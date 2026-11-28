"""How the panel gets opened: an app window when possible, else a tab."""

import unittest
from unittest import mock

from dendrite import launcher

URL = "http://127.0.0.1:3637/"


class OpenInBrowser(unittest.TestCase):
    def test_uses_an_app_window_when_a_chromium_browser_exists(self):
        with mock.patch("shutil.which", side_effect=lambda name: (
                "/usr/bin/chromium" if name == "chromium" else None)), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch("webbrowser.open") as tab:
            launcher.open_in_browser(URL)
        command = popen.call_args.args[0]
        self.assertEqual(command[:2], ["/usr/bin/chromium", f"--app={URL}?app"])
        tab.assert_not_called()

    def test_falls_back_to_a_tab_without_one(self):
        with mock.patch("shutil.which", return_value=None), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch("webbrowser.open") as tab:
            launcher.open_in_browser(URL)
        popen.assert_not_called()
        tab.assert_called_once_with(URL)

    def test_tab_on_request(self):
        with mock.patch("shutil.which", return_value="/usr/bin/chromium"), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch("webbrowser.open") as tab:
            launcher.open_in_browser(URL, app_window=False)
        popen.assert_not_called()
        tab.assert_called_once_with(URL)


class OpenPanel(unittest.TestCase):
    def test_starts_this_copy_of_dendrite_on_the_given_port(self):
        with mock.patch("subprocess.Popen") as popen:
            process = launcher.open_panel(4000)
        self.assertIs(process, popen.return_value)
        command = popen.call_args.args[0]
        self.assertEqual(command[0], launcher.sys.executable)
        self.assertEqual(command[1:], ["-m", "dendrite", "gui", "--port", "4000"])


class RunPanel(unittest.TestCase):
    def setUp(self):
        # Whether this machine has Qt's web engine must not decide the tests.
        patcher = mock.patch.object(launcher, "native_window", return_value=None)
        self.native = patcher.start()
        self.addCleanup(patcher.stop)

    def test_prefers_a_window_of_its_own(self):
        shown = []
        self.native.return_value = lambda url: shown.append(url) or 0
        panel = mock.Mock(url=URL)
        with mock.patch.object(launcher.server, "find_running", return_value=None), \
                mock.patch.object(launcher.server, "start", return_value=panel) as start, \
                mock.patch.object(launcher.server, "stop") as stop, \
                mock.patch.object(launcher, "open_in_browser") as browser:
            self.assertEqual(launcher.run_panel(hub="hub"), 0)
        self.assertEqual(shown, [URL])
        start.assert_called_once()
        stop.assert_called_once_with(panel)  # the server goes when the window does
        browser.assert_not_called()

    def test_a_window_of_its_own_attaches_to_a_running_panel(self):
        shown = []
        self.native.return_value = lambda url: shown.append(url) or 0
        with mock.patch.object(launcher.server, "find_running", return_value=URL), \
                mock.patch.object(launcher.server, "start") as start:
            launcher.run_panel(hub=None)
        self.assertEqual(shown, [URL])
        start.assert_not_called()

    def test_a_tab_on_request_never_uses_the_window(self):
        self.native.return_value = lambda url: self.fail("opened a window")
        with mock.patch.object(launcher.server, "find_running", return_value=URL), \
                mock.patch.object(launcher, "open_in_browser") as browser:
            launcher.run_panel(hub=None, app_window=False)
        browser.assert_called_once_with(URL, False)

    def test_reuses_a_panel_that_is_already_running(self):
        with mock.patch.object(launcher.server, "find_running", return_value=URL), \
                mock.patch.object(launcher.server, "serve") as serve, \
                mock.patch.object(launcher, "open_in_browser") as opened:
            self.assertEqual(launcher.run_panel(hub=None), 0)
        serve.assert_not_called()
        opened.assert_called_once_with(URL, True)

    def test_reports_a_port_it_cannot_use(self):
        with mock.patch.object(launcher.server, "find_running", return_value=None), \
                mock.patch.object(launcher.server, "serve",
                                  side_effect=OSError(98, "Address already in use")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(launcher.run_panel(hub=None, open_browser=False), 1)
        self.assertIn("Address already in use", printed.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
