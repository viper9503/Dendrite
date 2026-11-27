"""Local web server behind the control panel.

Serves the static UI in dendrite/web and a small JSON API:

    GET  /api/panel      version, capabilities and current state
    GET  /api/events     server-sent events, one "state" event per change;
                         ?focus=<section> says which page is on screen
    POST /api/<section>  apply a JSON object of changes, returns the new state

It listens on the loopback interface only, and refuses requests that a web
page on another origin could have caused (see PanelHandler._trusted). There
is no login: any program on this computer that can reach the port can use
the API, just as it could open the devices itself.
"""

from __future__ import annotations

import json
import queue
import sys
import threading
import time
import traceback
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .hidraw import HidError
from .hub import Hub
from .sound import SoundError

WEB_ROOT = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 3637  # "DNDR" on a phone keypad
APP_ID = "dendrite"

MAX_BODY_BYTES = 64 * 1024
KEEPALIVE_SECONDS = 5.0
# How long the panel may go unwatched before `dendrite gui` shuts down.
IDLE_EXIT_SECONDS = 8.0
STARTUP_GRACE_SECONDS = 45.0

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy":
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
}


class PanelServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, hub: Hub, port: int = DEFAULT_PORT):
        super().__init__(("127.0.0.1", port), PanelHandler)
        self.hub = hub

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/"

    def handle_error(self, request, client_address):
        # A browser dropping its connection is routine, not worth a traceback.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class PanelHandler(BaseHTTPRequestHandler):
    server: PanelServer
    server_version = f"Dendrite/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        pass  # the panel reports its own errors; keep the terminal quiet

    # -- request checks ------------------------------------------------------
    def _trusted(self, path: str, writing: bool) -> bool:
        """Reject requests that did not come from the panel itself.

        Checking Host stops DNS rebinding (a hostile site resolving its own
        name to 127.0.0.1). For the API, checking where the request came
        from stops other sites from reading state or holding the event
        stream open, and insisting on a JSON body stops cross-site form
        posts.
        """
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in allowed:
            return False
        if not path.startswith("/api/"):
            return True
        origin = self.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc not in allowed:
            return False
        # Sent by browsers on every request; absent from curl and scripts.
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in (
                "same-origin", "none"):
            return False
        if not writing:
            return True
        content_type = self.headers.get("Content-Type", "")
        return content_type.split(";")[0].strip() == "application/json"

    # -- routes --------------------------------------------------------------
    def do_GET(self):  # noqa: N802 - stdlib naming
        path = urlsplit(self.path).path
        if not self._trusted(path, writing=False):
            return self._fail(HTTPStatus.FORBIDDEN, "request not allowed")
        hub = self.server.hub
        if path == "/api/ping":
            self._json({"app": APP_ID, "version": __version__})
        elif path == "/api/panel":
            self._json({"version": __version__,
                        "capabilities": hub.capabilities(),
                        "state": hub.state()})
        elif path == "/api/events":
            self._events()
        elif path.startswith("/api/"):
            self._fail(HTTPStatus.NOT_FOUND, "no such endpoint")
        else:
            self._static(path)

    def do_POST(self):  # noqa: N802 - stdlib naming
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            return self._fail(HTTPStatus.NOT_FOUND, "no such endpoint")
        if not self._trusted(path, writing=True):
            return self._fail(HTTPStatus.FORBIDDEN, "request not allowed")
        section = path[len("/api/"):]
        try:
            changes = self._read_json()
        except ValueError as exc:
            return self._fail(HTTPStatus.BAD_REQUEST, str(exc))
        hub = self.server.hub
        try:
            self._json({"state": hub.apply(section, changes)})
        except KeyError:
            self._fail(HTTPStatus.NOT_FOUND, "no such section")
        except ValueError as exc:
            self._fail(HTTPStatus.BAD_REQUEST, str(exc),
                       state=hub.state()[section])
        except (HidError, SoundError) as exc:
            self._fail(HTTPStatus.SERVICE_UNAVAILABLE, str(exc),
                       state=hub.state()[section])
        except Exception as exc:  # noqa: BLE001 - answer rather than hang up
            traceback.print_exc()
            self._fail(HTTPStatus.INTERNAL_SERVER_ERROR,
                       f"unexpected error: {exc}", state=hub.state()[section])

    # -- helpers -------------------------------------------------------------
    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise ValueError("Content-Length required") from None
        if not 0 < length <= MAX_BODY_BYTES:
            raise ValueError("request body is empty or too large")
        try:
            data = json.loads(self.rfile.read(length))
        except ValueError:
            raise ValueError("body is not valid JSON") from None
        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")
        return data

    def _send(self, status: HTTPStatus, content_type: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK):
        self._send(status, CONTENT_TYPES[".json"],
                   json.dumps(payload).encode())

    def _fail(self, status: HTTPStatus, message: str, **extra):
        # The request body may not have been read, so the connection cannot
        # be reused for another request.
        self.close_connection = True
        self._json({"error": message, **extra}, status)

    def _static(self, url_path: str):
        relative = url_path.lstrip("/") or "index.html"
        try:
            target = (WEB_ROOT / relative).resolve()
            found = target.is_relative_to(WEB_ROOT) and target.is_file()
        except (OSError, ValueError):  # e.g. a NUL byte in the path
            found = False
        if not found:
            return self._fail(HTTPStatus.NOT_FOUND, "not found")
        content_type = CONTENT_TYPES.get(
            target.suffix, "application/octet-stream")
        self._send(HTTPStatus.OK, content_type, target.read_bytes())

    def _events(self):
        """Stream state changes until the client goes away."""
        hub = self.server.hub
        # ?focus=<section> names the page this client has on screen, which
        # is the only one worth checking several times a second.
        focus = parse_qs(urlsplit(self.path).query).get("focus", [None])[0]
        listener = hub.subscribe(focus)
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self._event("state", hub.state())
            while True:
                try:
                    self._event("state", listener.get(
                        timeout=KEEPALIVE_SECONDS))
                except queue.Empty:
                    # A comment line: keeps proxies and the browser happy,
                    # and is how a closed tab gets noticed.
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except OSError:
            pass  # client closed the connection
        finally:
            hub.unsubscribe(listener)

    def _event(self, name: str, payload: dict):
        self.wfile.write(
            f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode())
        self.wfile.flush()


