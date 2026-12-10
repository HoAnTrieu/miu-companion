import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from auth_store import AuthStore
from lab import Handler


class AuthHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        with patch.dict(os.environ, {"MIU_INITIAL_ADMIN_PASSWORD": "test-miu-admin"}):
            self.server.auth = AuthStore(Path(folder.name) / "test.sqlite3")
        self.server.bus = SimpleNamespace(state=lambda: {"online": False}, server_key="")
        self.server.key = ""
        self.server.auth_attempts = {}
        self.server.auth_lock = threading.Lock()
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.addCleanup(self.stop)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown()
        self.worker.join(2)
        self.server.server_close()

    def call(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = Request(self.url + path, data=data, headers=headers or {})
        try:
            with urlopen(request, timeout=4) as response:
                return response.status, dict(response.headers), json.load(response)
        except HTTPError as error:
            with error:
                return error.code, dict(error.headers), json.load(error)

    def test_api_requires_session_and_mutations_require_csrf(self):
        self.assertEqual(self.call("/api/status")[0], 401)
        self.assertEqual(self.call("/api/v1/auth/login", {"username": "admin",
                                                         "password": "bad"})[0], 401)
        code, headers, login = self.call("/api/v1/auth/login",
                                         {"username": "admin", "password": "test-miu-admin"})
        self.assertEqual(code, 200)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertNotIn("test-miu-admin", json.dumps(login))
        self.assertEqual(self.call("/api/status", headers={"Cookie": cookie})[0], 200)
        self.assertEqual(self.call("/api/v1/settings/groq", {"key": "gsk_" + "x" * 22},
                                   headers={"Cookie": cookie})[0], 403)
        good = {"Cookie": cookie, "X-CSRF-Token": login["csrf"],
                "Origin": self.url}
        self.assertEqual(self.call("/api/v1/settings/groq", {"key": "gsk_" + "x" * 22},
                                   headers={**good, "Origin": "http://evil.local"})[0], 403)
        self.assertEqual(self.call("/api/v1/settings/groq", {"key": "gsk_" + "x" * 22},
                                   headers=good)[0], 200)
        self.assertEqual(self.call("/api/v1/auth/logout", {}, headers=good)[0], 200)
        self.assertEqual(self.call("/api/status", headers={"Cookie": cookie})[0], 401)

    def test_five_bad_logins_block_later_attempts_temporarily(self):
        for _ in range(5):
            self.assertEqual(self.call("/api/v1/auth/login",
                                       {"username": "admin", "password": "bad"})[0], 401)
        self.assertEqual(self.call("/api/v1/auth/login",
                                   {"username": "admin", "password": "test-miu-admin"})[0], 429)

    def test_simultaneous_bad_logins_do_not_bypass_limit(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.call(
                "/api/v1/auth/login", {"username": "admin", "password": "bad"})[0],
                range(8)))
        self.assertGreaterEqual(results.count(429), 3)
