"""Stand-ins for the devices, so the panel can be tried without hardware.

    dendrite serve --demo

A demo controller describes itself and validates changes exactly like the
real one it wraps, but keeps its state in memory.
"""

from __future__ import annotations

import copy
import queue

from typing import Iterator

from .devices import blackshark as bs
from .hub import Controller, Hub, State
from .panel import (HeadsetController, SoundController, SpeakersController,
                    parse_changes)


class DemoController:
    def __init__(self, real, state: State, react=None):
        self._real = real
        self._state = state
        self._react = react
        self.WATCH_SECONDS = getattr(real, "WATCH_SECONDS", None)
        #: How often each kind of read happened, for the tests.
        self.reads = {"full": 0, "quick": 0}
        self._announced: queue.Queue = queue.Queue()

    def describe(self) -> State:
        return self._real.describe()

    def read(self) -> State:
        self.reads["full"] += 1
        return copy.deepcopy(self._state)

    def alive(self) -> bool:
        return self._state.get("present") is not False and self._state.get("online") is not False

    def watch(self) -> State | None:
        if self._state.get("online") is False:
            return None
        self.reads["quick"] += 1
        return {key: self._state[key] for key in getattr(self._real, "WATCH", ())}

    def announce(self, **change) -> None:
        """As if the device reported this change itself (a knob was turned).

        Without arguments: as if it reported only that something changed.
        """
        self._state.update(change)
        self._announced.put(change)

    def events(self, stop) -> Iterator[State]:
        while not stop.is_set():
            try:
                yield self._announced.get(timeout=0.5)
            except queue.Empty:
                continue

    def apply(self, changes: State) -> None:
        parsed = parse_changes(self._real.SETTINGS, changes)
        self._state.update(parsed)
        if self._react:
            self._react(self._state, parsed)


def _headset_reactions():
    """Mimic the headset keeping one editable curve per preset."""
    curves = {name: list(curve) for name, curve in bs.EQ_FACTORY_CURVES.items()}

    def react(state: State, changed: State) -> None:
        if "eq_bands" in changed:
            curves[state["eq_preset"]] = list(changed["eq_bands"])
        elif "eq_preset" in changed:
            state["eq_bands"] = list(curves[changed["eq_preset"]])
    return react


def build_demo_hub() -> Hub:
    headset = {
        "present": True, "online": True, "connection": "wireless",
        "battery": 82, "charging": False, "firmware": "1.5.0",
        "eq_preset": "game", "eq_bands": list(bs.EQ_FACTORY_CURVES["game"]),
        "sidetone": 6, "mic_muted": False, "mic_noise_cancellation": True,
        "mic_mute_prompt": True, "dnd": False,
        "auto_off_enabled": True, "auto_off_minutes": 30,
    }
    speakers = {
        "present": True, "online": True, "firmware": "1.3",
        "eq_preset": "music", "bass": 64, "brightness": 80,
        "effect": "breathing",
        "colors": ["#00e5c8", "#bf5af2"], "direction": "left",
    }
    sound = {
        "present": True,
        "sinks": [
            {"value": "demo_speakers", "label": "Nommo Chroma Analog Stereo"},
            {"value": "demo_headset", "label": "BlackShark V3 X Analog Stereo"},
        ],
        "eq_enabled": True, "eq_sink": "demo_speakers",
        "eq_gains": [5.0, 4.0, 2.0, 0.0, -1.0, 0.0, 1.0, 2.0, 3.0, 2.0],
        "eq_bass": 3.0,
        "surround_enabled": False, "surround_sink": "demo_headset",
        "surround_hrir": "", "follow_headset": False,
    }
    controllers: dict[str, Controller] = {
        "headset": DemoController(
            HeadsetController(), headset, _headset_reactions()),
        "speakers": DemoController(SpeakersController(), speakers),
        "sound": DemoController(SoundController(), sound),
    }
    return Hub(controllers)
