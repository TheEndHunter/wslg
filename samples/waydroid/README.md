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

## Display and sound

- The launcher tries the selected Wayland display in your runtime directory
  and then under `/mnt/wslg/runtime-dir`. An absolute `WAYLAND_DISPLAY`
  selects that exact socket.
- Waydroid expects a socket named `native`. The launcher checks the PulseAudio
  runtime directory and WSLg's shared `pulse` directory. If only the WSLg
  `PulseServer` socket is available, it creates a temporary private link for
  this session. Existing sockets and shell profiles stay untouched.
- If the direct display fails, install Weston in the user distribution
  (`sudo apt install weston` on Ubuntu) and run the launcher with `--nested`.
  This starts a separate Weston window for Waydroid and closes it when the
  launcher exits.
- If Android starts with a black screen, try Waydroid's
  [software rendering instructions](https://docs.waydro.id/faq/get-waydroid-to-work-through-a-vm).
  The launcher does not change Android graphics settings or provide GPU passthrough.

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
Reopen Ubuntu as UID 1000. Stop any manually started Ubuntu test server so a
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
