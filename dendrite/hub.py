"""The control panel's model.

A Hub owns one controller per section of the UI ("headset", "speakers",
"sound"). It reads their state, applies changes, and tells listeners when
something moved, whether the change came from the panel, the command line
or a button on the device itself.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Protocol

State = dict[str, Any]


class Controller(Protocol):
    """One section of the panel."""

    def describe(self) -> State:
        """Static facts the UI needs: ranges, option lists, labels."""

    def read(self) -> State:
        """Current state. Must not raise for a missing or sleeping device."""

    def apply(self, changes: State) -> None:
        """Change settings. Raises ValueError for anything it will not accept."""


class Hub:
    POLL_SECONDS = 4.0

    def __init__(self, controllers: dict[str, Controller]):
        self._controllers = controllers
        # Device exchanges are slow and must not interleave, so every
        # section is read and written under its own lock.
        self._locks = {name: threading.Lock() for name in controllers}
        self._state: dict[str, State] = {name: {} for name in controllers}
        self._listeners: set[queue.Queue] = set()
        self._guard = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._last_listener_seen = time.monotonic()
        self._had_listener = False

    # -- reading and writing -------------------------------------------------
    def capabilities(self) -> dict[str, State]:
        return {name: c.describe() for name, c in self._controllers.items()}

    def state(self) -> dict[str, State]:
        with self._guard:
            return dict(self._state)

    def refresh(self) -> None:
        """Re-read every section and publish what changed."""
        changed = False
        for name in self._controllers:
            with self._locks[name]:
                changed |= self._store(name, self._read(name))
        if changed:
            self._publish()

    def apply(self, name: str, changes: State) -> State:
        """Apply changes to a section and return its state afterwards."""
        if name not in self._controllers:
            raise KeyError(name)
        with self._locks[name]:
            try:
                self._controllers[name].apply(changes)
            finally:
                # Re-read even after a failure: a batch may have been applied
                # halfway, or the device may have gone away, and the panel
                # should show the truth either way.
                fresh = self._read(name)
                if self._store(name, fresh):
                    self._publish()
        return fresh

    def _read(self, name: str) -> State:
        """A section's state. A controller that fails reads as unavailable."""
        try:
            return self._controllers[name].read()
        except Exception as exc:  # noqa: BLE001 - one section must not sink the rest
            return {"present": True, "online": False, "problem": str(exc)}

    def _store(self, name: str, fresh: State) -> bool:
        with self._guard:
            if self._state[name] == fresh:
                return False
            self._state[name] = fresh
            return True

    # -- listeners -----------------------------------------------------------
    def subscribe(self) -> queue.Queue:
        listener: queue.Queue = queue.Queue(maxsize=8)
        with self._guard:
            self._listeners.add(listener)
            self._had_listener = True
        # Nobody was polling while nobody watched, so the state may be old.
        self._wake.set()
        return listener

    def unsubscribe(self, listener: queue.Queue) -> None:
        with self._guard:
            self._listeners.discard(listener)
            self._last_listener_seen = time.monotonic()

    def _publish(self) -> None:
        with self._guard:
            snapshot = dict(self._state)
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener.put_nowait(snapshot)
            except queue.Full:
                # A stalled client only needs the newest state, not a backlog.
                with listener.mutex:
                    listener.queue.clear()
                listener.put_nowait(snapshot)

    def idle_seconds(self) -> float | None:
        """How long nobody has been watching, or None while someone is.

        Before the first listener arrives this counts from start-up.
        """
        with self._guard:
            if self._listeners:
                return None
            return time.monotonic() - self._last_listener_seen

    @property
    def had_listener(self) -> bool:
        with self._guard:
            return self._had_listener

    # -- background polling --------------------------------------------------
    def poll_forever(self) -> None:
        """Keep the state fresh while at least one client is watching."""
        while not self._stop.is_set():
            with self._guard:
                watched = bool(self._listeners)
            if watched:
                self.refresh()
            self._wake.wait(self.POLL_SECONDS)
            self._wake.clear()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
