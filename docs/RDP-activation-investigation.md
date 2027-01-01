# RDP activation investigation

Status as of 2027-01-01. The session-activation disconnect is **not yet resolved**. Changing the invalid Window List support level from `3` to `2` did not restore activation. The capture also showed nonzero server-to-client keyboard metadata in the Input capability; the serializer now zeros those fields per the protocol, and a runtime retest is pending.

## Repository and dependency state

The active build dependency manifest is `wslg/cgmanifest.json`. It pins FreeRDP `da5e01964ca59ad8bef803c31797c6e3ad4e0afe` (FreeRDP 3.35.1), Weston `cd3d8fd4ab9126961ec1fb5f55576db3347beac9`, Mesa `fdf425f62482414d8de33b623f2519819b5cb6a0`, DirectX-Headers `4f308ef5a88aa602c512e5a1bf47801db851d79c`, and PulseAudio `c33051f2296af748ac5cd13e51abfac4d129e4c7`. The WSLg checkout is `b1c3c64f0a8a8527493634c4d8e28289536facf3`, matching the reported build. All five `wslg/vendor` build-copy worktrees resolve to the manifest commits. The separate Weston mirror checkout is merge `a0f386e2add69ccd3f4693324077c4e8ec2ab488`, which contains the pinned Weston commit as a parent. The separate DirectX-Headers `main` head is `364a2f4446b845e2046b3121a5d315e9e4e12f78`, newer than the manifest pin; the build-copy vendor tree remains at the pin.

The `freerdp-mirror/working` checkout is `f31f15e7cc3dd3c84916ca5241f67fcb74c915cb` and identifies as FreeRDP 2.4.0; it is not the WSLg build source. Changes and tests were made in a separate linked worktree, `freerdp-pinned-3.35.1`, detached at the exact WSLg FreeRDP pin. The original `working` branch and WSL/Weston worktrees remain unchanged; the pinned FreeRDP and WSLg worktrees have local uncommitted changes.

## Findings and changes

- **GCC `0xC00C` (`CS_UNUSED1`)**: the Microsoft protocol specification says this client block should be ignored. The pinned parser previously consumed only two bytes from its payload; the observed four-byte payload therefore produced the repeated offset warning. `gcc_read_client_unused1_data` now requires the two-byte padding field and consumes the entire opaque payload, including any additional ignored bytes.
- **GCC `0xC00D`**: it is not listed in the protocol's GCC user-data block table, and the pinned parser does not define it. No verified Microsoft-specific semantics were found. The existing parser already advances the outer stream over unrecognized block payloads; it now also consumes the block substream so those skipped bytes are not reported as a parser-offset error. The payload remains opaque and no meaning is assigned to its bytes.
- **GCC bounds**: client data block lengths are checked against the remaining GCC user-data length before payload access. An overlong block is rejected rather than being treated as successful parsing.
- **Demand Active / Confirm Active**: the pinned FreeRDP 3.35.1 Demand Active writer retains the same Share Control body layout, 14 base capability sets and ordering, optional persistent-cache/RAIL/window capability behavior as the available FreeRDP 2.4.0 Microsoft-era source. The Confirm Active parser and server finalization path also retain the same semantic sequence: read fields/capability sets, invoke the client-capabilities callback, then send server synchronization. The v3 server state machine is more granular, but no source evidence currently supports changing these protocol fields or bypassing validation.
- **Serialized Demand Active capture**: the debug VHD logs the complete PDU after FreeRDP has filled its TPKT, X.224, MCS, Share Control, and security framing. The captured packet is 394 bytes (`TPKT=0x018A`); its MCS and Share Control lengths are both 379 bytes, the combined-capability length is 357 bytes, and it declares 16 capability sets. The observed set lengths are General 24, Bitmap 28, Order 88, Pointer 10, Input 88, Virtual Channel 12, Share 8, Font 8, Multifragment Update 8, Large Pointer 6, Desktop Composition 6, Surface Commands 12, Bitmap Codecs 28, Frame Acknowledge 8, Remote Programs 8, and Window List 11 bytes. These outer and capability lengths are internally consistent; this does not establish that every capability field is semantically acceptable to MSRDC.
- **Window List support level**: decoding the captured Window List capability showed `WndSupportLevel=3`. [MS-RDPERP](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-rdperp/82ec7a69-f7e3-4294-830d-666178b35d15) limits this field to `0`, `1`, or `2`. FreeRDP initialized it as `WINDOW_LEVEL_SUPPORTED | WINDOW_LEVEL_SUPPORTED_EX` (`1 | 2`), incorrectly treating alternative enum values as flags. The default is now `WINDOW_LEVEL_SUPPORTED_EX` (`2`) in both the pinned source and WSLg build copy. The new capture confirms `2`, but the disconnect persists, so this violation was not sufficient by itself to explain activation failure.
- **Input capability keyboard metadata**: [MS-RDPBCGR](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-rdpbcgr/b3bc76ae-9ee5-454f-b197-ede845ca69cc) says the server-to-client `keyboardLayout`, `keyboardType`, `keyboardSubType`, and `keyboardFunctionKey` fields SHOULD be zero. The captured Input capability instead advertised `0x00000452`, `4`, `0`, and `12`. The server-mode writer now serializes zeros for these 16 bytes while leaving client-mode values unchanged; runtime validation is pending.
- **Windows-side evidence**: the WSL repository contains the MSRDC package reference, not the MSRDC client implementation. Its CI version check compares numeric major/minor/build/revision and treats a missing fourth revision as zero, so package `1.2.7547` and executable `1.2.7547.0` compare equal. This verifies the check's normalization, not the installed runtime. No Windows RDP ETW trace or active WinDbg target was available.

