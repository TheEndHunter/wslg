# Licensed under the MIT license.
"""Build as the caller. Attach two short-lived Android processes for a benchmark."""

import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time


MODES = ("auto", "virpipe", "swiftshader")
SOCKET_DIR = "/mnt/wslg/virgl"
SERVICE_UID = 1000  # WSLg server identity, independent of the interactive WSL user
MAX_ELF = 256 * 1024
PATH = "/usr/sbin:/usr/bin:/sbin:/bin"


def build():
    """Link a native PIE against Android sonames without installing an SDK."""
    if os.uname().machine not in ("x86_64", "aarch64"):
        raise RuntimeError("Use native x86_64 or aarch64 Linux and matching Android.")
    source = Path(__file__).resolve().with_suffix(".c")
    with tempfile.TemporaryDirectory(prefix="wslg-bridge-") as work:
        # Link-only symbol tables. Android supplies the real libraries.
        libs = {
            "libc.so": "__libc_init _exit dprintf getuid getgid setenv alarm strstr "
                       "strcmp memcpy memset usleep read write clock_gettime qsort",
            "libdl.so": "dlopen dlsym dlerror dladdr",
        }
        for name, symbols in libs.items():
            code = "".join(f"void {s}(void) {{}}\n" for s in symbols.split())
            subprocess.run(["cc", "-fno-builtin", "-shared", "-fPIC", "-nostdlib",
                            "-Wl,-soname," + name, "-x", "c", "-", "-o", name],
                           cwd=work, text=True, input=code, check=True)
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-fPIE",
                        "-fno-builtin", "-fno-stack-protector", "-U_FORTIFY_SOURCE",
                        "-nostdlib", "-pie", "-Wl,--dynamic-linker=/system/bin/linker64,"
                        "-z,now,-z,noexecstack,-z,max-page-size=16384",
                        str(source), "./libc.so", "./libdl.so", "-o", "bridge"],
                       cwd=work, check=True)
        return (Path(work) / "bridge").read_bytes()


def benchmark(renderer, frames):
    try:
        data = build()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("Could not compile the Android bridge.") from exc
    print("Attaching temporary Android workers to the running Waydroid container.",
          flush=True)
    # sudo authenticates via the terminal. No writable file is opened by root
    # to retrieve the program, which will run only inside the guest as AID_SYSTEM.
    return subprocess.run(["/usr/bin/sudo", "/usr/bin/python3", "-I",
                           str(Path(__file__).resolve()), renderer, str(frames)],
                          input=data).returncode


@contextmanager
def closing_fd(fd):
    try:
        yield fd
    finally:
        os.close(fd)


def endpoint(directory=SOCKET_DIR):
    flags = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
    with closing_fd(os.open(directory, flags | os.O_DIRECTORY)) as parent:
        info = os.fstat(parent)
        if info.st_uid != SERVICE_UID or stat.S_IMODE(info.st_mode) != 0o700:
            raise RuntimeError("Refusing unexpected WSLg VirGL directory owner or mode.")
        fd = os.open("vtest", flags, dir_fd=parent)
    info = os.fstat(fd)
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != SERVICE_UID
            or stat.S_IMODE(info.st_mode) != 0o700):
        os.close(fd)
        raise RuntimeError("Refusing unexpected WSLg VirGL socket type, owner or mode.")
    return fd


def program(data):
    if not data.startswith(b"\x7fELF\x02") or len(data) > MAX_ELF:
        raise RuntimeError("Unexpected bridge executable.")
    fd = os.memfd_create("wslg-frame-bridge", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING
                         | getattr(os, "MFD_EXEC", 0x10))
    try:
        if os.write(fd, data) != len(data):
            raise RuntimeError("Incomplete executable.")
        os.fchmod(fd, 0o555)
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW
                    | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SEAL)
        return fd
    except BaseException:
        os.close(fd)
        raise


# Android system UID and GID are independent of the invoking Linux account.
# Keep vendor libraries off libgui's search path so its EGL imports resolve.
GUEST = """
    set -eu
    [ "$(/system/bin/id -u)" = 1000 ] && [ "$(/system/bin/id -g)" = 1000 ] || exit 11
    [ -x "$1" ] && [ -p "/proc/self/fd/$4" ] && [ -p "/proc/self/fd/$5" ] || exit 12
    unset LD_PRELOAD
    if [ "$2" = virpipe ]; then
        [ -S "$3" ] || exit 13
        export LD_LIBRARY_PATH=/vendor/lib64/egl:/vendor/lib64:/vendor/lib64/hw:/system/lib64
    else
        search=/system/lib64
        for dir in /apex/com.android.i18n/lib64 /apex/com.android.runtime/lib64 \
                   /apex/com.android.art/lib64 /apex/com.android.media/lib64 \
                   /apex/com.android.os.statsd/lib64 /apex/com.android.conscrypt/lib64 \
                   /system_ext/lib64; do
            if [ -d "$dir" ]; then search="$search:$dir"; fi
        done
        export LD_LIBRARY_PATH="$search"
    fi
    exec "$@"
"""


