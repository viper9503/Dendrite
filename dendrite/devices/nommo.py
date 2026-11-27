"""Razer Nommo Chroma (1532:0517).

Standard 90-byte Razer report, sent as an unnumbered HID feature report:
  [0] status  [1] transaction id  [2..3] remaining packets  [4] protocol
  [5] data size  [6] command class  [7] command id  [8..87] arguments
  [88] XOR of bytes 2..87  [89] reserved

Lighting commands follow openrazer (extended matrix, class 0x0F). The EQ
preset command (class 0x08, id 0x02) was read from Synapse 4's logs.
"""

import time

from ..hidraw import DeviceNotFound, HidDevice, HidError, enumerate_devices

PID = 0x0517
REPORT_LEN = 90

VARSTORE = 0x01
# openrazer addresses LED 0x00, Synapse uses 0x05 (backlight); try both.
LED_IDS = (0x00, 0x05)

EQ_PRESETS = {"default": 0, "game": 1, "music": 2, "movie": 3}
EQ_PRESET_NAMES = {v: k for k, v in EQ_PRESETS.items()}

EFFECTS = ("off", "static", "breathing", "spectrum", "wave")
EFFECT_IDS = {0: "off", 1: "static", 2: "breathing", 3: "spectrum", 4: "wave"}
WAVE_DIRECTIONS = {"left": 1, "right": 2}

STATUS_NEW, STATUS_BUSY, STATUS_OK, STATUS_FAIL, STATUS_TIMEOUT, \
    STATUS_UNSUPPORTED = range(6)

POLL_DELAYS = (0.001, 0.002, 0.005, 0.01, 0.02, 0.04)


class ProtocolError(HidError):
    pass


class NotSupported(ProtocolError):
    pass


def build_report(transaction_id, cmd_class, cmd_id, data_size, args=b""):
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


def parse_color(text):
    text = text.strip().lstrip("#")
    if len(text) != 6:
        raise ValueError("colour must be RRGGBB")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


class Nommo:
    def __init__(self, device):
        self.dev = device
        self._tid = 0x1F
        self._led = None

    @classmethod
    def open(cls):
        nodes = enumerate_devices(pids=(PID,))
        if not nodes:
            raise DeviceNotFound("Razer Nommo Chroma not found")
        # Synapse talks to USB interface 1; fall back to the others.
        nodes.sort(key=lambda n: (n.interface != 1, n.path))
        last = None
        for node in nodes:
            try:
                speaker = cls(HidDevice(node))
            except HidError as exc:
                last = exc
                continue
            try:
                speaker.exchange(0x00, 0x82, 0x16)  # serial number
                return speaker
            except HidError as exc:
                last = exc
                speaker.close()
        raise HidError("Nommo Chroma found but not answering: %s" % last)

    def close(self):
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def exchange(self, cmd_class, cmd_id, data_size, args=b""):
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
                        return bytes(reply[8:8 + reply[5]])
                    if status == STATUS_FAIL:
                        raise ProtocolError(
                            "device rejected command %02x/%02x"
                            % (cmd_class, cmd_id))
                    if status == STATUS_UNSUPPORTED:
                        raise NotSupported(
                            "command %02x/%02x not supported"
                            % (cmd_class, cmd_id))
                    if status == STATUS_TIMEOUT:
                        last_error = "device timeout"
                        break
                    last_error = "device busy"
        raise ProtocolError("%02x/%02x: %s" % (cmd_class, cmd_id, last_error))

    def _led_command(self, cmd_id, data_size, make_args):
        """Run a lighting command, discovering which LED id the device takes."""
        candidates = (self._led,) if self._led is not None else LED_IDS
        error = None
        for led in candidates:
            try:
                reply = self.exchange(0x0F, cmd_id, data_size, make_args(led))
                self._led = led
                return reply
            except ProtocolError as exc:
                error = exc
        raise error

    # -- info ---------------------------------------------------------------
    def serial(self):
        data = self.exchange(0x00, 0x82, 0x16)
        return "".join(chr(b) for b in data if 0x20 <= b < 0x7F)

    def firmware(self):
        data = self.exchange(0x00, 0x81, 0x02)
        return "%d.%d" % (data[0], data[1])

    # -- sound --------------------------------------------------------------
    def eq_preset(self):
        value = self.exchange(0x08, 0x82, 0x02, bytes([VARSTORE]))[1]
        return EQ_PRESET_NAMES.get(value, "unknown(%d)" % value)

    def set_eq_preset(self, name):
        self.exchange(0x08, 0x02, 0x02, bytes([VARSTORE, EQ_PRESETS[name]]))

    # -- lighting -----------------------------------------------------------
    def brightness(self):
        """Brightness in percent."""
        data = self._led_command(0x84, 0x03, lambda led: bytes([VARSTORE, led]))
        return round(data[2] * 100 / 255)

    def set_brightness(self, percent):
        if not 0 <= percent <= 100:
            raise ValueError("brightness must be 0..100")
        raw = round(percent * 255 / 100)
        self._led_command(0x04, 0x03, lambda led: bytes([VARSTORE, led, raw]))

    def effect(self):
        """Name of the effect the speakers are showing right now."""
        data = self._led_command(0x82, 0x06, lambda led: bytes([VARSTORE, led]))
        return EFFECT_IDS.get(data[2], "custom")

    def _effect(self, data_size, effect_id, tail=b""):
        self._led_command(
            0x02, data_size,
            lambda led: bytes([VARSTORE, led, effect_id]) + bytes(tail))

    def light_off(self):
        self._effect(0x06, 0x00)

    def light_static(self, rgb):
        self._effect(0x09, 0x01, bytes([0, 0, 1]) + bytes(rgb))

    def light_spectrum(self):
        self._effect(0x06, 0x03)

    def light_wave(self, direction=1):
        if direction not in (0, 1, 2):
            raise ValueError("wave direction must be 0, 1 or 2")
        self._effect(0x06, 0x04, bytes([direction, 0x28]))

    def light_breathing(self, rgb1=None, rgb2=None):
        if rgb1 is None:
            self._effect(0x06, 0x02)
        elif rgb2 is None:
            self._effect(0x09, 0x02, bytes([1, 0, 1]) + bytes(rgb1))
        else:
            self._effect(0x0C, 0x02,
                         bytes([2, 0, 2]) + bytes(rgb1) + bytes(rgb2))

    def apply_effect(self, effect, colors=(), direction="left"):
        """Set an effect by name. colors are (r, g, b) tuples."""
        if effect == "off":
            self.light_off()
        elif effect == "static":
            self.light_static(colors[0] if colors else (0, 255, 0))
        elif effect == "breathing":
            self.light_breathing(*colors[:2])
        elif effect == "spectrum":
            self.light_spectrum()
        elif effect == "wave":
            if direction not in WAVE_DIRECTIONS:
                raise ValueError("wave direction must be left or right")
            self.light_wave(WAVE_DIRECTIONS[direction])
        else:
            raise ValueError(
                "effect must be one of: %s" % ", ".join(EFFECTS))

    def snapshot(self):
        def attempt(func):
            try:
                return func()
            except (ProtocolError, HidError):
                return None

        return {
            "firmware": attempt(self.firmware),
            "eq_preset": attempt(self.eq_preset),
            "brightness": attempt(self.brightness),
            "effect": attempt(self.effect),
        }
