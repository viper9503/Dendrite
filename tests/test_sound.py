"""PipeWire config generation and the handling of its service.

Nothing here talks to PipeWire: the config directory is a temporary one and
every external command is replaced by a recorder.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dendrite import config, sound

FLAT = [0] * len(sound.EQ_BAND_HZ)


class Quoting(unittest.TestCase):
    """Names and paths must not be able to add config of their own."""

    def test_quotes_and_backslashes_are_escaped(self):
        conf = sound.eq_config('odd "name" \\ here', FLAT)
        self.assertIn('target.object = "odd \\"name\\" \\\\ here"', conf)

    def test_control_characters_are_refused(self):
        hostile = 'x"\n}\ncontext.exec = [ { path = "/usr/bin/touch" } ]'
        for build in (lambda: sound.eq_config(hostile, FLAT),
                      lambda: sound.surround_config(hostile, __file__),
                      lambda: sound._quote("tab\there")):
            with self.assertRaises(ValueError):
                build()

    def test_hostile_file_name_stays_inside_its_string(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'a" } context.exec = [ ] { x = "b.wav')
            open(path, "w").close()
            conf = sound.surround_config("sink", path)
        self.assertIn('filename = "' + folder.replace("\\", "\\\\") + '/a\\" } context.exec', conf)
        self.assertFalse(any(line.lstrip().startswith("context.exec")
                             for line in conf.splitlines()))

    def test_equalizer_config(self):
        conf = sound.eq_config("some_sink", [3, 0, 0, 0, 0, 0, 0, 0, 0, -2], 2)
        self.assertEqual(conf.count("bq_peaking"), 10)
        # Largest boost (3 dB) plus bass boost (2 dB) is taken off up front.
        self.assertIn('name = preamp label = bq_highshelf '
                      'control = { "Freq" = 0.0 "Q" = 1.0 "Gain" = -5.0 }', conf)
        self.assertIn('target.object = "some_sink"', conf)
        self.assertIn(f'node.name = "{sound.EQ_SINK}"', conf)

    def test_equalizer_rejects_out_of_range(self):
        for gains, bass in (([13] + [0] * 9, 0), ([0] * 9, 0), (FLAT, 13)):
            with self.subTest(gains=gains, bass=bass), self.assertRaises(ValueError):
                sound.eq_config("sink", gains, bass)


class Surround(unittest.TestCase):
    MODEL = "/usr/share/libmysofa/default.sofa"

    def test_built_in_mode_places_eight_speakers_with_the_head_model(self):
        with mock.patch.object(sound, "head_model", return_value=self.MODEL):
            conf = sound.surround_config("phones")
        self.assertEqual(conf.count("type = sofa label = spatializer"), 8)
        self.assertEqual(conf.count(f'filename = "{self.MODEL}"'), 8)
        # Left of the listener is a positive angle: front left 30, side right 270.
        self.assertIn('name = spFL config = { filename = "%s" } '
                      'control = { "Azimuth" = 30.0' % self.MODEL, conf)
        self.assertIn('name = spSR config = { filename = "%s" } '
                      'control = { "Azimuth" = 270.0' % self.MODEL, conf)
        self.assertIn("audio.position = [ FL FR FC LFE RL RR SL SR ]", conf)
        self.assertIn('target.object = "phones"', conf)

    def test_every_speaker_reaches_both_ears_with_headroom(self):
        with mock.patch.object(sound, "head_model", return_value=self.MODEL):
            conf = sound.surround_config("phones")
        for side in "LR":
            self.assertEqual(conf.count(f'input = "mix{side}:In '), 8)
            self.assertIn(f'name = mix{side} control = {{ "Gain 1" = 0.50', conf)

    def test_without_a_head_model_it_says_so(self):
        with mock.patch.object(sound, "head_model", return_value=None):
            with self.assertRaisesRegex(sound.SoundError, "no head model"):
                sound.surround_config("phones")

    def test_a_file_of_your_own_uses_the_convolver(self):
        conf = sound.surround_config("phones", __file__)
        self.assertEqual(conf.count("label = convolver"), 16)
        self.assertNotIn("type = sofa", conf)

    def test_finds_the_head_model_where_libmysofa_puts_it(self):
        with mock.patch("os.path.isfile", side_effect=lambda p: p == sound.HEAD_MODEL_PATHS[1]):
            self.assertEqual(sound.head_model(), sound.HEAD_MODEL_PATHS[1])
        with mock.patch("os.path.isfile", return_value=False):
            self.assertIsNone(sound.head_model())


class Isolated(unittest.TestCase):
    """Base for tests that write configs: everything lands in a temp folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        conf_dir = os.path.join(folder.name, "pipewire", "filter-chain.conf.d")
        for target, name, value in (
                (sound, "CONF_DIR", conf_dir),
                (sound, "EQ_CONF", os.path.join(conf_dir, "dendrite-eq.conf")),
                (sound, "SURROUND_CONF", os.path.join(conf_dir, "dendrite-surround.conf")),
                (config, "PATH", os.path.join(folder.name, "dendrite", "config.json"))):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Every external command ends up here instead of being run.
        self.commands = []
        self.failing = set()  # first words of commands that should fail
        patcher = mock.patch.object(sound, "_run", side_effect=self.record)
        patcher.start()
        self.addCleanup(patcher.stop)

    def record(self, args):
        self.commands.append(" ".join(args))
        if any(word in args for word in self.failing):
            raise sound.SoundError(f"{args[0]} failed")
        return "[]" if args[0] == "pw-dump" else ""

    def systemctl(self):
        return [c.replace("systemctl --user ", "") for c in self.commands
                if c.startswith("systemctl")]


