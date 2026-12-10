import tempfile
import threading
import unittest
import urllib.request
import json
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from lab import Handler, LabBus
from telemetry_store import TelemetryStore, ingest_state


class TelemetryIngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = TelemetryStore(Path(self.temp.name) / "samples.sqlite3")

    def test_lab_ingest_uses_only_matching_room_state(self):
        body = {"v": 1, "device_id": "room-sim", "source": "mock",
                "boot_id": "boot-123", "dht": {"temperature_c": 28.4,
                "humidity_pct": 64.0, "sampled_ms": 1733700000000}}
        topic = "smartroom/lab/companion/room-sim/ingest"
        self.assertTrue(ingest_state(topic, body, self.store))
        self.assertTrue(ingest_state(topic, body, self.store))
        self.assertEqual(len(self.store.recent_samples("lab", "room-sim")), 1)
        self.assertFalse(ingest_state(topic, {**body, "source": "probe"}, self.store))
        self.assertFalse(ingest_state(topic, {**body, "device_id": "miu-body-sim"}, self.store))

    def test_live_ingest_requires_real_valid_reading(self):
        body = {"v": 1, "device_id": "miu-body-01", "source": "live", "boot_id": "abc",
                "uptime_ms": 10000,
                "dht": {"temperature_c": 27.6, "humidity_pct": 61.0,
                        "sampled_uptime_ms": 9000, "quality": "valid"}}
        topic = "miu/v1/live/miu-body-01/ingest"
        self.assertTrue(ingest_state(topic, body, self.store, received_ms=1733700000000))
        self.assertEqual(self.store.recent_samples("live", "miu-body-01")[0]["temperature_c"], 27.6)
        self.assertEqual(self.store.recent_samples("live", "miu-body-01")[0]["sampled_ms"],
                         1733699999000)
        self.assertFalse(ingest_state(topic, {**body, "dht": {**body["dht"], "quality": "stale"}},
                                      self.store, received_ms=1733700000000))
        self.assertFalse(ingest_state(topic, {**body, "dht": {**body["dht"],
                                                            "temperature_c": 0, "humidity_pct": 0}},
                                      self.store, received_ms=1733700000000))
        self.assertFalse(ingest_state(topic, {**body, "dht": {**body["dht"],
                                                            "sampled_uptime_ms": 10001}},
                                      self.store, received_ms=1733700000000))
        self.assertFalse(ingest_state("miu/v1/probe/python-probe-01/ingest", body, self.store,
                                      received_ms=1733700000000))

    def test_gateway_persists_only_nodered_forwarded_lab_state(self):
        bus = LabBus.__new__(LabBus)
        bus.store = self.store
        bus.live_enabled = False
        import threading
        bus.lock = threading.Condition()
        bus.reported = None
        bus.devices = {}
        bus.pending = {}
        body = {"v": 1, "device_id": "room-sim", "source": "mock", "boot_id": "boot-123",
                "dht": {"temperature_c": 28.4, "humidity_pct": 64.0,
                        "sampled_ms": 1733700000000}}
        import json
        bus.on_message(None, None, SimpleNamespace(
            topic="smartroom/lab/companion/room-sim/ingest", payload=json.dumps(body).encode(),
            retain=False))
        self.assertEqual(self.store.recent_samples("lab", "room-sim")[0]["temperature_c"], 28.4)

    def test_http_telemetry_reports_no_data_without_inventing_measurement(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        try:
            server.bus = SimpleNamespace(store=self.store)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/v1/telemetry/lab/room-sim") as response:
                result = json.load(response)
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()
        self.assertEqual(result["status"], "no-data")
        self.assertIsNone(result["sample"])

    def test_live_state_does_not_replace_lab_or_accept_retained_messages(self):
        bus = LabBus.__new__(LabBus)
        bus.store = self.store
        bus.live_enabled = True
        bus.live_state = None
        bus.live_seen = None
        bus.lock = threading.Condition()
        body = {"v": 1, "device_id": "miu-body-01", "source": "live",
                "boot_id": "b1", "uptime_ms": 10000,
                "dht": {"quality": "valid", "temperature_c": 28.4,
                        "humidity_pct": 64.0, "sampled_uptime_ms": 9000}}
        topic = "miu/v1/live/miu-body-01/state"
        bus.on_message(None, None, SimpleNamespace(
            topic=topic, payload=json.dumps(body).encode(), retain=True))
        self.assertIsNone(bus.live_state)
        bus.on_message(None, None, SimpleNamespace(
            topic=topic, payload=json.dumps(body).encode(), retain=False))
        self.assertEqual(bus.live_state["device_id"], "miu-body-01")
        self.assertEqual(self.store.recent_samples("live", "miu-body-01"), [],
                         "Node-RED ingest, not raw MQTT state, must write the database")

    def test_live_endpoint_distinguishes_current_reading_from_saved_sample(self):
        bus = LabBus.__new__(LabBus)
        bus.store = self.store
        bus.live_enabled = True
        bus.lock = threading.Condition()
        bus.live_seen = None
        bus.live_state = None
        now = time.time_ns() // 1_000_000
        self.store.record_sample("live", "miu-body-01", "b1", now - 40000, 26.5, 55, "valid")
        state = {"v": 1, "device_id": "miu-body-01", "source": "live",
                 "boot_id": "b1", "uptime_ms": 100000,
                 "dht": {"quality": "valid", "temperature_c": 28.4,
                         "humidity_pct": 64, "sampled_uptime_ms": 99000}}
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.bus = bus
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            def get_reading():
                path = f"http://127.0.0.1:{server.server_port}/api/v1/telemetry/live/miu-body-01"
                with urllib.request.urlopen(path, timeout=2) as response:
                    return json.load(response)

            def publish(dht):
                bus.on_message(None, None, SimpleNamespace(
                    topic="miu/v1/live/miu-body-01/state",
                    payload=json.dumps({**state, "dht": dht}).encode(), retain=False))

            publish(state["dht"])
            reading = get_reading()
            self.assertTrue(reading["online"])
            self.assertEqual(reading["status"], "stale")
            self.assertEqual(reading["sample"]["temperature_c"], 26.5)
            self.assertEqual(reading["current"]["status"], "fresh")
            self.assertEqual(reading["current"]["sample"]["temperature_c"], 28.4)
            with bus.lock:
                bus.live_seen -= 6.5
            reading = get_reading()
            self.assertTrue(reading["online"])
            self.assertEqual(reading["current"], {"status": "stale", "sample": None})
            publish({**state["dht"], "humidity_pct": 100})
            self.assertIsNone(get_reading()["current"]["sample"])
            publish(state["dht"])
            with bus.lock:
                bus.live_seen -= 8
            reading = get_reading()
            self.assertFalse(reading["online"])
            self.assertIsNone(reading["current"]["sample"])
            self.assertEqual(len(self.store.recent_samples("live", "miu-body-01")), 1)
        finally:
            server.shutdown()
            worker.join(2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
