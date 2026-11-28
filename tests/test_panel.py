"""Validation of changes coming from the web UI, and the hub that carries them."""

import time
import unittest
from unittest import mock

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
            {"auto_off_minutes": 0}, {"auto_off_minutes": 4},
            {"auto_off_minutes": 15.0}, {"auto_off_minutes": True},
            {"eq_preset": "custom"}, {"eq_preset": 1},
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

    def test_speaker_bass(self):
        self.assertEqual(parse_changes(SpeakersController.SETTINGS, {"bass": 37}), {"bass": 37})
        for level in (-1, 101, 50.5, "50"):
            with self.subTest(level), self.assertRaises(ValueError):
                parse_changes(SpeakersController.SETTINGS, {"bass": level})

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

class HubFailures(unittest.TestCase):
    class Flaky:
        """A controller whose device goes away when it is written to."""

        def __init__(self):
            self.online = True
            self.broken_read = False

        def describe(self):
            return {}

        def read(self):
            if self.broken_read:
                raise RuntimeError("unexpected reply")
            return {"present": True, "online": self.online}

        def apply(self, changes):
            self.online = False
            raise ValueError("device went away")

    def setUp(self):
        from dendrite.hub import Hub
        self.flaky = self.Flaky()
        self.steady = build_demo_hub()._controllers["speakers"]
        self.hub = Hub({"flaky": self.flaky, "steady": self.steady})
        self.hub.refresh()

    def test_a_failed_change_still_shows_what_the_device_says_now(self):
        listener = self.hub.subscribe()
        with self.assertRaises(ValueError):
            self.hub.apply("flaky", {"anything": 1})
        self.assertFalse(self.hub.state()["flaky"]["online"])
        self.assertFalse(listener.get(timeout=1)["flaky"]["online"])

    def test_a_section_that_cannot_be_read_does_not_stop_the_others(self):
        self.flaky.broken_read = True
        self.steady._state["brightness"] = 5
        self.hub.refresh()
        state = self.hub.state()
        self.assertEqual(state["flaky"]["problem"], "unexpected reply")
        self.assertFalse(state["flaky"]["online"])
        self.assertEqual(state["steady"]["brightness"], 5)



class Poking(unittest.TestCase):
    """Asking a device whether it is there, without reading everything."""

    def setUp(self):
        from dendrite.hub import Hub
        # Only what a plain device has: one that announces nothing by itself.
        self.device = mock.Mock(spec=["read", "alive"])
        self.device.read.side_effect = lambda: {"present": True, "online": self.on}
        self.device.alive.side_effect = lambda: self.on
        self.on = True
        self.hub = Hub({"headset": self.device})
        self.hub.refresh()
        self.device.read.reset_mock()

    def test_reads_in_full_only_when_presence_changed(self):
        self.hub.poke("headset")
        self.device.read.assert_not_called()         # still there
        self.on = False
        self.hub.poke("headset")
        self.assertEqual(self.device.read.call_count, 1)   # gone: read once
        self.assertFalse(self.hub.state()["headset"]["online"])
        self.hub.poke("headset")
        self.assertEqual(self.device.read.call_count, 1)   # still gone
        self.on = True
        self.hub.poke("headset")
        self.assertTrue(self.hub.state()["headset"]["online"])

    def test_a_device_that_cannot_answer_counts_as_gone(self):
        self.device.alive.side_effect = OSError("unplugged")
        self.on = False
        self.hub.poke("headset")
        self.assertFalse(self.hub.state()["headset"]["online"])

    def test_companions_start_and_stop_with_the_hub(self):
        companion = mock.Mock()
        self.hub.attach(companion)
        self.hub.start()
        companion.start.assert_called_once_with(self.hub)
        self.hub.stop()
        companion.stop.assert_called_once_with()


