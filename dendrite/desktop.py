"""Desktop integration: a tray icon and a window of the panel's own.

The tray icon shows the headset's battery, warns when it runs low, and
keeps the panel one click away. The window shows the panel without a
browser around it. The two never share a process: the tray icon stays for
the whole session and has to stay small, and the window brings a browser
engine with it.

This is the only part of Dendrite with a dependency: Qt for Python (PyQt6
or PySide6), plus QtWebEngine for the window. Everything else works
without it, and callers ask `tray_available()` / `window_available()`
before relying on it.
"""

from __future__ import annotations

import importlib
import queue
import signal
import sys
import time
from pathlib import Path

from . import autostart, launcher, server
from .alerts import LOW, BatteryAlerts
from .hub import Hub

try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    _BINDING = "PyQt6"
except ImportError:
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        _BINDING = "PySide6"
    except ImportError:
        QtCore = QtGui = QtWidgets = None
        _BINDING = None

ICON = Path(__file__).resolve().parent / "web" / "assets" / "icon.svg"
WINDOW_SIZE = (1240, 860)
#: The window takes a moment to appear. A second click on the tray icon
#: within this many seconds is a double click or impatience, not a wish
#: to close what has not been seen yet.
SETTLE_SECONDS = 2.0

ACCENT = "#ff8a4c"
GOOD, WARN, BAD, MUTED = "#4fd98a", "#f6c453", "#ff6b6b", "#8a93a5"


def tray_available() -> bool:
    return _BINDING is not None


def _web_engine(part: str = "QtWebEngineWidgets"):
    """A QtWebEngine module, or None where it is not installed."""
    if _BINDING is None:
        return None
    try:
        return importlib.import_module(f"{_BINDING}.{part}")
    except ImportError:
        return None


def window_available() -> bool:
    return _web_engine() is not None


def _application(web_engine: bool = False):
    """The Qt application, set up once.

    A process that is going to show the panel says so here: Qt wants its
    web engine loaded before the application exists.
    """
    if web_engine:
        _web_engine()
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv[:1])
        app.setApplicationName("Dendrite")
        app.setDesktopFileName("dendrite")  # ties windows to the menu entry
        app.setWindowIcon(QtGui.QIcon(str(ICON)))
        # Leave in an orderly way when interrupted (Ctrl+C) or asked to
        # stop (logout, the tray closing its window). Qt's event loop does
        # not look at signals unless Python gets a turn now and then.
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: app.quit())
        app._heartbeat = QtCore.QTimer()
        app._heartbeat.timeout.connect(lambda: None)
        app._heartbeat.start(250)
    return app


# -- the window --------------------------------------------------------------------
def _panel_window(url: str):
    """A window showing the panel. Closing it lets go of the page entirely."""
    widgets, core = _web_engine(), _web_engine("QtWebEngineCore")
    window = QtWidgets.QMainWindow()
    window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
    window.setWindowTitle("Dendrite")
    window.resize(*WINDOW_SIZE)
    view = widgets.QWebEngineView(window)
    # A named profile keeps the page's own settings (the theme) between runs.
    profile = core.QWebEngineProfile("dendrite", window)
    view.setPage(core.QWebEnginePage(profile, view))
    view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)
    view.titleChanged.connect(window.setWindowTitle)
    view.load(QtCore.QUrl(f"{url}?app"))
    window.setCentralWidget(view)
    return window


def run_window(url: str) -> int:
    """Show the panel in a window of its own until that window is closed."""
    app = _application(web_engine=True)
    app.setQuitOnLastWindowClosed(True)
    window = _panel_window(url)
    window.show()
    return app.exec()


# -- the tray icon -----------------------------------------------------------------
def battery_color(level: int) -> str:
    return BAD if level <= LOW else WARN if level <= 50 else GOOD


def paint_icon(level: int | None, size: int = 64):
    """A headset with its battery level as a bar underneath.

    Without a level (the headset is off) the headset is grayed out.
    """
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.scale(size / 64, size / 64)

    low = level is not None and level <= LOW
    glyph = QtGui.QColor(MUTED if level is None else BAD if low else ACCENT)
    band = QtGui.QPen(glyph, 6)
    band.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    painter.setPen(band)
    painter.drawArc(QtCore.QRectF(11, 6, 42, 42), 0, 180 * 16)  # the headband
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(glyph)
    for x in (5, 45):  # the ear cups
        painter.drawRoundedRect(QtCore.QRectF(x, 25, 14, 22), 5, 5)

    if level is not None:
        track = QtGui.QColor(glyph)
        track.setAlphaF(0.28)
        painter.setBrush(track)
        painter.drawRoundedRect(QtCore.QRectF(5, 54, 54, 8), 4, 4)
        painter.setBrush(QtGui.QColor(battery_color(level)))
        painter.drawRoundedRect(
            QtCore.QRectF(5, 54, max(8, 54 * level / 100), 8), 4, 4)
    painter.end()
    return QtGui.QIcon(pixmap)


