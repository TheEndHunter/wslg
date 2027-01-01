# Running Waydroid on WSLg

Run the launcher in your **user distribution** as your normal Linux user.
It opens the Android UI through WSLg and passes the display and audio sockets
to Waydroid. You can run it from a checkout without rebuilding WSLg.

## Before the first launch

1. Boot WSL 2 with Binder IPC, binderfs and memfd enabled. The
   [WSL 7.3.11 kernel](https://github.com/TheEndHunter/WSL2-Linux-Kernel/tree/linux-msft-wsl-7.3.y#android-containers-with-waydroid)
   has build instructions. Install the matching modules VHDX for bridge and
   netfilter support.
2. Enable [systemd in WSL](https://learn.microsoft.com/windows/wsl/systemd)
   and confirm that a regular GUI app works. Use a distribution with
   Python 3.8 or newer and a working user D-Bus session.
3. [Install Waydroid](https://docs.waydro.id/usage/install-on-desktops)
   in that distribution. Initialise a new installation once and start its
   container service.

   ```sh
   sudo waydroid init
   sudo systemctl start waydroid-container
   ```
4. Install Weston in the user distribution for the default windowed launch
   (`sudo apt install weston` on Ubuntu). Use `--direct` if you prefer to run
   without a nested compositor.

## Start Android

From the root of the WSLg checkout, run the following commands.

```sh
python3 samples/waydroid/wslg_waydroid.py --check
python3 samples/waydroid/wslg_waydroid.py
```

A [custom WSLg image](../../CONTRIBUTING.md#building-the-wslg-system-distro)
built from this tree also exposes the launcher in the user distribution.

```sh
python3 /mnt/wslg/doc/wslg/waydroid/wslg_waydroid.py
```

The check connects to the Wayland and PulseAudio sockets, checks for binderfs
and opens a memfd. It does not start Android. A normal launch runs
`waydroid show-full-ui`, which can start the session. Leave that terminal open.
In another terminal, use `waydroid status` to check the session and
`waydroid session stop` to end it. Stop an existing session before switching
displays so Waydroid can mount the new sockets.

## Open individual Android apps on the Windows desktop

Use this mode to keep Windows accessible without a nested desktop. It targets
`/mnt/wslg/runtime-dir/wayland-0` directly. Save Android work and run
`waydroid session stop` first if you already have a session. For first use,
enable Waydroid's persistent multi-window mode and request Settings.

```sh
launcher=/mnt/wslg/doc/wslg/waydroid/wslg_waydroid.py
python3 "$launcher" --multi-window on --app com.android.settings
```

From a checkout, use `launcher=samples/waydroid/wslg_waydroid.py` instead.
The first command boots a temporary background session, verifies the setting,
then restarts Android so the hardware composer can read it. Leave the terminal
that owns the session open. In another terminal, check `waydroid status` and
use a package name from `waydroid app list` for subsequent launches.

```sh
python3 /mnt/wslg/doc/wslg/waydroid/wslg_waydroid.py --app com.android.settings
```

An app request can reuse your existing direct session. The launcher refuses
to change the mode of a running session or switch away from nested Weston.
Check that a separate window appears, receives keyboard and pointer input,
and plays audio. A successful launch request alone cannot verify presentation.

To restore the single Android desktop, save work, stop the session and run
these commands from the original terminal.

```sh
python3 "$launcher" --multi-window off
python3 "$launcher" --nested
```

The [companion Waydroid host changes](https://github.com/TheEndHunter/waydroid/pull/1)
add automatic WSLg socket discovery and skip VGEM during automatic graphics
selection on DXG hosts. Install those tools separately in the user distribution.
Updating the WSLg image leaves that package and Android's renderer unchanged.

## Display and sound

- The launcher tries the selected Wayland display in your runtime directory
  and then under `/mnt/wslg/runtime-dir`. An absolute `WAYLAND_DISPLAY`
  selects that exact socket. It allows five seconds for the default WSLg
  socket to start accepting connections. Permission errors report the
  current UID and, when available, socket ownership and mode.
- Waydroid expects a socket named `native`. The launcher checks the PulseAudio
  runtime directory and WSLg's shared `pulse` directory. If only the WSLg
  `PulseServer` socket is available, it creates a temporary private link for
  this session. Existing sockets and shell profiles stay untouched.
- Windowed mode is the default. `--nested` still selects it explicitly.
  For a larger window, pass `--size 1280x720`. The Weston panel can reduce
  the usable Android height. The launcher closes its Weston when it exits.
- `--direct` passes the selected Wayland display straight to Waydroid.
  The full Android UI can cover the Windows desktop. A missing Weston will
  cause an error in windowed mode rather than switching displays.
- If Android starts with a black screen, try Waydroid's
  [software rendering instructions](https://docs.waydro.id/faq/get-waydroid-to-work-through-a-vm).
  The launcher does not change Android graphics settings or provide GPU passthrough.

## Troubleshoot a private Wayland socket

If `--check` reports permission denied, compare `id -u` with the owner in
`ls -ln /mnt/wslg/runtime-dir/wayland-0`. The per-user symlink can point to
the same socket. FreeRDP 3 can leave Weston with a private creation mask.

On a trusted machine, the updated system image can grant access to one
additional UID each time Weston starts. **All processes with that numeric
UID across WSL distributions can then connect to this display.** Add the
following key to the existing `[system-distro-env]` section in
`%USERPROFILE%\.wslgconfig`, using your own value from `id -u`.

```ini
[system-distro-env]
WSLG_WAYLAND_UID=1002
```

Save work in all distributions and run `wsl --shutdown` from PowerShell.
Start WSL again and retry `--check`. Remove the key and repeat shutdown
to disable the grant. By default the setting is unset. It accepts one
decimal UID of at least 1000 and only applies to the default owner-only
Wayland socket. It leaves existing ACLs, logs and VirGL permissions alone.
On failure check `grep WSLG_WAYLAND_UID /mnt/wslg/weston.log`.

For a one-session test on an older image, install `acl` on Ubuntu if
`setfacl` is missing and run the following commands.

```sh
sock=/mnt/wslg/runtime-dir/wayland-0
test -S "$sock" && test ! -L "$sock" && sudo setfacl -m "u:$(id -u):rw" "$sock"
python3 /mnt/wslg/doc/wslg/waydroid/wslg_waydroid.py --check
```

Remove this grant with `sudo setfacl -x "u:$(id -u)" "$sock"`. Replacing
the socket also discards the grant. Leave the runtime directory, lock file
and private VirGL socket unchanged.

If checks pass but no GUI applications appear, inspect
`tail -n 30 /mnt/wslg/stderr.log` for repeated RDP client exits and
`sudo head -n 45 /mnt/wslg/wlog.log` for the initial negotiation failure.
The socket check does not exercise the Windows RDP client.

## Verify the integration

Open an Android app, check keyboard and pointer input, and play audio. If the
session fails, inspect `waydroid log` and `systemctl status waydroid-container`.
To run the launcher tests from the checkout, use
`python3 -m unittest discover -s samples/waydroid`.

## Experimental WSLg VirGL server (Azure Linux 4, x86_64)

Use only in a trusted development environment. Vtest is a test protocol with
no client authentication. Processes sharing UID 1000 across WSL distributions
and privileged users can access this renderer. Leave it disabled on shared
systems. No TCP port is opened.

With the updated system VHD selected, add these keys to the existing
`[system-distro-env]` section of `%USERPROFILE%\.wslgconfig`, creating it
if necessary. Omit the second key for Mesa's default GPU.

```ini
[system-distro-env]
WSLG_VIRGL=1
WSLG_VIRGL_ADAPTER=NVIDIA
```

Save work in all distributions before running `wsl --shutdown` in PowerShell.
For the Linux-only `--check-virgl` probe, use the socket owner's UID (1000).
The Android benchmark below also works from a different login UID. Stop any manually started Ubuntu test server so a
client ignoring the socket override cannot give a false positive. Use Mesa
with virpipe and VTEST_SOCKET_NAME support, and install mesa-utils.

```sh
python3 /mnt/wslg/doc/wslg/waydroid/wslg_waydroid.py --check-virgl
VTEST_SOCKET_NAME=/mnt/wslg/virgl/vtest LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=virpipe glxgears
```

The client uses Mesa's software loader to select virpipe. The server uses
surfaceless EGL with D3D12. Look for a GLES renderer such as
`virgl (D3D12 (NVIDIA GeForce RTX 3090))`. GBM can fail without /dev/dri.
Check /mnt/wslg/versions.txt for virglrenderer-test-server, /dev/dxg for
GPU access and /mnt/wslg/stderr.log for startup errors. Keep the socket
directory private. To disable, remove both keys and repeat shutdown.

This checks Linux OpenGL ES forwarding only. It leaves Waydroid unchanged.
Android still needs a compatible EGL/virpipe driver, buffer allocation and
presentation support, and controlled access to the socket. The GBM gralloc
setting alone cannot provide those on a DXG-only machine.

## Experimental Android frame bridge

Keep the working Android desktop configuration. On a VGEM system with
memfd-backed buffers, use the software rendering setup linked above if
needed. The desktop can report ANGLE on SwiftShader even when the separate
Virpipe worker reports a hardware renderer. Direct EGL import of these
buffers has not been demonstrated.

Run from a trusted checkout on a private WSL development machine. The
benchmark compiles a small program as your regular user, then runs
`frame_bridge.py` with sudo to attach two temporary processes to Waydroid.
Review the checkout before granting sudo. Do not grant passwordless access
to the helper. Both processes run as Android system UID/GID 1000, which
has elevated privileges inside Android. The launcher itself runs as the
logged-in WSL user.

With Android already booted, run these commands from a second terminal
in the checkout. No WSLg rebuild or Waydroid restart is needed.

```sh
sudo apt install build-essential
waydroid status
python3 samples/waydroid/wslg_waydroid.py --benchmark 120 --renderer virpipe
python3 samples/waydroid/wslg_waydroid.py --benchmark 120 --renderer swiftshader
```

| Benchmark selection | Behaviour |
| --- | --- |
| `virpipe` | Require Android Mesa virpipe and a VirGL/D3D12 hardware renderer. |
| `swiftshader` | Use system EGL and require a SwiftShader renderer. Never open vtest. |
| `auto` (default) | Try SwiftShader if vtest is missing or Virpipe cannot initialise before readback. Unsafe permissions, bad frames and queue failures stop the run. |

Only the Virpipe worker inherits the pinned WSLg vtest socket descriptor.
The helper checks both the directory and socket for service UID 1000 and
mode 0700. It does not mount the socket in Android, change permissions,
or modify properties, images or container configuration. No benchmark
renderer selection applies to applications or SurfaceFlinger.

The producer draws changing quadrants into a 1024×608 framebuffer. It
reads RGBA pixels back, verifies them and sends them over a pipe. The
second process loads system EGL separately, copies the rows into a locked
Android native window with the correct stride and orientation, posts the
buffer and reads it back from a private ImageReader. It acknowledges each
frame only after checking every pixel. A single outstanding frame bounds
memory usage.

Choose 1–600 measured frames. One extra warm-up frame is excluded. Require
both `PASS render` and `PASS queue` with the requested count. FPS and mean
and p95 latency include readback, verification, IPC and queue processing.
CPU time covers each worker separately and excludes the host VirGL server.
This offscreen workload does not measure application FPS, RDP presentation
or input latency. Each attempt has a two-minute worker timeout.

The bridge expects matching 64-bit Linux and Android userspace, LXC with
`/var/lib/waydroid/lxc/waydroid`, a recent WSL kernel with executable memfds
and the Android 64-bit library layout used by Waydroid. The native entry
points cover x86_64 and AArch64. The bundled VirGL server currently targets
Azure Linux 4 on x86_64. AArch64 needs separate device validation.
The local tests use desktop Mesa EGL and a simulated queue with padded rows
and injected corruption. They require no sudo or running Android session.
