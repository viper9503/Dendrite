"""Razer Nommo Chroma (1532:0517).

Standard 90-byte Razer report, sent as an unnumbered HID feature report:
  [0] status  [1] transaction id  [2..3] remaining packets  [4] protocol
  [5] data size  [6] command class  [7] command id  [8..87] arguments
  [88] XOR of bytes 2..87  [89] reserved

Lighting commands follow openrazer (extended matrix, class 0x0F). The EQ
preset command (class 0x08, id 0x02) was read from Synapse 4's logs. The
bass level (class 0x08, id 0x07) is the value the bass knob on the right
speaker changes; Synapse has no control for it.

Turning either knob makes the speakers send an input report by themselves:
  [0] 0x05  [1] 0x0F  [2] volume knob position  [3] bass level
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..hidraw import DeviceNotFound, HidDevice, HidError, enumerate_devices

PID = 0x0517
REPORT_LEN = 90

VARSTORE = 0x01  # write to the device's own memory, so settings persist
# openrazer addresses LED 0x00, Synapse uses 0x05 (backlight); try both.
LED_IDS = (0x00, 0x05)

CLASS_INFO = 0x00
CLASS_SOUND = 0x08
CLASS_LIGHTING = 0x0F

EQ_PRESETS = {"default": 0, "game": 1, "music": 2, "movie": 3}
EQ_PRESET_NAMES = {v: k for k, v in EQ_PRESETS.items()}
BASS_MAX = 100  # the knob moves it in steps of 2; any whole number is accepted

EFFECT_IDS = {"off": 0, "static": 1, "breathing": 2, "spectrum": 3, "wave": 4}
EFFECT_NAMES = {v: k for k, v in EFFECT_IDS.items()}
EFFECTS = tuple(EFFECT_IDS)
# How many colors each effect accepts: (fewest, most). Breathing with no
# color picks random ones.
EFFECT_COLORS = {"off": (0, 0), "static": (1, 1), "breathing": (0, 2),
                 "spectrum": (0, 0), "wave": (0, 0)}
WAVE_DIRECTIONS = {"left": 1, "right": 2}
WAVE_DIRECTION_NAMES = {v: k for k, v in WAVE_DIRECTIONS.items()}
WAVE_SPEED = 0x28

EVENT_REPORT_ID = 0x05
EVENT_KNOBS = 0x0F

STATUS_NEW, STATUS_BUSY, STATUS_OK, STATUS_FAIL, STATUS_TIMEOUT, \
    STATUS_UNSUPPORTED = range(6)

POLL_DELAYS = (0.001, 0.002, 0.005, 0.01, 0.02, 0.04)

Color = tuple[int, int, int]


class ProtocolError(HidError):
    pass


class NotSupported(ProtocolError):
    pass


@dataclass(frozen=True)
class Lighting:
    """What the base rings are doing."""

    effect: str
    colors: tuple[Color, ...] = ()
    direction: str = "left"  # only used by "wave"

    def __post_init__(self):
        if self.effect not in EFFECT_IDS:
            raise ValueError(f"effect must be one of: {', '.join(EFFECTS)}")
        low, high = EFFECT_COLORS[self.effect]
        if not low <= len(self.colors) <= high:
            if high == 0:
                wanted = "no colors"
            elif low == high:
                wanted = "one color" if high == 1 else f"{high} colors"
            else:
                wanted = f"up to {high} colors"
            raise ValueError(f"{self.effect} takes {wanted}")
        if self.direction not in WAVE_DIRECTIONS:
            raise ValueError("direction must be left or right")

    def arguments(self) -> bytes:
        """Effect id and parameters, as they follow the LED id on the wire."""
        effect = EFFECT_IDS[self.effect]
        if self.effect == "wave":
            return bytes([effect, WAVE_DIRECTIONS[self.direction], WAVE_SPEED])
        if not self.colors:
            return bytes([effect])
        count = len(self.colors)
        # Breathing has a mode byte (1 = one color, 2 = two); static has none.
        mode = count if self.effect == "breathing" else 0
        rgb = b"".join(bytes(color) for color in self.colors)
        return bytes([effect, mode, 0, count]) + rgb

    @classmethod
    def parse(cls, data: bytes) -> Lighting:
        """Decode a reply to the 'get effect' command (after the LED id).

        Anything this module cannot represent (a custom frame, a reply cut
        short, an effect added by newer firmware) reads as "off".
        """
        data = bytes(data).ljust(4 + 3 * 2, b"\x00")
        effect = EFFECT_NAMES.get(data[0])
        if effect == "wave":
            return cls(effect, direction=WAVE_DIRECTION_NAMES.get(data[1], "left"))
        low, high = EFFECT_COLORS.get(effect, (0, 0))
        count = min(data[3], high)
        if effect is None or count < low:
            return cls("off")
        colors = tuple(
            (data[4 + 3 * i], data[5 + 3 * i], data[6 + 3 * i])
            for i in range(count))
        return cls(effect, colors)


def build_report(transaction_id: int, cmd_class: int, cmd_id: int,
                 data_size: int, args: bytes = b"") -> bytes:
    report = bytearray(REPORT_LEN)
    report[1] = transaction_id & 0xFF
    report[5] = data_size
    report[6] = cmd_class
    report[7] = cmd_id
    report[8:8 + len(args)] = bytes(args)
    crc = 0
    for byte in report[2:88]:
        crc ^= byte
    report[88] = crc
    return bytes(report)


def parse_color(text: str) -> Color:
    """'#rrggbb' or 'rrggbb' -> (r, g, b)."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", text.strip())
    if not match:
        raise ValueError("color must be RRGGBB")
    digits = match.group(1)
    return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))


