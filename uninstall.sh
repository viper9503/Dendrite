#!/usr/bin/env bash
# Removes what install.sh installed.   Usage: bash uninstall.sh
#
# Your settings (~/.config/dendrite) and any PipeWire filters Dendrite
# created are left alone; turn the filters off in the panel first, or run
#   dendrite sound eq off && dendrite sound surround off
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"

case "$here/" in
    "$data/dendrite/"*) echo "error: this checkout is inside $data/dendrite, which would be deleted" >&2; exit 1 ;;
esac

echo "==> Removing the udev rule (needs sudo)"
sudo rm -f /etc/udev/rules.d/70-dendrite.rules
sudo udevadm control --reload

echo "==> Removing Dendrite from $data"
rm -rf "$data/dendrite"
rm -f "$HOME/.local/bin/dendrite" \
      "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/dendrite-tray.desktop" \
      "$data/applications/dendrite.desktop" \
      "$data/icons/hicolor/scalable/apps/dendrite.svg"

echo "Done."
