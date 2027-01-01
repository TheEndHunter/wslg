#!/usr/bin/env python3
# Licensed under the MIT license.
"""Open Waydroid on WSLg from the user distribution."""

import argparse
from contextlib import contextmanager, ExitStack
import errno
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time


def connect_socket(path):
    if not path.is_absolute():
        raise OSError(errno.EINVAL, "expected an absolute socket path")
    if not stat.S_ISSOCK(path.stat().st_mode):
        raise OSError(errno.ENOTSOCK, "not a socket")
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(0.5)
        client.connect(str(path))


def listening(path):
    try:
        connect_socket(path)
        return True
    except OSError:
        return False


def wayland_socket(runtime, shared, display):
    """Keep the selected display and retry only a starting WSLg compositor."""
    paths = tuple(dict.fromkeys((runtime / display, shared / display)))
    deadline = time.monotonic() + 5
    while True:
        failures = []
        retry = False
        for path in paths:
            try:
                connect_socket(path)
                return path.resolve()
            except OSError as exc:
                detail = exc.strerror or str(exc) or type(exc).__name__
                if isinstance(exc, PermissionError):
                    detail = f"Permission denied for UID {os.getuid()}"
                    try:
                        info = path.stat()
                        detail += f" (owner UID {info.st_uid}, mode {stat.S_IMODE(info.st_mode):04o})"
                    except OSError:
                        pass
                elif path == shared / "wayland-0" and isinstance(
                        exc, (FileNotFoundError, ConnectionRefusedError, TimeoutError)):
                    retry = True
                failures.append(f"{path} ({detail})")
        remaining = deadline - time.monotonic()
        if not retry or remaining <= 0:
            raise RuntimeError("Cannot connect to Wayland display. Tried " +
                               ", ".join(failures) + ". Check WSLg.")
        time.sleep(min(0.25, remaining))


def session_environment(environ, share, private):
    env = environ.copy()
    # A caller's Wayland file descriptor is not inherited by child processes.
    env.pop("WAYLAND_SOCKET", None)
    shared = share / "runtime-dir"
    runtime = Path(env.get("XDG_RUNTIME_DIR") or shared)
    display = env.get("WAYLAND_DISPLAY") or "wayland-0"
    # Preserve the user's XDG runtime directory for the session bus.
    env["WAYLAND_DISPLAY"] = str(wayland_socket(runtime, shared, display))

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
def child(command, env, stop_timeout=5):
    process = subprocess.Popen(command, env=env)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=stop_timeout)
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


MULTI_WINDOW = "persist.waydroid.multi_windows"


def query(env, *command, timeout=15):
    """Waydroid sometimes logs a D-Bus failure and exits successfully."""
    try:
        result = subprocess.run(["waydroid", *command], env=env, timeout=timeout,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Timed out waiting for waydroid {command[0]}.") from exc
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"waydroid {command[0]} failed")
    errors = ("failed to access iplatform", "waydroid session is stopped",
              "waydroid is not initialized", "failed to get service waydroidplatform",
              "sending reply failed", "error:")
    # App names may contain arbitrary text. Keep them out of error matching.
    diagnostics = result.stderr
    if command[:2] != ("app", "list"):
        diagnostics += result.stdout
    if any(msg in diagnostics.lower() for msg in errors):
        raise RuntimeError(diagnostics.strip())
    return result.stdout.strip()


def running_on_display(env):
    fields = {}
    for line in query(env, "status").splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    if fields.get("Session") == "STOPPED":
        return False
    if (fields.get("Session") != "RUNNING"
            or fields.get("Container") not in ("RUNNING", "FROZEN")
            or not fields.get("Session user", "").endswith(f"({os.getuid()})")):
        raise RuntimeError("Cannot confirm your Waydroid session. Check waydroid status.")
    display = fields.get("Wayland display", "")
    if display:
        socket_path = Path(env.get("XDG_RUNTIME_DIR") or "/mnt/wslg/runtime-dir") / display
        try:
            if socket_path.samefile(env["WAYLAND_DISPLAY"]):
                return True
        except OSError:
            pass
    raise RuntimeError("Waydroid is using a different display. Save work and run "
                       "'waydroid session stop' before switching.")


