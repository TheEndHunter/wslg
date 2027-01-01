#!/usr/bin/env python3
# Licensed under the MIT license.
"""Open Waydroid on WSLg from the user distribution."""

import argparse
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time


def listening(path):
    """Ignore regular files, broken links and sockets left by a dead server."""
    try:
        if path.is_absolute() and path.is_socket():
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(0.5)
                client.connect(str(path))
                return True
    except OSError:
        pass
    return False


def session_environment(environ, share, private):
    env = environ.copy()
    # A caller's Wayland file descriptor is not inherited by child processes.
    env.pop("WAYLAND_SOCKET", None)
    shared = share / "runtime-dir"
    runtime = Path(env.get("XDG_RUNTIME_DIR") or shared)
    display = env.get("WAYLAND_DISPLAY") or "wayland-0"
    for candidate in (runtime / display, shared / display):
        if listening(candidate):
            # Waydroid accepts an absolute display. Preserve the user's XDG
            # runtime directory for the session bus and other desktop services.
            env["WAYLAND_DISPLAY"] = str(candidate.resolve())
            break
    else:
        raise RuntimeError(f"Cannot connect to Wayland display {display}. Check WSLg.")

    # Waydroid bind-mounts PULSE_RUNTIME_PATH/native into the container.
    # Prefer an existing native socket, including WSL's systemd projection.
    directories = [runtime / "pulse", shared / "pulse"]
    if env.get("PULSE_RUNTIME_PATH"):
        directories.insert(0, Path(env["PULSE_RUNTIME_PATH"]))
    for directory in dict.fromkeys(directories):
        if listening(directory / "native"):
            env["PULSE_RUNTIME_PATH"] = str(directory)
            break
    else:
        server = env.get("PULSE_SERVER") or str(share / "PulseServer")
        if server.startswith("unix:"):
            server = server[5:]
        if not listening(Path(server)):
            raise RuntimeError("Cannot connect to PulseAudio. Check WSLg and PULSE_SERVER.")
        # Keep the alias private to this invocation. Never replace host sockets.
        (private / "native").symlink_to(server)
        env["PULSE_RUNTIME_PATH"] = str(private)

    return env


@contextmanager
def child(command, env):
    process = subprocess.Popen(command, env=env)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def launch(env, private, nested, size=None):
    with ExitStack() as stack:
        if nested:
            # WAYLAND_DISPLAY selects Weston's Wayland backend. Keep its
            # socket separate from the absolute path of the parent display.
            display = private / "wayland-0"
            command = ["weston", "--no-config", "--socket=wayland-0", "--idle-time=0"]
            if size:
                command.extend([f"--width={size[0]}", f"--height={size[1]}"])
            try:
                weston = stack.enter_context(child(command, dict(env, XDG_RUNTIME_DIR=str(private))))
            except FileNotFoundError as exc:
                raise RuntimeError("Install weston for windowed mode or use --direct.") from exc
            deadline = time.monotonic() + 10
            while not listening(display):
                if weston.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Nested Weston did not open its Wayland socket.")
                time.sleep(0.1)
            env = dict(env, WAYLAND_DISPLAY=str(display))

        session = stack.enter_context(child(["waydroid", "show-full-ui"], env))
        if nested:
            while session.poll() is None:
                if weston.poll() is not None:
                    raise RuntimeError("Nested Weston closed during the Waydroid session.")
                time.sleep(0.25)
        status = session.wait()
        return status if status >= 0 else 128 - status