class Service(Isolated):
    SERVICE = sound.SERVICE

    def test_switches_the_service_on_and_back_off(self):
        self.failing = {"is-enabled"}  # the service was off before us
        sound.enable_eq("sink", FLAT)
        self.assertEqual(self.systemctl()[-2:],
                         [f"enable {self.SERVICE}", f"restart {self.SERVICE}"])
        self.failing = set()
        self.commands.clear()
        sound.disable_eq()
        self.assertEqual(self.systemctl(), [f"disable --now {self.SERVICE}"])

    def test_leaves_a_service_alone_that_was_already_on(self):
        sound.enable_eq("sink", FLAT)
        self.assertNotIn(f"enable {self.SERVICE}", self.systemctl())
        self.commands.clear()
        sound.disable_eq()
        self.assertEqual(self.systemctl(), [f"try-restart {self.SERVICE}"])

    def test_stays_on_while_another_filter_of_ours_runs(self):
        self.failing = {"is-enabled"}
        sound.enable_eq("sink", FLAT)
        sound.enable_surround("sink", __file__)
        self.failing = set()
        self.commands.clear()
        sound.disable_eq()
        self.assertEqual(self.systemctl()[-1], f"restart {self.SERVICE}")
        sound.disable_surround()
        self.assertEqual(self.systemctl()[-1], f"disable --now {self.SERVICE}")


class Rollback(Isolated):
    def test_failed_start_leaves_no_config_behind(self):
        self.failing = {"restart"}
        with self.assertRaises(sound.SoundError):
            sound.enable_eq("sink", FLAT)
        self.assertFalse(sound.eq_enabled())

    def test_failed_update_keeps_the_running_config(self):
        sound.enable_eq("sink", FLAT)
        before = Path(sound.EQ_CONF).read_text()
        self.failing = {"restart"}
        with self.assertRaises(sound.SoundError):
            sound.enable_eq("other_sink", [6] + [0] * 9)
        self.assertEqual(Path(sound.EQ_CONF).read_text(), before)

    def test_new_gains_do_not_restart_a_running_filter(self):
        sound.enable_eq("sink", FLAT)
        self.commands.clear()
        with mock.patch.object(sound, "_node_id", return_value=42):
            sound.enable_eq("sink", [3] + [0] * 9, 2)
        self.assertEqual(self.systemctl(), [])
        self.assertTrue(any(c.startswith("pw-cli set-param 42 Props") and
                            '"eq1:Gain" 3.0' in c for c in self.commands))
        self.assertIn('"Gain" = 3.0', Path(sound.EQ_CONF).read_text())

    def test_reads_the_target_back_from_a_config(self):
        sound.enable_eq('speakers "left"', FLAT)
        self.assertEqual(sound._target_of(sound.EQ_CONF), 'speakers "left"')


if __name__ == "__main__":
    unittest.main()