class Following(unittest.TestCase):
    """How each section is kept up to date, depending on who is looking at what.

    In the simulated devices, as in the real ones, the speakers announce
    their knob and the headset has values that are checked quickly.
    """

    def setUp(self):
        self.hub = build_demo_hub()
        self.hub.refresh()
        # Same behavior, on a clock fast enough for a test.
        self.hub.FULL_SECONDS = 0.4
        self.hub.RETRY_SECONDS = 0.1
        self.headset = self.hub._controllers["headset"]
        self.speakers = self.hub._controllers["speakers"]
        self.headset.WATCH_SECONDS = 0.05
        self.hub.start()
        self.addCleanup(self.hub.stop)

    def drained(self, listener):
        time.sleep(0.1)
        while not listener.empty():
            listener.get_nowait()
        return listener

    def test_nothing_is_read_while_nobody_is_watching(self):
        before = (dict(self.headset.reads), dict(self.speakers.reads))
        time.sleep(0.3)
        self.assertEqual((self.headset.reads, self.speakers.reads), before)

    def test_only_the_page_on_screen_is_checked_quickly(self):
        self.hub.subscribe("headset")
        time.sleep(0.3)
        self.assertGreater(self.headset.reads["quick"], 3)
        # ... while everything is still read in full now and then.
        self.assertGreaterEqual(self.speakers.reads["full"], 2)

    def test_a_hidden_page_gets_no_quick_checks(self):
        self.hub.subscribe(None)
        time.sleep(0.3)
        self.assertEqual(self.headset.reads["quick"], 0)
        self.assertGreaterEqual(self.headset.reads["full"], 2)

    def test_changing_page_moves_the_quick_checks(self):
        first = self.hub.subscribe("headset")
        time.sleep(0.15)
        self.hub.unsubscribe(first)
        self.hub.subscribe("speakers")
        time.sleep(0.1)
        then = self.headset.reads["quick"]
        time.sleep(0.3)
        self.assertEqual(self.headset.reads["quick"], then)

    def test_a_device_that_is_off_is_asked_in_full_not_quickly(self):
        self.headset._state["online"] = False
        self.hub.subscribe("headset")
        time.sleep(0.45)
        self.assertEqual(self.headset.reads["quick"], 0)
        # Asked again sooner than the usual pace, to notice it coming back.
        self.assertGreaterEqual(self.headset.reads["full"], 4)

    def test_an_unknown_page_name_counts_as_none(self):
        self.hub.subscribe("toaster")
        time.sleep(0.2)
        self.assertEqual(self.headset.reads["quick"], 0)

    def test_a_knob_turn_arrives_at_once_without_asking(self):
        listener = self.drained(self.hub.subscribe("speakers"))
        asked = dict(self.speakers.reads)
        turned = time.monotonic()
        self.speakers.announce(bass=11)
        state = listener.get(timeout=0.3)
        self.assertEqual(state["speakers"]["bass"], 11)
        self.assertLess(time.monotonic() - turned, 0.1)
        self.assertEqual(self.speakers.reads, asked)

    def test_it_arrives_whichever_page_is_on_screen(self):
        listener = self.drained(self.hub.subscribe("headset"))
        self.speakers.announce(bass=77)
        self.assertEqual(listener.get(timeout=0.3)["speakers"]["bass"], 77)

    def test_a_bare_announcement_has_the_section_read_again(self):
        listener = self.drained(self.hub.subscribe(None))
        full_reads = self.headset.reads["full"]
        self.headset._state["mic_muted"] = True  # the button, behind our back
        self.headset.announce()
        state = listener.get(timeout=0.3)
        self.assertTrue(state["headset"]["mic_muted"])
        self.assertEqual(self.headset.reads["full"], full_reads + 1)

    def test_a_burst_of_bare_announcements_is_one_read(self):
        self.drained(self.hub.subscribe(None))
        full_reads = self.headset.reads["full"]
        for _ in range(20):
            self.headset.announce()
        time.sleep(0.15)
        self.assertLessEqual(self.headset.reads["full"] - full_reads, 3)

    def test_the_tray_alone_gets_a_slow_pace(self):
        self.hub.BACKGROUND_SECONDS = 0.3
        self.hub.subscribe(background=True)
        time.sleep(0.5)
        # One read on arrival, then one per (shortened) minute, never the quick kind.
        self.assertLessEqual(self.headset.reads["full"], 4)
        self.assertEqual(self.headset.reads["quick"], 0)

    def test_an_open_panel_restores_the_usual_pace(self):
        self.hub.BACKGROUND_SECONDS = 30
        self.hub.subscribe(background=True)
        time.sleep(0.1)
        before = self.headset.reads["full"]
        self.hub.subscribe("headset")
        time.sleep(0.1)
        self.assertGreater(self.headset.reads["full"], before)  # read at once on opening
        time.sleep(0.5)
        self.assertGreaterEqual(self.headset.reads["full"], before + 2)

    def test_the_tray_does_not_count_as_someone_viewing_the_panel(self):
        self.hub.subscribe(background=True)
        self.assertIsNotNone(self.hub.idle_seconds())

    def test_announcements_reach_the_tray_too(self):
        tray = self.drained(self.hub.subscribe(background=True))
        self.headset._state["battery"] = 19
        self.headset.announce()
        self.assertEqual(tray.get(timeout=0.3)["headset"]["battery"], 19)

    def test_announcements_are_ignored_while_nobody_is_watching(self):
        before = dict(self.speakers.reads)
        self.speakers.announce(bass=5)
        self.headset.announce()
        time.sleep(0.2)
        self.assertEqual(self.speakers.reads, before)
        self.assertNotEqual(self.hub.state()["speakers"]["bass"], 5)


