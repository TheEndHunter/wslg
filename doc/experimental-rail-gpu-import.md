# Experimental RAIL EGL GPU buffer import

Default WSLg remains the original Pixman RDP backend. To opt in on a test
installation, add this to the existing `.wslgconfig` section (do not create
a duplicate section):

    [system-distro-env]
    WSLG_RDP_GPU_IMPORT=1

Then close GUI/WSL workloads and run `wsl --shutdown` from Windows before
reopening the distro. Remove the setting and restart to compare the default
renderer. Do not combine it with `WSL2_WESTON_SHELL_DESKTOP=true`: desktop mode
continues using Pixman. The GL path supports HiDef RAIL only.

## What the implementation does

- Loads the GL renderer on a surfaceless EGL display; if initialization fails
  before protocol publication, falls back to Pixman. Once protocol globals
  are published, a hot renderer switch is not safe; restart to change modes.
- Publishes linux-dmabuf only if the renderer has EGL DMA-BUF import support;
  explicit synchronization is published only when supported by EGL's native
  fence and wait-sync capabilities. Unavailable extensions are not fabricated.
- A pending acquire fence is watched by the compositor's event loop per
  surface, without blocking unrelated windows. The watch is removed on
  subsequent commits, destruction, and disconnect. The current fence is
  checked again before readback or resource creation. Failed fences are
  not sampled.
- RAIL uses the renderer's dummy EGL surface and per-window crop FBO, not
  Pixman's desktop output buffers. GPU crop/scale supports fractional DPI,
  alpha, cursor Y flip, padded SHM and RGBA-to-BGRA conversion.
- Synchronous GL readback completes sampling before the CPU data is written
  to the normal RDPGFX/GFXREDIR transport. Imported EGL buffers remain held
  while attached; the Windows presentation ACK controls reuse of the
  separate shared transport buffer, not the Linux GPU object.

This is a GPU **import/readback** implementation, not direct GPU-to-Windows
zero-copy. Linux DMA-BUF and a D3D12/DXG shared handle are not interchangeable.
Do not force the DMA-BUF protocol or treat a D3D12 renderer string as proof
of export/import support. If the selected EGL driver does not expose
DMA-BUF, clients must use a supported EGL Wayland or SHM path. Implicit
driver synchronization and a stalled GPU can still block synchronous
readback; this change does not implement an asynchronous GPU staging queue.

## Testing

1. Record `cat /mnt/wslg/versions.txt` and compare the logs with and without
   the experimental setting. Look for `RDP GPU import:` in weston.log:
   it reports the renderer and DMA-BUF / explicit-sync availability.
2. In the user distro, run `wayland-info` (if installed) and verify that
   linux-dmabuf and explicit-sync globals match the Weston logs. Run
   `eglinfo -B` where supported; on X11, compare `glxinfo -B`.
3. Launch a native SHM Wayland application first, then an EGL Wayland
   application, X11 and finally a true DMA-BUF producer with a known
   compatible format/modifier. Inspect actual renderer and client behavior;
   a visible SHM app is not evidence of DMA-BUF import.
4. Use fractional scale, resize, cursor, alpha and multiple windows; test
   ordinary RDPGFX with WSLG_DISABLE_SHARED_MEMORY=true and the default
   GFXREDIR path. Confirm no missing damage, wrong colours or flipped images.
5. Exercise unsignaled/signaled acquire fences, a new commit replacing an
   unsignaled fence, disconnect with a pending fence, invalid descriptors,
   and failing buffer import. Check file descriptors after repeated cycles.
6. Repeat on the AMD and NVIDIA adapters where actual EGL/DMA-BUF support is
   available. Record the adapter LUID and D3D12 renderer selected. Do not
   proceed to ARM64 or Waydroid until native x86_64 tests pass.

CI compiles Weston and executes rdp-gpu-import (portable layout/fence tests);
the local portable tests passed under UBSan, and a separate surfaceless
software EGL pixel test confirmed crop and inverted crop coordinates.
Physical Windows GPU validation and genuine DMA-BUF imports remain pending.
