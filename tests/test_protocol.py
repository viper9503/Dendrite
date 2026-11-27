"""Packet building, checked against bytes captured from Razer Synapse."""

import unittest
from unittest import mock

from dendrite.devices import blackshark as bs
from dendrite.devices import nommo as nm


class BlackSharkPackets(unittest.TestCase):
    def test_get_eq_preset(self):
        report = bs.build_report(0x0E, 0x18, 0x80, b"\x00\x01")
        self.assertEqual(len(report), 64)
        self.assertEqual(report[:11].hex(), "07000e0000000218800001")
        self.assertEqual(report[62], 0x9B)

    def test_set_eq_preset(self):
        report = bs.build_report(0x0F, 0x18, 0x00, bytes([0, 1, 0, 1]))
        self.assertEqual(report[:13].hex(), "07000f00000004180000010001")
        self.assertEqual(report[62], 0x1C)

    def test_set_auto_power_off_900_seconds(self):
        report = bs.build_report(0x00, 0x07, 0x03, bytes([0x03, 0x84]))
        self.assertEqual(report[:11].hex(), "0700000000000207030384")
        self.assertEqual(report[62], 0x81)

    def test_eq_gain_encoding_is_sign_and_magnitude(self):
        raw = bytes.fromhex("000181010202020000020201")
        self.assertEqual([bs._decode_db(b) for b in raw[2:]],
                         [-1, 1, 2, 2, 2, 0, 0, 2, 2, 1])
        self.assertEqual(bytes(bs._encode_db(db) for db in (-6, -1, 0, 6)),
                         bytes([0x86, 0x81, 0x00, 0x06]))

    def test_gain_round_trip(self):
        for db in range(-bs.EQ_DB_MAX, bs.EQ_DB_MAX + 1):
            self.assertEqual(bs._decode_db(bs._encode_db(db)), db)


class FakeDongle:
    """A hidraw device that answers every command the same way."""

    def __init__(self, status):
        self.status = status
        self.request = None
        self.polls = 0
        self.info = None

    def locked(self):
        import contextlib
        return contextlib.nullcontext()

    def set_feature(self, data):
        self.request = bytes(data)

    def get_feature(self, report_id, length):
        self.polls += 1
        reply = bytearray(self.request)
        reply[1] = self.status
        reply[6] = 2
        reply[9:11] = (0xFF, 0xFF) if self.status == bs.STATUS_BUSY else (0x00, 0x50)
        reply[62] = bs.checksum(reply)
        return bytes(reply)


class BlackSharkLink(unittest.TestCase):
    def test_a_headset_that_answers_is_linked(self):
        dongle = FakeDongle(bs.STATUS_OK)
        with mock.patch("time.sleep"):
            self.assertTrue(bs.BlackShark(dongle).linked())
        self.assertEqual(dongle.polls, 1)

    def test_a_dongle_alone_keeps_saying_busy(self):
        dongle = FakeDongle(bs.STATUS_BUSY)
        with mock.patch("time.sleep"):
            self.assertFalse(bs.BlackShark(dongle).linked())
        # The question is given up quickly: a few polls, not the full wait.
        self.assertEqual(dongle.polls, len(bs.LINK_CHECK_DELAYS))
        self.assertLess(len(bs.LINK_CHECK_DELAYS), len(bs.POLL_DELAYS))


class NommoPackets(unittest.TestCase):
    def test_set_eq_preset(self):
        report = nm.build_report(0x04, 0x08, 0x02, 0x02, bytes([1, 0]))
        self.assertEqual(len(report), 90)
        self.assertEqual(report[:10].hex(), "00040000000208020100")
        self.assertEqual(report[88], 0x09)

    def test_set_bass_level(self):
        report = nm.build_report(0x21, 0x08, 0x07, 0x02, bytes([nm.VARSTORE, 92]))
        self.assertEqual(report[:10].hex(), "0021000000020807015c")

    def test_static_effect(self):
        args = bytes([nm.VARSTORE, 0x05]) + nm.Lighting(
            "static", ((0xFF, 0, 0),)).arguments()
        report = nm.build_report(0x3F, 0x0F, 0x02, 0x09, args)
        self.assertEqual(report[:17].hex(), "003f000000090f02010501000001ff0000")