## Files changed

In the linked FreeRDP 3.35.1 worktree:

- `libfreerdp/core/gcc.c`: consume ignored C00C payload fully, enforce its required padding, skip unknown block payloads, and reject blocks that exceed the containing GCC data length.
- `libfreerdp/core/connection.c`: add parser/callback/synchronization stage diagnostics for Confirm Active without changing protocol decisions.
- `libfreerdp/core/capabilities.c`: emit the fully serialized Demand Active PDU at DEBUG level in debug-capability builds. The same diagnostic is present in the WSLg `vendor/FreeRDP` build copy.
- `libfreerdp/core/settings.c`: default `RemoteWndSupportLevel` to the valid extended level (`2`) instead of the invalid combined value (`3`); mirrored in the WSLg build copy.
- `libfreerdp/core/capabilities.c`: zero server-to-client Input capability keyboard metadata while preserving client-mode values; mirrored in the WSLg build copy.
- `libfreerdp/core/test/TestSettings.c`: add a server-mode regression test for the default Window List support level; mirrored in the WSLg build copy.
- `libfreerdp/core/test/TestGcc.c`: add framed-parser tests for valid C00C/C00D/unknown blocks, minimum valid and invalid C00C lengths, truncated headers and payloads, invalid/overlong lengths, unexpected trailing bytes, consecutive blocks, and stream alignment.
- `libfreerdp/core/test/CMakeLists.txt`: register `TestGcc` in internal core tests.
- `C:\Users\spros\.wslconfig`: select the new diagnostic VHD and leave `WLOG_LEVEL=DEBUG`.

## Validation

- `git diff --check`: passed for the FreeRDP and WSLg worktrees.
- `clang-format --dry-run --Werror` on `TestGcc.c` and the new `connection.c` diagnostic lines: passed.
- Rebuilt `TestCore` with Ninja from the pinned FreeRDP worktree; `Testing/TestCore TestSettings` and `Testing/TestCore TestGcc` passed. The settings run includes `test_remote_window_support_level_default`.
- Built FreeRDP 3.35.1 `TestCore` in the Ubuntu-Preview WSL distro; the modified server library and `TestGcc` compiled and linked successfully. Direct `Testing/TestCore TestGcc` execution passed (exit code 0); `ctest` is not installed in this distro.
- Built the debug WSLg image from the pinned components with `SYSTEMDISTRO_DEBUG_BUILD=true`. The local build metadata is `WSLg: dev`; `/etc/versions.txt` confirms the expected WSLg, FreeRDP, Weston, Mesa, PulseAudio, and DirectX-Headers revisions.
- Deployed and selected `D:\WSL\system_x64_azl4-rdpdiag-demand-active-framed.vhd` (SHA-256 `D5FDEF93ECC5730BC6C607B3678C8D9C99B73D8F7390B42A1910ADCC17538919`). The exported tar is preserved at `D:\WSL\system_x64_azl4-rdpdiag-demand-active-framed.tar` (SHA-256 `C74EBB6FC1FB4FC422C0AE53066F26F7A131C247BFE49E0E51AA14820B741756`). Earlier diagnostic VHDs and the baseline VHD were not replaced.
- After deploying the Window List fix, the runtime logged 11 Demand Active sends, zero `rdp_recv_confirm_active` markers, and repeated `ERRINFO_LOGOFF_BY_USER` / `DisconnectProviderUltimatum: reason: 3` disconnects. The serialized packet contains `WndSupportLevel=2`; the server still reaches the expected Confirm Active state without receiving a Confirm Active PDU. Weston continues reporting `checkDescriptor` failures during reconnects.
- A post-restart TRACE probe still emitted only DEBUG-level capability summaries and no field-level trace output. `WLOG_LEVEL` was restored to DEBUG; the full serialized PDU remains available in the debug log.
- The `freerdp-pinned-3.35.1` and `wslg/vendor/FreeRDP` linked-worktree pointers now use relative paths; Windows and WSL Git resolve both to the pinned FreeRDP commit. For WSL Git validation of this Windows checkout, use `git -c core.autocrlf=true` so existing CRLF handling is normalized without changing files.
- WinDbg remains without an attachable debugger session or stable MSRDC process. The available Windows-side RDP events still provide no more specific cause than the generic disconnect.

## Remaining blockers

1. Deploy the server Input-capability fix and verify its four keyboard fields are zero in the wire capture. If the disconnect persists, continue validating remaining capability fields against MS-RDPBCGR and compare with a known-good server/client capture.
2. Capture more specific Windows-side RDP diagnostics or a stable MSRDC trace to identify why the client aborts before sending Confirm Active.
3. Keep protocol validation intact; do not force ACTIVE, suppress the disconnect, or treat the state-transition log as a received Confirm Active PDU.
