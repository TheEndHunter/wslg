# Licensed under the MIT license.
import contextlib
import ctypes.util
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import frame_bridge as bridge
import wslg_waydroid as launcher


class LaunchTests(unittest.TestCase):
    def test_windowed_by_default_and_explicit_direct(self):
        for argv, nested, size in [([], True, None), (["--direct"], False, None),
                                   (["--nested", "--size", "1280x720"], True, (1280, 720))]:
            with patch.object(launcher.sys, "argv", ["script"] + argv), \
                    patch.object(os, "geteuid", return_value=1002), \
                    patch.object(launcher, "session_environment", return_value={}), \
                    patch.object(launcher, "launch", return_value=0) as launch:
                self.assertEqual(launcher.main(), 0)
                self.assertEqual(launch.call_args.args[2:], (nested, size))

    def test_invalid_combinations(self):
        for args in ("--direct --size 800x600", "--renderer virpipe", "--size 0x100",
                     "--size 1024x", "--benchmark 601", "--benchmark 0", "--direct --nested",
                     "--benchmark 1 --check", "--renderer none --benchmark 1"):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                launcher.options(args.split())

    def test_benchmark_never_starts_desktop(self):
        with patch.object(launcher.sys, "argv", ["script", "--benchmark", "30"]), \
                patch.object(os, "geteuid", return_value=1002), \
                patch.object(bridge, "benchmark", return_value=0) as bench:
            self.assertEqual(launcher.main(), 0)
            bench.assert_called_once_with("auto", 30)


class BridgeTests(unittest.TestCase):
    def test_socket_is_private_to_renderer(self):
        for mode in ("queue", "swiftshader", "virpipe"):
            args, fds = bridge.worker(4, mode, 5, 6, 7, 8)
            self.assertIn("--uid=1000", args)
            self.assertEqual(5 in fds, mode == "virpipe")
            self.assertEqual("/proc/self/fd/5" in args, mode == "virpipe")
            self.assertIn("--clear-env", args)
            self.assertEqual(args[-3:], ["6", "7", "8"])

    def test_reject_untrusted_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bridge, "SERVICE_UID", os.getuid()):
            folder = Path(tmp)
            node = folder / "vtest"
            node.touch(mode=0o700)
            with self.assertRaisesRegex(RuntimeError, "socket"):
                bridge.endpoint(folder)
            node.unlink()
            node.symlink_to("/does/not/exist")
            with self.assertRaisesRegex(RuntimeError, "socket"):
                bridge.endpoint(folder)
            folder.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, "directory"):
                bridge.endpoint(folder)

    def test_auto_missing_endpoint(self):
        with patch.object(bridge, "endpoint", side_effect=FileNotFoundError), \
                patch.object(bridge, "stream") as stream:
            bridge.run(4, "auto", 7)
            stream.assert_called_once_with(4, "swiftshader", None, 7)
            with self.assertRaises(RuntimeError):
                bridge.run(4, "virpipe", 7)
            self.assertEqual(stream.call_count, 1)

    def test_auto_refuses_invalid_socket(self):
        with patch.object(bridge, "endpoint", side_effect=RuntimeError("bad mode")), \
                patch.object(bridge, "stream") as stream, self.assertRaises(RuntimeError):
            bridge.run(4, "auto", 2)
        stream.assert_not_called()

    def test_fallback_only_on_initialization_failure(self):
        with patch.object(bridge, "endpoint", return_value=os.open("/dev/null", os.O_RDONLY)), \
                patch.object(bridge, "stream", side_effect=[False, True]) as stream:
            bridge.run(4, "auto", 20)
            self.assertEqual([c.args[1] for c in stream.call_args_list], ["virpipe", "swiftshader"])
        with patch.object(bridge, "endpoint", return_value=os.open("/dev/null", os.O_RDONLY)), \
                patch.object(bridge, "stream", side_effect=RuntimeError("bad pixel")) as stream, \
                self.assertRaisesRegex(RuntimeError, "bad pixel"):
            bridge.run(4, "auto", 20)
        self.assertEqual(stream.call_count, 1)

    def test_swiftshader_never_opens_socket(self):
        with patch.object(bridge, "endpoint") as sock, patch.object(bridge, "stream"):
            bridge.run(4, "swiftshader", 7)
            sock.assert_not_called()

    def test_require_both_pass_markers(self):
        def silent(*args):
            return ["/bin/true"], ()
        with self.assertRaisesRegex(RuntimeError, "Unverified"):
            bridge.stream(4, "virpipe", None, 5, silent)


@unittest.skipUnless(shutil.which("cc") and os.uname().machine in ("x86_64", "aarch64"),
                     "requires native 64-bit compiler")
class NativeTests(unittest.TestCase):
    def test_android_binary(self):
        data = bridge.build()
        self.assertTrue(data.startswith(b"\x7fELF\x02"))
        self.assertLess(len(data), bridge.MAX_ELF)
        self.assertIn(b"/system/bin/linker64\0", data)
        self.assertIn(b"libc.so\0", data)
        self.assertIn(b"libdl.so\0", data)
        self.assertNotIn(b"GLIBC_", data)

    @unittest.skipUnless(ctypes.util.find_library("EGL"), "requires desktop Mesa EGL")
    def test_stream_and_corruption(self):
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            binary = str(Path(tmp) / "test")
            subprocess.run(["cc", "-O2", "-DLOCAL_TEST", "-Wall", "-Wextra", "-Werror",
                            "-rdynamic", "frame_bridge.c", "mock_queue.c", "-ldl", "-o", binary],
                           cwd=here, check=True)

            def local(elf, role, sock, data, ack, count):
                return [elf, role, fault, str(data), str(ack), str(count)], (data, ack)

            fault = "none"
            with contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertTrue(bridge.stream(binary, "swiftshader", None, 6, local))
                self.assertIn("p95", log.getvalue())
                self.assertFalse(bridge.stream(binary, "virpipe", None, 6, local))
                fault = "corrupt"
                with self.assertRaisesRegex(RuntimeError, "queue exit 17"):
                    bridge.stream(binary, "swiftshader", None, 6, local)
                self.assertIn("622591/622592", log.getvalue())
