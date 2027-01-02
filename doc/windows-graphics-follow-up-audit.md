# WSL 7.3 Windows/graphics boundary follow-up

This is a source audit and integration candidate, not evidence of a working
Windows desktop. Validate the actual installed MSI, system-distro image and
kernel together. Do not suppress the Windows certificate warnings.

| Contract | Changes in this round | Remaining gates |
| --- | --- | --- |
| GFXREDIR | Weston resource transaction and bounded ACK lifetime (weston-mirror#54); FreeRDP exact ACK length, checked packet allocation, supported pixel format and extent validation (FreeRDP-mirror#6). | Windows must accept pool names, create/map resources and ACK the exact window/presentation pair; test late, duplicate, missing ACKs and close during present. |
| VirtioFS DAX | Kernel PR #8 checks page offset before subtract/shift and refuses zeroing outside a returned range; DAX object survives removal until the final filesystem reference and is killed before queue/devres teardown; Weston checks mapping allocation and region bounds. | Actual DAX tag, host mapping lifetime, coherency of CPU writes vs ACK, teardown with in-flight mapping, repeated WSL shutdown/start. |
| RAIL | Verify negotiated RAIL and graphics-pipeline flags rather than silently switching HiDef off then sending a HiDef handshake. Fail graphics activation on dead transport. Limit handshake polling to 10 s. | Windows Confirm Active, RAIL/window capability level, HandshakeEx, RDPGFX and GFXREDIR capability convention. Compare MSRDC and MSTSC without changing trust defaults. |
| Hyper-V | Kernel PR #8 handles rescind racing with running delayed close work and drops the lookup ref after unlocking. The 7.3 accept queue accounting and network namespace behavior were reviewed in the earlier boundary audit. | Stress repeated reconnects and concurrent host close, verify no leaked sockets or channels. |
| DXG | PR #7 fixes typed syncobj lookup, ref/error paths and immutable fence threshold; the sync-file implementation was identical to Microsoft 6.18 before these fixes. | Validate adapter LUID identity (AMD and NVIDIA independently), shared allocation import/export, and native fence waits across process/device boundaries. |
| Mesa / Weston | Pinned Mesa source inspected at fdf425f62482414d8de33b623f2519819b5cb6a0 (public mirror). Import size narrowing and allocation failure are patched at build time. | Genuine DMA-BUF import and explicit sync in the RDP renderer are **not implemented**; GPU-backed application rendering and compositor GPU imports are distinct. |

## Compatibility markers checked

- FreeRDP 3 remote-programs capability read sets RemoteApplicationMode from RAIL_LEVEL_SUPPORTED and copies the client support level; the write path masks by configured support. Window capability is separate; a valid RAIL flag alone is not proof of usable window remoting.
- Weston RDP backend selects Pixman and binds Pixman output buffers in desktop mode. GL renderer has an EGL DMA-BUF import hook, Pixman does not. Advertising DMA-BUF or explicit sync without a renderer/allocator supporting both would break Wayland clients. Keep the SHM fallback; do not equate a D3D12 renderer string with GPU-backed Weston import.
- Mesa D3D12 resource handles use CreateSharedHandle/OpenSharedHandle, even in the WINSYS_HANDLE_TYPE_FD branch. Such a descriptor is not proof of Linux DMA-BUF format/modifier or fence semantics. The D3D12 screen exposes adapter LUID and GPU sharing interop; test actual descriptor class and adapter pairing before passing to a Wayland importer.
- Kernel DXG user ABI structs and channel negotiation were not modified by this follow-up. Optional feature query EINVAL/ENOENT alone does not demonstrate missing Microsoft patches; trace required and optional query types against the same Windows host.
- Windows MSRDC, DXCore and WDDM backend are packaged binaries. No source-level audit or build of those closed implementations has been performed.
- The new Weston ACK timeout defaults to 5 s and active destruction waits at most 1 s; these are initial recovery budgets and need measurement under GPU load.

## Acceptance matrix (x86_64 first)

1. Compare stock kernel/WSLg and proposed kernel/WSLg combinations using the same Windows host and client version. Record commit pins and installed binary hashes.
2. For each client (normal MSRDC, isolated MSTSC), run RAIL in default shared mode and with WSLG_DISABLE_SHARED_MEMORY=true. Confirm Active, DVC readiness, visible native SHM and X11 windows, metadata updates, audio and app-list.
3. Stress 100 launches/close/reconnect cycles, multiple monitors, resize, damage on the final buffer row, missing/reordered ACK, and disconnect during active present. Record WSLGd, Weston, FreeRDP and Windows logs. No artificial suppression of security warnings.
4. For DAX, verify mount type and options from the system distro, repeated mapping and shutdown, release only after successful peer acknowledgement or transport teardown. Test actual host cache visibility.
5. Compare Mesa renderer and EGL extensions on each GPU; check Wayland globals and distinguish SHM from DMA-BUF. Test same-adapter shared resource and fence imports, cross-adapter rejection, already-signaled fence, invalid handle and host wait failure. Do not force DMA-BUF if unsupported.
6. Gate Android/Waydroid and ARM64 on working native x86_64 windows. Only then design renderer import/explicit-sync changes, with negotiated format/modifier support and a defined CPU fallback.

## Follow-on phases

Settings app: inventory actual config keys, defaults and mapping to wslconfig vs wslgconfig; build/package the existing Windows settings app with architecture-specific CI. Apply changes atomically and require an explicit WSL shutdown/restart confirmation, preserving unrelated config and warning about running workloads.

Notifications: use the DesktopNotificationsService idea for freedesktop D-Bus to Windows toast mapping, not a separate Windows service. Propose a new negotiated, versioned DVC in the existing WSLg client plugin with bounded messages, per-distro identity, icon sanitization, action/replacement/dismissal IDs, and close/reconnect cleanup. Standard RAIL/VAIL does not establish a notification API by itself. Need a Linux session notification owner and Windows toast registration identity; investigate packaged plugin support before implementation.
