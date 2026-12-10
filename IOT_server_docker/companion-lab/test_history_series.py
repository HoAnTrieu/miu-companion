import tempfile
import unittest
from pathlib import Path

from telemetry_store import TelemetryStore


class HistorySeriesTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = TelemetryStore(Path(self.folder.name) / "series.sqlite3")
        self.start = 1733700000000

    def add(self, when, temp, env="live", device="miu-body-01"):
        self.store.record_sample(env, device, "boot", when, temp, 60, "valid" if env == "live" else "synthetic")

    def test_month_history_keeps_real_readings_beyond_seven_days(self):
        self.add(self.start, 20)
        self.add(self.start + 10 * 86400000, 24)
        rows = self.store.series("live", "miu-body-01", "month",
                                 self.start + 10 * 86400000 + 1000)
        self.assertEqual([row["temperature_c"] for row in rows], [20, 24])

    def test_hour_day_and_month_aggregate_real_data_only(self):
        self.add(self.start, 20)
        self.add(self.start + 61000, 22)
        self.add(self.start + 122000, 24)
        self.add(self.start, 42, "lab", "room-sim")
        hour = self.store.series("live", "miu-body-01", "hour", self.start + 123000)
        day = self.store.series("live", "miu-body-01", "day", self.start + 123000)
        self.assertEqual(len(hour), 3)
        self.assertEqual(sum(point["count"] for point in day), 3)
        self.assertEqual(sum(point["temperature_c"] * point["count"] for point in day), 66)
        self.assertTrue(all(point["temperature_c"] < 40 for point in hour))

    def test_range_query_is_bounded_and_excludes_lab_data(self):
        self.add(self.start, 20)
        self.add(self.start + 61000, 22)
        self.add(self.start + 61000, 33, "lab", "room-sim")
        rows = self.store.history("live", "miu-body-01", self.start, self.start + 70000)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["temperature_c"], 22)
        with self.assertRaises(ValueError):
            self.store.history("live", "miu-body-01", self.start + 1, self.start)
