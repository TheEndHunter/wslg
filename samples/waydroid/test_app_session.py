# Licensed under the MIT license.
"""Exercise session lifetime and display selection without WSL or Android."""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import wslg_waydroid as launcher


PACKAGE = "com.android.settings"


class AppTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runtime = Path(folder.name)
        self.display = self.runtime / "wayland-0"
        self.display.touch()
        self.env = {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": str(self.display)}
        self.running = False
        self.mode = "true"
        self.owner = os.getuid()
        self.commands = []
        self.children = []
        for method, side_effect in [("run", self.run_command), ("Popen", self.spawn)]:
            ctx = patch.object(subprocess, method, side_effect=side_effect)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.state = "RUNNING"
        self.session_display = "wayland-0"
        self.verified = True
        self.boot = "1"

    def spawn(self, args, env):
        self.assertEqual(args, ["waydroid", "session", "start"])
        self.assertEqual(env, self.env)
        self.assertFalse(self.running)
        self.running = True
        proc = Mock()
        proc.poll.side_effect = lambda: None if self.running else 0
        proc.wait.return_value = 0
        proc.terminate.side_effect = lambda: setattr(self, "running", False)
        self.children.append(proc)
        return proc

    def run_command(self, args, **kwargs):
        self.assertEqual(kwargs["env"], self.env)
        self.assertGreater(kwargs["timeout"], 0)
        self.assertEqual(args[0], "waydroid")
        cmd = args[1:]
        self.commands.append(cmd)
        out = ""
        if cmd == ["status"]:
            out = (f"Session: RUNNING\nContainer: {self.state}\nSession user: dev({self.owner})\n"
                   f"Wayland display: {self.session_display}" if self.running else "Session: STOPPED")
        elif cmd == ["prop", "get", "sys.boot_completed"]:
            out = self.boot
        elif cmd == ["prop", "get", launcher.MULTI_WINDOW]:
            out = self.mode
        elif cmd[:3] == ["prop", "set", launcher.MULTI_WINDOW]:
            if self.verified:
                self.mode = cmd[3]
        elif cmd == ["app", "list"]:
            out = f"Name: Settings\npackageName: {PACKAGE}\ncategories:\n"
        elif cmd != ["app", "launch", PACKAGE]:
            self.fail(f"Unexpected command {cmd}")
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def test_cold_boot_and_second_launch(self):
        self.assertEqual(launcher.app_session(self.env, PACKAGE, None), 0)
        self.assertEqual(len(self.children), 1)
        self.assertIn(["app", "launch", PACKAGE], self.commands)
        self.assertFalse(any("set" in cmd for cmd in self.commands))
        self.running = True
        self.state = "FROZEN"
        self.assertEqual(launcher.app_session(self.env, PACKAGE, None), 0)
        self.assertEqual(len(self.children), 1)
        self.assertTrue(self.running)

    def test_setup_restarts_only_owned_session(self):
        self.mode = ""
        launcher.app_session(self.env, PACKAGE, "on")
        self.assertEqual(self.mode, "true")
        self.assertEqual(len(self.children), 2)
        self.children[0].terminate.assert_called_once()
        self.assertEqual(self.commands.count(["app", "launch", PACKAGE]), 1)
        self.assertEqual(self.commands.count(["prop", "get", "sys.boot_completed"]), 2)
        launcher.app_session(self.env, None, "off")
        self.assertEqual(self.mode, "false")
        self.assertFalse(self.running)

    def test_does_not_stop_or_reconfigure_active_session(self):
        self.running = True
        with self.assertRaisesRegex(RuntimeError, "stop Waydroid"):
            launcher.app_session(self.env, PACKAGE, "on")
        self.session_display = "/tmp/nested-example/wayland-0"
        with self.assertRaisesRegex(RuntimeError, "different display"):
            launcher.app_session(self.env, PACKAGE, None)
        self.owner += 1
        with self.assertRaisesRegex(RuntimeError, "confirm"):
            launcher.app_session(self.env, PACKAGE, None)
        self.assertEqual(self.commands, [["status"]] * 3)

    def test_mode_and_package_must_match(self):
        self.mode = "false"
        with self.assertRaisesRegex(RuntimeError, "mode is off"):
            launcher.app_session(self.env, PACKAGE, None)
        self.verified = False
        with self.assertRaisesRegex(RuntimeError, "did not confirm"):
            launcher.app_session(self.env, PACKAGE, "on")
        self.mode = "true"
        with self.assertRaisesRegex(RuntimeError, "not found"):
            launcher.app_session(self.env, "com.android", None)
        self.assertFalse(self.running)
        self.assertNotIn(["app", "launch", PACKAGE], self.commands)

    def test_boot_timeout_or_early_exit(self):
        self.boot = ""
        with patch.object(launcher.time, "monotonic", side_effect=[0, 1, 91]), \
                patch.object(launcher.time, "sleep"), self.assertRaisesRegex(RuntimeError, "did not become ready"):
            launcher.app_session(self.env, PACKAGE, None)
        self.assertFalse(self.running)
        with self.assertRaisesRegex(RuntimeError, "exited"):
            launcher.wait_for_android(self.env, self.children[0])

    def test_cli_errors_including_zero_exit(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout="", stderr="Failed to access IPlatform service")):
            with self.assertRaisesRegex(RuntimeError, "IPlatform"):
                launcher.query(self.env, "app", "launch", PACKAGE)
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("waydroid", 5)):
            with self.assertRaisesRegex(RuntimeError, "Timed out"):
                launcher.query(self.env, "status")

    def test_app_forces_shared_socket_and_keeps_alias_alive(self):
        def connect(path):
            if path.name not in ("wayland-0", "PulseServer"):
                raise FileNotFoundError

        def check_env(env, package, setting):
            self.assertEqual(env["WAYLAND_DISPLAY"], "/mnt/wslg/runtime-dir/wayland-0")
            self.assertTrue((Path(env["PULSE_RUNTIME_PATH"]) / "native").is_symlink())
            self.assertEqual((package, setting), (PACKAGE, "on"))
            return 0

        with patch.object(launcher.sys, "argv", ["script", "--app", PACKAGE, "--multi-window", "on"]), \
                patch.dict(os.environ, {"WAYLAND_DISPLAY": "/nested/wayland-0"}, clear=True), \
                patch.object(os, "geteuid", return_value=1002), \
                patch.object(launcher, "connect_socket", side_effect=connect), \
                patch.object(launcher, "app_session", side_effect=check_env):
            self.assertEqual(launcher.main(), 0)

    def test_reject_bad_options(self):
        for extra in (["--direct"], ["--nested"], ["--size", "10x20"], ["--multi-window", "off"],
                      ["--check"], ["--benchmark", "5"], ["--renderer", "auto"]):
            with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                launcher.options(["--app", PACKAGE] + extra)
        for name in ("app", "../foo", "--help", "com.foo;echo", "com..app", "com.app /tmp"):
            with self.subTest(name=name), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                launcher.options(["--app", name])
