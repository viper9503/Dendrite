"""End-to-end check of the panel in a real browser.

Serves the panel on simulated devices, uses it the way a person would
(clicking presets, dragging the equalizer, typing on the keyboard) and
checks that every change arrives at the device layer and comes back.

    python3 tools/check_ui.py

Needs a Chromium-family browser. Exits non-zero if any check fails.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from browser import Browser  # noqa: E402 - lives next to this file

from dendrite.demo import build_demo_hub  # noqa: E402
from dendrite.devices import blackshark as bs  # noqa: E402
from dendrite.server import PanelServer  # noqa: E402

PAGE = "article:not([hidden])"
EQ = '[aria-label="Equalizer bands"]'
PRESETS = f'{PAGE} [aria-label="Equalizer preset"] button'
MOVIE = list(bs.EQ_FACTORY_CURVES["movie"])
MUSIC = list(bs.EQ_FACTORY_CURVES["music"])


class Run:
    """The browser, the simulated devices behind the panel, and the tally."""

    def __init__(self, page: Browser, hub, url: str):
        self.page = page
        self.hub = hub
        self.url = url
        self.failed: list[str] = []
        self.count = 0

    def state(self, section: str) -> dict:
        return self.hub.state()[section]

    def device(self, section: str) -> dict:
        """The simulated device's own state, to change it behind the panel's back."""
        return self.hub._controllers[section]._state

    def check(self, name: str, passed, detail="") -> None:
        self.count += 1
        if not passed:
            self.failed.append(name)
        print(f"  {'ok  ' if passed else 'FAIL'} {name}" + (f"   [{detail}]" if detail and not passed else ""))

    def open(self, section: str, query: str = "") -> None:
        self.page.goto(f"{self.url}{query}#{section}")

    def shown_rows(self) -> str:
        return self.page.js(
            f"[...document.querySelectorAll('{PAGE} .row')].filter((row) => !row.hidden)"
            ".map((row) => row.querySelector('.row-label').textContent).join('|')")

    def bands_on_screen(self) -> list[int]:
        return self.page.js(f"[...document.querySelectorAll('{EQ} .eq-band')]"
                            ".map((band) => Number(band.getAttribute('aria-valuenow')))")


def check_headset(run: Run) -> None:
    page, check = run.page, run.check
    print("headset")
    run.open("headset")
    check("battery tile shows the level", "82" in page.text(".tile-value"))
    check("sidebar shows the battery too", "82%" in page.text(".nav-status"))
    check("reset is off while the curve is the factory one",
          page.js("document.querySelector('.card-foot button').disabled"))

    page.click(PRESETS, "Movie")
    page.wait(0.4)
    check("picking a preset reaches the headset", run.state("headset")["eq_preset"] == "movie")
    check("the curve follows the preset", run.bands_on_screen() == MOVIE, run.bands_on_screen())

    left, top, width, height = page.box(f"{EQ} .eq-bands")
    column = lambda index: left + width * (index + 0.5) / 10  # noqa: E731
    page.drag([(column(2), top + height * 0.5), (column(2), top + height * 0.3), (column(2), top + 2)])
    page.wait(0.6)
    bands = run.state("headset")["eq_bands"]
    check("dragging a band writes it", bands[2] == 6, bands)
    check("and only that band", bands[:2] + bands[3:] == MOVIE[:2] + MOVIE[3:], bands)
    check("the edit stays on the selected preset", run.state("headset")["eq_preset"] == "movie")
    check("an edited preset says so", "edited" in page.text(".card-foot"))

    middle = top + height * 0.5
    page.drag([(column(index), middle) for index in range(5, 10)])
    page.wait(0.6)
    bands = run.state("headset")["eq_bands"]
    check("one sweep draws a run of bands", bands[5:] == [0] * 5, bands)

    page.js(f"document.querySelector('{EQ} .eq-band').focus()")
    page.press("ArrowDown")
    page.press("ArrowDown")
    page.wait(0.6)
    check("arrow keys change the focused band", run.state("headset")["eq_bands"][0] == 0)
    page.press("ArrowRight")
    check("arrow right moves to the next band",
          page.js("document.activeElement.getAttribute('aria-label')") == "63Hz")

    page.click(".card-foot button")
    page.wait(0.4)
    check("reset restores the factory curve", run.state("headset")["eq_bands"] == MOVIE)

    page.double_click(column(0), top + height * 0.2)
    page.wait(0.6)
    check("double-click zeroes a band", run.state("headset")["eq_bands"][0] == 0)
    page.click(".card-foot button")
    page.wait(0.4)

    # A slow headset: touching the curve right after picking a preset must
    # not write the previous preset's curve into the new one.
    controller = run.hub._controllers["headset"]
    apply_now = controller.apply

    def apply_slowly(changes):
        time.sleep(0.8)
        apply_now(changes)

    controller.apply = apply_slowly
    page.click(PRESETS, "Music")
    locked = page.js(f"document.querySelector('{EQ}').getAttribute('aria-disabled')")
    page.drag([(column(4), top + 4)])
    page.js(f"document.querySelectorAll('{EQ} .eq-band')[7].focus()")
    page.press("ArrowUp")
    page.wait(2.2)
    controller.apply = apply_now
    check("the curve is locked while a preset switch is on its way", locked == "true", locked)
    check("so the new preset keeps its own curve", run.state("headset")["eq_bands"] == MUSIC,
          run.state("headset")["eq_bands"])
    check("and unlocks once the headset has answered",
          page.js(f"document.querySelector('{EQ}').getAttribute('aria-disabled')") == "false")

    page.set_value('[aria-label="Mic monitoring"]', 11)
    page.wait(0.5)
    check("mic monitoring slider", run.state("headset")["sidetone"] == 11)
    page.set_value('[aria-label="Mic monitoring"]', 0)
    page.wait(0.5)
    check("level 0 reads Off", page.text(f"{PAGE} .slider-value") == "Off")

    for label, key in (("Noise cancellation", "mic_noise_cancellation"),
                       ("Announce mute", "mic_mute_prompt"), ("Do not disturb", "dnd")):
        before = run.state("headset")[key]
        page.click(f'button[aria-label="{label}"]')
        page.wait(0.3)
        check(f"{label} switch", run.state("headset")[key] is (not before))

    page.set_value('[aria-label="Wireless power saving"]', 60, event="change")
    page.wait(0.3)
    check("power saving after 60 minutes", run.state("headset")["auto_off_minutes"] == 60)
    page.set_value('[aria-label="Wireless power saving"]', "off", event="change")
    page.wait(0.3)
    check("power saving never", run.state("headset")["auto_off_enabled"] is False)

    run.device("headset").update(battery=17, mic_muted=True)
    page.wait(1.6)
    check("a battery change shows up by itself", "17" in page.text(".tile-value"))
    check("a low battery turns the gauge red", page.js("document.querySelector('.gauge').dataset.tone") == "bad")
    check("so does the mute button", page.js("document.querySelectorAll('.tile-value')[1].textContent") == "Muted")


def check_speakers(run: Run) -> None:
    page, check = run.page, run.check
    print("speakers")
    run.open("speakers")
    effect = lambda name: page.click(f'{PAGE} [aria-label="Lighting effect"] button', name)  # noqa: E731
    colors = lambda: run.state("speakers")["colors"]  # noqa: E731

    check("two-color breathing shows both pickers",
          run.shown_rows() == "Effect|Colors|Color|Second color|Brightness|Equalizer preset|Bass", run.shown_rows())
    check("the preview plays the effect", page.js("document.querySelector('.stage').dataset.effect") == "breathing")

    effect("Static")
    page.wait(0.5)
    check("static keeps the first color", colors() == ["#00e5c8"], colors())
    check("and shows one picker", run.shown_rows() == "Effect|Color|Brightness|Equalizer preset|Bass", run.shown_rows())
    page.click(f'{PAGE} .swatch[data-color="#ff3b30"]')
    page.wait(0.5)
    check("a swatch sets the color", colors() == ["#ff3b30"], colors())
    check("the preview takes it", page.js("document.querySelector('.stage').style.getPropertyValue('--c1')") == "#ff3b30")
    page.js(f"document.querySelector('{PAGE} .swatch[data-color=\"#ff3b30\"]').focus()")
    page.press("ArrowRight")
    page.wait(0.5)
    check("arrow keys move through the swatches", colors() == ["#ff9500"], colors())
    check("which are one tab stop", page.js(
        f"document.querySelectorAll('{PAGE} .row:not([hidden]) .swatch[tabindex=\"0\"]').length") == 1)

    effect("Wave")
    page.wait(0.5)
    check("wave offers a direction and no colors",
          run.shown_rows() == "Effect|Direction|Brightness|Equalizer preset|Bass", run.shown_rows())
    page.click(f'{PAGE} [aria-label="Direction"] button', "Right")
    page.wait(0.5)
    check("wave direction", run.state("speakers")["direction"] == "right")

    # The preview is only worth drawing for someone looking at the window.
    ring = lambda what: page.js(  # noqa: E731
        f"getComputedStyle(document.querySelector('.stage .ring:not(.ring-glow)')).{what}")

    def in_front(yes: bool) -> None:
        """Have the page find its window in front, or behind another one."""
        page.js(f"document.hasFocus = () => {str(yes).lower()};"
                f" dispatchEvent(new Event('{'focus' if yes else 'blur'}'))")
        page.wait(0.2)

    in_front(True)
    check("the preview moves while the window is in front", ring("animationPlayState") == "running")
    check("and in steps, not on every frame", "steps(" in ring("animationTimingFunction"),
          ring("animationTimingFunction"))
    in_front(False)
    check("the preview holds still in the background", ring("animationPlayState") == "paused")

    effect("Breathing")
    page.wait(0.5)
    lit = float(page.js("document.querySelector('.stage').style.getPropertyValue('--level')"))
    check("breathing rests lit, never dark",
          ring("animationName") == "none" and abs(float(ring("opacity")) - lit) < 0.01, ring("opacity"))
    in_front(True)
    check("and breathes again in front", ring("animationName") != "none", ring("animationName"))
    page.click(f'{PAGE} [aria-label="Colors"] button', "Two colors")
    page.wait(0.5)
    check("the second color is remembered", colors() == ["#ff9500", "#bf5af2"], colors())
    page.click(f'{PAGE} [aria-label="Colors"] button', "Random")
    page.wait(0.5)
    check("random breathing sends no colors", colors() == [], colors())

    page.set_value('[aria-label="Brightness"]', 25)
    page.set_value('[aria-label="Bass"]', 70)
    page.wait(0.5)
    check("brightness slider", run.state("speakers")["brightness"] == 25)
    check("bass slider", run.state("speakers")["bass"] == 70)
    headset_checks = run.hub._controllers["headset"].reads["quick"]
    run.hub._controllers["speakers"].announce(bass=42)
    page.wait(0.25)
    check("turning the bass knob moves the slider at once",
          page.js("document.querySelector('[aria-label=\"Bass\"]').value") == "42")
    check("the headset is left alone while another page is on screen",
          run.hub._controllers["headset"].reads["quick"] == headset_checks)
    page.click(PRESETS, "Movie")
    page.wait(0.4)
    check("speaker equalizer preset", run.state("speakers")["eq_preset"] == "movie")

    run.device("speakers")["eq_preset"] = "unknown(9)"
    page.wait(1.6)
    check("a group with nothing chosen stays reachable by keyboard",
          page.js(f"document.querySelectorAll('{PRESETS}[tabindex=\"0\"]').length") == 1)

    problem = "No permission to open /dev/hidraw5. Install the udev rule (see install.sh)."
    run.device("speakers").update(online=False, problem=problem)
    page.wait(1.6)
    check("a problem is shown as the server reports it", problem in page.text(f"{PAGE} .empty"))
    check("under an honest title", page.text(f"{PAGE} .empty-title") == "Cannot talk to the speakers")


def check_sound(run: Run) -> None:
    page, check = run.page, run.check
    print("PC sound")
    run.open("sound")
    page.click('button[aria-label="Software equalizer"]')
    page.wait(0.4)
    check("equalizer switch", run.state("sound")["eq_enabled"] is False)
    check("the sidebar follows", "No processing" in page.js("document.querySelectorAll('.nav-status')[2].textContent"))
    page.set_value('[aria-label="Bass boost"]', 9)
    page.wait(0.5)
    check("bass boost", run.state("sound")["eq_bass"] == 9.0)
    page.click('button[aria-label="Virtual surround"]')
    page.wait(0.4)
    check("surround is one click, no file asked for",
          run.state("sound")["surround_enabled"] is True and run.state("sound")["surround_hrir"] == "")
    page.set_value('[aria-label="Head model file"]', "/music/room.wav", event="change")
    page.wait(0.4)
    check("a head model of your own can be set", run.state("sound")["surround_hrir"] == "/music/room.wav")

    page.click('button[aria-label="Follow the headset"]')
    page.wait(0.4)
    check("following the headset is a switch", run.state("sound")["follow_headset"] is True)
    check("and says which outputs count as headset and speakers",
          "Headset: BlackShark V3 X Analog Stereo. Speakers: Nommo Chroma Analog Stereo."
          in page.text(PAGE))

    controller = run.hub._controllers["sound"]
    apply_now = controller.apply

    def refuse(changes):
        raise ValueError("pick an output device first")

    controller.apply = refuse
    page.click('button[aria-label="Virtual surround"]')
    page.wait(0.5)
    controller.apply = apply_now
    check("a refused change says why", "pick an output device first" in page.text("#toasts"))
    check("and the switch goes back",
          page.js("document.querySelector('button[aria-label=\"Virtual surround\"]').getAttribute('aria-checked')") == "true")


def check_shell(run: Run) -> None:
    page, check = run.page, run.check
    print("window")
    page.click("#theme-toggle")
    check("theme switch", page.js("document.documentElement.dataset.theme") == "light")
    page.click(".nav-item .nav-title", "BlackShark V3 X")
    page.wait(0.2)
    check("the sidebar switches pages", page.text(".nav-item[aria-current=page] .nav-title") == "BlackShark V3 X")
    check("the window title follows", page.js("document.title") == "BlackShark V3 X · Dendrite")
    check("the sidebar has no links for the browser to announce on hover",
          page.js("document.querySelectorAll('.nav a').length") == 0)

    blocked = ("(() => { const event = new KeyboardEvent('keydown', "
               "{ key: 'n', ctrlKey: true, cancelable: true }); "
               "dispatchEvent(event); return event.defaultPrevented; })()")
    check("in a tab, the browser keeps its shortcuts", page.js(blocked) is False)
    run.open("headset", query="?app")
    check("in its own window, Ctrl+N does not open a browser window", page.js(blocked) is True)

    # The refused change above is logged by the browser as a failed request.
    unexpected = [problem for problem in page.problems if "status of 400" not in str(problem)]
    check("nothing in the console", not unexpected, "; ".join(map(str, unexpected[:4])))


def main() -> int:
    hub = build_demo_hub()
    hub.FULL_SECONDS = 1.0
    hub.refresh()
    server = PanelServer(hub, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hub.start()
    try:
        with Browser() as page:
            run = Run(page, hub, server.url)
            page.goto(server.url)
            page.use_theme("dark")
            for part in (check_headset, check_speakers, check_sound, check_shell):
                part(run)
    finally:
        hub.stop()
        server.shutdown()
    print(f"\n{run.count - len(run.failed)}/{run.count} checks passed")
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
