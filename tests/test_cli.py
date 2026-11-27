"""Command line behavior that does not need a device."""

import contextlib
import io
import unittest
from unittest import mock

from dendrite import cli


def run(*argv):
    """Run the CLI, returning (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class FakeSound:
    """Stands in for panel.SoundController."""

    def __init__(self):
        self.applied = []
        self.state = {
            "present": True,
            "sinks": [{"value": "spk", "label": "Speakers"}],
            "eq_enabled": False, "eq_sink": "spk",
            "eq_gains": [0.0] * 10, "eq_bass": 0.0,
            "surround_enabled": False, "surround_sink": "spk", "surround_hrir": "",
        }

    def read(self):
        return dict(self.state)

    def apply(self, changes):
        self.applied.append(changes)
        self.state.update(changes)


class Sound(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSound()
        patcher = mock.patch("dendrite.panel.SoundController", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_value_reports_and_changes_nothing(self):
        for action in ("eq", "surround"):
            with self.subTest(action):
                code, out, _err = run("sound", action)
                self.assertEqual((code, out.strip()), (0, "off"))
        self.assertEqual(self.fake.applied, [])

    def test_gains_turn_the_equalizer_on(self):
        code, out, _err = run("sound", "eq", "4", "3", "1", "0", "0", "0", "0", "1", "2", "3", "--bass", "3")
        self.assertEqual(code, 0)
        self.assertEqual(self.fake.applied, [{
            "eq_gains": [4.0, 3.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0],
            "eq_bass": 3.0, "eq_enabled": True}])
        self.assertIn("on, playing through Speakers", out)
        self.assertIn("31:+4", out)
        self.assertIn("bass:+3", out)

    def test_on_and_off(self):
        run("sound", "surround", "on")
        run("sound", "surround", "off")
        run("sound", "eq", "on")
        self.assertEqual(self.fake.applied, [{"surround_enabled": True},
                                             {"surround_enabled": False},
                                             {"eq_enabled": True}])

    def test_surround_reports_which_head_model_it_uses(self):
        _code, out, _err = run("sound", "surround", "builtin")
        self.assertEqual(self.fake.applied, [{"surround_hrir": "", "surround_enabled": True}])
        self.assertIn("built-in head model", out)
        _code, out, _err = run("sound", "surround", "/music/room.wav")
        self.assertEqual(self.fake.applied[-1],
                         {"surround_hrir": "/music/room.wav", "surround_enabled": True})
        self.assertIn("/music/room.wav", out)

    def test_follow_the_headset(self):
        self.fake.state["follow_headset"] = False
        code, out, _err = run("sound", "follow")
        self.assertEqual((code, out.strip(), self.fake.applied), (0, "off", []))
        code, out, _err = run("sound", "follow", "on")
        self.assertEqual(self.fake.applied, [{"follow_headset": True}])
        self.assertIn("Speakers while the headset is on", out)
        code, _out, err = run("sound", "follow", "maybe")
        self.assertEqual(code, 1)

    def test_wrong_number_of_gains(self):
        code, _out, err = run("sound", "eq", "1", "2")
        self.assertEqual(code, 1)
        self.assertIn("10 band gains", err)
        self.assertEqual(self.fake.applied, [])


class Parser(unittest.TestCase):
    def test_every_documented_command_parses(self):
        parser = cli.build_parser()
        for line in ("status", "gui --demo --tab", "serve --port 4000",
                     "headset", "headset eq game", "headset eq-bands reset",
                     "headset sidetone 8", "headset noise-cancellation on",
                     "headset mute-prompt off", "headset auto-off 30", "headset dnd on",
                     "speakers", "speakers eq music", "speakers bass 70",
                     "speakers brightness 60",
                     "speakers light breathing ff0000 0000ff", "speakers light wave right",
                     "sound sinks", "sound eq off", "sound surround on",
                     "sound surround builtin", "sound surround x.wav --sink nommo",
                     "sound follow on", "tray --autostart on",
                     "raw headset 18 80 00 01"):
            with self.subTest(line):
                self.assertTrue(callable(parser.parse_args(line.split()).func))


if __name__ == "__main__":
    unittest.main()