def describe(state: dict) -> str:
    """One line about the headset, for the tooltip and the menu."""
    headset = state.get("headset", {})
    if headset.get("present") is False:
        return "Headset not connected"
    if headset.get("online") is False or headset.get("battery") is None:
        return "Headset off"
    charging = ", charging" if headset.get("charging") else ""
    return f"Headset {headset['battery']}%{charging}"


ALERT_TEXT = {
    "low": ("Headset battery low", "{level}% left. Time to find the cable."),
    "critical": ("Headset battery almost empty", "{level}% left."),
}


class Tray:
    """The icon in the system tray, kept current from the hub."""

    def __init__(self, app, hub: Hub, port: int):
        self.app = app
        self.port = port
        self.panel = None  # the process showing the panel, while there is one
        self.panel_since = 0.0
        self.alerts = BatteryAlerts()
        self.updates = hub.subscribe(background=True)

        self.icon = QtWidgets.QSystemTrayIcon(app)
        self.menu = QtWidgets.QMenu()
        self.summary = self.menu.addAction("")
        self.summary.setEnabled(False)
        self.menu.addSeparator()
        self.panel_action = self.menu.addAction("", self.toggle_panel)
        self.menu.aboutToShow.connect(self._name_panel_action)
        self._name_panel_action()
        self.at_login = self.menu.addAction("Start at login")
        self.at_login.setCheckable(True)
        self.at_login.setChecked(autostart.enabled())
        self.at_login.toggled.connect(
            lambda on: autostart.enable() if on else autostart.disable())
        self.menu.addSeparator()
        self.menu.addAction("Quit", app.quit)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        app.aboutToQuit.connect(self.close_panel)

        self.show(hub.state())
        self.icon.show()
        # The hub hands out updates on a queue; look at it twice a second,
        # and notice when the panel has been closed.
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self._drain)
        self.timer.timeout.connect(self.panel_open)
        self.timer.start(500)

    def _activated(self, reason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_panel()

    def _drain(self) -> None:
        latest = None
        try:
            while True:
                latest = self.updates.get_nowait()
        except queue.Empty:
            pass
        if latest is not None:
            self.show(latest)

    def show(self, state: dict) -> None:
        """Bring icon, tooltip and menu in line with the devices, and warn if due."""
        headset = state.get("headset", {})
        usable = headset.get("present") is not False and headset.get("online") is not False
        level = headset.get("battery") if usable else None
        line = describe(state)
        self.icon.setIcon(paint_icon(level))
        self.icon.setToolTip(f"Dendrite: {line}")
        self.summary.setText(line)

        alert = self.alerts.check(level, bool(headset.get("charging")))
        if alert:
            title, text = ALERT_TEXT[alert]
            urgent = QtWidgets.QSystemTrayIcon.MessageIcon
            self.icon.showMessage(
                title, text.format(level=level),
                urgent.Critical if alert == "critical" else urgent.Warning, 15000)

    def panel_open(self) -> bool:
        """Whether a panel we started is still showing."""
        if self.panel is not None and self.panel.poll() is not None:
            self.panel = None
        return self.panel is not None

    def toggle_panel(self) -> None:
        """Show the panel, or close it if it is showing.

        Where the panel opens in a browser there is no window of ours to
        close, and every click opens it again.
        """
        if not self.panel_open():
            self.panel = launcher.open_panel(self.port)
            self.panel_since = time.monotonic()
        elif time.monotonic() - self.panel_since >= SETTLE_SECONDS:
            self.close_panel()

    def close_panel(self) -> None:
        if self.panel_open():
            self.panel.terminate()

    def _name_panel_action(self) -> None:
        self.panel_action.setText(
            "Close Dendrite" if self.panel_open() else "Open Dendrite")


def run_tray(hub: Hub, port: int = server.DEFAULT_PORT) -> int:
    """Sit in the system tray until quit, serving the panel all the while."""
    app = _application()
    app.setQuitOnLastWindowClosed(False)
    # Right after login the desktop's tray may not be up yet.
    deadline = time.monotonic() + 30
    while (not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
           and time.monotonic() < deadline):
        app.processEvents()
        time.sleep(0.5)
    if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        print("error: this desktop has no system tray", file=sys.stderr)
        return 1
    if server.find_running(port):
        print("error: Dendrite is already running; close its window, wait a "
              "few seconds and try again", file=sys.stderr)
        return 1
    try:
        panel = server.start(hub, port)
    except OSError as exc:
        print(f"error: cannot listen on port {port}: {exc.strerror or exc}",
              file=sys.stderr)
        return 1
    tray = Tray(app, hub, port)  # noqa: F841 - lives as long as the loop
    try:
        return app.exec()
    finally:
        server.stop(panel)
