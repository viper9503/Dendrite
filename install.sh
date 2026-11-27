#!/usr/bin/env bash
# Installs dendrite for the current user. Run with: bash install.sh
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/dendrite"
bin="$HOME/.local/bin"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if ! python3 -c 'import PySide6' 2>/dev/null && ! python3 -c 'import PyQt6' 2>/dev/null; then
    echo "==> Installing Qt for Python (needed for the control panel)"
    sudo pacman -S --needed pyside6
fi

echo "==> Installing the udev rule (needs sudo)"
sudo install -Dm644 "$here/data/70-dendrite.rules" /etc/udev/rules.d/70-dendrite.rules
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hidraw

echo "==> Installing dendrite to $dest"
mkdir -p "$dest" "$bin" "$apps"
rm -rf "$dest/dendrite"
cp -r "$here/dendrite" "$dest/dendrite"
find "$dest" -name __pycache__ -type d -prune -exec rm -rf {} +
cat > "$bin/dendrite" <<EOF
#!/bin/sh
PYTHONPATH="$dest\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m dendrite "\$@"
EOF
chmod +x "$bin/dendrite"
install -m644 "$here/data/dendrite.desktop" "$apps/dendrite.desktop"

echo
echo "Done. Try:  dendrite selftest && dendrite status"
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Note: $bin is not in your PATH; add it or run $bin/dendrite" ;;
esac
