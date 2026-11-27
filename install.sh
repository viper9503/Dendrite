#!/usr/bin/env bash
# Installs Dendrite for the current user.   Usage: bash install.sh
#
# Needs sudo once, for the udev rule that lets you talk to the devices
# without root. Everything else goes under ~/.local.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$data/dendrite"
bin="$HOME/.local/bin"
rule=/etc/udev/rules.d/70-dendrite.rules

command -v python3 >/dev/null || { echo "error: python3 is required" >&2; exit 1; }
# $dest is replaced wholesale below, so it must not be where this checkout lives.
case "$here/" in
    "$dest/"*) echo "error: this checkout is inside $dest; move it elsewhere first" >&2; exit 1 ;;
esac

echo "==> Installing the udev rule (needs sudo)"
sudo install -Dm644 "$here/data/70-dendrite.rules" "$rule"
# Before it was called Dendrite, this project installed as "razerctl".
sudo rm -f /etc/udev/rules.d/70-razerctl.rules
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hidraw

echo "==> Installing Dendrite to $dest"
rm -rf "$dest" "$data/razerctl" "$bin/razerctl" "$data/applications/razerctl.desktop"
mkdir -p "$dest" "$bin" "$data/applications" "$data/icons/hicolor/scalable/apps"
cp -r "$here/dendrite" "$dest/dendrite"
find "$dest" -name __pycache__ -type d -prune -exec rm -rf {} +

cat > "$bin/dendrite" <<EOF
#!/bin/sh
PYTHONPATH="$dest\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m dendrite "\$@"
EOF
chmod +x "$bin/dendrite"

install -m644 "$here/dendrite/web/assets/icon.svg" \
    "$data/icons/hicolor/scalable/apps/dendrite.svg"
# Menu entries do not always inherit ~/.local/bin in PATH, so point at the file.
sed "s|^Exec=dendrite|Exec=$bin/dendrite|" "$here/data/dendrite.desktop" \
    > "$data/applications/dendrite.desktop"

echo
echo "Done. Replug the devices once, then run:  dendrite gui"
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Note: $bin is not in your PATH; add it, or run $bin/dendrite" ;;
esac
