#!/usr/bin/env bash
#
# Grant the permissions the Wayland (evdev) backend needs.  NOT required for the
# X11 backend.  Run once with sudo, then log out and back in.
#
#   sudo ./scripts/setup-permissions.sh
#
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0" >&2
    exit 1
fi

TARGET_USER="${SUDO_USER:-$USER}"
RULE=/etc/udev/rules.d/99-snippet-expander-uinput.rules

echo "==> Adding '$TARGET_USER' to the 'input' group (read /dev/input/event*)"
usermod -aG input "$TARGET_USER"

echo "==> Installing udev rule for /dev/uinput -> $RULE"
cat > "$RULE" <<'EOF'
# Allow the 'input' group to write to /dev/uinput (Snippet Expander, Wayland)
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
EOF

echo "==> Reloading udev rules"
udevadm control --reload-rules
udevadm trigger /dev/uinput || true
modprobe uinput || true

echo
echo "Done.  Log out and back in (or reboot) for group membership to take effect."
