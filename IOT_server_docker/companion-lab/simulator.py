"""MQTT device simulator launched separately from the HTTP gateway."""

import json
import os
import threading
import time

import paho.mqtt.client as mqtt

from device_protocol import DEVICE_ID, TOPIC, Simulator


def main():
    device_id = os.getenv("DEVICE_ID", DEVICE_ID)
    device = Simulator(device_id)
    topic = f"{TOPIC}/{device_id}"
    lock = threading.Lock()
    mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=device_id)

    def publish(path, payload):
        mqtt_client.publish(f"{topic}/{path}", json.dumps(payload), qos=1)

    def on_connect(client, _, flags, reason, properties):
        if not reason.is_failure:
            client.subscribe(f"{TOPIC}/device/command" if device_id == DEVICE_ID
                             else f"{topic}/command", qos=1)

    def on_message(client, _, message):
        if message.retain:
            return
        try:
            request = json.loads(message.payload)
        except (ValueError, UnicodeError):
            return
        with lock:
            result = device.apply(request)
            if result is not None:
                publish("device/result" if device_id == DEVICE_ID else "result", result)
                publish("device/state" if device_id == DEVICE_ID else "state", device.snapshot())

    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message
    mqtt_client.connect_async(os.getenv("MQTT_HOST", "mosquitto"), 1883)
    mqtt_client.loop_start()
    last_read = 0
    while True:
        if mqtt_client.is_connected():
            with lock:
                timestamp = time.monotonic()
                if timestamp - last_read >= 8:
                    device.read_dht()
                    last_read = timestamp
                publish("availability", {"device_id": device_id, "source": "mock",
                                           "online": True, "at_ms": int(time.time() * 1000)})
                publish("device/state" if device_id == DEVICE_ID else "state", device.snapshot())
        time.sleep(2)


if __name__ == "__main__":
    main()
