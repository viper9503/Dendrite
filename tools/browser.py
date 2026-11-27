"""A headless Chromium to drive the panel with, for the tools in this folder.

Speaks the DevTools protocol over a pipe, using only the standard library.
"""

from __future__ import annotations

import base64
import fcntl
import json
import os
import select
import shutil
import subprocess
import tempfile
import time

BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable",
            "google-chrome", "brave", "brave-browser", "microsoft-edge-stable")
KEY_CODES = {"ArrowUp": 38, "ArrowDown": 40, "ArrowLeft": 37, "ArrowRight": 39,
             "Delete": 46, "Home": 36, "End": 35}


class Browser:
    """One headless browser window.

        with Browser() as page:
            page.goto("http://127.0.0.1:3637/")
            page.click("button[aria-label='Do not disturb']")
    """

    def __init__(self, width: int = 1280, height: int = 900):
        executable = next(filter(None, map(shutil.which, BROWSERS)), None)
        if executable is None:
            raise RuntimeError("no Chromium-family browser found")
        self._profile = tempfile.TemporaryDirectory()
        # The browser reads commands on fd 3 and answers on fd 4. A shell
        # puts our pipe ends there, whatever numbers they have here.
        commands_out, self._commands = os.pipe()
        self._replies, replies_in = os.pipe()
        commands_out = fcntl.fcntl(commands_out, fcntl.F_DUPFD, 10)
        replies_in = fcntl.fcntl(replies_in, fcntl.F_DUPFD, 10)
        self._process = subprocess.Popen(
            ["sh", "-c", f'exec "$0" "$@" 3<&{commands_out} 4>&{replies_in}',
             executable, "--headless=new", "--remote-debugging-pipe",
             "--disable-gpu", "--no-first-run", "--hide-scrollbars",
             f"--user-data-dir={self._profile.name}",
             f"--window-size={width},{height}", "about:blank"],
            pass_fds=(commands_out, replies_in),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(commands_out)
        os.close(replies_in)
        self._buffer = b""
        self._next_id = 0
        self._session = None
        #: Console errors, warnings and uncaught exceptions seen so far.
        self.problems: list[str] = []

        target = next(info for info in self.call("Target.getTargets")["targetInfos"]
                      if info["type"] == "page")
        self._session = self.call("Target.attachToTarget", flatten=True,
                                  targetId=target["targetId"])["sessionId"]
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")

    def __enter__(self) -> Browser:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._process.terminate()
        self._process.wait(timeout=10)
        for fd in (self._commands, self._replies):
            os.close(fd)
        # The browser's helper processes may still be writing to the profile
        # for a moment after the main one has gone, so removal is best effort.
        shutil.rmtree(self._profile.name, ignore_errors=True)

    # -- protocol ---------------------------------------------------------------
    def _read(self, timeout: float) -> dict | None:
        """The next message from the browser, or None after the timeout."""
        deadline = time.monotonic() + timeout
        while b"\0" not in self._buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self._replies], [], [], remaining)[0]:
                return None
            chunk = os.read(self._replies, 1 << 16)
            if not chunk:
                raise RuntimeError("the browser went away")
            self._buffer += chunk
        raw, self._buffer = self._buffer.split(b"\0", 1)
        return json.loads(raw)

    def _note(self, message: dict) -> None:
        """Keep anything a developer would see in red in the console."""
        params = message.get("params", {})
        method = message.get("method")
        if method == "Runtime.exceptionThrown":
            details = params["exceptionDetails"]
            self.problems.append(details.get("exception", {}).get("description")
                                 or details.get("text"))
        elif method == "Log.entryAdded" and params["entry"]["level"] in ("error", "warning"):
            entry = params["entry"]
            self.problems.append(f"{entry['level']}: {entry['text']} {entry.get('url', '')}")
        elif method == "Runtime.consoleAPICalled" and params["type"] in ("error", "warning"):
            self.problems.append("console: " + " ".join(
                str(arg.get("value", arg.get("description"))) for arg in params["args"]))

    def call(self, method: str, **params) -> dict:
        """Send one protocol command and return its result."""
        self._next_id += 1
        message = {"id": self._next_id, "method": method, "params": params}
        if self._session:
            message["sessionId"] = self._session
        os.write(self._commands, json.dumps(message).encode() + b"\0")
        while True:
            reply = self._read(timeout=30)
            if reply is None:
                raise TimeoutError(f"no answer to {method}")
            if reply.get("id") == self._next_id:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']['message']}")
                return reply["result"]
            self._note(reply)

    def wait(self, seconds: float) -> None:
        """Let the page run, still collecting what it logs."""
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            message = self._read(timeout=remaining)
            if message is not None:
                self._note(message)

    # -- the page ---------------------------------------------------------------
    def goto(self, url: str, settle: float = 0.8) -> None:
        self.call("Page.navigate", url=url)
        self.wait(settle)

    def js(self, expression: str):
        """Evaluate an expression in the page and return its value."""
        result = self.call("Runtime.evaluate", expression=expression,
                           awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            raise RuntimeError(details.get("exception", {}).get("description")
                               or details["text"])
        return result["result"].get("value")

    def text(self, selector: str) -> str:
        return self.js(f"document.querySelector({json.dumps(selector)})?.textContent ?? ''")

    def click(self, selector: str, containing: str | None = None) -> None:
        """Click the first match, or the first match with this exact text."""
        pick = (f"[...document.querySelectorAll({json.dumps(selector)})]"
                f".find((el) => el.textContent === {json.dumps(containing)})"
                if containing is not None
                else f"document.querySelector({json.dumps(selector)})")
        self.js(f"{pick}.click()")

    def set_value(self, selector: str, value, event: str = "input") -> None:
        """Change a form control the way a user would, firing its event."""
        self.js(f"(() => {{ const el = document.querySelector({json.dumps(selector)});"
                f" el.value = {json.dumps(str(value))};"
                f" el.dispatchEvent(new Event({json.dumps(event)}, {{ bubbles: true }})); }})()")

    def box(self, selector: str) -> tuple[float, float, float, float]:
        """Left, top, width and height of an element."""
        return tuple(self.js(
            f"(() => {{ const r = document.querySelector({json.dumps(selector)})"
            ".getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()"))

    def mouse(self, kind: str, x: float, y: float, clicks: int = 1) -> None:
        """kind is "mousePressed", "mouseMoved" or "mouseReleased"."""
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left",
                  buttons=0 if kind == "mouseReleased" else 1, clickCount=clicks)

    def drag(self, points: list[tuple[float, float]]) -> None:
        self.mouse("mousePressed", *points[0])
        for point in points[1:]:
            self.mouse("mouseMoved", *point)
        self.mouse("mouseReleased", *points[-1])

    def double_click(self, x: float, y: float) -> None:
        for clicks in (1, 2):
            self.mouse("mousePressed", x, y, clicks)
            self.mouse("mouseReleased", x, y, clicks)

    def press(self, key: str) -> None:
        for kind in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                      windowsVirtualKeyCode=KEY_CODES.get(key, 0))

    def use_theme(self, theme: str) -> None:
        """Show the page as someone with this system theme would see it."""
        self.call("Emulation.setEmulatedMedia",
                  features=[{"name": "prefers-color-scheme", "value": theme}])
        self.js("try { localStorage.removeItem('dendrite.theme'); } catch {}"
                f" document.documentElement.dataset.theme = {json.dumps(theme)}")

    def screenshot(self, path: str, full_page: bool = True) -> None:
        options = {}
        if full_page:
            size = self.call("Page.getLayoutMetrics")["cssContentSize"]
            options = {"captureBeyondViewport": True,
                       "clip": {"x": 0, "y": 0, "width": size["width"],
                                "height": size["height"], "scale": 1}}
        image = self.call("Page.captureScreenshot", format="png", **options)
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(image["data"]))
