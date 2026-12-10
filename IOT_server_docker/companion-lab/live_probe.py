"""Bounded MQTT round-trip probe; never publishes to device/control topics."""

import argparse
import json
import os
import re
import threading
import time
from uuid import uuid4


def probe_topic(nonce: str, channel: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{6,32}", nonce) or channel != "telemetry":
        raise ValueError("Probe accepts only isolated telemetry topics.")
    return f"miu/v1/probe/{nonce}/telemetry"


def build_probe_payload(device_id: str, timestamp_ms: int) -> dict:
    return {"v": 1, "device_id": device_id, "source": "probe",
            "sampled_ms": timestamp_ms, "temperature_c": 27.0,
            "humidity_pct": 60.0, "quality": "synthetic"}


def round_trip(host: str, port: int, username: str = "", password: str = "",
               timeout: float = 8) -> str:
    import paho.mqtt.client as mqtt

    nonce = uuid4().hex[:12]
    topic = probe_topic(nonce, "telemetry")
    payload = build_probe_payload("python-probe-01", time.time_ns() // 1_000_000)
    connected = threading.Event()
    received = threading.Event()
    failed = threading.Event()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"miu-probe-{nonce}")
    if username:
        client.username_pw_set(username, password)

    def on_connect(connection, _userdata, _flags, reason_code, _properties):
        if reason_code.is_failure:
            failed.set()
        else:
            connection.subscribe(topic, qos=1)
            connected.set()

    def on_message(_connection, _userdata, message):
        if message.topic == topic and not message.retain:
            try:
                if json.loads(message.payload) == payload:
                    received.set()
            except (UnicodeError, ValueError):
                pass

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=20)
    client.loop_start()
    try:
        if not connected.wait(timeout) or failed.is_set():
            raise TimeoutError("MQTT connect/subscribe failed or rejected.")
        published = client.publish(topic, json.dumps(payload), qos=1, retain=False)
        published.wait_for_publish(timeout=timeout)
        if not received.wait(timeout):
            raise TimeoutError("MQTT probe was not received on its isolated topic.")
    finally:
        client.disconnect()
        client.loop_stop()
    return topic


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()
    topic = round_trip(args.host, args.port,
                       os.getenv("MIU_MQTT_USER", ""), os.getenv("MIU_MQTT_PASSWORD", ""))
    print(f"MQTT round trip OK: {topic} (synthetic; no actuator commands)")


if __name__ == "__main__":
    main()
