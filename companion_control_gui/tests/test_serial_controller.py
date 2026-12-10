import json
import queue
import threading
import time
import unittest

from serial_controller import SerialController
from serial_protocol import SETTING_KEYS, parse_settings_line, parse_wifi_status, wifi_trial_command


def snapshot(**overrides):
    values = {key: True for key in SETTING_KEYS}
    values.update(overrides)
    return values


def machine_line(values):
    return "SETTINGS " + json.dumps(values, separators=(",", ":"))


class FakeSerial:
    """A deterministic in-memory stand-in; never opens a real port."""

    def __init__(self, port, baudrate, timeout, write_timeout):
        self.port = port
        self.timeout = timeout
        self.incoming = queue.Queue()
        self.writes = []
        self.closed = False
        self.lock = threading.Lock()
        self.input_resets = 0

    def write(self, data):
        text = data.decode("utf-8").strip()
        with self.lock:
            self.writes.append(text)
        if text == "settings get":
            self.incoming.put((machine_line(snapshot()) + "\r\n").encode())
        elif text == "settings set dht off":
            self.incoming.put(
                (machine_line(snapshot(dht=False)) + "\r\n").encode()
            )
        return len(data)

    def readline(self):
        if self.closed:
            return b""
        try:
            return self.incoming.get(timeout=self.timeout)
        except queue.Empty:
            return b""

    def reset_input_buffer(self):
        self.input_resets += 1
        while True:
            try:
                self.incoming.get_nowait()
            except queue.Empty:
                return

    def close(self):
        self.closed = True


class FakeSerialNoSettings(FakeSerial):
    def write(self, data):
        text = data.decode("utf-8").strip()
        with self.lock:
            self.writes.append(text)
        return len(data)


class FakeSerialMismatch(FakeSerial):
    def write(self, data):
        text = data.decode("utf-8").strip()
        with self.lock:
            self.writes.append(text)
        if text == "settings get" and self.writes.count(text) == 1:
            self.incoming.put((machine_line(snapshot()) + "\r\n").encode())
        elif text == "settings set dht off":
            # A stale snapshot arrives instead of the requested ACK.
            self.incoming.put((machine_line(snapshot()) + "\r\n").encode())
        # Deliberately do not answer the forced readback GET.
        return len(data)


class FakeSerialError(FakeSerial):
    def write(self, data):
        text = data.decode("utf-8").strip()
        with self.lock:
            self.writes.append(text)
        if text == "settings get":
            self.incoming.put((machine_line(snapshot()) + "\r\n").encode())
        elif text == "settings set dht off":
            self.incoming.put(b"ERR settings write failed\r\n")
        return len(data)


class SerialProtocolTests(unittest.TestCase):
    def test_wifi_profile_preserves_spaces_and_rejects_command_delimiters(self):
        self.assertEqual(wifi_trial_command("Nhà Miu", " pass word ", "192.168.137.1"),
                         "wifi try 192.168.137.1\tNhà Miu\t pass word ")
        with self.assertRaises(ValueError):
            wifi_trial_command("Miu\nwifi save", "password", "192.168.137.1")
        with self.assertRaises(ValueError):
            wifi_trial_command("á" * 17, "password", "192.168.137.1")
        with self.assertRaises(ValueError):
            wifi_trial_command("Miu", "password", "192.168.137.999")

    def test_wifi_status_requires_valid_device_confirmation(self):
        self.assertEqual(parse_wifi_status("WIFI_CONFIG ready 192.168.137.24 192.168.137.1"),
                         ("ready", "192.168.137.24", "192.168.137.1"))
        self.assertIsNone(parse_wifi_status("WIFI_CONFIG ready 0.0.0.0 192.168.137.1"))
        self.assertIsNone(parse_wifi_status("WIFI_CONFIG ready not-an-ip 192.168.137.1"))

    def test_only_exact_valid_snapshot_is_accepted(self):
        expected = snapshot(dht=False)
        self.assertEqual(parse_settings_line(machine_line(expected)), expected)
        self.assertEqual(parse_settings_line((machine_line(expected) + "\r\n").encode()), expected)
        self.assertIsNone(parse_settings_line("log SETTINGS " + json.dumps(expected)))
        self.assertIsNone(parse_settings_line('SETTINGS {"dht":1}'))
        self.assertIsNone(parse_settings_line(machine_line({**expected, "extra": True})))
        self.assertIsNone(parse_settings_line("SETTINGS " + json.dumps(
            {key: "true" for key in SETTING_KEYS}
        )))
        self.assertIsNone(parse_settings_line(b"\xff"))


