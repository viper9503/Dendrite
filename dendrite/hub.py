"""The control panel's model.

A Hub owns one controller per section of the UI ("headset", "speakers",
"sound"). It reads their state, applies changes, and tells listeners when
something moved, whether the change came from the panel, the command line
or a button on the device itself.

Keeping up with the devices costs traffic, so it is done as cheaply as each
device allows, and only while someone is looking:

- A full read of every section at a relaxed pace. Most settings only change
  when the user changes them.
- What a device announces by itself (a knob being turned) is taken as it
  comes, which is both instant and free.
- Where a device does not announce a change, a quick check of just those
  values, about once a second, and only for the section on screen.

A listener in the background (the tray icon, which only shows the battery)
is content with a full read once a minute.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Iterator, Protocol

State = dict[str, Any]

#: Stands in for a section name: a listener with nothing on screen at all.
BACKGROUND = object()


class Controller(Protocol):
    """One section of the panel."""

    def describe(self) -> State:
        """Static facts the UI needs: ranges, option lists, labels."""

    def read(self) -> State:
        """Current state. Must not raise for a missing or sleeping device."""

    def apply(self, changes: State) -> None:
        """Change settings. Raises ValueError for anything it will not accept."""


class Announcing(Protocol):
    """A controller whose device reports changes by itself."""

    def events(self, stop: threading.Event) -> Iterator[State]:
        """Yield each change as the device announces it, until stop is set.

        A change is the part of the state that moved. An empty one means
        "something changed, read the section again".
        """


class Watchable(Protocol):
    """A controller with values worth checking often."""

    #: Seconds between quick checks while the section is on screen.
    WATCH_SECONDS: float

    def watch(self) -> State | None:
        """The values that can change by themselves, read as cheaply as possible.

        Returns only those keys. None means they cannot be read on their own
        right now (the device is off, say) and a full read should decide.
        """


class Hub:
    #: Seconds between full reads of a section while anyone is watching.
    FULL_SECONDS = 5.0
    #: The same for a device that is not answering, while its page is open.
    RETRY_SECONDS = 2.0
    #: Seconds between full reads while only background listeners remain.
    BACKGROUND_SECONDS = 60.0

    def __init__(self, controllers: dict[str, Controller]):
        self._controllers = controllers
        # Device exchanges are slow and must not interleave, so every
        # section is read and written under its own lock.
        self._locks = {name: threading.Lock() for name in controllers}
        self._state: dict[str, State] = {name: {} for name in controllers}
        # Each listener, with the section it has on screen (None: none).
        # A background listener is recorded as BACKGROUND instead.
        self._listeners: dict[queue.Queue, str | None] = {}
        self._guard = threading.Lock()
        self._stop = threading.Event()
        self._wake = {name: threading.Event() for name in controllers}
        self._read_now: set[str] = set()  # sections asked to be read in full
        self._threads: list[threading.Thread] = []
        self._companions: list[Any] = []
        self._last_listener_seen = time.monotonic()
        self._had_listener = False

    # -- reading and writing -------------------------------------------------
    def capabilities(self) -> dict[str, State]:
        return {name: c.describe() for name, c in self._controllers.items()}

    def state(self) -> dict[str, State]:
        with self._guard:
            return dict(self._state)

    def refresh(self, name: str | None = None) -> None:
        """Read one section in full, or all of them, and publish what changed."""
        changed = False
        for section in ([name] if name else list(self._controllers)):
            with self._locks[section]:
                changed |= self._store(section, self._read(section))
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

    def poke(self, name: str) -> None:
        """Ask a section's device whether it is there, and read it if that is news.

        Much cheaper than a full read, so it can be done every few seconds
        by something that only cares whether the device is on.
        """
        with self._locks[name]:
            try:
                alive = bool(self._controllers[name].alive())
            except Exception:  # noqa: BLE001 - not answering is an answer
                alive = False
        if alive != self._usable(name):
            self.refresh(name)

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

    def _watch(self, name: str) -> bool:
        """Quick check of a section. False if it needs a full read instead."""
        with self._locks[name]:
            try:
                partial = self._controllers[name].watch()
            except Exception:  # noqa: BLE001 - the full read reports what is wrong
                partial = None
            if partial is None:
                return False
            changed = self._overlay(name, partial)
        if changed:
            self._publish()
        return True

    def _overlay(self, name: str, partial: State) -> bool:
        """Lay freshly read values over a section's state. Needs its lock."""
        with self._guard:
            current = self._state[name]
        return self._store(name, {**current, **partial})

    # -- listeners -----------------------------------------------------------
    def subscribe(self, focus: str | None = None,
                  background: bool = False) -> queue.Queue:
        """Start listening.

        `focus` is the section this listener has on screen. A background
        listener has nothing on screen and can wait a minute for news.
        """
        listener: queue.Queue = queue.Queue(maxsize=8)
        with self._guard:
            if background:
                self._listeners[listener] = BACKGROUND
            else:
                self._listeners[listener] = focus if focus in self._controllers else None
            self._had_listener = True
            # With nobody watching, or only the tray, the state may be up to
            # a minute old. Read everything now.
            self._read_now.update(self._controllers)
        self._wake_all()
        return listener

    def unsubscribe(self, listener: queue.Queue) -> None:
        with self._guard:
            self._listeners.pop(listener, None)
            self._last_listener_seen = time.monotonic()

    def _attention(self, name: str) -> tuple[bool, bool]:
        """Whether anyone is listening at all, and whether anyone has this section on screen."""
        with self._guard:
            return bool(self._listeners), name in self._listeners.values()

    def _pace(self) -> float:
        """Seconds between full reads, given who is listening."""
        with self._guard:
            in_front = any(focus is not BACKGROUND for focus in self._listeners.values())
        return self.FULL_SECONDS if in_front else self.BACKGROUND_SECONDS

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
            if any(focus is not BACKGROUND for focus in self._listeners.values()):
                return None
            return time.monotonic() - self._last_listener_seen

    @property
    def had_listener(self) -> bool:
        with self._guard:
            return self._had_listener

    # -- keeping up with the devices -------------------------------------------
    def attach(self, companion) -> None:
        """Add something that runs for as long as the hub does.

        It gets start(hub) when the hub starts and stop() when it stops.
        """
        self._companions.append(companion)

    def start(self) -> None:
        """Begin following the devices, one thread per section.

        Separate threads keep a slow section (a headset that is switched
        off takes a while to say so) from holding up a quick one.
        """
        for name, controller in self._controllers.items():
            jobs = [self._follow]
            if hasattr(controller, "events"):
                jobs.append(self._listen)
            for job in jobs:
                thread = threading.Thread(target=job, args=(name,), daemon=True)
                thread.start()
                self._threads.append(thread)
        for companion in self._companions:
            companion.start(self)

    def stop(self) -> None:
        self._stop.set()
        self._wake_all()
        for companion in self._companions:
            companion.stop()

    def _wake_all(self) -> None:
        for event in self._wake.values():
            event.set()

    def _usable(self, name: str) -> bool:
        """Whether the section's device answered the last time it was read."""
        with self._guard:
            state = self._state[name]
        return state.get("present") is not False and state.get("online") is not False

    def _sleep(self, name: str, seconds: float | None) -> None:
        """Wait for the given time, or less if something changes who is watching."""
        self._wake[name].wait(seconds)
        self._wake[name].clear()

    def _follow(self, name: str) -> None:
        interval = getattr(self._controllers[name], "WATCH_SECONDS", None)
        full_due = 0.0
        quick_from = 0.0
        while not self._stop.is_set():
            listening, on_screen = self._attention(name)
            with self._guard:
                if name in self._read_now:
                    self._read_now.discard(name)
                    full_due = 0.0
            if not listening:
                full_due = 0.0  # read in full as soon as someone shows up
                self._sleep(name, None)
                continue
            now = time.monotonic()
            quick = bool(interval) and on_screen and now >= quick_from and self._usable(name)
            if now >= full_due:
                self.refresh(name)
                usable = self._usable(name)
                # A device that is off is asked again sooner while its page
                # is open, so it appears promptly when it is switched on.
                wait = self._pace() if usable or not on_screen else self.RETRY_SECONDS
                full_due = time.monotonic() + wait
                quick = quick and usable
            elif quick and not self._watch(name):
                # The quick check could not tell. Read in full, and leave the
                # quick checks alone until the next full read has gone well.
                self.refresh(name)
                full_due = quick_from = time.monotonic() + self._pace()
                quick = False
            until_full = max(full_due - time.monotonic(), 0.0)
            self._sleep(name, min(interval, until_full) if quick else until_full)

    def _listen(self, name: str) -> None:
        """Take what a device announces by itself, as it comes."""
        for change in self._controllers[name].events(self._stop):
            if not self._attention(name)[0]:
                continue  # nobody is looking, and the next viewer gets a full read
            if change and self._usable(name):
                with self._locks[name]:
                    changed = self._overlay(name, change)
                if changed:
                    self._publish()
            else:
                # It only says that something moved (or the device just came
                # back). Have the section read again, once, however many
                # announcements arrive in the meantime.
                with self._guard:
                    self._read_now.add(name)
                self._wake[name].set()
