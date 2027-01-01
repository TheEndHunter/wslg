# Licensed under the MIT license.
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import wslg_waydroid as launcher


class SocketTests(unittest.TestCase):
    def test_listener_and_stale_socket(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            path = Path(tmp) / "wayland-0"
            try:
                sock = socket.socket(socket.AF_UNIX)
            except PermissionError:
                self.skipTest("AF_UNIX is restricted on this host")
            with sock:
                sock.bind(str(path))
                sock.listen()
                self.assertTrue(launcher.listening(path))
            self.assertFalse(launcher.listening(path))

    def test_regular_file_is_not_a_socket(self):
        self.assertFalse(launcher.listening(Path(__file__).resolve()))

    def test_probe_checks_connection(self):
        path = Path("/run/user/1000/wayland-0")
        with patch.object(Path, "stat", return_value=Mock(st_mode=stat.S_IFSOCK)), patch.object(socket, "socket") as sock:
            client = sock.return_value.__enter__.return_value
            self.assertTrue(launcher.listening(path))
            client.connect.assert_called_once_with(str(path))
            client.connect.side_effect = ConnectionRefusedError
            self.assertFalse(launcher.listening(path))


class DisplayTests(unittest.TestCase):
    shared = Path("/mnt/wslg/runtime-dir")
    runtime = Path("/run/user/1002")

    def test_private_socket_reports_owner_without_retry(self):
        display = self.shared / "wayland-0"
        info = Mock(st_mode=stat.S_IFSOCK | 0o700, st_uid=1000)
        with patch.object(Path, "stat", return_value=info), \
                patch.object(launcher.os, "getuid", return_value=1002), \
                patch.object(launcher, "connect_socket", side_effect=PermissionError) as connect, \
                patch.object(launcher.time, "sleep") as sleep, \
                self.assertRaisesRegex(RuntimeError, "Permission denied for UID 1002 .*owner UID 1000, mode 0700"):
            launcher.wayland_socket(self.runtime, self.shared, str(display))
        connect.assert_called_once_with(display)
        sleep.assert_not_called()

    def test_shared_socket_starts_late(self):
        display = self.shared / "wayland-0"
        with patch.object(launcher, "connect_socket",
                          side_effect=[FileNotFoundError, ConnectionRefusedError, None]) as connect, \
                patch.object(launcher.time, "sleep") as sleep:
            self.assertEqual(launcher.wayland_socket(self.runtime, self.shared, str(display)),
                             display.resolve())
        self.assertEqual(connect.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_report_both_endpoints_after_deadline(self):
        with patch.object(launcher, "connect_socket",
                          side_effect=[FileNotFoundError, ConnectionRefusedError]), \
                patch.object(launcher.time, "monotonic", side_effect=[0, 5]), \
                self.assertRaisesRegex(RuntimeError, "FileNotFoundError.*ConnectionRefusedError"):
            launcher.wayland_socket(self.runtime, self.shared, "wayland-0")


class WaydroidTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.share = Path(tmp.name)
        self.shared = self.share / "runtime-dir"
        self.runtime = self.share / "user"
        self.private = self.share / "private"
        self.private.mkdir(mode=0o700)
        self.env = {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": "wayland-0"}
        self.listeners = set()

        def connect(path):
            if path not in self.listeners:
                raise FileNotFoundError

        probe = patch.object(launcher, "connect_socket", side_effect=connect)
        probe.start()
        self.addCleanup(probe.stop)

    def listen(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        self.listeners.add(path)

    def prepare(self):
        return launcher.session_environment(self.env, self.share, self.private)

    def test_existing_user_sockets_take_priority(self):
        self.listen(self.runtime / "wayland-0")
        self.listen(self.runtime / "pulse/native")
        self.listen(self.shared / "wayland-0")
        self.listen(self.shared / "pulse/native")
        env = self.prepare()
        self.assertEqual(env["WAYLAND_DISPLAY"], str(self.runtime / "wayland-0"))
        self.assertEqual(env["PULSE_RUNTIME_PATH"], str(self.runtime / "pulse"))
        self.assertEqual(self.env["WAYLAND_DISPLAY"], "wayland-0")
        self.assertFalse(list(self.private.iterdir()))

    def test_fallback_leaves_existing_user_files_alone(self):
        self.runtime.mkdir()
        (self.runtime / "wayland-0").symlink_to("missing")
        (self.runtime / "pulse").mkdir()
        original = self.runtime / "pulse/native"
        original.write_text("keep")
        self.listen(self.shared / "wayland-0")
        self.listen(self.shared / "pulse/native")
        env = self.prepare()
        self.assertEqual(env["WAYLAND_DISPLAY"], str(self.shared / "wayland-0"))
        self.assertEqual(env["PULSE_RUNTIME_PATH"], str(self.shared / "pulse"))
        self.assertEqual(env["XDG_RUNTIME_DIR"], str(self.runtime))
        self.assertEqual(original.read_text(), "keep")
        self.assertTrue((self.runtime / "wayland-0").is_symlink())

    def test_absolute_display_and_explicit_audio_runtime(self):
        self.listen(self.share / "display")
        self.listen(self.share / "audio/native")
        self.env = {"WAYLAND_DISPLAY": str(self.share / "display"),
                    "PULSE_RUNTIME_PATH": str(self.share / "audio")}
        self.assertEqual(self.prepare(), self.env)

    def test_user_session_uses_paths_instead_of_inherited_descriptor(self):
        self.listen(self.runtime / "wayland-0")
        self.listen(self.runtime / "pulse/native")
        self.env["WAYLAND_SOCKET"] = "7"
        self.assertNotIn("WAYLAND_SOCKET", self.prepare())
        self.assertEqual(self.env["WAYLAND_SOCKET"], "7")

    def test_pulse_server_alias_is_private(self):
        self.listen(self.shared / "wayland-0")
        self.listen(self.share / "PulseServer")
        self.env = {"PULSE_SERVER": "unix:" + str(self.share / "PulseServer")}
        env = self.prepare()
        self.assertEqual(env["PULSE_RUNTIME_PATH"], str(self.private))
        self.assertTrue((self.private / "native").samefile(self.share / "PulseServer"))

    def test_missing_display_or_audio(self):
        with patch.object(launcher.time, "monotonic", side_effect=[0, 6]), self.assertRaisesRegex(RuntimeError, "Wayland"):
            self.prepare()
        self.listen(self.shared / "wayland-0")
        with self.assertRaisesRegex(RuntimeError, "PulseAudio"):
            self.prepare()

    def test_direct_launch(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            spawn.return_value.wait.return_value = 3
            self.assertEqual(launcher.launch(self.env, self.private, False), 3)
            spawn.assert_called_once_with(["waydroid", "show-full-ui"], env=self.env)

    def test_waydroid_status_and_nested_socket_isolation(self):
        self.listen(self.shared / "wayland-0")
        self.listen(self.shared / "pulse/native")
        env = self.prepare()
        processes = []

        def spawn(command, env):
            if command[0] == "weston":
                self.listen(Path(env["XDG_RUNTIME_DIR"]) / "wayland-0")
                proc = real_popen(["sleep", "30"])
            else:
                proc = real_popen(["sh", "-c", "exit 7"])
            processes.append(proc)
            return proc

        real_popen = subprocess.Popen
        with patch.object(launcher.subprocess, "Popen", side_effect=spawn) as mock:
            self.assertEqual(launcher.launch(env, self.private, True), 7)
        weston, waydroid = mock.call_args_list
        self.assertEqual(weston.args[0][0], "weston")
        parent = weston.kwargs["env"]
        session = waydroid.kwargs["env"]
        self.assertEqual(parent["WAYLAND_DISPLAY"], str(self.shared / "wayland-0"))
        self.assertEqual(parent["XDG_RUNTIME_DIR"], str(self.private))
        self.assertEqual(waydroid.args[0], ["waydroid", "show-full-ui"])
        self.assertEqual(session["WAYLAND_DISPLAY"], str(self.private / "wayland-0"))
        self.assertEqual(session["XDG_RUNTIME_DIR"], str(self.runtime))
        self.assertIsNotNone(processes[0].returncode)

    def test_failed_nested_start_does_not_launch_waydroid(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            spawn.return_value.poll.return_value = 1
            with self.assertRaisesRegex(RuntimeError, "Weston"):
                launcher.launch(self.env, self.private, True)
            spawn.assert_called_once()


class VirglTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def test_missing_or_unsafe_socket(self):
        with self.assertRaisesRegex(RuntimeError, "Missing"):
            launcher.check_virgl(self.directory)
        (self.directory / "vtest").touch()
        with self.assertRaisesRegex(RuntimeError, "type or owner"):
            launcher.check_virgl(self.directory)
        self.directory.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "private"):
            launcher.check_virgl(self.directory)

    @patch("wslg_waydroid.stat.S_ISSOCK", return_value=True)
    @patch("wslg_waydroid.subprocess.run")
    def test_renderer(self, run, _socket):
        endpoint = self.directory / "vtest"
        endpoint.touch()
        label = "OpenGL ES profile renderer: "
        run.return_value.stdout = ("GBM platform: eglInitialize failed\n" + label +
                                   "virgl (D3D12 (NVIDIA GeForce RTX 3090))")
        self.assertEqual(launcher.check_virgl(self.directory), 0)
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["VTEST_SOCKET_NAME"], str(endpoint))
        self.assertEqual(env["GALLIUM_DRIVER"], "virpipe")
        self.assertEqual(env["LIBGL_ALWAYS_SOFTWARE"], "1")
        for renderer in ("D3D12 (AMD)", "virgl (llvmpipe)",
                         "virgl (D3D12 (Microsoft Basic Render Driver))"):
            run.return_value.stdout = label + renderer
            with self.assertRaisesRegex(RuntimeError, "No hardware"):
                launcher.check_virgl(self.directory)
        run.side_effect = subprocess.TimeoutExpired("eglinfo", 20)
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            launcher.check_virgl(self.directory)


if __name__ == "__main__":
    unittest.main()
