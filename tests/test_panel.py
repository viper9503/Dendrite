"""Validation of changes coming from the web UI, and the hub that carries them."""

import unittest

from dendrite import sound
from dendrite.demo import build_demo_hub
from dendrite.devices import nommo as nm
from dendrite.panel import (HeadsetController, SoundController,
                            SpeakersController, parse_changes)


class ParseChanges(unittest.TestCase):
    def test_accepts_valid_headset_changes(self):
        parsed = parse_changes(HeadsetController.SETTINGS, {
            "sidetone": 7, "dnd": True, "eq_preset": "game",
            "eq_bands": [0, 1, 2, 3, 4, 5, 6, -6, -1, 0]})
        self.assertEqual(parsed["sidetone"], 7)
        self.assertIs(parsed["dnd"], True)

    def test_returns_changes_in_the_order_they_must_be_applied(self):
        parsed = parse_changes(HeadsetController.SETTINGS, {
            "eq_bands": [0] * 10, "eq_preset": "music"})
        self.assertEqual(list(parsed), ["eq_preset", "eq_bands"])

    def test_rejects_bad_values(self):
        bad = [
            {"sidetone": 16}, {"sidetone": -1}, {"sidetone": "7"},
            {"sidetone": 7.5}, {"sidetone": True}, {"dnd": 1},
            {"eq_preset": "loud"}, {"eq_bands": [0] * 9},
            {"eq_bands": [0] * 9 + [7]}, {"eq_bands": "flat"},
            {"auto_off_minutes": 0}, {"auto_off_minutes": 20},
            {"auto_off_minutes": True}, {"eq_preset": "custom"},
            {"made_up": 1},
        ]
        for changes in bad:
            with self.subTest(changes), self.assertRaises(ValueError):
                parse_changes(HeadsetController.SETTINGS, changes)

    def test_error_names_the_setting(self):
        with self.assertRaisesRegex(ValueError, "^sidetone: "):
            parse_changes(HeadsetController.SETTINGS, {"sidetone": 99})
        with self.assertRaisesRegex(ValueError, "unknown setting: nope"):
            parse_changes(HeadsetController.SETTINGS, {"nope": 1})

    def test_speaker_colors(self):
        parsed = parse_changes(SpeakersController.SETTINGS,
                               {"colors": ["#FF8800", "00ff00"]})
        self.assertEqual(parsed["colors"], ["#ff8800", "#00ff00"])
        for colors in (["red"], ["#ff8800"] * 3, "#ff8800", [16711680]):
            with self.subTest(colors), self.assertRaises(ValueError):
                parse_changes(SpeakersController.SETTINGS, {"colors": colors})

    def test_sound_gains(self):
        gains = [12, -12, 0.5, 0, 0, 0, 0, 0, 0, 0]
        parsed = parse_changes(SoundController.SETTINGS, {"eq_gains": gains})
        self.assertEqual(parsed["eq_gains"], [float(g) for g in gains])
        with self.assertRaises(ValueError):
            parse_changes(SoundController.SETTINGS,
                          {"eq_gains": [13] + [0] * 9})


class MergedLighting(unittest.TestCase):
    """Partial lighting changes are laid over what the speakers show now."""

    def setUp(self):
        self.merge = SpeakersController()._merged

    def test_new_color_keeps_the_effect(self):
        current = nm.Lighting("static", ((255, 0, 0),))
        merged = self.merge(current, {"colors": ["#0000ff"]})
        self.assertEqual(merged, nm.Lighting("static", ((0, 0, 255),)))

    def test_switching_effect_drops_colors_it_cannot_use(self):
        current = nm.Lighting("breathing", ((255, 0, 0), (0, 0, 255)))
        self.assertEqual(self.merge(current, {"effect": "static"}),
                         nm.Lighting("static", ((255, 0, 0),)))
        self.assertEqual(self.merge(current, {"effect": "spectrum"}),
                         nm.Lighting("spectrum"))

    def test_effect_that_needs_a_color_gets_a_default(self):
        merged = self.merge(nm.Lighting("spectrum"), {"effect": "static"})
        self.assertEqual(len(merged.colors), 1)

    def test_direction(self):
        merged = self.merge(nm.Lighting("wave"), {"direction": "right"})
        self.assertEqual(merged, nm.Lighting("wave", direction="right"))


class Hub(unittest.TestCase):
    def setUp(self):
        self.hub = build_demo_hub()
        self.hub.refresh()

    def test_apply_returns_and_stores_the_new_state(self):
        after = self.hub.apply("headset", {"sidetone": 3})
        self.assertEqual(after["sidetone"], 3)
        self.assertEqual(self.hub.state()["headset"]["sidetone"], 3)

    def test_each_preset_keeps_its_own_curve(self):
        edited = [1] * 10
        after = self.hub.apply("headset", {"eq_bands": edited})
        self.assertEqual(after["eq_preset"], "game")  # edits stay on the preset
        self.hub.apply("headset", {"eq_preset": "movie"})
        after = self.hub.apply("headset", {"eq_preset": "game"})
        self.assertEqual(after["eq_bands"], edited)

    def test_listeners_hear_about_changes(self):
        listener = self.hub.subscribe()
        self.hub.apply("speakers", {"brightness": 10})
        state = listener.get(timeout=1)
        self.assertEqual(state["speakers"]["brightness"], 10)

    def test_no_event_when_nothing_changed(self):
        listener = self.hub.subscribe()
        self.hub.refresh()
        self.assertTrue(listener.empty())

    def test_invalid_change_leaves_state_alone(self):
        before = self.hub.state()["headset"]
        with self.assertRaises(ValueError):
            self.hub.apply("headset", {"sidetone": 99})
        self.assertEqual(self.hub.state()["headset"], before)

    def test_unknown_section(self):
        with self.assertRaises(KeyError):
            self.hub.apply("toaster", {"on": True})

    def test_idle_tracking(self):
        self.assertFalse(self.hub.had_listener)
        self.assertIsNotNone(self.hub.idle_seconds())
        listener = self.hub.subscribe()
        self.assertIsNone(self.hub.idle_seconds())
        self.hub.unsubscribe(listener)
        self.assertTrue(self.hub.had_listener)
        self.assertLess(self.hub.idle_seconds(), 1)


class SoundConfig(unittest.TestCase):
    def test_equalizer_config(self):
        conf = sound.eq_config("some_sink", [3, 0, 0, 0, 0, 0, 0, 0, 0, -2], 2)
        self.assertEqual(conf.count("bq_peaking"), 10)
        # Largest boost (3 dB) plus bass boost (2 dB) is taken off up front.
        self.assertIn('name = preamp label = bq_highshelf '
                      'control = { "Freq" = 0.0 "Q" = 1.0 "Gain" = -5.0 }', conf)
        self.assertIn('target.object = "some_sink"', conf)
        self.assertIn(f'node.name = "{sound.EQ_SINK}"', conf)

    def test_equalizer_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            sound.eq_config("sink", [13] + [0] * 9)
        with self.assertRaises(ValueError):
            sound.eq_config("sink", [0] * 9)
        with self.assertRaises(ValueError):
            sound.eq_config("sink", [0] * 10, bass_boost=13)


if __name__ == "__main__":
    unittest.main()
