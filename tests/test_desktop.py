"""The tray icon and its autostart entry.

The Qt parts run without a display (Qt's "offscreen" platform) and are
skipped where Qt for Python is not installed.
"""

import os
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
        self.tray = desktop.Tray(self.app, self.hub, "http://127.0.0.1:1/")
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

    def test_without_the_web_engine_the_panel_opens_in_a_browser(self):
        with mock.patch.object(desktop, "window_available", return_value=False), \
                mock.patch.object(desktop.launcher, "open_in_browser") as browser:
            self.tray.open()
        browser.assert_called_once_with("http://127.0.0.1:1/")


if __name__ == "__main__":
    unittest.main()
