# WSLg x86_64 regression test and graphics audit (2027-01-01)

## What the source audit establishes

- The RDP backend initializes Pixman unconditionally. RAIL/GFXREDIR reads surface pixels into shared memory via `weston_surface_copy_content`. Neither the desktop nor RemoteApp path uses the GL renderer just because it was built into the image.
- Pixman accepts Wayland SHM buffers and has no DMA-BUF import or explicit-sync hooks. The GL renderer has conditional DMA-BUF/EGL synchronization facilities but is not the RDP renderer. Xwayland's missing GBM Wayland interfaces and software glamor fallback are consistent with this design. They alone do not prove a kernel or FreeRDP patch is missing.
- In the GL path, an EGL format query failing after allocation previously freed its output without clearing the pointer; the protocol binder could then free it a second time. Modifier queries had similar stale pointer ownership. The fix clears outputs on failure and bounds returned counts against allocated capacity. Local mocked EGL success/failure/zero/oversized-count tests passed under ASan/UBSan (leak sanitizer unavailable in the host sandbox). This repairs the GL path without claiming it is currently used by RDP.
- A real GPU-import path requires validated format/modifier and plane/stride/offset handling, import and lifetime ownership, acquire/release synchronization, bounded failure handling, and RAIL readback/presentation integration. Do not advertise a protocol or turn on GL without the implementation and corresponding runtime tests. Do not broaden DRM permissions to mask a device identity problem.
- The observed DXG ioctl errors need comparison against the stock kernel on the same host and Mesa build. `-22` and `-2` alone cannot identify which ioctls are fatal; user-distro GLX reported D3D12 acceleration, which is distinct from compositor acceleration.
- The earlier client disconnected before Confirm Active in both TLS and standard RDP. Certificate prompts and client launch loops are related symptoms, not evidence that GPU probing caused the disconnect. Keep the WSLg local transport settings and test the updated FreeRDP capability parsing and Weston's single-display activation separately.
- The invalid notification introspection XML is independent of RDP activation and GPU probing.

## Acceptance gates (Windows runtime required)

1. Use an x86_64 Azure Linux 4 image whose `/mnt/wslg/versions.txt` matches the integration manifest. Keep a known-good stock WSLg image available for rollback. Do not alter certificate trust or Windows RDP global security settings.
2. Start with the normal RAIL shell and default RDP client, without desktop-shell override, forced GPU selection, or experimental Android/VirGL settings. Capture Windows version, `wsl --version`, and the actual RDP client command line. Address .wslconfig parser warnings independently.
3. Run `bash scripts/check-wslg-runtime.sh` in the user distribution (copy the script there if the checkout is on Windows). Check Weston and WLOG logs for a stable connection reaching Confirm Active/finalization/active, not a repeating disconnect or restart. Launch a native Wayland SHM app, then an X11 app (e.g. xeyes), then glxgears. Verify actual visible windows, focus, resize, clipboard and closure; a successful glxinfo alone is insufficient. Test reopening the apps.
4. Test two windows concurrently, minimize/restore, screen changes, Windows suspend/resume and repeated disconnect/reconnect. Verify no frame starvation, stale windows, repeated channel errors or teardown crashes. If a failure occurs preserve both logs before restarting.
5. Repeat with the stock kernel and then the custom kernel, holding host, Mesa and WSLg image fixed; compare the DXG logs and renderer. If logs differ, capture kernel version, exact ioctl and return codes. Test the alternate RDP client or desktop-shell mode only as isolated A/B changes.
6. Verify the notification bridge returns well-formed XML via ElementTree, and send a test notification. Check PulseAudio playback/capture and the private runtime directory. Do not change the user runtime dir: systemd user sessions should retain /run/user/<uid> with the WSLg Wayland socket linked there.
7. Only after native GUI gates pass, enable Waydroid/VirGL with the intended UID and private socket; verify the Android boot-complete property, SurfaceFlinger, native display/input, and GPU renderer. Keep software rendering as a control test.
8. ARM64 comes after x86_64 native GUI and Android gates pass. CI build/test success is not a substitute for these Windows integration tests.

## Current source changes

The pinned Weston branch contains guarded peer construction and cleanup on early failure, checked event registration, and guarded Pixman SHM readback; existing WSLg image tests run the expanded rdp-teardown suite. The companion FreeRDP branch contains GCC bounds and capability regression fixes. GPU import and explicit synchronization remain an architectural gap rather than a confirmed missing cherry-pick.
