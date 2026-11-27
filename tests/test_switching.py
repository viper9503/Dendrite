"""Sound following the headset (dendrite.switching)."""

import unittest
from unittest import mock

from dendrite import sound
from dendrite.switching import OutputSwitcher, headset_on, output_for

SOUND = {"present": True, "follow_headset": True,
         "eq_enabled": False, "eq_sink": "speakers",
         "surround_enabled": False, "surround_sink": "phones"}
ON = {"present": True, "online": True, "battery": 80}
OFF = {"present": True, "online": False, "battery": None}


def state(headset, **sound_changes):
    return {"headset": headset, "sound": {**SOUND, **sound_changes}}


class Routing(unittest.TestCase):
    def test_headset_state(self):
        self.assertTrue(headset_on(state(ON)))
        self.assertFalse(headset_on(state(OFF)))
        self.assertFalse(headset_on(state({"present": False})))
        self.assertFalse(headset_on({}))

    def test_plain_outputs(self):
        self.assertEqual(output_for(SOUND, True), "phones")
        self.assertEqual(output_for(SOUND, False), "speakers")

    def test_goes_through_a_filter_that_is_on(self):
        self.assertEqual(output_for({**SOUND, "surround_enabled": True}, True), sound.SURROUND_SINK)
        self.assertEqual(output_for({**SOUND, "eq_enabled": True}, False), sound.EQ_SINK)
        # ... each for its own device only
        self.assertEqual(output_for({**SOUND, "eq_enabled": True}, True), "phones")


class Switching(unittest.TestCase):
    def setUp(self):
        self.default = "speakers"
        self.moves = []

        def move(sink, wait=0):
            self.moves.append(sink)
            self.default = sink

        for name, replacement in (("default_sink", lambda: self.default),
                                  ("set_default_sink", move)):
            patcher = mock.patch.object(sound, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.switcher = OutputSwitcher()

    def test_follows_the_headset_on_and_off(self):
        self.switcher.react(state(OFF))
        self.switcher.react(state(ON))
        self.switcher.react(state(OFF))
        self.assertEqual(self.moves, ["phones", "speakers"])

    def test_acts_on_the_change_only(self):
        self.switcher.react(state(ON))
        self.default = "tv"  # picked by hand afterwards
        self.switcher.react(state(ON))
        self.switcher.react(state({**ON, "battery": 79}))
        self.assertEqual(self.default, "tv")
        self.switcher.react(state(OFF))
        self.assertEqual(self.default, "speakers")

    def test_does_nothing_when_switched_off(self):
        self.switcher.react(state(ON, follow_headset=False))
        self.assertEqual(self.moves, [])

    def test_switching_it_on_applies_at_once(self):
        self.switcher.react(state(ON, follow_headset=False))
        self.switcher.react(state(ON))
        self.assertEqual(self.moves, ["phones"])

    def test_switching_it_off_and_on_again_applies_again(self):
        self.switcher.react(state(ON))
        self.default = "tv"
        self.switcher.react(state(ON, follow_headset=False))
        self.switcher.react(state(ON))
        self.assertEqual(self.default, "phones")

    def test_no_move_when_already_there(self):
        self.default = "phones"
        self.switcher.react(state(ON))
        self.assertEqual(self.moves, [])

    def test_a_failure_to_switch_is_not_fatal(self):
        def refuse(sink, wait=0):
            raise sound.SoundError("no such sink")

        with mock.patch.object(sound, "set_default_sink", refuse), \
                mock.patch("sys.stderr"):
            self.switcher.react(state(ON))  # must not raise

    def test_without_pipewire_nothing_is_attempted(self):
        self.switcher.react({"headset": ON, "sound": {"present": False, "follow_headset": True}})
        self.assertEqual(self.moves, [])


class Running(unittest.TestCase):
    """The switcher as the hub's companion, on simulated devices."""

    def test_follows_a_headset_being_switched_off_and_on(self):
        import time

        from dendrite import switching
        from dendrite.demo import build_demo_hub
        moves = []
        hub = build_demo_hub()
        hub.refresh()
        hub._controllers["sound"]._state["follow_headset"] = True
        hub.refresh()
        hub.attach(OutputSwitcher())
        with mock.patch.object(switching, "CHECK_SECONDS", 0.05), \
                mock.patch.object(sound, "default_sink", lambda: moves[-1] if moves else "other"), \
                mock.patch.object(sound, "set_default_sink", lambda sink, wait=0: moves.append(sink)):
            hub.start()
            self.addCleanup(hub.stop)
            time.sleep(0.2)
            hub._controllers["headset"]._state.update(online=False, battery=None)
            time.sleep(0.3)
            hub._controllers["headset"]._state.update(online=True, battery=70)
            time.sleep(0.3)
        # The simulated equalizer is on, so "the speakers" means through it.
        self.assertEqual(moves, ["demo_headset", sound.EQ_SINK, "demo_headset"])


if __name__ == "__main__":
    unittest.main()
