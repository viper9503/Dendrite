"""Razer BlackShark V3 X HyperSpeed (dongle 1532:057D, wired 1532:057C).

Protocol taken from Synapse 4's own device module (rzDevice25ValkyrieT3) and
cross-checked against openrazer PR #2899.

64-byte feature report, report id 0x07:
  [0]  report id 0x07       [6]  argument count
  [1]  status (0 request)   [7]  command class
  [2]  transaction id       [8]  command id (GET = SET | 0x80)
  [9..] arguments           [62] XOR of bytes 3..60
"""

import random
import time

from ..hidraw import DeviceNotFound, HidDevice, HidError, enumerate_devices

PID_DONGLE = 0x057D
PID_WIRED = 0x057C
REPORT_ID = 0x07
REPORT_LEN = 64

CLASS_INFO = 0x00
CLASS_POWER = 0x07
CLASS_AUDIO = 0x18

EQ_PRESETS = {"default": 0, "game": 1, "music": 2, "movie": 3, "custom": 31}
EQ_PRESET_NAMES = {v: k for k, v in EQ_PRESETS.items()}
EQ_BAND_HZ = (31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_DB_MAX = 6
SIDETONE_MAX = 15

STATUS_NEW, STATUS_BUSY, STATUS_OK, STATUS_FAIL, STATUS_TIMEOUT, \
    STATUS_UNSUPPORTED = range(6)


class ProtocolError(HidError):
    pass


class NotSupported(ProtocolError):
    pass


class NotLinked(ProtocolError):
    pass


POLL_DELAYS = (0.02, 0.03, 0.04, 0.04, 0.05, 0.05, 0.06, 0.06)


def checksum(report):
    crc = 0
    for byte in report[3:61]:
        crc ^= byte
    return crc


def build_report(transaction_id, cmd_class, cmd_id, args=b""):
    report = bytearray(REPORT_LEN)
    report[0] = REPORT_ID
    report[2] = transaction_id & 0xFF
    report[6] = len(args)
    report[7] = cmd_class
    report[8] = cmd_id
    report[9:9 + len(args)] = bytes(args)
    report[62] = checksum(report)
    return bytes(report)


def _encode_db(value):
    return (0x80 | -value) if value < 0 else value


def _decode_db(raw):
    return -(raw & 0x7F) if raw & 0x80 else raw


class BlackShark:
    SETTLE = 0.25  # a setting takes up to ~200 ms to commit

    def __init__(self, device):
        self.dev = device
        self._tid = random.randrange(1, 255)

    @classmethod
    def open(cls):
        nodes = enumerate_devices(pids=(PID_DONGLE, PID_WIRED))
        if not nodes:
            raise DeviceNotFound("BlackShark V3 X dongle/headset not found")
        # The control collection lives on USB interface 0. With the headset
        # on its USB cable the dongle is unlinked, so prefer the cable.
        nodes.sort(key=lambda n: (n.interface != 0, n.pid != PID_WIRED, n.path))
        return cls(HidDevice(nodes[0]))

    def close(self):
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def exchange(self, cmd_class, cmd_id, args=b"", min_args=0):
        """Send a command, return the reply's argument bytes."""
        last_error = "no reply"
        with self.dev.locked():
            for _attempt in range(4):
                self._tid = (self._tid + 1) & 0xFF
                request = build_report(self._tid, cmd_class, cmd_id, args)
                self.dev.set_feature(request)
                busy = False
                for delay in POLL_DELAYS:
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
                            "device rejected command %02x/%02x"
                            % (cmd_class, cmd_id))
                    if status == STATUS_UNSUPPORTED:
                        raise NotSupported(
                            "command %02x/%02x not supported"
                            % (cmd_class, cmd_id))
                    if status == STATUS_TIMEOUT:
                        last_error = "device timeout (headset off?)"
                        break
                    last_error = "command not processed"
                if busy:
                    # The dongle stays "busy" (with 0xFF placeholders) for as
                    # long as it has no headset to relay the command to.
                    raise NotLinked("headset is off or not linked")
        raise ProtocolError("%02x/%02x: %s" % (cmd_class, cmd_id, last_error))

    def _set(self, cmd_class, cmd_id, args):
        self.exchange(cmd_class, cmd_id, args)
        time.sleep(self.SETTLE)

    # -- info ---------------------------------------------------------------
    def serial(self):
        data = self.exchange(CLASS_INFO, 0x82, b"\x00\x00", 1)
        return "".join(chr(b) for b in data if 0x20 <= b < 0x7F)

    def firmware(self):
        data = self.exchange(CLASS_INFO, 0x87, b"\x00\x00", 3)
        return "%d.%d.%d" % (data[0], data[1], data[2])

    # -- power --------------------------------------------------------------
    def battery(self):
        """Battery percent, or None while the headset is off/unlinked."""
        try:
            data = self.exchange(CLASS_POWER, 0x80, b"\x00\x00", 2)
        except NotLinked:
            return None
        return data[1] if data[1] <= 100 else None

    def charging(self):
        data = self.exchange(CLASS_POWER, 0x84, b"\x00\x00", 2)
        return data[1] == 1

    def auto_off_enabled(self):
        return self.exchange(CLASS_POWER, 0x88, b"\x00\x00", 2)[1] == 1

    def set_auto_off_enabled(self, enabled):
        self._set(CLASS_POWER, 0x08, bytes([0, 1 if enabled else 0]))

    def auto_off_seconds(self):
        data = self.exchange(CLASS_POWER, 0x83, b"\x00\x00", 2)
        seconds = (data[0] << 8) | data[1]
        if seconds == 0xFFFF:
            raise ProtocolError("headset not linked")
        return seconds

    def set_auto_off_seconds(self, seconds):
        if not 60 <= seconds < 0xFFFF:
            raise ValueError("auto power-off must be 60..65534 seconds")
        self._set(CLASS_POWER, 0x03, bytes([seconds >> 8, seconds & 0xFF]))

    # -- audio --------------------------------------------------------------
    def eq_preset(self):
        value = self.exchange(CLASS_AUDIO, 0x80, b"\x00\x01", 4)[3]
        return EQ_PRESET_NAMES.get(value, "unknown(%d)" % value)

    def set_eq_preset(self, name):
        self._set(CLASS_AUDIO, 0x00, bytes([0, 1, 0, EQ_PRESETS[name]]))

    def eq_bands(self):
        data = self.exchange(CLASS_AUDIO, 0x81, b"\x00\x01", 12)
        return [_decode_db(b) for b in data[2:12]]

    def set_eq_bands(self, bands):
        """Write a custom curve: 10 integer dB values, -6..+6.

        The device stores one curve per preset and a band write lands on
        whichever preset is active, so switch to the custom slot first and
        never write while a factory preset is selected.
        """
        bands = [int(b) for b in bands]
        if len(bands) != 10 or any(abs(b) > EQ_DB_MAX for b in bands):
            raise ValueError("need 10 band values within -6..+6 dB")
        if self.eq_preset() != "custom":
            self.set_eq_preset("custom")
            if self.eq_preset() != "custom":
                raise ProtocolError("headset did not switch to the custom EQ")
        self._set(CLASS_AUDIO, 0x01,
                  bytes([0, 1] + [_encode_db(b) for b in bands]))

    def sidetone_enabled(self):
        return self.exchange(CLASS_AUDIO, 0x84, b"\x00\x03\x00", 3)[2] == 1

    def set_sidetone_enabled(self, enabled):
        self._set(CLASS_AUDIO, 0x04, bytes([0, 3, 1 if enabled else 0]))

    def sidetone(self):
        level = self.exchange(CLASS_AUDIO, 0x83, b"\x00\x03\x00", 3)[2]
        if level > SIDETONE_MAX:
            raise ProtocolError("headset not linked")
        return level

    def set_sidetone(self, level):
        if not 0 <= level <= SIDETONE_MAX:
            raise ValueError("sidetone must be 0..15")
        self._set(CLASS_AUDIO, 0x03, bytes([0, 3, level]))

    def mic_muted(self):
        return self.exchange(CLASS_AUDIO, 0x84, b"\x00\x02\x00", 3)[2] == 1

    def mic_noise_reduction(self):
        return self.exchange(CLASS_AUDIO, 0x8F, b"\x00\x00", 2)[1] == 1

    def set_mic_noise_reduction(self, enabled):
        self._set(CLASS_AUDIO, 0x0F, bytes([0, 1 if enabled else 0]))

    def dnd(self):
        return self.exchange(CLASS_AUDIO, 0x85, b"\x00\x00", 2)[1] == 1

    def set_dnd(self, enabled):
        self._set(CLASS_AUDIO, 0x05, bytes([0, 1 if enabled else 0]))

    def snapshot(self):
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
                ("sidetone_enabled", self.sidetone_enabled),
                ("sidetone", self.sidetone),
                ("mic_muted", self.mic_muted),
                ("mic_noise_reduction", self.mic_noise_reduction),
                ("dnd", self.dnd),
                ("auto_off_enabled", self.auto_off_enabled),
                ("auto_off_seconds", self.auto_off_seconds)):
            state[key] = attempt(func)
        return state
