import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

from lab import Handler
from telemetry_store import TelemetryStore


class HistoryHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = TelemetryStore(Path(folder.name) / "history.sqlite3")
        self.start = 1733700000000
        store.record_sample("live", "miu-body-01", "test", self.start, 28, 61, "valid")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.bus = SimpleNamespace(store=store)
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.addCleanup(self.stop)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown()
        self.worker.join(2)
        self.server.server_close()

    def test_series_and_export_return_only_actual_stored_readings(self):
        with urlopen(self.url + "/api/v1/telemetry/live/miu-body-01/series?period=month&now_ms=" +
                     str(self.start + 1000)) as response:
            series = json.load(response)
        self.assertEqual(series["source"], "live")
        self.assertEqual(series["points"][0]["temperature_c"], 28)
        with urlopen(self.url + "/api/v1/telemetry/live/miu-body-01/export.csv?from_ms=" +
                     str(self.start) + "&to_ms=" + str(self.start + 1000)) as response:
            csv = response.read().decode()
        self.assertIn("sampled_ms,temperature_c,humidity_pct,quality", csv)
        self.assertIn(f"{self.start},28.0,61.0,valid", csv)

    def test_invalid_range_is_rejected(self):
        with self.assertRaises(HTTPError) as exc:
            urlopen(self.url + "/api/v1/telemetry/live/miu-body-01/series?period=century")
        self.assertEqual(exc.exception.code, 400)
        exc.exception.close()

    def test_dashboard_modules_are_served_as_javascript(self):
        for module in ("auth.js", "dashboard.js"):
            with urlopen(self.url + "/" + module) as response:
                self.assertIn("javascript", response.headers["Content-Type"])
                self.assertGreater(len(response.read()), 100)