def wait_for_android(env, process):
    deadline = time.monotonic() + 90
    last_error = "Android is still booting"
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError("Waydroid exited before boot completed. Check waydroid log.")
        try:
            ready = query(env, "prop", "get", "sys.boot_completed", timeout=5) == "1"
        except RuntimeError as error:
            last_error = str(error)
        else:
            if ready and running_on_display(env):
                if process is not None and process.poll() is not None:
                    raise RuntimeError("Waydroid session owner exited during startup.")
                return
        time.sleep(1)
    raise RuntimeError(f"Android did not become ready. {last_error}. Check waydroid log.")


def launch_package(env, package):
    if query(env, "prop", "get", MULTI_WINDOW) != "true":
        raise RuntimeError("Multi-window mode is off. Stop Waydroid and use "
                           "'--multi-window on --app PACKAGE' for first setup.")
    installed = query(env, "app", "list", timeout=30)
    fields = (line.partition(":") for line in installed.splitlines())
    if not any(key.strip() == "packageName" and value.strip() == package for key, _, value in fields):
        raise RuntimeError(f"{package} not found in waydroid app list.")
    if not running_on_display(env):
        raise RuntimeError("Waydroid stopped before app launch.")
    query(env, "app", "launch", package, timeout=30)
    print(f"Requested {package} on {env['WAYLAND_DISPLAY']}", flush=True)


def app_session(env, package, setting):
    """Use a background boot so an app request never invokes show-full-ui."""
    if running_on_display(env):
        if setting:
            raise RuntimeError("Save work and stop Waydroid before changing multi-window mode.")
        wait_for_android(env, None)
        launch_package(env, package)
        return 0

    if setting:
        # Android's hardware composer reads this property at startup. Only
        # restart a session started here, never one found on the session bus.
        desired = "true" if setting == "on" else "false"
        with child(["waydroid", "session", "start"], env, stop_timeout=30) as setup:
            wait_for_android(env, setup)
            if setup.poll() is not None:
                raise RuntimeError("Setup session closed before the property change.")
            query(env, "prop", "set", MULTI_WINDOW, desired)
            if query(env, "prop", "get", MULTI_WINDOW) != desired:
                raise RuntimeError("Waydroid did not confirm the multi-window setting.")
            print(f"Set {MULTI_WINDOW}={desired}", flush=True)
        if not package:
            return 0
        if running_on_display(env):
            raise RuntimeError("Waydroid is still stopping. Retry --app after it stops.")

    with child(["waydroid", "session", "start"], env, stop_timeout=30) as session:
        wait_for_android(env, session)
        launch_package(env, package)
        print("Leave this terminal open. Run 'waydroid session stop' to finish.", flush=True)
        status = session.wait()
        return status if status >= 0 else 128 - status


def package_name(value):
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+", value):
        raise argparse.ArgumentTypeError("expected a package name such as com.android.settings")
    return value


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
    mode.add_argument("--app", type=package_name, metavar="PACKAGE",
                      help="open one Android package directly on WSLg")
    parser.add_argument("--multi-window", choices=("on", "off"),
                        help="persist Waydroid window mode in a temporary background session")
    mode.add_argument("--check", action="store_true", help="check sockets, binderfs and memfd")
    mode.add_argument("--check-virgl", action="store_true", help="check Linux host GPU forwarding")
    mode.add_argument("--benchmark", type=int, metavar="FRAMES",
                      help="test 1 to 600 frames in a running Android container (uses sudo)")
    parser.add_argument("--size", type=window_size, help="nested Weston output, e.g. 1280x720")
    parser.add_argument("--renderer", choices=("auto", "virpipe", "swiftshader"),
                        help="benchmark renderer only (default auto)")
    args = parser.parse_args(argv)
    other = args.direct or args.check or args.check_virgl or args.benchmark is not None
    if args.multi_window and (other or args.nested or (args.app and args.multi_window == "off")):
        parser.error("--multi-window is standalone or use --multi-window on --app PACKAGE")
    if args.size and (other or args.app or args.multi_window):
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
        share = Path("/mnt/wslg")
        if args.app or args.multi_window:
            direct = dict(os.environ, WAYLAND_DISPLAY=str(share / "runtime-dir/wayland-0"))
            env = session_environment(direct, share, private)
            return app_session(env, args.app, args.multi_window)
        env = session_environment(os.environ, share, private)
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