def worker(elf, mode, sock, data, ack, count):
    args = ["/usr/bin/lxc-attach", "-P", "/var/lib/waydroid/lxc", "-n", "waydroid",
            "--clear-env", "--uid=1000", "--gid=1000"]
    for var in ("PATH=/system/bin:/vendor/bin:/apex/com.android.runtime/bin",
                "ANDROID_ROOT=/system", "ANDROID_DATA=/data", "ANDROID_STORAGE=/storage",
                "ANDROID_RUNTIME_ROOT=/apex/com.android.runtime",
                "ANDROID_ART_ROOT=/apex/com.android.art",
                "ANDROID_I18N_ROOT=/apex/com.android.i18n",
                "ANDROID_TZDATA_ROOT=/apex/com.android.tzdata"):
        args.extend(["--set-var", var])
    fds = (elf, data, ack)
    path = "none"
    if mode == "virpipe":
        fds += (sock,)
        path = f"/proc/self/fd/{sock}"
    args.extend(["--", "/system/bin/sh", "-c", GUEST, "bridge", f"/proc/self/fd/{elf}",
                 mode, path, str(data), str(ack), str(count)])
    return args, fds


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def stream(elf, mode, sock, count, command=worker):
    print(f"Testing {mode}, {count} measured frames + 1 warm-up", flush=True)
    with ExitStack() as stack:
        jobs = []
        with ExitStack() as pipes:
            data_in, data_out = os.pipe()
            pipes.callback(os.close, data_in)
            pipes.callback(os.close, data_out)
            ack_in, ack_out = os.pipe()
            pipes.callback(os.close, ack_in)
            pipes.callback(os.close, ack_out)
            for role, data, ack in [(mode, data_out, ack_in), ("queue", data_in, ack_out)]:
                args, fds = command(elf, role, sock, data, ack, count)
                log = stack.enter_context(tempfile.TemporaryFile())
                proc = subprocess.Popen(args, cwd="/", env={"PATH": PATH, "LC_ALL": "C"},
                                        stdin=subprocess.DEVNULL, stdout=log,
                                        stderr=subprocess.STDOUT, pass_fds=fds)
                stack.callback(stop, proc)
                jobs.append((proc, log))
        # Close the parent's pipe ends before waiting, so a peer failure sends EOF.
        deadline = time.monotonic() + 125
        results = []
        for proc, log in jobs:
            try:
                code = proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Frame bridge timed out.") from exc
            log.seek(0)
            output = log.read(65536).decode(errors="replace")
            print(output, end="", flush=True)
            results.append((code, output.splitlines()))
        (producer, gl), (consumer, queue) = results
        if producer == 40 and consumer == 21:
            return False  # EGL unavailable and the queue saw EOF before any frame
        if (producer or consumer or f"PASS render {count}" not in gl
                or f"PASS queue {count}" not in queue):
            raise RuntimeError(f"Unverified stream (renderer exit {producer}, queue exit {consumer}).")
        return True


def run(elf, mode, count):
    if mode != "swiftshader":
        try:
            sock = endpoint()
        except FileNotFoundError:
            if mode == "virpipe":
                raise RuntimeError("Missing WSLg vtest socket. Check WSLG_VIRGL.")
            print("No WSLg vtest socket. Trying SwiftShader.")
        else:
            with closing_fd(sock):
                if stream(elf, "virpipe", sock, count):
                    return
            if mode == "virpipe":
                raise RuntimeError("Virpipe renderer unavailable.")
            print("Virpipe initialization failed. Trying SwiftShader.")
    if not stream(elf, "swiftshader", None, count):
        raise RuntimeError("Android did not provide a working SwiftShader context.")


def main():
    parser = argparse.ArgumentParser(description="Internal Waydroid bridge worker")
    parser.add_argument("renderer", choices=MODES)
    parser.add_argument("frames", type=int)
    args = parser.parse_args()
    if os.geteuid() != 0 or not 1 <= args.frames <= 600:
        parser.error("Use wslg_waydroid.py --benchmark FRAMES as your normal user.")
    with closing_fd(program(sys.stdin.buffer.read(MAX_ELF + 1))) as elf:
        run(elf, args.renderer, args.frames)
    print("Verified private ImageReader stream. SurfaceFlinger configuration unchanged.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError) as error:
        sys.exit(f"frame-bridge: {error}")
