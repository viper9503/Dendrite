"""Sound follows the headset.

When the headset is switched on, the default output moves to it; when it
goes off, back to the speakers. If virtual surround or the software
equalizer is on for that device, sound goes through it.

Only the change is acted on. Picking another output by hand afterwards
sticks until the headset is next switched on or off.
"""

from __future__ import annotations

import queue
import sys
import threading

from . import sound
from .hub import Hub, State

#: Seconds between asking the headset whether it is still on.
CHECK_SECONDS = 3.0


def headset_on(state: State) -> bool:
    headset = state.get("headset", {})
    return headset.get("present") is not False and headset.get("online") is True


def output_for(sound_state: State, on_headset: bool) -> str | None:
    """Where sound should go.

    "The headphones" are the output virtual surround plays through, and
    "the speakers" the one the equalizer plays through, as chosen on the PC
    sound page.
    """
    if on_headset:
        if sound_state.get("surround_enabled"):
            return sound.SURROUND_SINK
        return sound_state.get("surround_sink")
    if sound_state.get("eq_enabled"):
        return sound.EQ_SINK
    return sound_state.get("eq_sink")


class OutputSwitcher:
    """Runs alongside the hub (see Hub.attach) and moves the default output."""

    def __init__(self):
        self._stop = threading.Event()
        self._acted_on: bool | None = None  # the headset state last acted on

    def start(self, hub: Hub) -> None:
        threading.Thread(target=self._run, args=(hub,), daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self, hub: Hub) -> None:
        updates = hub.subscribe(background=True)
        self.react(hub.state())
        while not self._stop.is_set():
            try:
                self.react(updates.get(timeout=CHECK_SECONDS))
            except queue.Empty:
                # Nothing new. The hub reads the headset only once a minute
                # in the background, which is too slow to follow a power
                # button, so ask it the cheap question ourselves.
                if hub.state().get("sound", {}).get("follow_headset"):
                    hub.poke("headset")

    def react(self, state: State) -> None:
        """Move the default output if the headset was just switched on or off."""
        sound_state = state.get("sound", {})
        if not sound_state.get("follow_headset") or sound_state.get("present") is False:
            self._acted_on = None  # switched off: start afresh when it comes back
            return
        on = headset_on(state)
        if on == self._acted_on:
            return
        self._acted_on = on
        target = output_for(sound_state, on)
        if not target:
            return
        try:
            if sound.default_sink() != target:
                sound.set_default_sink(target, wait=1.0)
        except sound.SoundError as exc:
            print(f"dendrite: could not switch output: {exc}", file=sys.stderr)
