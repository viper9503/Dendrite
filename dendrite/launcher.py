"""Starting the control panel and opening it in a browser."""

from __future__ import annotations

import shutil
import subprocess
import sys
import webbrowser

from . import server
from .hub import Hub

# Chromium-family browsers can show a page as a chromeless "app" window.
APP_WINDOW_BROWSERS = (
    "chromium", "chromium-browser", "google-chrome-stable", "google-chrome",
    "brave", "brave-browser", "microsoft-edge-stable", "vivaldi-stable",
    "vivaldi",
)
WINDOW_SIZE = "1240,860"


def open_in_browser(url: str, app_window: bool = True) -> None:
    """Show the panel: in its own window when possible, else in a tab."""
    if app_window:
        for name in APP_WINDOW_BROWSERS:
            browser = shutil.which(name)
            if browser:
                # "?app" tells the page it has a window to itself.
                subprocess.Popen(
                    [browser, f"--app={url}?app", f"--window-size={WINDOW_SIZE}"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
                return
    webbrowser.open(url)


def run_panel(hub: Hub, port: int = server.DEFAULT_PORT, open_browser: bool = True,
              app_window: bool = True) -> int:
    """Serve the panel, reusing a server that is already running.

    When the browser is opened for the user the server stops by itself once
    the panel has been closed; otherwise it runs until interrupted.
    """
    running = server.find_running(port)
    if running:
        if open_browser:
            open_in_browser(running, app_window)
        else:
            print(f"Dendrite is already running at {running}")
        return 0

    def ready(url: str) -> None:
        print(f"Dendrite is running at {url}  (Ctrl+C to stop)")
        if open_browser:
            open_in_browser(url, app_window)

    try:
        server.serve(hub, port, exit_when_idle=open_browser, on_ready=ready)
    except OSError as exc:
        print(f"error: cannot listen on port {port}: {exc.strerror or exc}",
              file=sys.stderr)
        return 1
    return 0