class SerialControllerTests(unittest.TestCase):
    def setUp(self):
        self.created = []

        def factory(**kwargs):
            fake = FakeSerial(**kwargs)
            self.created.append(fake)
            return fake

        self.controller = SerialController(
            serial_factory=factory, settings_timeout=0.1,
            settings_retries=2, read_interval=0.01,
        )

    def tearDown(self):
        self.controller.close()
        self.controller._thread.join(timeout=1)

    def wait_for(self, kind, timeout=1.5):
        deadline = time.monotonic() + timeout
        found = []
        while time.monotonic() < deadline:
            try:
                event = self.controller.events.get(timeout=0.03)
            except queue.Empty:
                continue
            found.append(event)
            if event["type"] == kind:
                return event, found
        self.fail(f"Timed out waiting for {kind}; saw {found!r}")

    def test_connect_queries_and_only_snapshot_enables_actual_settings(self):
        self.controller.connect("COM5")
        settings_event, events = self.wait_for("settings")
        try:
            while not any(event.get("state") == "connected" for event in events):
                events.append(self.controller.events.get(timeout=0.1))
        except queue.Empty:
            self.fail(f"Settings acknowledged without connected state: {events!r}")
        self.assertEqual(settings_event["values"], snapshot())
        self.assertTrue(any(event.get("state") == "connected" for event in events))
        self.assertIn("settings get", self.created[0].writes)

    def test_wifi_trial_sends_credentials_without_emitting_them(self):
        self.controller.connect("COM5")
        self.wait_for("settings")
        self.controller.try_wifi("Test WiFi", "private-password", "192.168.137.1")
        event, _ = self.wait_for("tx")
        self.assertEqual(event["line"], "wifi try [ẩn thông tin Wi-Fi]")
        self.assertIn("wifi try 192.168.137.1\tTest WiFi\tprivate-password",
                      self.created[0].writes)

    def test_toggle_uses_ack_snapshot_not_requested_value(self):
        self.controller.connect("COM5")
        self.wait_for("settings")
        self.controller.set_feature("dht", False)
        settings_event, events = self.wait_for("settings")
        self.assertFalse(settings_event["values"]["dht"])
        self.assertIn("settings set dht off", self.created[0].writes)
        self.assertTrue(any(event["type"] == "tx" for event in events))

    def test_reconnect_discards_old_snapshot_and_queries_new_port(self):
        self.controller.connect("COM5")
        self.wait_for("settings")
        first = self.created[0]
        self.controller.connect("COM6")
        settings_event, _events = self.wait_for("settings")
        self.assertEqual(settings_event["values"], snapshot())
        self.assertTrue(first.closed)
        self.assertEqual(len(self.created), 2)
        self.assertEqual(self.created[1].port, "COM6")
        self.assertEqual(self.created[1].writes[0], "settings get")

    def test_missing_snapshot_retries_then_marks_stale(self):
        self.controller.close()
        self.controller._thread.join(timeout=1)
        fake_ports = []

        def no_settings_factory(**kwargs):
            fake = FakeSerialNoSettings(**kwargs)
            fake_ports.append(fake)
            return fake

        self.controller = SerialController(
            serial_factory=no_settings_factory,
            settings_timeout=0.04, settings_retries=2, read_interval=0.005,
        )
        self.controller.connect("COM7")
        state, events = self.wait_for("state")
        while state.get("state") != "stale":
            try:
                state = self.controller.events.get(timeout=0.2)
                events.append(state)
            except queue.Empty:
                self.fail("Never transitioned to stale after missing snapshot")
        self.assertEqual(state["state"], "stale")
        self.assertEqual(len(fake_ports), 1)
        self.assertEqual(fake_ports[0].writes, ["settings get", "settings get"])
        self.assertEqual(
            [event["line"] for event in events if event["type"] == "tx"],
            ["settings get", "settings get"],
        )

    def test_set_is_refused_when_no_current_snapshot(self):
        self.controller.set_feature("dht", False)
        event, _ = self.wait_for("error")
        self.assertIn("chưa có cấu hình", event["message"].lower())
        self.assertEqual(self.created, [])

    def test_disconnect_cancels_settings_wait_and_closes_port(self):
        self.controller.close()
        self.controller._thread.join(timeout=1)
        fake_ports = []
        self.controller = SerialController(
            serial_factory=lambda **kwargs: fake_ports.append(
                FakeSerialNoSettings(**kwargs)
            ) or fake_ports[-1],
            settings_timeout=1.0, settings_retries=3, read_interval=0.01,
        )
        self.controller.connect("COM8")
        self.wait_for("state")  # opening
        self.controller.disconnect()
        deadline = time.monotonic() + 0.4
        states = []
        while time.monotonic() < deadline:
            try:
                event = self.controller.events.get(timeout=0.04)
            except queue.Empty:
                continue
            if event["type"] == "state":
                states.append(event["state"])
                if event["state"] == "disconnected":
                    break
        self.assertIn("disconnected", states)
        self.assertEqual(len(fake_ports), 1)
        self.assertTrue(fake_ports[0].closed)

    def test_mismatched_set_snapshot_is_not_ack_and_forces_readback(self):
        self.controller.close()
        self.controller._thread.join(timeout=1)
        fake_ports = []

        def factory(**kwargs):
            fake = FakeSerialMismatch(**kwargs)
            fake_ports.append(fake)
            return fake

        self.controller = SerialController(
            serial_factory=factory, settings_timeout=0.05,
            settings_retries=2, read_interval=0.005,
        )
        self.controller.connect("COM9")
        self.wait_for("settings")
        connected, _ = self.wait_for("state")
        self.assertEqual(connected["state"], "connected")
        # Discard the initial connection events before inspecting the toggle ACK.
        while True:
            try:
                self.controller.events.get_nowait()
            except queue.Empty:
                break

        self.controller.set_feature("dht", False)
        observed = []
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                event = self.controller.events.get(timeout=0.03)
            except queue.Empty:
                continue
            observed.append(event)
            if event["type"] == "state" and event["state"] == "stale":
                # The set mismatch marks stale; subsequent readback has no reply.
                if fake_ports[0].writes.count("settings get") == 2:
                    break

        self.assertEqual(
            fake_ports[0].writes,
            ["settings get", "settings set dht off", "settings get"],
        )
        self.assertGreaterEqual(fake_ports[0].input_resets, 2)
        self.assertFalse(any(event["type"] == "settings" for event in observed))
        self.assertFalse(any(
            event["type"] == "state" and event["state"] == "connected"
            for event in observed
        ))
        self.assertTrue(any(event["type"] == "error" for event in observed))
        self.assertTrue(any(
            event["type"] == "state" and event["state"] == "stale"
            for event in observed
        ))

    def test_err_stops_set_wait_without_repeated_readback(self):
        self.controller.close()
        self.controller._thread.join(timeout=1)
        fake_ports = []

        def factory(**kwargs):
            fake = FakeSerialError(**kwargs)
            fake_ports.append(fake)
            return fake

        self.controller = SerialController(
            serial_factory=factory, settings_timeout=0.2,
            settings_retries=3, read_interval=0.005,
        )
        self.controller.connect("COM10")
        self.wait_for("settings")
        self.wait_for("state")
        while True:
            try:
                self.controller.events.get_nowait()
            except queue.Empty:
                break

        started = time.monotonic()
        self.controller.set_feature("dht", False)
        observed = []
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            try:
                event = self.controller.events.get(timeout=0.03)
            except queue.Empty:
                continue
            observed.append(event)
            if event["type"] == "state" and event["state"] == "stale":
                break

        self.assertLess(time.monotonic() - started, 0.15)
        self.assertEqual(
            fake_ports[0].writes, ["settings get", "settings set dht off"]
        )
        self.assertTrue(any(
            event["type"] == "error" and "ERR" in event["message"]
            for event in observed
        ))
        self.assertTrue(any(
            event["type"] == "state" and event["state"] == "stale"
            for event in observed
        ))


if __name__ == "__main__":
    unittest.main()
