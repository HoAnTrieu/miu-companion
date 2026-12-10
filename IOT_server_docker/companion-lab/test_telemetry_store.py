import tempfile
import unittest
from pathlib import Path

from telemetry_store import TelemetryStore, latest_reading


class TelemetryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "miu.sqlite3"
        self.store = TelemetryStore(self.path)

    def test_live_and_lab_samples_remain_separate_across_reopen(self):
        self.store.record_sample("lab", "room-sim", "boot-1", 1733700000000, 27.0, 60.0, "synthetic")
        self.store.record_sample("live", "miu-body-01", "boot-2", 1733700000001, 28.0, 61.0, "valid")
        reopened = TelemetryStore(self.path)
        self.assertEqual(reopened.recent_samples("lab", "room-sim", 5)[0]["temperature_c"], 27.0)
        self.assertEqual(reopened.recent_samples("live", "miu-body-01", 5)[0]["temperature_c"], 28.0)
        self.assertEqual(reopened.recent_samples("live", "room-sim", 5), [])

    def test_invalid_numbers_and_probe_source_are_rejected(self):
        for value in (float("nan"), float("inf"), -100.0):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.store.record_sample("live", "miu-body-01", "boot-1", 1733700000000,
                                             value, 60.0, "valid")
        with self.assertRaises(ValueError):
            self.store.record_sample("probe", "python-probe-01", "boot-1", 1733700000000,
                                     27.0, 60.0, "synthetic")
        self.assertEqual(self.store.recent_samples("live", "miu-body-01", 5), [])

    def test_duplicate_delivery_does_not_duplicate_history(self):
        sample = ("lab", "room-sim", "boot-1", 1733700000000, 27.0, 60.0, "synthetic")
        self.store.record_sample(*sample)
        self.store.record_sample(*sample)
        self.assertEqual(len(self.store.recent_samples("lab", "room-sim", 5)), 1)

    def test_history_labels_stale_and_missing_samples(self):
        self.assertEqual(latest_reading(self.store, "live", "miu-body-01", 1733700016000),
                         {"status": "no-data", "sample": None})
        self.store.record_sample("live", "miu-body-01", "boot-1",
                                 1733700000000, 27.0, 60.0, "valid")
        self.assertEqual(latest_reading(self.store, "live", "miu-body-01",
                                        1733700016000)["status"], "stale")
        self.assertEqual(latest_reading(self.store, "live", "miu-body-01",
                                        1733700001000)["status"], "fresh")

    def test_old_samples_are_pruned_after_thirteen_months(self):
        self.store.record_sample("lab", "room-sim", "first", 1733700000000, 27.0, 60.0, "synthetic")
        self.store.record_sample("live", "miu-body-01", "real", 1733700000000,
                                 26.0, 59.0, "valid")
        self.store.record_sample("lab", "room-sim", "second", 1733700000000 + 397 * 86400000,
                                 28.0, 61.0, "synthetic")
        self.assertEqual([row["boot_id"] for row in self.store.recent_samples("lab", "room-sim")],
                         ["second"])
        self.assertEqual([row["boot_id"] for row in self.store.recent_samples("live", "miu-body-01")],
                         ["real"], "lab replay must not prune live measurements")

    def test_live_samples_are_downsampled_to_reduce_sd_writes(self):
        for offset in (0, 2000, 4000, 60000):
            self.store.record_sample("live", "miu-body-01", "boot-1", 1733700000000 + offset,
                                     27.0, 60.0, "valid")
        self.assertEqual(len(self.store.recent_samples("live", "miu-body-01")), 2)


if __name__ == "__main__":
    unittest.main()
