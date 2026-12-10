"""The live broker probe must not be able to address actuators."""

import unittest

from live_probe import build_probe_payload, probe_topic


class LiveProbeTests(unittest.TestCase):
    def test_probe_topic_isolated_from_live_commands(self):
        self.assertEqual(probe_topic("7ac231", "telemetry"),
                         "miu/v1/probe/7ac231/telemetry")
        for forbidden in ("command", "request", "ir", "servo", "result", "state"):
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(ValueError):
                    probe_topic("7ac231", forbidden)
        with self.assertRaises(ValueError):
            probe_topic("../miu/v1/live/miu-body-01", "telemetry")

    def test_probe_payload_is_always_labeled_nonphysical(self):
        self.assertEqual(build_probe_payload("python-probe-01", 1733700000000),
                         {"v": 1, "device_id": "python-probe-01",
                          "source": "probe", "sampled_ms": 1733700000000,
                          "temperature_c": 27.0, "humidity_pct": 60.0,
                          "quality": "synthetic"})


if __name__ == "__main__":
    unittest.main()
