"""Small JSON settings file for things the devices cannot report back."""

from __future__ import annotations

import contextlib
import json
import os

# An empty XDG_CONFIG_HOME counts as unset, as the XDG specification says.
HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
PATH = os.path.join(HOME, "dendrite", "config.json")

# Section that records whether Dendrite switched PipeWire's filter service on.
SERVICE_SECTION = "filter_chain_service"


def load() -> dict:
    try:
        with open(PATH) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict) -> None:
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, PATH)


def update(section: str, values: dict) -> None:
    data = load()
    data[section] = values
    save(data)


def remove(section: str) -> None:
    data = load()
    if data.pop(section, None) is None:
        return
    if data:
        save(data)
        return
    # Nothing left to remember: leave no empty file or folder behind.
    with contextlib.suppress(OSError):
        os.remove(PATH)
        os.rmdir(os.path.dirname(PATH))
