from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
import unittest

from audio_station.auth import Authentication, COOKIE_NAME
from audio_station.demo import DemoStation
from audio_station.server import EMBED_COOKIE, EMBED_PATH, Server


class StationsEmbedTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        auth = Authentication(Path(temporary.name))
        self.password = secrets.token_urlsafe(16)
        self.full_session = auth.setup("station", self.password)
        self.server = Server(("127.0.0.1", 0), DemoStation("Salle de bain"), auth)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, *, data=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            if data is None:
                connection.request("GET", path, headers=headers or {})
            else:
                request_headers = {"Content-Type": "application/json", "X-Audio-Station": "1", **(headers or {})}
                connection.request("POST", path, json.dumps(data), request_headers)
            with connection.getresponse() as response:
                return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def login(self):
        return self.request(EMBED_PATH + "api/auth/login", data={"username": "station", "password": self.password},
                            headers={"Host": "dashboard.local", "Origin": "https://dashboard.local"})

    def test_only_the_shared_stations_view_can_be_framed(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn(b'id="multi-station-grid"', body)
        status, headers, body = self.request(EMBED_PATH)
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'self'", headers["Content-Security-Policy"])
        self.assertIn(b'id="multi-station-grid"', body)
        self.assertIn(b'id="multi-station-card"', body)
        self.assertNotIn(b'class="sidebar"', body)
        self.assertEqual(self.request(EMBED_PATH + "multi-station.js")[0], 200)
        self.assertEqual(self.request("/embed-stations.html")[0], 404)

    def test_proxy_login_uses_a_separate_cookie_with_a_scoped_path(self):
        roster = EMBED_PATH + "api/multi-station"
        full = {"Cookie": f"{COOKIE_NAME}={self.full_session}"}
        self.assertEqual(self.request(roster, headers=full)[0], 401)
        status, headers, body = self.login()
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["multiStation"])
        cookie = SimpleCookie(headers["Set-Cookie"])[EMBED_COOKIE]
        self.assertEqual(cookie["path"], EMBED_PATH)
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        embed = {"Cookie": f"{EMBED_COOKIE}={cookie.value}"}
        self.assertEqual(self.request(roster, headers=embed)[0], 200)
        self.assertEqual(self.request("/api/multi-station", headers=embed)[0], 401)
        self.assertEqual(self.request(roster, data={"action": "enable", "enabled": False}, headers=embed)[0], 403)

    def test_only_stations_and_login_routes_are_available_inside_the_embed(self):
        self.assertEqual(self.request(EMBED_PATH + "api/settings/backup")[0], 404)
        self.assertEqual(self.request(EMBED_PATH + "api/auth/setup", data={})[0], 404)
        self.assertEqual(self.request(EMBED_PATH + "api/auth/login", data={}, headers={
            "Host": "dashboard.local", "Origin": "https://another.local"
        })[0], 403)
        self.assertEqual(self.request(EMBED_PATH.rstrip("/"))[0], 308)
        self.assertEqual(self.request(EMBED_PATH + "open")[1]["Location"], "/")