class Announcements(unittest.TestCase):
    """Listening to a device's own reports (panel.announcements)."""

    class FakeDevice:
        """Hands out canned input reports, then stops the listener."""

        def __init__(self, bursts, stop):
            self.bursts = [list(burst) for burst in bursts]
            self.stop = stop

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read_report(self, timeout):
            if not self.bursts:
                self.stop.set()
                return None
            if self.bursts[0]:
                return self.bursts[0].pop(0)
            if timeout:  # the burst is over; the next blocking read starts a new one
                self.bursts.pop(0)
                return self.read_report(timeout)
            return None

    def listen(self, bursts, parse):
        import threading

        from dendrite import panel
        stop = threading.Event()
        device = self.FakeDevice(bursts, stop)
        with mock.patch.object(panel, "HidDevice", return_value=device):
            return list(panel.announcements(lambda: "node", parse, stop))

    def test_a_burst_from_a_turning_knob_is_reduced_to_where_it_ended(self):
        knob = lambda level: bytes([0x05, 0x0F, 0x19, level])  # noqa: E731
        volume_key = bytes([0x01, 0xE9, 0x00])
        changes = self.listen(
            [[knob(28), volume_key, knob(30), knob(34)], [knob(36)]], nm.parse_event)
        self.assertEqual(changes, [{"bass": 34}, {"bass": 36}])

    def test_reports_that_are_not_about_state_are_passed_over(self):
        self.assertEqual(self.listen([[bytes([0x01, 0xEA, 0x00])]], nm.parse_event), [])

    def test_keeps_trying_while_the_device_is_missing(self):
        import threading

        from dendrite import panel
        from dendrite.hidraw import DeviceNotFound
        stop = threading.Event()
        attempts = []

        def missing():
            attempts.append(1)
            if len(attempts) == 3:
                stop.set()
            raise DeviceNotFound("not plugged in")

        with mock.patch.object(panel, "RECONNECT_SECONDS", 0.01):
            self.assertEqual(list(panel.announcements(missing, nm.parse_event, stop)), [])
        self.assertEqual(len(attempts), 3)


