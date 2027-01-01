#!/usr/bin/env bash
# Read-only native WSLg diagnostic; run from the user distribution, not as root.
set -u
section() { printf '\n===== %s =====\n' "$1"; }
run() { if command -v "$1" >/dev/null 2>&1; then "$@" 2>&1 || true; else printf '%s not installed\n' "$1"; fi; }
section "Build and identity"
id
uname -a
cat /mnt/wslg/versions.txt 2>/dev/null || true
section "Display and session"
env | grep -E '^(DISPLAY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|PULSE_SERVER|DBUS_SESSION_BUS_ADDRESS|GALLIUM_DRIVER|MESA_D3D12_DEFAULT_ADAPTER_NAME|LIBGL_ALWAYS_SOFTWARE|EGL_PLATFORM)=' || true
run systemctl --user is-system-running
if [ -n "${XDG_RUNTIME_DIR:-}" ]; then ls -ld "$XDG_RUNTIME_DIR"; ls -l "$XDG_RUNTIME_DIR/${WAYLAND_DISPLAY:-wayland-0}" "$XDG_RUNTIME_DIR/bus" 2>/dev/null || true; fi
ls -ld /mnt/wslg/runtime-dir /mnt/wslg/runtime-dir/wayland-0 /tmp/.X11-unix /dev/dxg /dev/dri/* 2>/dev/null || true
section "Wayland globals"
run timeout 10 wayland-info
section "GLX renderer"
run timeout 15 glxinfo -B
section "Notification bridge"
run busctl --user --no-pager status org.freedesktop.Notifications
if command -v python3 >/dev/null 2>&1; then
python3 - <<'PY'
try:
    import dbus
    import xml.etree.ElementTree as ET
    bus = dbus.SessionBus()
    obj = bus.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications", introspect=False)
    ET.fromstring(str(dbus.Interface(obj, "org.freedesktop.DBus.Introspectable").Introspect(timeout=5)))
    print("PASS: notification XML parses")
except Exception as e:
    print("Notification XML check unavailable or failed:", e)
PY
fi
section "RDP negotiation and activation"
for log in /mnt/wslg/wlog.log /mnt/wslg/weston.log /mnt/wslg/stderr.log; do
    echo "--- $log ---"
    if [ -r "$log" ]; then
        grep -Ei 'Negotiated Security|CONFIRM_ACTIVE|FINALIZATION|STATE_ACTIVE|DisconnectProvider|LOGOFF_BY_USER|checkDescriptor|synthetic monitor|glamor|Permission denied|XDG_RUNTIME_DIR|Unknown username|exited more than' "$log" | tail -60 || true
    else
        echo "Not readable; collect separately with sudo if needed."
    fi
done
section "DXG diagnostics"
run bash -c 'dmesg 2>&1 | grep -Ei "dxg|Operation not permitted|Permission denied" | tail -40'
printf '\nManual acceptance: verify visible Wayland and X11 windows, resize/focus, audio and clipboard. Do not infer success from GLX alone.\n'
