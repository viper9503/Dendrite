"""The panel's controllers: one per section of the UI (see hub.Controller).

Each controller turns a protocol module into three things the web UI
needs: a description of what can be set, a snapshot of the current state,
and a way to apply a JSON object of changes safely.
"""

from __future__ import annotations

import contextlib
import os
import threading
import wave
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from . import config, sound
from .devices import blackshark as bs
from .devices import nommo as nm
from .hidraw import DeviceNotFound, HidDevice, HidError
from .hub import Controller, Hub, State


# -- validating values that arrive as JSON ---------------------------------------
def boolean(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("expected true or false")
    return value


def integer(low: int, high: int) -> Callable[[Any], int]:
    def parse(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) \
                or not low <= value <= high:
            raise ValueError(f"expected a whole number from {low} to {high}")
        return value
    return parse


def number(low: float, high: float) -> Callable[[Any], float]:
    def parse(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not low <= value <= high:
            raise ValueError(f"expected a number from {low} to {high}")
        return float(value)
    return parse


def choice(allowed) -> Callable[[Any], str]:
    allowed = tuple(allowed)

    def parse(value: Any) -> str:
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(f"expected one of: {', '.join(allowed)}")
        return value
    return parse


def sequence(length: int, item: Callable[[Any], Any]) -> Callable[[Any], list]:
    def parse(value: Any) -> list:
        if not isinstance(value, list) or len(value) != length:
            raise ValueError(f"expected a list of {length} values")
        return [item(entry) for entry in value]
    return parse


def up_to(most: int, item: Callable[[Any], Any]) -> Callable[[Any], list]:
    def parse(value: Any) -> list:
        if not isinstance(value, list) or len(value) > most:
            raise ValueError(f"expected a list of at most {most} values")
        return [item(entry) for entry in value]
    return parse


def text(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("expected text")
    return value.strip()


def hex_color(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("expected a color like #ff8800")
    return nm.format_color(nm.parse_color(value))


@dataclass(frozen=True)
class Setting:
    """One thing the panel may change: how to check it and how to write it."""

    key: str
    parse: Callable[[Any], Any]
    write: Callable[[Any, Any], None] | None = None


def parse_changes(settings: tuple[Setting, ...], changes: State) -> State:
    """Validate a change object, returning it in the order settings apply."""
    known = {setting.key for setting in settings}
    unknown = sorted(set(changes) - known)
    if unknown:
        raise ValueError(f"unknown setting: {', '.join(unknown)}")
    parsed = {}
    for setting in settings:
        if setting.key in changes:
            try:
                parsed[setting.key] = setting.parse(changes[setting.key])
            except ValueError as exc:
                raise ValueError(f"{setting.key}: {exc}") from None
    return parsed


def options(names) -> list[dict]:
    return [{"value": name, "label": name.capitalize()} for name in names]


class Link:
    """Keeps a device open between uses, and reopens it after any failure.

    Opening costs an exchange or two, which adds up when a value is checked
    several times a second. Dropping the handle on every error is what makes
    unplugging, replugging and switching from dongle to cable just work.
    """

    def __init__(self, open_device: Callable[[], Any]):
        self._open = open_device
        self._device = None

    @contextlib.contextmanager
    def use(self):
        if self._device is None:
            self._device = self._open()
        try:
            yield self._device
        except HidError:
            self._device.close()
            self._device = None
            raise


RECONNECT_SECONDS = 3.0


def announcements(find_node: Callable[[], Any],
                  parse: Callable[[bytes], State | None],
                  stop: threading.Event) -> Iterator[State]:
    """Yield what a device announces by itself, for as long as it is around.

    `parse` turns an input report into the change it describes, or None for
    a report that is not about the device's state. Listening is free: the
    thread sleeps until the device has something to say.
    """
    while not stop.is_set():
        try:
            with HidDevice(find_node()) as device:
                while not stop.is_set():
                    report = device.read_report(timeout=1.0)
                    if report is None:
                        continue
                    change = parse(report)
                    # A turning knob sends a burst of reports. Only where it
                    # ended up matters, so skip ahead to the last one.
                    while (report := device.read_report(timeout=0)) is not None:
                        newer = parse(report)
                        change = change if newer is None else newer
                    if change is not None:
                        yield change
        except HidError:
            # Unplugged, or not plugged in yet. Look again in a moment.
            stop.wait(RECONNECT_SECONDS)


# -- headset ---------------------------------------------------------------------
class HeadsetController:
    """Razer BlackShark V3 X HyperSpeed."""

    # Order matters: the preset is chosen before its bands are written, and
    # the power-saving time is set before power saving is switched on.
    SETTINGS = (
        Setting("eq_preset", choice(bs.EQ_PRESETS),
                lambda dev, v: dev.set_eq_preset(v)),
        Setting("eq_bands",
                sequence(len(bs.EQ_BAND_HZ),
                         integer(-bs.EQ_DB_MAX, bs.EQ_DB_MAX)),
                lambda dev, v: dev.set_eq_bands(v)),
        Setting("sidetone", integer(0, bs.SIDETONE_MAX),
                lambda dev, v: dev.set_sidetone(v)),
        Setting("mic_noise_cancellation", boolean,
                lambda dev, v: dev.set_mic_noise_cancellation(v)),
        Setting("mic_mute_prompt", boolean,
                lambda dev, v: dev.set_mic_mute_prompt(v)),
        Setting("dnd", boolean, lambda dev, v: dev.set_dnd(v)),
        Setting("auto_off_minutes",
                integer(bs.AUTO_OFF_MIN_SECONDS // 60,
                        bs.AUTO_OFF_MAX_SECONDS // 60),
                lambda dev, v: dev.set_auto_off_seconds(v * 60)),
        Setting("auto_off_enabled", boolean,
                lambda dev, v: dev.set_auto_off_enabled(v)),
    )
    # What a hand can change on the headset itself: the mute button and
    # the charging cable. Checked once a second while its page is open,
    # in case the headset does not announce them (see events below).
    WATCH = {"mic_muted": lambda dev: dev.mic_muted(),
             "charging": lambda dev: dev.charging()}
    WATCH_SECONDS = 1.0

    def __init__(self):
        self._link = Link(bs.BlackShark.open)

    def describe(self) -> State:
        return {
            "title": "BlackShark V3 X",
            "model": "Razer BlackShark V3 X HyperSpeed",
            "eq": {
                "presets": options(bs.EQ_PRESETS),
                "factory": {name: list(curve)
                            for name, curve in bs.EQ_FACTORY_CURVES.items()},
                "frequencies": list(bs.EQ_BAND_HZ),
                "min": -bs.EQ_DB_MAX,
                "max": bs.EQ_DB_MAX,
                "step": 1,
            },
            "sidetone_max": bs.SIDETONE_MAX,
            "auto_off_minutes": list(bs.AUTO_OFF_MINUTES),
        }

    def read(self) -> State:
        try:
            with self._link.use() as headset:
                state = headset.snapshot()
                wired = headset.wired
        except DeviceNotFound:
            return {"present": False}
        except HidError as exc:
            return {"present": True, "online": False, "problem": str(exc)}
        seconds = state.pop("auto_off_seconds", None)
        state["auto_off_minutes"] = round(seconds / 60) if seconds else None
        return {"present": True,
                "connection": "usb" if wired else "wireless", **state}

    def apply(self, changes: State) -> None:
        parsed = parse_changes(self.SETTINGS, changes)
        with self._link.use() as headset:
            for setting in self.SETTINGS:
                if setting.key in parsed:
                    setting.write(headset, parsed[setting.key])

    def watch(self) -> State | None:
        try:
            with self._link.use() as headset:
                return {key: read(headset) for key, read in self.WATCH.items()}
        except HidError:
            return None

    def alive(self) -> bool:
        """Whether the headset is switched on, asked as cheaply as possible."""
        try:
            with self._link.use() as headset:
                return headset.linked()
        except HidError:
            return False

    def events(self, stop: threading.Event) -> Iterator[State]:
        # The headset announces battery, mute, link and sidetone changes.
        # Their layouts are unconfirmed, so each one just asks for a re-read.
        return announcements(
            bs.find_node, lambda report: {} if bs.is_event(report) else None, stop)


# -- speakers --------------------------------------------------------------------
class SpeakersController:
    """Razer Nommo Chroma."""

    MAX_COLORS = max(high for _low, high in nm.EFFECT_COLORS.values())
    # Used when an effect needs a color and none has been chosen yet.
    DEFAULT_COLOR = "#00ff66"

    SETTINGS = (
        Setting("eq_preset", choice(nm.EQ_PRESETS),
                lambda dev, v: dev.set_eq_preset(v)),
        Setting("bass", integer(0, nm.BASS_MAX),
                lambda dev, v: dev.set_bass(v)),
        Setting("brightness", integer(0, 100),
                lambda dev, v: dev.set_brightness(v)),
        # The lighting keys describe one effect and are applied together.
        Setting("effect", choice(nm.EFFECTS)),
        Setting("colors", up_to(MAX_COLORS, hex_color)),
        Setting("direction", choice(nm.WAVE_DIRECTIONS)),
    )
    LIGHTING_KEYS = ("effect", "colors", "direction")
    def __init__(self):
        self._link = Link(nm.Nommo.open)

    def describe(self) -> State:
        return {
            "title": "Nommo Chroma",
            "model": "Razer Nommo Chroma",
            "eq_presets": options(nm.EQ_PRESETS),
            "bass_max": nm.BASS_MAX,
            "effects": [
                {"value": name, "label": name.capitalize(),
                 "min_colors": low, "max_colors": high,
                 "directional": name == "wave"}
                for name, (low, high) in nm.EFFECT_COLORS.items()],
            "directions": options(nm.WAVE_DIRECTIONS),
        }

    def read(self) -> State:
        try:
            with self._link.use() as speakers:
                state = speakers.snapshot()
        except DeviceNotFound:
            return {"present": False}
        except HidError as exc:
            return {"present": True, "online": False, "problem": str(exc)}
        lighting = state.pop("lighting") or nm.Lighting("off")
        return {
            "present": True, "online": True, **state,
            "effect": lighting.effect,
            "colors": [nm.format_color(c) for c in lighting.colors],
            "direction": lighting.direction,
        }

    def apply(self, changes: State) -> None:
        parsed = parse_changes(self.SETTINGS, changes)
        with self._link.use() as speakers:
            for setting in self.SETTINGS:
                if setting.key in parsed and setting.write:
                    setting.write(speakers, parsed[setting.key])
            if any(key in parsed for key in self.LIGHTING_KEYS):
                speakers.set_lighting(
                    self._merged(speakers.lighting(), parsed))

    def events(self, stop: threading.Event) -> Iterator[State]:
        # The speakers report every knob movement with the new bass level
        # in it, so the slider follows the knob with nothing to ask.
        return announcements(lambda: nm.find_nodes()[0], nm.parse_event, stop)

    def _merged(self, current: nm.Lighting, parsed: State) -> nm.Lighting:
        """The current effect with the requested changes laid over it."""
        effect = parsed.get("effect", current.effect)
        colors = parsed.get(
            "colors", [nm.format_color(c) for c in current.colors])
        # Fit the color list to what the effect accepts.
        low, high = nm.EFFECT_COLORS[effect]
        colors = colors[:high]
        colors += [self.DEFAULT_COLOR] * (low - len(colors))
        return nm.Lighting(
            effect, tuple(nm.parse_color(c) for c in colors),
            parsed.get("direction", current.direction))


# -- PC-side sound -----------------------------------------------------------------
class SoundController:
    """Software equalizer and virtual surround (PipeWire)."""

    SETTINGS = (
        Setting("eq_sink", text),
        Setting("eq_gains", sequence(len(sound.EQ_BAND_HZ),
                                     number(-sound.EQ_DB_MAX, sound.EQ_DB_MAX))),
        Setting("eq_bass", number(0, sound.BASS_BOOST_MAX)),
        Setting("eq_enabled", boolean),
        Setting("surround_sink", text),
        Setting("surround_hrir", text),
        Setting("surround_enabled", boolean),
        Setting("follow_headset", boolean),
    )
    # What is kept in the config file, with the value used until it is set.
    REMEMBERED = {
        "eq_sink": None,
        "eq_gains": [0.0] * len(sound.EQ_BAND_HZ),
        "eq_bass": 0.0,
        "surround_sink": None,
        "surround_hrir": "",
        "follow_headset": False,
    }
    # Until the user picks an output, aim each feature at the device it suits.
    PREFERRED_OUTPUT = {"eq_sink": "nommo", "surround_sink": "blackshark"}

    def describe(self) -> State:
        return {
            "title": "PC sound",
            "eq": {
                "label": sound.EQ_LABEL,
                "frequencies": list(sound.EQ_BAND_HZ),
                "min": -sound.EQ_DB_MAX,
                "max": sound.EQ_DB_MAX,
                "step": 1,
                "bass_max": sound.BASS_BOOST_MAX,
            },
            "surround": {"label": sound.SURROUND_LABEL,
                         "head_model": sound.head_model() is not None,
                         "hrir_channels": sound.HESUVI_CHANNELS},
        }

    def read(self) -> State:
        try:
            sinks = sound.list_sinks()
        except sound.SoundError as exc:
            return {"present": False, "problem": str(exc)}
        saved = config.load().get("sound", {})
        state = {key: saved.get(key, default)
                 for key, default in self.REMEMBERED.items()}
        names = [name for name, _label in sinks]
        for key, keyword in self.PREFERRED_OUTPUT.items():
            if state[key] not in names:
                state[key] = next(
                    (name for name, label in sinks
                     if keyword in f"{name} {label}".lower()),
                    names[0] if names else None)
        return {
            "present": True,
            "sinks": [{"value": name, "label": label} for name, label in sinks],
            "eq_enabled": sound.eq_enabled(),
            "surround_enabled": sound.surround_enabled(),
            **state,
        }

    def apply(self, changes: State) -> None:
        parsed = parse_changes(self.SETTINGS, changes)
        before = self.read()
        if not before["present"]:
            raise sound.SoundError(before["problem"])
        outputs = {sink["value"] for sink in before["sinks"]}
        for key in self.PREFERRED_OUTPUT:
            if key in parsed and parsed[key] not in outputs:
                raise ValueError(f"{key}: no such output device")
        if "surround_hrir" in parsed:
            parsed["surround_hrir"] = os.path.expanduser(parsed["surround_hrir"])
        wanted = {**before, **parsed}

        def touched(prefix: str) -> bool:
            return any(key.startswith(prefix) for key in parsed)

        if touched("eq_"):
            self._switch(
                "eq", wanted["eq_enabled"], before["eq_enabled"],
                sound.EQ_SINK, wanted["eq_sink"],
                enable=lambda: sound.enable_eq(
                    wanted["eq_sink"], wanted["eq_gains"], wanted["eq_bass"]),
                disable=sound.disable_eq)
        if touched("surround_"):
            # An empty path means the head model that comes with PipeWire.
            hrir = wanted["surround_hrir"] or None
            if wanted["surround_enabled"]:
                check_head_model(hrir)
            self._switch(
                "surround", wanted["surround_enabled"], before["surround_enabled"],
                sound.SURROUND_SINK, wanted["surround_sink"],
                enable=lambda: sound.enable_surround(
                    wanted["surround_sink"], hrir),
                disable=sound.disable_surround)

        # Saved last, so a change PipeWire refused is not remembered. Only
        # what was actually chosen is kept: an output that was picked
        # automatically should keep following the hardware.
        chosen = {key: parsed[key] for key in self.REMEMBERED if key in parsed}
        if chosen:
            config.update("sound", {**config.load().get("sound", {}), **chosen})

    def _switch(self, feature: str, wanted: bool, was_on: bool,
                virtual_sink: str, hardware_sink: str | None,
                enable, disable) -> None:
        """Turn a virtual output on or off and move the default output along.

        Switching on routes all sound through the new output. Switching off
        hands the default back to whatever had it before.
        """
        key = f"{feature}_previous_default"
        saved = config.load().get("sound", {})
        if wanted:
            if not hardware_sink:
                raise ValueError("pick an output device first")
            previous = sound.default_sink()
            enable()
            if was_on:
                return
            try:
                sound.set_default_sink(virtual_sink)
            except sound.SoundError:
                # The new output never appeared, so PipeWire could not build
                # the filter. Take it out again rather than leave it half on.
                disable()
                raise sound.SoundError(
                    "PipeWire could not start the filter") from None
            config.update("sound", {**saved, key: previous})
        elif was_on:
            was_default = sound.default_sink() == virtual_sink
            disable()
            previous = saved.pop(key, None)
            if was_default:
                # The earlier default may have been unplugged in the meantime.
                still_there = previous in self._outputs()
                fallback = previous if still_there else hardware_sink
                if fallback:
                    sound.set_default_sink(fallback)
            if saved:
                config.update("sound", saved)
            else:
                config.remove("sound")

    @staticmethod
    def _outputs() -> set[str]:
        """Everything the default output could be handed to right now."""
        outputs = {name for name, _label in sound.list_sinks()}
        if sound.eq_enabled():
            outputs.add(sound.EQ_SINK)
        if sound.surround_enabled():
            outputs.add(sound.SURROUND_SINK)
        return outputs


def check_head_model(path: str | None) -> None:
    """Make sure surround has something to work with before switching it on.

    Without a path that is the system's head model; with one, the file must
    at least look like a HeSuVi impulse response.
    """
    if not path:
        if sound.head_model() is None:
            raise ValueError("this system has no built-in head model; "
                             "choose an impulse response file")
        return
    if not os.path.isfile(path):
        raise ValueError(f"no such file: {path}")
    try:
        with wave.open(path, "rb") as audio:
            channels = audio.getnchannels()
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc.strerror or exc}") from None
    except (wave.Error, EOFError):
        return  # not a format the wave module reads; let PipeWire judge it
    if channels != sound.HESUVI_CHANNELS:
        raise ValueError(
            f"{os.path.basename(path)} has {channels} channels; a HeSuVi "
            f"impulse response has {sound.HESUVI_CHANNELS}")


def build_hub() -> Hub:
    from .switching import OutputSwitcher
    controllers: dict[str, Controller] = {
        "headset": HeadsetController(),
        "speakers": SpeakersController(),
        "sound": SoundController(),
    }
    hub = Hub(controllers)
    hub.attach(OutputSwitcher())
    return hub