class Events(unittest.TestCase):
    """Reports the devices send by themselves."""

    def test_speaker_knob_report_carries_the_bass_level(self):
        # Captured while the knob was turned: the level read 28 at the time.
        self.assertEqual(nm.parse_event(bytes.fromhex("050f191c") + bytes(12)), {"bass": 28})
        self.assertEqual(nm.parse_event(bytes.fromhex("050f171a") + bytes(12)), {"bass": 26})

    def test_other_speaker_reports_are_not_state(self):
        for report in ("01e90000", "01ea0000", "01000000", "050e191c", "050f", "", "050f19ff"):
            with self.subTest(report):
                self.assertIsNone(nm.parse_event(bytes.fromhex(report)))

    def test_headset_event_reports_are_recognized(self):
        self.assertTrue(bs.is_event(bytes.fromhex("05313d01")))
        for report in ("0600", "0800", "05", ""):
            with self.subTest(report):
                self.assertFalse(bs.is_event(bytes.fromhex(report)))


class NommoLighting(unittest.TestCase):
    # Effect arguments as they follow the LED id on the wire.
    CASES = {
        "off": (nm.Lighting("off"), "00"),
        "static": (nm.Lighting("static", ((255, 85, 0),)), "01000001ff5500"),
        "breathing, random": (nm.Lighting("breathing"), "02"),
        "breathing, one color": (
            nm.Lighting("breathing", ((1, 2, 3),)), "02010001010203"),
        "breathing, two colors": (
            nm.Lighting("breathing", ((0, 229, 200), (191, 90, 242))),
            "0202000200e5c8bf5af2"),
        "spectrum": (nm.Lighting("spectrum"), "03"),
        "wave": (nm.Lighting("wave", direction="right"), "040228"),
    }

    def test_arguments(self):
        for name, (lighting, expected) in self.CASES.items():
            with self.subTest(name):
                self.assertEqual(lighting.arguments().hex(), expected)

    def test_parse_reverses_arguments(self):
        for name, (lighting, _expected) in self.CASES.items():
            with self.subTest(name):
                # The device pads its reply with zeros.
                reply = lighting.arguments() + bytes(10)
                self.assertEqual(nm.Lighting.parse(reply), lighting)

    def test_odd_replies_never_raise(self):
        off = nm.Lighting("off")
        odd = {
            "empty": (b"", off),
            "static without a color": (bytes([1, 0, 0, 0]), off),
            "custom frame": (bytes([8, 0, 0, 0]), off),
            "unknown effect": (bytes([0x77, 1, 2, 3, 4, 5, 6]), off),
            "cut short": (bytes([2, 2]), nm.Lighting("breathing")),
            "more colors than the effect has": (
                bytes([1, 0, 0, 9, 1, 2, 3, 4, 5, 6]),
                nm.Lighting("static", ((1, 2, 3),))),
        }
        for name, (reply, expected) in odd.items():
            with self.subTest(name):
                self.assertEqual(nm.Lighting.parse(reply), expected)

    def test_rejects_wrong_color_count(self):
        with self.assertRaisesRegex(ValueError, "one color"):
            nm.Lighting("static")
        with self.assertRaisesRegex(ValueError, "no colors"):
            nm.Lighting("spectrum", ((1, 2, 3),))
        with self.assertRaisesRegex(ValueError, "up to 2"):
            nm.Lighting("breathing", ((1, 2, 3),) * 3)

    def test_rejects_unknown_effect_and_direction(self):
        with self.assertRaises(ValueError):
            nm.Lighting("disco")
        with self.assertRaises(ValueError):
            nm.Lighting("wave", direction="up")

    def test_color_text(self):
        self.assertEqual(nm.parse_color("#FF8800"), (255, 136, 0))
        self.assertEqual(nm.parse_color("ff8800"), (255, 136, 0))
        self.assertEqual(nm.format_color((255, 136, 0)), "#ff8800")
        for bad in ("", "#fff", "gggggg", "#ff88001", "-f-f-f", "+1+2+3", "##ff8800"):
            with self.subTest(bad), self.assertRaises(ValueError):
                nm.parse_color(bad)


if __name__ == "__main__":
    unittest.main()