def format_color(color: Color) -> str:
    return "#%02x%02x%02x" % tuple(color)


def parse_event(report: bytes) -> dict | None:
    """What an input report says about the speakers' state, if anything.

    The same hidraw node also carries the volume keys the knob sends to
    the operating system; those are not ours to interpret.
    """
    if (len(report) >= 4 and report[0] == EVENT_REPORT_ID
            and report[1] == EVENT_KNOBS and report[3] <= BASS_MAX):
        return {"bass": report[3]}
    return None


def find_nodes() -> list:
    """The speakers' hidraw nodes, the one to try first in front."""
    nodes = enumerate_devices(pids=(PID,))
    if not nodes:
        raise DeviceNotFound("Razer Nommo Chroma not found")
    # Synapse talks to USB interface 1; fall back to the others.
    return sorted(nodes, key=lambda n: (n.interface != 1, n.path))


class Nommo:
    def __init__(self, device: HidDevice):
        self.dev = device
        self._tid = 0x1F
        self._led = None

    @classmethod
    def open(cls) -> Nommo:
        last = None
        for node in find_nodes():
            try:
                speaker = cls(HidDevice(node))
            except HidError as exc:
                last = exc
                continue
            try:
                speaker.serial()
                return speaker
            except HidError as exc:
                last = exc
                speaker.close()
        raise HidError(f"Nommo Chroma found but not answering: {last}")

    def close(self) -> None:
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def exchange(self, cmd_class: int, cmd_id: int, data_size: int,
                 args: bytes = b"", min_args: int = 0) -> bytes:
        """Send a command, return the reply's argument bytes."""
        last_error = "no reply"
        with self.dev.locked():
            for _attempt in range(4):
                self._tid = self._tid + 1 if self._tid < 0xFE else 0x20
                request = build_report(
                    self._tid, cmd_class, cmd_id, data_size, args)
                self.dev.set_feature(b"\x00" + request)
                # The speakers answer within a millisecond. Read right away:
                # the reply slot is shared, so anything else talking to the
                # device (a lighting stream, say) overwrites it quickly.
                for delay in POLL_DELAYS:
                    time.sleep(delay)
                    reply = self.dev.get_feature(0, REPORT_LEN + 1)[1:]
                    if (len(reply) < REPORT_LEN or reply[1] != request[1]
                            or reply[6] != cmd_class or reply[7] != cmd_id):
                        last_error = "stale or malformed reply"
                        continue
                    status = reply[0]
                    if status == STATUS_OK:
                        if reply[5] < min_args:
                            last_error = "reply too short"
                            continue
                        return bytes(reply[8:8 + reply[5]])
                    if status == STATUS_FAIL:
                        raise ProtocolError(
                            f"device rejected command "
                            f"{cmd_class:02x}/{cmd_id:02x}")
                    if status == STATUS_UNSUPPORTED:
                        raise NotSupported(
                            f"command {cmd_class:02x}/{cmd_id:02x} "
                            f"not supported")
                    if status == STATUS_TIMEOUT:
                        last_error = "device timeout"
                        break
                    last_error = "device busy"
        raise ProtocolError(f"{cmd_class:02x}/{cmd_id:02x}: {last_error}")

    def _led_command(self, cmd_id: int, data_size: int, args: bytes = b"",
                     min_reply: int = 0) -> bytes:
        """Run a lighting command; returns the reply after the LED id.

        Discovers which LED id the device takes on first use.
        """
        candidates = (self._led,) if self._led is not None else LED_IDS
        error = None
        for led in candidates:
            try:
                reply = self.exchange(CLASS_LIGHTING, cmd_id, data_size,
                                      bytes([VARSTORE, led]) + args,
                                      min_args=2 + min_reply)
                self._led = led
                return reply[2:]
            except ProtocolError as exc:
                error = exc
        raise error

    # -- info ---------------------------------------------------------------
    def serial(self) -> str:
        data = self.exchange(CLASS_INFO, 0x82, 0x16)
        return "".join(chr(b) for b in data if 0x20 <= b < 0x7F)

    def firmware(self) -> str:
        data = self.exchange(CLASS_INFO, 0x81, 0x02, min_args=2)
        return f"{data[0]}.{data[1]}"

    # -- sound --------------------------------------------------------------
    def eq_preset(self) -> str:
        value = self.exchange(
            CLASS_SOUND, 0x82, 0x02, bytes([VARSTORE]), min_args=2)[1]
        return EQ_PRESET_NAMES.get(value, f"unknown({value})")

    def set_eq_preset(self, name: str) -> None:
        self.exchange(CLASS_SOUND, 0x02, 0x02,
                      bytes([VARSTORE, EQ_PRESETS[name]]))

    def bass(self) -> int:
        """Bass level, 0 to 100: where the bass knob currently stands."""
        return self.exchange(
            CLASS_SOUND, 0x87, 0x02, bytes([VARSTORE]), min_args=2)[1]

    def set_bass(self, level: int) -> None:
        """Set the bass level. The knob carries on from the new value."""
        if not 0 <= level <= BASS_MAX:
            raise ValueError(f"bass must be 0..{BASS_MAX}")
        self.exchange(CLASS_SOUND, 0x07, 0x02, bytes([VARSTORE, level]))

    # -- lighting -----------------------------------------------------------
    def brightness(self) -> int:
        """Brightness in percent."""
        return round(self._led_command(0x84, 0x03, min_reply=1)[0] * 100 / 255)

    def set_brightness(self, percent: int) -> None:
        if not 0 <= percent <= 100:
            raise ValueError("brightness must be 0..100")
        self._led_command(0x04, 0x03, bytes([round(percent * 255 / 100)]))

    def lighting(self) -> Lighting:
        """The effect the speakers are showing, with its colors."""
        return Lighting.parse(self._led_command(0x82, 0x0C))

    def set_lighting(self, lighting: Lighting) -> None:
        args = lighting.arguments()
        # The size covers the two address bytes and at least four parameters.
        self._led_command(0x02, max(0x06, 2 + len(args)), args)

    def snapshot(self) -> dict:
        """Read everything the UI shows; unreadable values come back None."""
        def attempt(func):
            try:
                return func()
            except (ProtocolError, HidError):
                return None

        return {
            "firmware": attempt(self.firmware),
            "eq_preset": attempt(self.eq_preset),
            "bass": attempt(self.bass),
            "brightness": attempt(self.brightness),
            "lighting": attempt(self.lighting),
        }
