"""Starting the tray icon when the user logs in.

Uses the desktop's own mechanism: an entry in ~/.config/autostart, which
KDE, GNOME and the others all honor.
"""

from __future__ import annotations

import os
import shutil
import sys

from . import config

ENTRY = os.path.join(config.HOME, "autostart", "dendrite-tray.desktop")


def command() -> str:
    """How to start Dendrite from outside a shell."""
    installed = shutil.which("dendrite")
    return installed if installed else f"{sys.executable} -m dendrite"


def enabled() -> bool:
    return os.path.exists(ENTRY)


def enable() -> None:
    os.makedirs(os.path.dirname(ENTRY), exist_ok=True)
    with open(ENTRY, "w") as fh:
        fh.write("[Desktop Entry]\n"
                 "Type=Application\n"
                 "Name=Dendrite\n"
                 "Comment=Headset battery in the system tray\n"
                 f"Exec={command()} tray\n"
                 "Icon=dendrite\n"
                 "Terminal=false\n")


def disable() -> None:
    try:
        os.remove(ENTRY)
    except FileNotFoundError:
        pass
