"""Regenerate the images in docs/ from the simulated devices.

    python3 tools/screenshots.py           # the stills
    python3 tools/screenshots.py --demo    # also docs/demo.gif (needs ffmpeg)

Needs a Chromium-family browser.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from browser import Browser  # noqa: E402 - lives next to this file

from dendrite.demo import build_demo_hub  # noqa: E402
from dendrite.server import PanelServer  # noqa: E402

DOCS = ROOT / "docs"
EQ = '[aria-label="Equalizer bands"] .eq-bands'
PAGE = "article:not([hidden])"
DEMO_SIZE = (1200, 760)
DEMO_FPS = 12


def start_panel():
    hub = build_demo_hub()
    hub.FULL_SECONDS = 1.0
    hub.refresh()
    server = PanelServer(hub, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hub.start()
    return hub, server


def freeze_lighting(page: Browser) -> None:
    """Hold the lighting preview at its first, brightest frame."""
    page.js("document.querySelectorAll('.ring').forEach((ring) => {"
            " ring.style.animationPlayState = 'paused'; ring.style.animationDelay = '0s'; })")


def stills(url: str) -> None:
    shots = (("headset", "dark"), ("headset", "light"), ("speakers", "dark"), ("sound", "dark"))
    with Browser(1280, 800) as page:
        for section, theme in shots:
            page.goto(f"{url}#{section}")
            page.use_theme(theme)
            freeze_lighting(page)
            page.wait(0.5)
            name = section if theme == "dark" else f"{section}-{theme}"
            page.screenshot(str(DOCS / f"{name}.png"))
            print("wrote", f"docs/{name}.png")


class Film:
    """Collects viewport frames while a scene plays."""

    def __init__(self, page: Browser, folder: str):
        self.page = page
        self.folder = Path(folder)
        self.count = 0

    def frame(self) -> None:
        self.page.screenshot(str(self.folder / f"{self.count:04d}.png"), full_page=False)
        self.count += 1

    def hold(self, seconds: float) -> None:
        """Keep filming while the page animates by itself."""
        for _ in range(round(seconds * DEMO_FPS)):
            self.frame()
            self.page.wait(1 / DEMO_FPS / 2)

    def glide(self, start: tuple[float, float], end: tuple[float, float], steps: int) -> None:
        """Drag the mouse from start to end, a frame per step."""
        self.page.mouse("mousePressed", *start)
        for step in range(1, steps + 1):
            share = step / steps
            eased = share * share * (3 - 2 * share)
            self.page.mouse("mouseMoved", start[0] + (end[0] - start[0]) * eased,
                            start[1] + (end[1] - start[1]) * eased)
            self.frame()
        self.page.mouse("mouseReleased", *end)


def demo(url: str) -> None:
    """A short tour: shape the equalizer, change the lighting, switch surround on."""
    if not shutil.which("ffmpeg"):
        sys.exit("the demo needs ffmpeg")
    with tempfile.TemporaryDirectory() as folder, Browser(*DEMO_SIZE) as page:
        film = Film(page, folder)
        page.goto(f"{url}#headset")
        page.use_theme("dark")
        film.hold(0.8)

        left, top, width, height = page.box(EQ)
        column = lambda index: left + width * (index + 0.5) / 10  # noqa: E731
        level = lambda share: top + height * share  # noqa: E731
        film.glide((column(0), level(0.56)), (column(0), level(0.2)), 10)
        film.glide((column(1), level(0.44)), (column(1), level(0.28)), 8)
        film.glide((column(8), level(0.4)), (column(8), level(0.72)), 10)
        film.hold(0.5)
        for preset in ("Music", "Movie"):
            page.click(f'{PAGE} [aria-label="Equalizer preset"] button', preset)
            film.hold(0.9)

        page.goto(f"{url}#speakers", settle=0.4)
        page.use_theme("dark")
        film.hold(0.6)
        for effect, seconds in (("Wave", 2.2), ("Static", 0.5)):
            page.click(f'{PAGE} [aria-label="Lighting effect"] button', effect)
            film.hold(seconds)
        for color in ("#ff3b30", "#ffd60a", "#0a84ff", "#bf5af2"):
            page.click(f'{PAGE} .swatch[data-color="{color}"]')
            film.hold(0.45)
        page.click(f'{PAGE} [aria-label="Lighting effect"] button', "Spectrum")
        film.hold(1.6)

        page.goto(f"{url}#sound", settle=0.4)
        page.use_theme("dark")
        film.hold(0.6)
        page.js("document.querySelector('button[aria-label=\"Virtual surround\"]').scrollIntoView({block: 'center'})")
        film.hold(0.4)
        page.click('button[aria-label="Virtual surround"]')
        film.hold(1.2)

        target = DOCS / "demo.gif"
        palette = ("scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160"
                   ":stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5"
                   ":diff_mode=rectangle")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(DEMO_FPS),
                        "-i", f"{folder}/%04d.png", "-vf", palette, "-loop", "0", str(target)],
                       check=True)
        print(f"wrote docs/demo.gif ({film.count} frames, {target.stat().st_size / 1e6:.1f} MB)")


def tray_icons() -> None:
    """docs/tray.png: the tray icon at a range of levels, on a dark and a light panel."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dendrite import desktop
    if not desktop.tray_available():
        print("skipped docs/tray.png: Qt for Python is not installed")
        return
    from dendrite.desktop import QtCore, QtGui
    app = desktop._application()  # noqa: F841 - painting needs one to exist
    levels = (100, 75, 45, 20, 8, None)
    cell, pad = 96, 24
    sheet = QtGui.QPixmap(len(levels) * cell + 2 * pad, 2 * (cell + 34))
    sheet.fill(QtGui.QColor("#1b1e24"))
    painter = QtGui.QPainter(sheet)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.fillRect(0, sheet.height() // 2, sheet.width(), sheet.height() // 2,
                     QtGui.QColor("#eff0f1"))
    for row, ink in enumerate(("#c9ced8", "#3a4150")):
        top = row * (cell + 34) + 16
        for column, level in enumerate(levels):
            left = pad + column * cell
            painter.drawPixmap(left + 16, top, desktop.paint_icon(level).pixmap(64, 64))
            painter.setPen(QtGui.QColor(ink))
            painter.drawText(QtCore.QRectF(left, top + 70, cell, 20),
                             QtCore.Qt.AlignmentFlag.AlignCenter,
                             "off" if level is None else f"{level}%")
    painter.end()
    sheet.save(str(DOCS / "tray.png"))
    print("wrote docs/tray.png")


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    tray_icons()
    hub, server = start_panel()
    try:
        stills(server.url)
        if "--demo" in sys.argv[1:]:
            demo(server.url)
    finally:
        hub.stop()
        server.shutdown()


if __name__ == "__main__":
    main()
