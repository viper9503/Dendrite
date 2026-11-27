"""When the tray warns about the headset's battery."""

import unittest

from dendrite.alerts import BatteryAlerts


def said(readings):
    """The alerts a run of (level, charging) readings produces, in order."""
    alerts = BatteryAlerts()
    return [alerts.check(level, charging) for level, charging in readings]


class Alerts(unittest.TestCase):
    def test_says_low_once_on_the_way_down(self):
        self.assertEqual(said([(22, False), (21, False), (20, False), (19, False), (18, False)]),
                         [None, None, "low", None, None])

    def test_says_critical_once_more(self):
        self.assertEqual(said([(20, False), (11, False), (10, False), (9, False)]),
                         ["low", None, "critical", None])

    def test_starting_out_nearly_empty_says_critical_only(self):
        self.assertEqual(said([(7, False), (6, False)]), ["critical", None])

    def test_nothing_while_charging(self):
        self.assertEqual(said([(15, True), (8, True)]), [None, None])

    def test_charging_arms_it_again(self):
        self.assertEqual(said([(18, False), (19, True), (18, False)]), ["low", None, "low"])

    def test_a_wobbling_reading_does_not_nag(self):
        self.assertEqual(said([(20, False), (21, False), (20, False), (22, False), (20, False)]),
                         ["low", None, None, None, None])

    def test_recovering_well_above_the_mark_arms_it_again(self):
        self.assertEqual(said([(20, False), (26, False), (20, False)]), ["low", None, "low"])

    def test_a_headset_that_is_off_neither_warns_nor_forgets(self):
        self.assertEqual(said([(20, False), (None, False), (19, False)]), ["low", None, None])


if __name__ == "__main__":
    unittest.main()
