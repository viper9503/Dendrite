"""Razer BlackShark V3 X HyperSpeed (dongle 1532:057D, wired 1532:057C).

Protocol taken from Synapse 4's own device module (rzDevice25ValkyrieT3) and
cross-checked against openrazer PR #2899.

64-byte feature report, report id 0x07:
  [0]  report id 0x07       [6]  argument count
  [1]  status (0 request)   [7]  command class
  [2]  transaction id       [8]  command id (GET = SET | 0x80)
  [9..] arguments           [62] XOR of bytes 3..60

The headset also sends input reports by itself, starting with 0x05, when
its battery, mute button, link or sidetone wheel changes. Their layouts are
known from Synapse's code but have not been confirmed on hardware, so they
are only used as a signal that something changed.
"""

from __future__ import annotations

import random
import time

from ..hidraw import DeviceNotFound, HidDevice, HidError, enumerate_devices

PID_DONGLE = 0x057D
PID_WIRED = 0x057C
PID_XBOX = 0x0A5B
REPORT_ID = 0x07
REPORT_LEN = 64
EVENT_REPORT_ID = 0x05

CLASS_INFO = 0x00
CLASS_POWER = 0x07
CLASS_AUDIO = 0x18

EQ_PRESETS = {"default": 0, "game": 1, "music": 2, "movie": 3}
EQ_PRESET_NAMES = {v: k for k, v in EQ_PRESETS.items()}
EQ_BAND_HZ = (31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_DB_MAX = 6
# The headset keeps one editable curve per preset. These are the curves
# Synapse writes back when you press its Reset button.
EQ_FACTORY_CURVES = {
    "default": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "game": (-1, 1, 2, 2, 2, 0, 0, 2, 2, 1),
    "music": (1, 1, 0, -1, -1, -1, 0, 2, 2, 2),
    "movie": (2, 2, 0, -2, -2, 0, 2, 3, 3, 2),
}

SIDETONE_MAX = 15
# Arguments that pick which microphone property a command is about.
MIC_MUTE = 0x02
MIC_SIDETONE = 0x03
VOICE_PROMPT_MIC_MUTE = 0x00

# Synapse offers these; the headset refuses anything under five minutes.
AUTO_OFF_MINUTES = (15, 30, 45, 60)
AUTO_OFF_MIN_SECONDS = 300
AUTO_OFF_MAX_SECONDS = 0xFFFE  # two bytes on the wire; 0xFFFF means unlinked

STATUS_NEW, STATUS_BUSY, STATUS_OK, STATUS_FAIL, STATUS_TIMEOUT, \
    STATUS_UNSUPPORTED = range(6)

POLL_DELAYS = (0.02, 0.03, 0.04, 0.04, 0.05, 0.05, 0.06, 0.06)
# A linked headset answers on the first poll or two, so asking whether it
# is there need not wait as long as a command that has to get through.
LINK_CHECK_DELAYS = POLL_DELAYS[:3]


class ProtocolError(HidError):
    pass


class NotSupported(ProtocolError):
    pass


class NotLinked(ProtocolError):
    pass


def checksum(report: bytes) -> int:
    crc = 0
    for byte in report[3:61]:
        crc ^= byte
    return crc


def build_report(transaction_id: int, cmd_class: int, cmd_id: int,
                 args: bytes = b"") -> bytes:
    report = bytearray(REPORT_LEN)
    report[0] = REPORT_ID
    report[2] = transaction_id & 0xFF
    report[6] = len(args)
    report[7] = cmd_class
    report[8] = cmd_id
    report[9:9 + len(args)] = bytes(args)
    report[62] = checksum(report)
    return bytes(report)


def is_event(report: bytes) -> bool:
    """Whether an input report is the headset announcing a change.

    The same hidraw node carries its media keys and call buttons as well.
    """
    return len(report) >= 2 and report[0] == EVENT_REPORT_ID


def find_node():
    """The hidraw node that takes commands."""
    nodes = enumerate_devices(pids=(PID_DONGLE, PID_WIRED, PID_XBOX))
    if not nodes:
        raise DeviceNotFound("BlackShark V3 X dongle/headset not found")
    # The control collection lives on USB interface 0. With the headset
    # on its USB cable the dongle is unlinked, so prefer the cable.
    return min(nodes, key=lambda n: (n.interface != 0, n.pid != PID_WIRED, n.path))


def _encode_db(value: int) -> int:
    """Gains travel as sign and magnitude: -2 dB is 0x82."""
    return (0x80 | -value) if value < 0 else value


def _decode_db(raw: int) -> int:
    return -(raw & 0x7F) if raw & 0x80 else raw


class BlackShark:
    SETTLE = 0.25  # a setting takes up to ~200 ms to commit

    def __init__(self, device: HidDevice):
        self.dev = device
        self._tid = random.randrange(1, 255)

    @classmethod
    def open(cls) -> BlackShark:
        return cls(HidDevice(find_node()))

    @property
    def wired(self) -> bool:
        return self.dev.info.pid == PID_WIRED

    def close(self) -> None:
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def exchange(self, cmd_class: int, cmd_id: int, args: bytes = b"",
                 min_args: int = 0, delays=POLL_DELAYS) -> bytes:
        """Send a command, return the reply's argument bytes."""
        last_error = "no reply"
        with self.dev.locked():
            for _attempt in range(4):
                self._tid = (self._tid + 1) & 0xFF
                request = build_report(self._tid, cmd_class, cmd_id, args)
                self.dev.set_feature(request)
                busy = False
                for delay in delays:
                    time.sleep(delay)
                    reply = self.dev.get_feature(REPORT_ID, REPORT_LEN)
                    if (len(reply) < REPORT_LEN or reply[0] != REPORT_ID
                            or reply[2] != request[2] or reply[7] != cmd_class
                            or reply[8] != cmd_id
                            or reply[62] != checksum(reply)):
                        last_error = "stale or malformed reply"
                        continue
                    status = reply[1]
                    if status == STATUS_OK:
                        if reply[6] < min_args:
                            last_error = "reply too short"
                            continue
                        return bytes(reply[9:9 + reply[6]])
                    if status == STATUS_BUSY:
                        busy = True
                        continue
                    if status == STATUS_FAIL:
                        raise ProtocolError(
                            f"device rejected command "
                            f"{cmd_class:02x}/{cmd_id:02x}")
                    if status == STATUS_UNSUPPORTED:
                        raise NotSupported(
                            f"command {cmd_class:02x}/{cmd_id:02x} "
                            f"not supported")
                    if status == STATUS_TIMEOUT:
                        last_error = "device timeout (headset off?)"
                        break
                    last_error = "command not processed"
                if busy:
                    # The dongle stays "busy" (with 0xFF placeholders) for as
                    # long as it has no headset to relay the command to.
                    raise NotLinked("headset is off or not linked")
        raise ProtocolError(f"{cmd_class:02x}/{cmd_id:02x}: {last_error}")

    def _set(self, cmd_class: int, cmd_id: int, args: bytes) -> None:
        self.exchange(cmd_class, cmd_id, args)
        time.sleep(self.SETTLE)

    # -- info ---------------------------------------------------------------
    def serial(self) -> str:
        data = self.exchange(CLASS_INFO, 0x82, b"\x00\x00", 1)
        return "".join(chr(b) for b in data if 0x20 <= b < 0x7F)

    def firmware(self) -> str:
        data = self.exchange(CLASS_INFO, 0x87, b"\x00\x00", 3)
        return f"{data[0]}.{data[1]}.{data[2]}"

    # -- power --------------------------------------------------------------
    def linked(self) -> bool:
        """Whether the headset is on and within reach of its dongle.

        One command, answered within a tenth of a second either way, so it
        can be asked every few seconds.
        """
        try:
            self.exchange(CLASS_POWER, 0x80, b"\x00\x00", 2,
                          delays=LINK_CHECK_DELAYS)
        except NotLinked:
            return False
        return True

    def battery(self) -> int | None:
        """Battery percent, or None while the headset is off/unlinked."""
        try:
            data = self.exchange(CLASS_POWER, 0x80, b"\x00\x00", 2)
        except NotLinked:
            return None
        return data[1] if data[1] <= 100 else None

    def charging(self) -> bool:
        data = self.exchange(CLASS_POWER, 0x84, b"\x00\x00", 2)
        return data[1] == 1

    def auto_off_enabled(self) -> bool:
        return self.exchange(CLASS_POWER, 0x88, b"\x00\x00", 2)[1] == 1

    def set_auto_off_enabled(self, enabled: bool) -> None:
        self._set(CLASS_POWER, 0x08, bytes([0, 1 if enabled else 0]))

    def auto_off_seconds(self) -> int:
        data = self.exchange(CLASS_POWER, 0x83, b"\x00\x00", 2)
        seconds = (data[0] << 8) | data[1]
        if seconds == 0xFFFF:
            raise NotLinked("headset is off or not linked")
        return seconds

    def set_auto_off_seconds(self, seconds: int) -> None:
        if not AUTO_OFF_MIN_SECONDS <= seconds <= AUTO_OFF_MAX_SECONDS:
            raise ValueError(
                f"auto power-off must be {AUTO_OFF_MIN_SECONDS // 60} to "
                f"{AUTO_OFF_MAX_SECONDS // 60} minutes")
        self._set(CLASS_POWER, 0x03, bytes([seconds >> 8, seconds & 0xFF]))

    # -- equalizer ----------------------------------------------------------
    def eq_preset(self) -> str:
        value = self.exchange(CLASS_AUDIO, 0x80, b"\x00\x01", 4)[3]
        return EQ_PRESET_NAMES.get(value, f"unknown({value})")

    def set_eq_preset(self, name: str) -> None:
        self._set(CLASS_AUDIO, 0x00, bytes([0, 1, 0, EQ_PRESETS[name]]))

    def eq_bands(self) -> list[int]:
        """The active preset's curve, one gain in dB per band."""
        data = self.exchange(CLASS_AUDIO, 0x81, b"\x00\x01", 12)
        return [_decode_db(b) for b in data[2:12]]

    def set_eq_bands(self, bands) -> None:
        """Rewrite the active preset's curve: 10 integer dB values, -6..+6.

        This replaces that preset's curve on the headset for good; the
        original is in EQ_FACTORY_CURVES.
        """
        bands = [int(b) for b in bands]
        if len(bands) != len(EQ_BAND_HZ) or any(abs(b) > EQ_DB_MAX for b in bands):
            raise ValueError(
                f"need {len(EQ_BAND_HZ)} band values within "
                f"-{EQ_DB_MAX}..+{EQ_DB_MAX} dB")
        self._set(CLASS_AUDIO, 0x01,
                  bytes([0, 1] + [_encode_db(b) for b in bands]))

    # -- microphone ---------------------------------------------------------
    def sidetone(self) -> int:
        """Mic monitoring level, 0 (off) to 15."""
        if self.exchange(CLASS_AUDIO, 0x84, bytes([0, MIC_SIDETONE, 0]), 3)[2] != 1:
            return 0
        level = self.exchange(CLASS_AUDIO, 0x83, bytes([0, MIC_SIDETONE, 0]), 3)[2]
        if level > SIDETONE_MAX:
            raise NotLinked("headset is off or not linked")
        return level

    def set_sidetone(self, level: int) -> None:
        """Set mic monitoring; level 0 switches it off."""
        if not 0 <= level <= SIDETONE_MAX:
            raise ValueError(f"sidetone must be 0..{SIDETONE_MAX}")
        if level:
            self._set(CLASS_AUDIO, 0x03, bytes([0, MIC_SIDETONE, level]))
        self._set(CLASS_AUDIO, 0x04, bytes([0, MIC_SIDETONE, 1 if level else 0]))

    def mic_muted(self) -> bool:
        """State of the mute button on the headset (it cannot be set)."""
        return self.exchange(CLASS_AUDIO, 0x84, bytes([0, MIC_MUTE, 0]), 3)[2] == 1

    def mic_noise_cancellation(self) -> bool:
        return self.exchange(CLASS_AUDIO, 0x8F, b"\x00\x00", 2)[1] == 1

    def set_mic_noise_cancellation(self, enabled: bool) -> None:
        self._set(CLASS_AUDIO, 0x0F, bytes([0, 1 if enabled else 0]))

    def mic_mute_prompt(self) -> bool:
        """Whether a voice announces muting and unmuting (firmware 1.5+)."""
        data = self.exchange(CLASS_AUDIO, 0x90,
                             bytes([1, VOICE_PROMPT_MIC_MUTE]), 3)
        return data[2] == 1

    def set_mic_mute_prompt(self, enabled: bool) -> None:
        self._set(CLASS_AUDIO, 0x10,
                  bytes([1, VOICE_PROMPT_MIC_MUTE, 1 if enabled else 0]))

    # -- calls --------------------------------------------------------------
    def dnd(self) -> bool:
        """Do not disturb: blocks Bluetooth phone calls while on 2.4 GHz."""
        return self.exchange(CLASS_AUDIO, 0x85, b"\x00\x00", 2)[1] == 1

    def set_dnd(self, enabled: bool) -> None:
        self._set(CLASS_AUDIO, 0x05, bytes([0, 1 if enabled else 0]))

    def snapshot(self) -> dict:
        """Read everything the UI shows; unreadable values come back None."""
        def attempt(func):
            try:
                return func()
            except (ProtocolError, HidError):
                return None

        state = {"battery": attempt(self.battery)}
        if state["battery"] is None:
            state["online"] = False
            return state
        state["online"] = True
        for key, func in (
                ("charging", self.charging),
                ("firmware", self.firmware),
                ("eq_preset", self.eq_preset),
                ("eq_bands", self.eq_bands),
                ("sidetone", self.sidetone),
                ("mic_muted", self.mic_muted),
                ("mic_noise_cancellation", self.mic_noise_cancellation),
                ("mic_mute_prompt", self.mic_mute_prompt),
                ("dnd", self.dnd),
                ("auto_off_enabled", self.auto_off_enabled),
                ("auto_off_seconds", self.auto_off_seconds)):
            state[key] = attempt(func)
        return state
