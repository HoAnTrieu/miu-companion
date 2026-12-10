import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

from lab import LabBus


class MqttConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.env = {"MIU_DB_PATH": str(self.directory / "data.sqlite")}
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        client = patch("paho.mqtt.client.Client")
        self.client = client.start().return_value
        self.addCleanup(client.stop)

    def test_live_only_broker_auth_and_subscriptions(self):
        password = self.directory / "password"
        password.write_text("test-secret\n", encoding="utf-8")
        os.environ.update(MIU_MQTT_USER="miu-web", MIU_MQTT_PASSWORD_FILE=str(password),
                          MIU_LIVE_ENABLED="true", MIU_MQTT_LIVE_ONLY="true",
                          MQTT_HOST="mosquitto")
        bus = LabBus()
        self.assertEqual(self.client.method_calls[:2], [
            call.username_pw_set("miu-web", "test-secret"), call.connect_async("mosquitto", 1883),
        ])
        bus.on_connect(self.client, None, None, SimpleNamespace(is_failure=False), None)
        self.assertEqual(set(self.client.subscribe.call_args.args[0]), {
            ("miu/v1/live/miu-body-01/state", 1), ("miu/v1/live/miu-body-01/ingest", 1),
            ("miu/v1/live/miu-body-01/routed", 1), ("miu/v1/live/miu-body-01/result", 1),
            ("miu/v1/live/room-01/routed", 1), ("miu/v1/live/room-01/result", 1),
        })

    def test_incomplete_broker_auth_fails_before_connect(self):
        os.environ["MIU_MQTT_USER"] = "miu-web"
        with self.assertRaisesRegex(ValueError, "MQTT"):
            LabBus()
        self.client.connect_async.assert_not_called()

    def test_lab_broker_keeps_legacy_subscriptions_without_auth(self):
        bus = LabBus()
        self.client.username_pw_set.assert_not_called()
        bus.on_connect(self.client, None, None, SimpleNamespace(is_failure=False), None)
        self.assertIn(("smartroom/lab/companion/room-sim/ingest", 1),
                      self.client.subscribe.call_args.args[0])
