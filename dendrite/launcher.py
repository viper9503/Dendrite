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


def open_panel(port: int) -> subprocess.Popen:
    """Show the panel served on this port, from a process of its own.

    For a caller that stays running, like the tray icon. A browser engine
    takes several hundred megabytes and keeps them for as long as its
    process lives, so the window gets a process that ends with it.
    """
    return subprocess.Popen(
        [sys.executable, "-m", "dendrite", "gui", "--port", str(port)],
        stdin=subprocess.DEVNULL)


def native_window():
    """The function that shows the panel in a window of our own, if we can."""
    from . import desktop  # imported late: it is the one part that needs Qt
    return desktop.run_window if desktop.window_available() else None


def run_panel(hub: Hub, port: int = server.DEFAULT_PORT, open_browser: bool = True,
              app_window: bool = True) -> int:
    """Serve the panel, reusing a server that is already running.

    The panel opens in a window of its own when Qt's web engine is
    installed, in a browser's app window when a Chromium-family browser is,
    and in a tab otherwise. When it is opened for the user the server
    stops once the panel has been closed; otherwise it runs until
    interrupted.
    """
    running = server.find_running(port)
    show = native_window() if open_browser and app_window else None
    if running:
        if show:
            return show(running)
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
        if show:
            panel = server.start(hub, port)
            try:
                return show(panel.url)
            finally:
                server.stop(panel)
        server.serve(hub, port, exit_when_idle=open_browser, on_ready=ready)
    except OSError as exc:
        print(f"error: cannot listen on port {port}: {exc.strerror or exc}",
              file=sys.stderr)
        return 1
    return 0