def find_running(port: int = DEFAULT_PORT) -> str | None:
    """URL of a Dendrite panel already listening on this port, if any."""
    url = f"http://127.0.0.1:{port}/"
    try:
        with urllib.request.urlopen(url + "api/ping", timeout=1.0) as reply:
            answer = json.load(reply)
    except (OSError, ValueError):
        return None  # nothing there, or something that is not Dendrite
    if isinstance(answer, dict) and answer.get("app") == APP_ID:
        return url
    return None


def start(hub: Hub, port: int = DEFAULT_PORT) -> PanelServer:
    """Begin serving the panel and following the devices, in the background."""
    server = PanelServer(hub, port)
    hub.refresh()
    hub.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def stop(server: PanelServer) -> None:
    server.hub.stop()
    server.shutdown()
    server.server_close()


def serve(hub: Hub, port: int = DEFAULT_PORT, exit_when_idle: bool = False,
          on_ready=None) -> None:
    """Run the panel until interrupted.

    With exit_when_idle the server stops shortly after the last browser tab
    showing the panel is closed, so launching the panel from a menu entry
    does not leave a process behind.
    """
    server = start(hub, port)
    if on_ready:
        on_ready(server.url)
    try:
        while True:
            time.sleep(1.0)
            if not exit_when_idle:
                continue
            idle = hub.idle_seconds()
            limit = (IDLE_EXIT_SECONDS if hub.had_listener
                     else STARTUP_GRACE_SECONDS)
            if idle is not None and idle > limit:
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop(server)
