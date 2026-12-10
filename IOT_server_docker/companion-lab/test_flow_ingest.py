import json
import unittest
from pathlib import Path


class FlowIngestTests(unittest.TestCase):
    def test_live_command_routes_only_documented_device_capabilities(self):
        nodes = json.loads((Path(__file__).parent / "flows.json").read_text(encoding="utf-8"))
        by_id = {node["id"]: node for node in nodes}
        for node_id, allowed in (("live-body-validate", ("face.set", "servo.set")),
                                 ("live-room-validate", ("dht.sample", "ir.learn", "ir.list", "ir.replay"))):
            validator = by_id[node_id]
            self.assertEqual(validator["type"], "function")
            for action in allowed:
                self.assertIn(action, validator["func"])
            self.assertIn("expires_ms", validator["func"])
            self.assertIn("retain", validator["func"])

    def test_room_command_flow_allows_only_bounded_ir_actions(self):
        nodes = json.loads((Path(__file__).parent / "flows.json").read_text(encoding="utf-8"))
        validator = next(node for node in nodes if node["id"] == "room-validate")
        self.assertIn("ir.learn", validator["func"])
        self.assertIn("ir.replay", validator["func"])
        self.assertNotIn("audio.play", validator["func"])
    def test_room_state_reaches_validated_nodered_ingest_not_an_actuator(self):
        nodes = json.loads((Path(__file__).parent / "flows.json").read_text(encoding="utf-8"))
        incoming = next(node for node in nodes if node["type"] == "mqtt in" and
                        node["topic"] == "smartroom/lab/companion/room-sim/state")
        by_id = {node["id"]: node for node in nodes}
        validator = by_id[incoming["wires"][0][0]]
        self.assertEqual(validator["type"], "function")
        self.assertIn("source", validator["func"])
        out = by_id[validator["wires"][0][0]]
        self.assertEqual(out["type"], "mqtt out")
        self.assertEqual(out["topic"], "smartroom/lab/companion/room-sim/ingest")
        self.assertNotIn("command", out["topic"])

    def test_live_state_forwards_only_valid_dht_to_ingest(self):
        nodes = json.loads((Path(__file__).parent / "flows.json").read_text(encoding="utf-8"))
        incoming = next(node for node in nodes if node["type"] == "mqtt in" and
                        node["topic"] == "miu/v1/live/miu-body-01/state")
        by_id = {node["id"]: node for node in nodes}
        validator = by_id[incoming["wires"][0][0]]
        self.assertEqual(validator["type"], "function")
        self.assertIn("quality", validator["func"])
        out = by_id[validator["wires"][0][0]]
        self.assertEqual(out["topic"], "miu/v1/live/miu-body-01/ingest")


if __name__ == "__main__":
    unittest.main()