class SoundSettings(unittest.TestCase):
    """SoundController.apply, with PipeWire replaced by recorders."""

    SINKS = [("speakers_sink", "Nommo Chroma"), ("phones_sink", "BlackShark V3 X")]

    def setUp(self):
        import tempfile
        from dendrite import config
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.on = set()
        self.calls = []
        self.default = "speakers_sink"

        def switch(name, enabled):
            def run(*args):
                self.calls.append((name, *args))
                (self.on.add if enabled else self.on.discard)(name.split("_")[1])
            return run

        def set_default(name):
            self.calls.append(("set_default", name))
            self.default = name

        replacements = {
            "list_sinks": lambda: list(self.SINKS),
            "eq_enabled": lambda: "eq" in self.on,
            "surround_enabled": lambda: "surround" in self.on,
            "enable_eq": switch("enable_eq", True),
            "disable_eq": switch("disable_eq", False),
            "enable_surround": switch("enable_surround", True),
            "disable_surround": switch("disable_surround", False),
            "default_sink": lambda: self.default,
            "set_default_sink": set_default,
        }
        for name, replacement in replacements.items():
            patcher = mock.patch.object(sound, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(config, "PATH", f"{self.folder}/config.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = config
        self.controller = SoundController()

    def test_outputs_default_to_the_device_they_suit(self):
        state = self.controller.read()
        self.assertEqual(state["eq_sink"], "speakers_sink")
        self.assertEqual(state["surround_sink"], "phones_sink")

    def test_turning_the_equalizer_on_routes_sound_through_it(self):
        self.controller.apply({"eq_enabled": True, "eq_gains": [3] + [0] * 9})
        self.assertIn(("enable_eq", "speakers_sink", [3.0] + [0.0] * 9, 0.0), self.calls)
        self.assertEqual(self.default, sound.EQ_SINK)
        self.controller.apply({"eq_enabled": False})
        self.assertEqual(self.default, "speakers_sink")

    def test_switching_off_hands_the_default_back_to_what_had_it(self):
        # Speakers are the default; surround feeds the headphones.
        with mock.patch.object(sound, "head_model", return_value="/x/default.sofa"):
            self.controller.apply({"surround_enabled": True})
        self.assertEqual(self.default, sound.SURROUND_SINK)
        self.controller.apply({"surround_enabled": False})
        self.assertEqual(self.default, "speakers_sink")
        self.assertNotIn("sound", self.config.load())

    def test_falls_back_to_its_own_device_if_the_old_default_is_gone(self):
        self.default = "unplugged_sink"
        with mock.patch.object(sound, "head_model", return_value="/x/default.sofa"):
            self.controller.apply({"surround_enabled": True})
        self.controller.apply({"surround_enabled": False})
        self.assertEqual(self.default, "phones_sink")

    def test_leaves_the_default_alone_if_it_was_moved_elsewhere(self):
        self.controller.apply({"eq_enabled": True})
        self.default = "phones_sink"  # the user picked another output meanwhile
        self.controller.apply({"eq_enabled": False})
        self.assertEqual(self.default, "phones_sink")

    def test_only_outputs_that_exist_are_accepted(self):
        for key in ("eq_sink", "surround_sink"):
            with self.subTest(key), self.assertRaisesRegex(ValueError, "no such output"):
                self.controller.apply({key: 'x"\n} context.exec = [ ]'})
        self.assertEqual(self.calls, [])

    def test_following_the_headset_is_a_remembered_switch(self):
        self.assertIs(self.controller.read()["follow_headset"], False)
        self.controller.apply({"follow_headset": True})
        self.assertIs(self.controller.read()["follow_headset"], True)
        self.assertEqual(self.calls, [])  # the switch alone moves nothing
        with self.assertRaises(ValueError):
            self.controller.apply({"follow_headset": "yes"})

    def test_only_what_was_chosen_is_remembered(self):
        self.controller.apply({"eq_bass": 4})
        self.assertEqual(self.config.load()["sound"], {"eq_bass": 4.0})

    def test_a_refused_change_is_not_remembered(self):
        with mock.patch.object(sound, "enable_eq", side_effect=sound.SoundError("no")):
            with self.assertRaises(sound.SoundError):
                self.controller.apply({"eq_enabled": True, "eq_bass": 9})
        self.assertNotIn("sound", self.config.load())

    def test_equalizer_edits_do_not_depend_on_the_surround_file(self):
        self.on.add("surround")  # switched on elsewhere, file no longer there
        self.controller.apply({"eq_bass": 2})
        self.assertEqual(self.config.load()["sound"]["eq_bass"], 2.0)

    def test_surround_is_a_plain_switch_with_the_built_in_head_model(self):
        with mock.patch.object(sound, "head_model", return_value="/somewhere/default.sofa"):
            self.controller.apply({"surround_enabled": True})
        self.assertIn(("enable_surround", "phones_sink", None), self.calls)
        self.assertEqual(self.default, sound.SURROUND_SINK)

    def test_surround_without_any_head_model_asks_for_a_file(self):
        with mock.patch.object(sound, "head_model", return_value=None):
            with self.assertRaisesRegex(ValueError, "no built-in head model"):
                self.controller.apply({"surround_enabled": True})
        self.assertEqual(self.calls, [])

    def test_a_file_of_your_own_must_exist(self):
        with self.assertRaisesRegex(ValueError, "no such file"):
            self.controller.apply({"surround_enabled": True,
                                   "surround_hrir": f"{self.folder}/missing.wav"})
        self.assertEqual(self.calls, [])

    def test_a_file_of_your_own_replaces_the_built_in_model(self):
        own = f"{self.folder}/room.wav"
        with open(own, "wb") as fh:
            fh.write(b"not a wav the wave module reads")
        self.controller.apply({"surround_enabled": True, "surround_hrir": own})
        self.assertIn(("enable_surround", "phones_sink", own), self.calls)

    def test_a_filter_that_never_appears_is_taken_out_again(self):
        def never(name):
            raise sound.SoundError("no such sink")

        with mock.patch.object(sound, "set_default_sink", never):
            with self.assertRaisesRegex(sound.SoundError, "could not start"):
                self.controller.apply({"eq_enabled": True})
        self.assertNotIn("eq", self.on)


if __name__ == "__main__":
    unittest.main()