def check_virgl(directory):
    """Verify host EGL forwarding independently of Android startup."""
    endpoint = directory / "vtest"
    try:
        folder = directory.lstat()
        if (not stat.S_ISDIR(folder.st_mode) or stat.S_IMODE(folder.st_mode) != 0o700
                or folder.st_uid != os.geteuid()):
            raise RuntimeError("VirGL requires a private directory owned by your UID.")
        node = endpoint.lstat()
        if not stat.S_ISSOCK(node.st_mode) or node.st_uid != folder.st_uid:
            raise RuntimeError(f"Unexpected VirGL socket type or owner at {endpoint}")
    except FileNotFoundError as error:
        raise RuntimeError("Missing WSLg VirGL socket. Check WSLG_VIRGL and /dev/dxg.") from error

    env = dict(os.environ, LC_ALL="C", LIBGL_ALWAYS_SOFTWARE="1",
               GALLIUM_DRIVER="virpipe", VTEST_SOCKET_NAME=str(endpoint))
    try:
        result = subprocess.run(["eglinfo", "-B"], env=env, text=True, timeout=20,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except FileNotFoundError as error:
        raise RuntimeError("Install eglinfo (mesa-utils on Ubuntu).") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("VirGL EGL probe timed out.") from error

    # eglinfo probes every platform. GBM can fail on a working DXG system.
    for line in result.stdout.splitlines():
        label, _, renderer = line.strip().partition(":")
        renderer = renderer.strip()
        if (label == "OpenGL ES profile renderer" and renderer.startswith("virgl (D3D12 (")
                and not any(x in renderer.lower() for x in
                            ("llvmpipe", "softpipe", "warp", "basic render", "software"))):
            print("WSLg host GLES renderer:", renderer)
            return 0
    raise RuntimeError(f"No hardware VirGL/D3D12 GLES renderer reported via {endpoint}.")


def window_size(value):
    width, _, height = value.partition("x")
    if (not width.isdecimal() or not height.isdecimal()
            or not all(1 <= int(x) <= 8192 for x in (width, height))):
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT with dimensions from 1 to 8192")
    return int(width), int(height)


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--nested", action="store_true", help="use nested Weston (default)")
    mode.add_argument("--direct", action="store_true", help="use WSLg directly (may fill the desktop)")
    mode.add_argument("--check", action="store_true", help="check sockets, binderfs and memfd")
    mode.add_argument("--check-virgl", action="store_true", help="check Linux host GPU forwarding")
    mode.add_argument("--benchmark", type=int, metavar="FRAMES",
                      help="test 1 to 600 frames in a running Android container (uses sudo)")
    parser.add_argument("--size", type=window_size, help="nested Weston output, e.g. 1280x720")
    parser.add_argument("--renderer", choices=("auto", "virpipe", "swiftshader"),
                        help="benchmark renderer only (default auto)")
    args = parser.parse_args(argv)
    if args.size and (args.direct or args.check or args.check_virgl or args.benchmark is not None):
        parser.error("--size requires windowed launch")
    if args.renderer and args.benchmark is None:
        parser.error("--renderer requires --benchmark")
    if args.benchmark is not None and not 1 <= args.benchmark <= 600:
        parser.error("--benchmark requires 1 to 600 frames")
    return args


def main():
    args = options(sys.argv[1:])
    if os.geteuid() == 0:
        raise RuntimeError("run as your normal WSL user without sudo")

    if args.benchmark is not None:
        from frame_bridge import benchmark
        return benchmark(args.renderer or "auto", args.benchmark)

    if args.check_virgl:
        return check_virgl(Path("/mnt/wslg/virgl"))

    with tempfile.TemporaryDirectory(prefix="wslg-waydroid-", dir="/tmp") as tmp:
        private = Path(tmp)
        env = session_environment(os.environ, Path("/mnt/wslg"), private)
        if args.check:
            print("Wayland:", env["WAYLAND_DISPLAY"])
            print("PulseAudio:", (Path(env["PULSE_RUNTIME_PATH"]) / "native").resolve())
            if "binder" not in Path("/proc/filesystems").read_text().split():
                raise RuntimeError("Boot a WSL kernel with Android Binder and binderfs enabled.")
            os.close(os.memfd_create("wslg-waydroid"))
            print("binderfs and memfd are available")
            return 0
        return launch(env, private, not args.direct, args.size)


def shutdown(signum, frame):
    sys.exit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGHUP, shutdown)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError) as error:
        sys.exit(f"wslg-waydroid: {error}")
