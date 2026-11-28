"""The tray icon and its autostart entry.

The Qt parts run without a display (Qt's "offscreen" platform) and are
skipped where Qt for Python is not installed.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dendrite import autostart, desktop  # noqa: E402
from dendrite.demo import build_demo_hub  # noqa: E402


class Autostart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(
            autostart, "ENTRY", os.path.join(folder.name, "autostart", "dendrite-tray.desktop"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_on_and_off(self):
        self.assertFalse(autostart.enabled())
        with mock.patch("shutil.which", return_value="/usr/bin/dendrite"):
            autostart.enable()
        self.assertTrue(autostart.enabled())
        with open(autostart.ENTRY) as fh:
            entry = fh.read()
        self.assertIn("Exec=/usr/bin/dendrite tray\n", entry)
        self.assertTrue(entry.startswith("[Desktop Entry]\nType=Application\n"))
        autostart.disable()
        autostart.disable()  # twice is fine
        self.assertFalse(autostart.enabled())

    def test_runs_from_a_checkout_when_not_installed(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertTrue(autostart.command().endswith(" -m dendrite"))


class Describe(unittest.TestCase):
    def test_one_line_about_the_headset(self):
        cases = {
            "Headset 82%": {"present": True, "online": True, "battery": 82, "charging": False},
            "Headset 40%, charging": {"present": True, "online": True, "battery": 40, "charging": True},
            "Headset off": {"present": True, "online": False, "battery": None},
            "Headset not connected": {"present": False},
        }
        for line, headset in cases.items():
            with self.subTest(line):
                self.assertEqual(desktop.describe({"headset": headset}), line)


@unittest.skipUnless(desktop.tray_available(), "Qt for Python is not installed")
class TrayIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = desktop._application()

    def setUp(self):
        self.hub = build_demo_hub()
        self.hub.refresh()
        self.headset = self.hub._controllers["headset"]._state
        patcher = mock.patch.object(desktop.QtWidgets.QSystemTrayIcon, "showMessage")
        self.message = patcher.start()
        self.addCleanup(patcher.stop)
        self.tray = desktop.Tray(self.app, self.hub, 3637)
        self.addCleanup(self.tray.timer.stop)

    def show(self, **headset):
        self.headset.update(headset)
        self.hub.refresh()
        self.tray._drain()

    def test_icons_paint_for_every_state(self):
        for level in (100, 50, 20, 1, None):
            with self.subTest(level):
                self.assertFalse(desktop.paint_icon(level).pixmap(22, 22).isNull())

    def test_tooltip_and_menu_follow_the_headset(self):
        self.assertEqual(self.tray.icon.toolTip(), "Dendrite: Headset 82%")
        self.show(battery=64, charging=True)
        self.assertEqual(self.tray.icon.toolTip(), "Dendrite: Headset 64%, charging")
        self.assertEqual(self.tray.summary.text(), "Headset 64%, charging")
        self.show(online=False)
        self.assertEqual(self.tray.icon.toolTip(), "Dendrite: Headset off")

    def test_warns_once_when_the_battery_runs_low(self):
        self.message.assert_not_called()
        self.show(battery=19)
        self.show(battery=18)
        self.assertEqual(self.message.call_count, 1)
        title, text = self.message.call_args.args[:2]
        self.assertEqual(title, "Headset battery low")
        self.assertIn("19%", text)
        self.show(battery=9)
        self.assertEqual(self.message.call_args.args[0], "Headset battery almost empty")

    def test_is_a_background_listener(self):
        # The tray alone must not keep the devices on the panel's fast pace.
        self.assertEqual(self.hub._pace(), self.hub.BACKGROUND_SECONDS)
        self.assertIsNotNone(self.hub.idle_seconds())

    def test_start_at_login_follows_the_menu(self):
        with mock.patch.object(autostart, "enable") as enable, \
                mock.patch.object(autostart, "disable") as disable:
            self.tray.at_login.setChecked(not self.tray.at_login.isChecked())
            self.tray.at_login.setChecked(not self.tray.at_login.isChecked())
        self.assertEqual(enable.call_count + disable.call_count, 2)
        self.assertEqual(enable.call_count, 1)

    def panel_process(self):
        """Stands in for the process showing the panel: running until terminated."""
        process = mock.Mock()
        process.poll.return_value = None
        process.terminate.side_effect = lambda: process.poll.configure_mock(return_value=-15)
        return process

    def a_while_later(self):
        self.tray.panel_since -= desktop.SETTLE_SECONDS

    def test_the_panel_opens_in_a_process_of_its_own_and_the_next_click_closes_it(self):
        process = self.panel_process()
        with mock.patch.object(desktop.launcher, "open_panel", return_value=process) as start:
            self.tray.toggle_panel()
            start.assert_called_once_with(3637)
            self.assertTrue(self.tray.panel_open())
            self.tray._name_panel_action()
            self.assertEqual(self.tray.panel_action.text(), "Close Dendrite")

            self.a_while_later()
            self.tray.toggle_panel()
            process.terminate.assert_called_once()
            self.assertFalse(self.tray.panel_open())
            self.assertEqual(start.call_count, 1)
            self.tray._name_panel_action()
            self.assertEqual(self.tray.panel_action.text(), "Open Dendrite")

    def test_a_double_click_opens_the_panel_once_and_leaves_it_open(self):
        process = self.panel_process()
        with mock.patch.object(desktop.launcher, "open_panel", return_value=process) as start:
            self.tray.toggle_panel()
            self.tray.toggle_panel()
        self.assertEqual(start.call_count, 1)
        process.terminate.assert_not_called()
        self.assertTrue(self.tray.panel_open())

    def test_a_panel_closed_by_hand_can_be_opened_again(self):
        first, second = self.panel_process(), self.panel_process()
        with mock.patch.object(desktop.launcher, "open_panel", side_effect=[first, second]):
            self.tray.toggle_panel()
            first.poll.return_value = 0  # the user closed the window
            self.tray.toggle_panel()
        first.terminate.assert_not_called()
        self.assertIs(self.tray.panel, second)

    def test_quitting_takes_the_panel_along(self):
        process = self.panel_process()
        with mock.patch.object(desktop.launcher, "open_panel", return_value=process):
            self.tray.toggle_panel()
        self.tray.close_panel()
        process.terminate.assert_called_once()
        self.tray.close_panel()  # nothing left to close
        process.terminate.assert_called_once()


@unittest.skipUnless(desktop.tray_available(), "Qt for Python is not installed")
class Footprint(unittest.TestCase):
    def test_the_tray_process_does_not_load_the_browser_engine(self):
        # It runs for the whole session; the engine is hundreds of megabytes.
        script = ("import sys; from dendrite import desktop; desktop._application(); "
                  "print(sorted(name for name in sys.modules if 'WebEngine' in name))")
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, timeout=60,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(result.stdout.strip(), "[]", result.stderr)


if __name__ == "__main__":
    unittest.main()
