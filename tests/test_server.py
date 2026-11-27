"""The HTTP layer, exercised against simulated devices."""

import http.client
import json
import socket
import threading
import time
import unittest
from unittest import mock

from dendrite import __version__
from dendrite.demo import build_demo_hub
from dendrite.server import PanelServer


class ServerCase(unittest.TestCase):
    def setUp(self):
        hub = build_demo_hub()
        hub.refresh()
        self.server = PanelServer(hub, port=0)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port

    def request(self, method, path, body=None, headers=None):
        """Returns (status, headers, body bytes)."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        send_headers = dict(headers or {})
        if body is not None and "Content-Type" not in send_headers:
            send_headers["Content-Type"] = "application/json"
        payload = json.dumps(body) if isinstance(body, (dict, list)) else body
        connection.request(method, path, body=payload, headers=send_headers)
        reply = connection.getresponse()
        return reply.status, reply.headers, reply.read()

    def json(self, method, path, body=None, headers=None):
        status, _headers, raw = self.request(method, path, body, headers)
        return status, json.loads(raw)


class Api(ServerCase):
    def test_panel(self):
        status, panel = self.json("GET", "/api/panel")
        self.assertEqual(status, 200)
        self.assertEqual(panel["version"], __version__)
        self.assertEqual(set(panel["state"]), {"headset", "speakers", "sound"})
        self.assertEqual(set(panel["capabilities"]), set(panel["state"]))

    def test_apply(self):
        status, reply = self.json("POST", "/api/speakers", {"brightness": 35})
        self.assertEqual(status, 200)
        self.assertEqual(reply["state"]["brightness"], 35)
        _status, panel = self.json("GET", "/api/panel")
        self.assertEqual(panel["state"]["speakers"]["brightness"], 35)

    def test_invalid_change_reports_why_and_returns_the_real_state(self):
        status, reply = self.json("POST", "/api/headset", {"sidetone": 99})
        self.assertEqual(status, 400)
        self.assertIn("sidetone", reply["error"])
        self.assertEqual(reply["state"]["sidetone"], 6)

    def test_unknown_section_and_endpoint(self):
        self.assertEqual(self.json("POST", "/api/toaster", {"on": True})[0], 404)
        self.assertEqual(self.json("GET", "/api/nothing")[0], 404)

    def test_an_unexpected_failure_is_answered_not_dropped(self):
        controller = self.server.hub._controllers["headset"]
        with mock.patch.object(controller, "apply", side_effect=RuntimeError("boom")), \
                mock.patch("traceback.print_exc"):
            status, reply = self.json("POST", "/api/headset", {"dnd": True})
        self.assertEqual(status, 500)
        self.assertIn("boom", reply["error"])
        self.assertIn("battery", reply["state"])

    def test_body_must_be_a_json_object(self):
        for body in ("[1, 2]", "not json", '"text"'):
            with self.subTest(body):
                self.assertEqual(self.json("POST", "/api/headset", body)[0], 400)

    def test_events_can_name_the_page_on_screen(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", "/api/events?focus=speakers")
        reply = connection.getresponse()
        reply.fp.readline()  # the stream is up once its first event arrives
        hub = self.server.hub
        self.assertEqual(hub._attention("speakers"), (True, True))
        self.assertEqual(hub._attention("headset"), (True, False))

    def test_events_start_with_the_current_state(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", "/api/events")
        reply = connection.getresponse()
        self.assertEqual(reply.headers["Content-Type"], "text/event-stream")
        self.assertEqual(reply.fp.readline(), b"event: state\n")
        data = reply.fp.readline()
        self.assertTrue(data.startswith(b"data: "))
        self.assertIn("headset", json.loads(data[len(b"data: "):]))


class Protection(ServerCase):
    """Requests a hostile web page could trigger must be refused."""

    def test_foreign_host_header(self):
        status, _reply = self.json("GET", "/api/panel", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_foreign_origin(self):
        status, _reply = self.json("POST", "/api/headset", {"dnd": True},
                                   {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_own_origin_is_fine(self):
        status, _reply = self.json("POST", "/api/headset", {"dnd": True},
                                   {"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)

    def test_form_posts_are_refused(self):
        # A cross-site <form> cannot send application/json.
        for content_type in ("text/plain", "application/x-www-form-urlencoded"):
            with self.subTest(content_type):
                status, _reply = self.json("POST", "/api/headset", '{"dnd": true}',
                                           {"Content-Type": content_type})
                self.assertEqual(status, 403)

    def test_oversized_body(self):
        status, _reply = self.json("POST", "/api/headset", "x" * 70_000)
        self.assertEqual(status, 400)

    def test_other_sites_cannot_read_the_api_either(self):
        for headers in ({"Origin": "https://evil.example"},
                        {"Sec-Fetch-Site": "cross-site"},
                        {"Sec-Fetch-Site": "same-site"}):
            for path in ("/api/panel", "/api/events", "/api/ping"):
                with self.subTest(headers=headers, path=path):
                    self.assertEqual(self.request("GET", path, headers=headers)[0], 403)

    def test_the_panel_itself_and_scripts_can(self):
        for headers in ({}, {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"},
                        {"Origin": f"http://localhost:{self.port}", "Host": f"localhost:{self.port}"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.request("GET", "/api/panel", headers=headers)[0], 200)

    def test_a_link_from_another_site_can_still_open_the_page(self):
        status, _headers, _body = self.request("GET", "/", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 200)


class StaticFiles(ServerCase):
    def test_index(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn(b"<title>Dendrite</title>", body)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

    def test_assets_have_the_right_types(self):
        for path, expected in (("/css/tokens.css", "text/css"),
                               ("/js/main.js", "text/javascript"),
                               ("/assets/icon.svg", "image/svg+xml")):
            with self.subTest(path):
                status, headers, _body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith(expected))

    def test_a_nul_byte_in_the_path_is_just_not_found(self):
        # http.client refuses to send this, so speak HTTP by hand.
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as raw:
            raw.sendall(f"GET /css/\x00.css HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())
            status_line = raw.makefile("rb").readline()
        self.assertIn(b" 404 ", status_line)

    def test_cannot_escape_the_web_root(self):
        for path in ("/../server.py", "/../../etc/passwd", "/css/../../hub.py",
                     "/%2e%2e/server.py", "/missing.js"):
            with self.subTest(path):
                self.assertEqual(self.request("GET", path)[0], 404)


class Lifetime(unittest.TestCase):
    """`dendrite gui` must not leave a server behind once the panel is closed."""

    def run_server(self, **patches):
        from dendrite import server as server_module
        for name, value in patches.items():
            original = getattr(server_module, name)
            setattr(server_module, name, value)
            self.addCleanup(setattr, server_module, name, original)
        hub = build_demo_hub()
        ready = threading.Event()
        urls = []

        def announce(url):
            urls.append(url)
            ready.set()

        thread = threading.Thread(
            target=server_module.serve, daemon=True,
            kwargs={"hub": hub, "port": 0, "exit_when_idle": True, "on_ready": announce})
        thread.start()
        self.assertTrue(ready.wait(5))
        return hub, thread, urls[0]

    def test_stops_after_the_last_viewer_leaves(self):
        hub, thread, _url = self.run_server(IDLE_EXIT_SECONDS=0.2)
        viewer = hub.subscribe()
        thread.join(1.5)
        self.assertTrue(thread.is_alive(), "stopped while someone was watching")
        hub.unsubscribe(viewer)
        thread.join(4)
        self.assertFalse(thread.is_alive(), "kept running with nobody watching")

    def test_stops_if_nobody_ever_opens_it(self):
        _hub, thread, _url = self.run_server(STARTUP_GRACE_SECONDS=0.2)
        thread.join(4)
        self.assertFalse(thread.is_alive())

    def test_a_running_panel_is_found(self):
        from dendrite.server import find_running
        _hub, _thread, url = self.run_server(STARTUP_GRACE_SECONDS=30)
        port = int(url.rsplit(":", 1)[1].strip("/"))
        self.assertEqual(find_running(port), url)

    def test_something_else_on_the_port_is_not_mistaken_for_a_panel(self):
        import io
        from dendrite.server import find_running
        for body in (b"[1, 2]", b'{"app": "other"}', b"<html>", b'"dendrite"'):
            with self.subTest(body), \
                    mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body)):
                self.assertIsNone(find_running(1))

class ClosedTab(ServerCase):
    def test_a_closed_tab_stops_counting_as_a_viewer(self):
        from dendrite import server as server_module
        original = server_module.KEEPALIVE_SECONDS
        server_module.KEEPALIVE_SECONDS = 0.05
        self.addCleanup(setattr, server_module, "KEEPALIVE_SECONDS", original)

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request("GET", "/api/events")
        reply = connection.getresponse()
        reply.fp.readline()
        hub = self.server.hub
        self.assertIsNone(hub.idle_seconds(), "an open stream is a viewer")

        # Close the socket outright, as a browser does when a tab goes away.
        reply.close()
        connection.close()
        deadline = time.monotonic() + 3
        while hub.idle_seconds() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIsNotNone(hub.idle_seconds(), "the closed stream was never noticed")


if __name__ == "__main__":
    unittest.main()
