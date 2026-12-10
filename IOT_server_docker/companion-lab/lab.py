import json
import os
import random
import re
import threading
import time
import io
import wave
import struct
import math
import socket
import secrets
import csv
from http.cookies import SimpleCookie
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener, urlopen
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from device_protocol import DEVICE_ID, DEVICES, EXPRESSIONS, TOPIC, action_intent, command, motion_intent
from telemetry_store import TelemetryStore, current_live_reading, ingest_state, latest_reading
from voice import DEFAULT_VOICE, MAX_BODY, MAX_WAV, voice_request
from auth_store import AuthStore
from speech_codec import wav_to_mulaw_16k

MODEL = "openai/gpt-oss-120b"
WEB = Path(__file__).parent / "web"
FACE_MOODS = ("neutral", "warm", "gentle", "playful", "curious")
MAX_COMPLETION_TOKENS = 1500
MAX_HISTORY_CHARS = 3000
MAX_STORY_CONTEXT_CHARS = 1200
MAX_STORY_TAIL_CHARS = 600
MAX_DEVICE_SPEECH_BYTES = 48000  # 3 seconds at 16 kHz μ-law; leave heap for Wi-Fi/I2S.
SAMPLE_ACTIONS = {"dht": "dht.sample", "ir": "ir.receive",
                  "face": "face.set", "servo": "servo.set"}


def read_face_profile():
    path = WEB.parent / "FaceProfile.inc"
    if not path.is_file():
        path = (WEB.parent.parent.parent / "ESP32-khung-code" /
                "oled-face" / "oled_face" / path.name)
    poses, timing = {}, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        kind, _, values = line.partition("(")
        if kind in ("FACE_POSE", "FACE_TIME"):
            name, *numbers = (part.strip() for part in values.removesuffix(")").split(","))
            if kind == "FACE_POSE":
                poses[name] = list(map(int, numbers))
            else:
                timing[name] = int(numbers[0])
    return {"poses": poses, "timing": timing}


FACE_PROFILE = read_face_profile()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sample(kind, controls=None):
    if kind == "dht":
        values = {"temperature_c": random.randint(265, 305) / 10,
                  "humidity_pct": random.randint(55, 76)}
    elif kind == "ir":
        values = {"protocol": "NEC", "address": "0x00FF",
                  "command": random.choice(["0x45", "0x46", "0x47"])}
    elif kind == "face":
        expression = controls.get("expression") if isinstance(controls, dict) else None
        if expression not in EXPRESSIONS:
            raise ValueError("Biểu cảm OLED không hợp lệ.")
        values = {"expression": expression}
    elif kind == "servo":
        fields = ("pan_angle", "tilt_angle")
        angles = [controls.get(field) for field in fields] if isinstance(controls, dict) else []
        if len(angles) != 2 or any(type(angle) is not int or not 60 <= angle <= 120
                                   for angle in angles):
            raise ValueError("Pan và tilt phải là góc nguyên từ 60° đến 120°.")
        values = dict(zip(fields, angles))
    else:
        raise ValueError("Loại mẫu không hợp lệ.")
    return {"kind": kind, "id": uuid4().hex, "sent_at": now(), "source": "mock", **values}


def mock_reply(message, readings):
    message = message.casefold()
    if any(term in message for term in ("nhiệt", "ẩm", "phòng")):
        dht = readings.get("dht")
        if dht is None:
            return "Mình chưa có mẫu DHT11. Hãy bấm «Gửi mẫu DHT11»."
        return (f"Mẫu giả lập mới nhất: {dht['temperature_c']} °C, "
                f"độ ẩm {dht['humidity_pct']} %RH.")
    if any(term in message for term in ("ir", "remote", "hồng ngoại")):
        ir = readings.get("ir")
        if ir is None:
            return "Mình chưa có sự kiện IR. Hãy bấm «Gửi mã IR»."
        return f"Sự kiện IR giả lập mới nhất: {ir['protocol']} · mã {ir['command']}."
    if any(term in message for term in ("hôm nay anh mệt", "anh buồn", "anh căng thẳng")):
        return "Em nghe đây anh. Anh muốn kể bé nghe thêm về hôm nay không?"
    if message.startswith(("chào", "xin chào", "bé ơi")):
        return "Em đây anh. Hôm nay anh có chuyện gì kể bé nghe không?"
    return "Bé đang dùng phản hồi mẫu. Anh có thể hỏi bé nhiệt độ, độ ẩm hoặc mã IR mới nhất nha."


class LabError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


MAX_LIVE_MULAW = 8000 * 8


def decode_mulaw_8k(payload: bytes) -> bytes:
    """Expand G.711 μ-law bytes to little-endian 8 kHz mono PCM16."""
    samples = []
    for encoded in payload:
        value = (~encoded) & 0xff
        magnitude = (((value & 15) << 3) + 132) << ((value >> 4) & 7)
        sample = magnitude - 132
        samples.append(-sample if value & 0x80 else sample)
    return struct.pack("<%dh" % len(samples), *samples)


class LabBus:
    def __init__(self):
        import paho.mqtt.client as mqtt

        self.lock = threading.Condition()
        self.connected = False
        self.latest = {}
        self.pending = {}
        self.reported = None
        self.last_heartbeat = None
        self.devices = {}
        self.live_enabled = os.getenv("MIU_LIVE_ENABLED", "false").lower() == "true"
        self.mqtt_live_only = os.getenv("MIU_MQTT_LIVE_ONLY", "false").lower() == "true"
        if self.mqtt_live_only and not self.live_enabled:
            raise ValueError("MQTT live-only mode requires MIU_LIVE_ENABLED.")
        self.live_state = None
        self.live_seen = None
        self.audio_sessions = {}
        self.audio_results = {}
        self.audio_reply = None
        self.voice_url = os.getenv("VIENEU_URL", "").strip().rstrip("/")
        self.store = TelemetryStore(os.getenv("MIU_DB_PATH", "/app/data/miu.sqlite3"))
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_message = self.on_message
        mqtt_user = os.getenv("MIU_MQTT_USER")
        mqtt_password_file = os.getenv("MIU_MQTT_PASSWORD_FILE")
        if mqtt_user is not None or mqtt_password_file is not None:
            if not mqtt_user or not mqtt_password_file:
                raise ValueError("MQTT requires both a username and a password file.")
            try:
                password = Path(mqtt_password_file).read_text(encoding="utf-8").rstrip("\r\n")
            except (OSError, UnicodeError):
                raise ValueError("MQTT password file is unreadable.") from None
            if not password:
                raise ValueError("MQTT password file is empty.")
            self.client.username_pw_set(mqtt_user, password)
        self.client.connect_async(os.getenv("MQTT_HOST", "mosquitto"), 1883)
        self.client.loop_start()

    def on_connect(self, client, _, flags, reason, properties):
        if not reason.is_failure:
            lab_topics = [
                (f"{TOPIC}/{path}", 1) for path in ("routed", "device/result", "device/state")
            ] + [
                (f"{TOPIC}/{device_id}/{path}", 1)
                for device_id in DEVICES for path in ("routed", "result", "state")
            ] + [(f"{TOPIC}/room-sim/ingest", 1)]
            live_topics = [
                ("miu/v1/live/miu-body-01/state", 1),
                ("miu/v1/live/miu-body-01/ingest", 1),
                ("miu/v1/live/miu-body-01/routed", 1),
                ("miu/v1/live/miu-body-01/result", 1),
                ("miu/v1/live/room-01/routed", 1),
                ("miu/v1/live/room-01/result", 1),
            ] if self.live_enabled else []
            client.subscribe(([] if self.mqtt_live_only else lab_topics) + live_topics)

    def on_subscribe(self, client, _, mid, reasons, properties):
        with self.lock:
            self.connected = bool(reasons) and all(not reason.is_failure for reason in reasons)

    def on_disconnect(self, client, _, flags, reason, properties):
        with self.lock:
            self.connected = False
            self.lock.notify_all()

    def on_message(self, client, _, message):
        try:
            body = json.loads(message.payload)
            if not isinstance(body, dict) or body.get("v") != 1 or message.retain:
                return
        except ValueError:
            return
        if self.live_enabled and message.topic == "miu/v1/live/miu-body-01/state":
            if (body.get("device_id") == "miu-body-01" and
                    body.get("source") == "live" and isinstance(body.get("boot_id"), str) and
                    type(body.get("uptime_ms")) is int):
                with self.lock:
                    self.live_state = body
                    self.live_seen = time.monotonic()
            return
        if self.live_enabled and message.topic in (
                "miu/v1/live/miu-body-01/routed",
                "miu/v1/live/miu-body-01/result"):
            event_id = body.get("id")
            with self.lock:
                record = self.pending.get(event_id)
                if record and message.topic.endswith("/routed"):
                    record["node_red_at"] = body.get("node_red_at")
                elif record and message.topic.endswith("/result"):
                    record["result"] = body
                self.lock.notify_all()
            return
        if self.live_enabled and message.topic == "miu/v1/live/miu-body-01/ingest":
            ingest_state(message.topic, body, self.store)
            return
        if body.get("device_id") not in (*DEVICES, DEVICE_ID):
            return
        if message.topic == f"{TOPIC}/room-sim/ingest" and not message.retain:
            ingest_state(message.topic, body, self.store)
            return
        with self.lock:
            if message.topic in (f"{TOPIC}/device/state", *(f"{TOPIC}/{d}/state" for d in DEVICES)):
                if body.get("source") == "mock" and body.get("device_id") in (*DEVICES, DEVICE_ID):
                    self.reported = body
                    self.last_heartbeat = time.monotonic()
                    self.devices[body["device_id"]] = {"device": body,
                                                        "seen": self.last_heartbeat}
                return
            event_id = body.get("id")
            if not isinstance(event_id, str) or event_id not in self.pending:
                return
            record = self.pending[event_id]
            if message.topic.endswith("/routed"):
                if isinstance(body.get("node_red_at"), str):
                    record["node_red_at"] = body["node_red_at"]
            elif (message.topic.endswith(("/device/result", "/result")) and
                  body.get("status") in ("applied", "rejected") and
                  body.get("action") == record["action"]):
                record["result"] = body
            self.lock.notify_all()

    def accept_live_recording(self, payload: bytes) -> str:
        if not self.live_enabled:
            raise LabError(503, "ESP32 live chưa bật.")
        if not 2800 <= len(payload) <= MAX_LIVE_MULAW:
            raise LabError(422, "Bản ghi quá ngắn hoặc vượt 8 giây.")
        pcm = normalize_pcm16(decode_mulaw_8k(payload))
        session_id = uuid4().hex
        with self.lock:
            self.audio_reply = None
            self.audio_results["miu-body-01"] = {
                "status": "processing", "samples": len(payload),
                "id": session_id,
            }
        threading.Thread(target=self.process_live_audio,
                         args=(pcm, session_id, 8000), daemon=True).start()
        return session_id

    def process_live_audio(self, pcm, session_id=None, sample_rate=16000):
        session_id = session_id or uuid4().hex
        spoken_candidates = ()
        try:
            if sample_rate == 16000:
                pcm = normalize_pcm16(pcm)
            wav = io.BytesIO()
            with wave.open(wav, "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(sample_rate)
                output.writeframes(pcm)
            if not getattr(self, "server_key", ""):
                result = {"status": "error", "error": "GROQ_API_KEY chưa được cấu hình."}
            else:
                transcript = transcribe(wav.getvalue(), "audio/wav", self.server_key)["text"]
                state = self.state()
                readings = ({kind: {"source": "live", **state["device"][kind]}
                             for kind in SAMPLE_ACTIONS if state.get("device") and state["device"].get(kind)}
                            if state.get("online") else {})
                dht = readings.get("dht")
                intent = action_intent(transcript)
                question = transcript.casefold()
                if intent and intent[0] == "servo.set":
                    status, command_result = self.execute_live("miu-body-01", intent[0], intent[1])
                    reply = (f"Em đã nhận lệnh nhìn {intent[2]}." if status == 200 else
                             command_result.get("error", "Servo chưa nhận được lệnh."))
                    response = {"reply": reply, "reaction": {"mood": "warm"}}
                elif intent and intent[0].startswith("ir."):
                    response = {"reply": "Lệnh IR cần xác nhận thủ công trên dashboard để tránh phát nhầm mã.",
                                "reaction": {"mood": "gentle"}}
                elif dht and any(word in question for word in
                                 ("thời tiết", "nhiệt độ", "độ ẩm", "trời nóng", "trời lạnh")):
                    reply = (f"Cảm biến DHT11 trên Miu đang đo được {dht['temperature_c']:.1f}°C "
                             f"và độ ẩm {dht['humidity_pct']}%RH. Đây là số đo thật tại cảm biến, "
                             "không phải dự báo thời tiết ngoài trời nha anh.")
                    response = {"reply": reply, "reaction": {"mood": "warm"}}
                    temperature = f"{dht['temperature_c']:.1f}".removesuffix(".0").replace(".", ",")
                    humidity = f"{dht['humidity_pct']:g}".replace(".", ",")
                    temperature_only = f"Trong phòng {temperature} độ."
                    humidity_only = f"Độ ẩm trong phòng {humidity}%."
                    if "độ ẩm" in question and not any(word in question for word in
                                                       ("nhiệt độ", "thời tiết", "trời nóng", "trời lạnh")):
                        spoken_candidates = (humidity_only,)
                    elif "nhiệt độ" in question and "độ ẩm" not in question and "thời tiết" not in question:
                        spoken_candidates = (temperature_only,)
                    else:
                        spoken_candidates = (
                            f"Phòng {temperature} độ, ẩm {humidity}%.",
                            f"{temperature} độ, ẩm {humidity}%.",
                            temperature_only,
                        )
                else:
                    response = chat(transcript, readings, self.server_key, allow_mock=False,
                                    device_reply=True)
                result = {"status": "processed", "transcript": transcript,
                          "reply": response["reply"],
                          "mood": response.get("reaction", {}).get("mood", "warm"),
                          "id": session_id}
            with self.lock:
                if self.audio_results.get("miu-body-01", {}).get("id") != session_id:
                    return
                if result.get("status") == "processed":
                    result["speech_status"] = "pending"
                self.audio_results["miu-body-01"] = result
            if result.get("status") == "processed":
                threading.Thread(target=self.generate_speech,
                                 args=(session_id, result["reply"], spoken_candidates), daemon=True).start()
            if result.get("status") == "error":
                try:
                    self.execute_live("miu-body-01", "audio.error", {})
                except LabError:
                    pass
        except Exception as exc:
            failure = str(exc)
            if not failure or failure == "None":
                failure = "Groq/TTS không xử lý được bản ghi. Kiểm tra API key, quota và kết nối mạng."
            with self.lock:
                if self.audio_results.get("miu-body-01", {}).get("id") != session_id:
                    return
                self.audio_results["miu-body-01"] = {
                    "status": "error", "error": failure, "id": session_id}
            try:
                self.execute_live("miu-body-01", "audio.error", {})
            except LabError:
                pass

    def generate_speech(self, session_id, text, spoken_candidates=()):
        try:
            candidates = spoken_candidates
            if not candidates:
                sentences = re.split(r"(?<=[.!?…])\s+", text.strip(), maxsplit=2)
                candidates = [sentences[0]]
                if len(sentences) > 1 and sentences[1].endswith((".", "!", "?", "…")):
                    candidates.insert(0, " ".join(sentences[:2]))
                candidates.append("Anh xem câu trả lời trên màn hình nhé.")
            for excerpt in dict.fromkeys(candidates):
                if not 0 < len(excerpt) <= 72:
                    continue
                wav = synthesize_voice({"text": excerpt}, getattr(self, "voice_url", ""))
                encoded = wav_to_mulaw_16k(wav, fit_samples=MAX_DEVICE_SPEECH_BYTES
                                          if spoken_candidates else None)
                if 1600 <= len(encoded) <= MAX_DEVICE_SPEECH_BYTES:
                    break
                print(f"VOICE: speaker reply outside device budget bytes={len(encoded)}",
                      flush=True)
            else:
                raise ValueError("Speech exceeds device memory budget")
            status = "ready"
        except (LabError, ValueError, OSError):
            encoded = None
            status = "error"
        with self.lock:
            current = self.audio_results.get("miu-body-01", {})
            if current.get("id") != session_id:
                return
            current["speech_status"] = status
            if encoded:
                self.audio_reply = (session_id, encoded)
                print(f"VOICE: speaker reply ready bytes={len(encoded)}", flush=True)

    def state(self):
        with self.lock:
            if getattr(self, "live_enabled", False):
                heartbeat_age = (max(0.0, time.monotonic() - self.live_seen)
                                 if self.live_seen is not None else None)
                live_online = heartbeat_age is not None and heartbeat_age < 7
                live = dict(self.live_state or {})
                live["online"] = live_online
                return {"mqtt": self.connected, "online": live_online,
                        "heartbeat_age_s": round(heartbeat_age, 1)
                        if heartbeat_age is not None else None,
                        "device": live or None,
                        "devices": {"miu-body-01": {"device": live,
                                                     "seen": self.live_seen or 0,
                                                     "online": live_online}},
                        "readings": self.latest.copy()}
            online = (self.connected and self.last_heartbeat is not None and
                      time.monotonic() - self.last_heartbeat < 7)
            devices = {device_id: {**item["device"],
                        "online": self.connected and time.monotonic() - item["seen"] < 7}
                       for device_id, item in self.devices.items()}
            body = devices.get("miu-body-sim") or (self.reported if self.reported and
                   self.reported.get("device_id") == DEVICE_ID else None)
            room = devices.get("room-sim")
            legacy = ({**(body or {}), "dht": room.get("dht") if room else None,
                       "ir": room.get("ir") if room else None} if body else self.reported)
            return {"mqtt": self.connected, "online": online or bool(body and body.get("online")),
                    "device": legacy, "devices": devices, "readings": self.latest.copy()}

    def device_list(self):
        if getattr(self, "live_enabled", False):
            state = self.state()
            item = state["devices"]["miu-body-01"]
            return [{"id": "miu-body-01", "role": "combined", "source": "live",
                     "online": item["online"],
                     "capabilities": ["dht11", "oled", "servo", "ir", "mic", "speaker"],
                     "state": item["device"]}]
        state = self.state()
        return [{"id": device_id, "role": role, "source": "mock",
                 "online": (bool(state["devices"].get(device_id, {}).get("online"))
                            if device_id in state["devices"] else
                             bool(state["online"]) if (state.get("device") or {}).get("device_id") == DEVICE_ID
                            else False),
                 "capabilities": (["face.set", "servo.set"] if role == "body" else
                                  ["dht.sample", "ir.receive"]),
                 "state": state["devices"].get(device_id)}
                for device_id, role in DEVICES.items()]

    def device_state(self, device_id):
        if getattr(self, "live_enabled", False) and device_id == "miu-body-01":
            state = self.state()
            return state["devices"][device_id]
        return self.state()["devices"].get(device_id)

    def execute(self, action, params):
        device_id = "room-sim" if action in ("dht.sample", "ir.receive", "ir.learn", "ir.replay") else "miu-body-sim"
        request = command(action, params, device_id)
        event_id = request["id"]
        device_id = request["device_id"]
        with self.lock:
            if not self.connected:
                raise LabError(503, "Web chưa kết nối MQTT.")
            devices = self.state()["devices"]
            if not devices.get(device_id, {}).get("online"):
                raise LabError(503, f"Thiết bị {device_id} đang offline.")
            record = {"action": action}
            self.pending[event_id] = record
            try:
                info = self.client.publish(f"{TOPIC}/{device_id}/request", json.dumps(request), qos=1)
                if info.rc != 0:
                    raise LabError(503, "Chưa gửi lệnh được tới MQTT.")
                self.lock.wait_for(
                    lambda: ("node_red_at" in record and "result" in record)
                    or not self.connected, timeout=5.5
                )
                response = {"v": 1, "device_id": DEVICE_ID, "id": event_id, "action": action,
                            "node_red_at": record.get("node_red_at")}
                result = record.get("result")
                if result is None or not response["node_red_at"]:
                    phase = "routed" if response["node_red_at"] else "unconfirmed"
                    return 504, {**response, "status": phase,
                                 "error": "Chưa nhận đủ xác nhận chuyển lệnh và kết quả từ bé."}
                response.update(result)
                return (200 if result["status"] == "applied" else 409), response
            finally:
                self.pending.pop(event_id, None)

    def execute_live(self, device_id, action, params):
        if not self.live_enabled:
            raise LabError(503, "Điều khiển live đang tắt; chưa cho phép gửi tới ESP32.")
        if device_id not in ("miu-body-01", "room-01"):
            raise LabError(400, "Thiết bị live không hợp lệ.")
        expected = {"miu-body-01": {"face.set", "servo.set", "audio.play", "audio.stop", "audio.error"},
                    "room-01": {"dht.sample", "ir.learn", "ir.list", "ir.replay"}}
        if action not in expected[device_id]:
            raise LabError(400, "Thiết bị live không có capability này.")
        # Body and Room are logical capabilities of the single physical ESP32.
        # Route both through its authenticated MQTT identity; do not publish a
        # command that the firmware would (correctly) reject as another device.
        physical_device_id = "miu-body-01"
        request = command(action, params, physical_device_id)
        event_id = request["id"]
        prefix = f"miu/v1/live/{physical_device_id}"
        with self.lock:
            if not self.connected:
                raise LabError(503, "Web chưa kết nối MQTT.")
            record = {"action": action}
            self.pending[event_id] = record
            try:
                info = self.client.publish(f"{prefix}/request", json.dumps(request), qos=1)
                if info.rc != 0:
                    raise LabError(503, "Chưa gửi lệnh live được tới MQTT.")
                self.lock.wait_for(lambda: ("node_red_at" in record and "result" in record)
                                   or not self.connected, timeout=5.5)
                result = record.get("result")
                if result is None or not record.get("node_red_at"):
                    return 504, {"v": 1, "device_id": device_id, "id": event_id,
                                 "action": action, "status": "unconfirmed",
                                 "error": "Chưa nhận đủ xác nhận live từ Node-RED và ESP32."}
                result["node_red_at"] = record["node_red_at"]
                result["device_id"] = device_id
                return (200 if result.get("status") == "applied" else 409), result
            finally:
                self.pending.pop(event_id, None)

    def transmit(self, event):
        kind = event["kind"]
        fields = {"face": ("expression",), "servo": ("pan_angle", "tilt_angle")}
        status, result = self.execute(SAMPLE_ACTIONS[kind], {
            field: event[field] for field in fields.get(kind, ())
        })
        if status != 200:
            raise LabError(status, result["error"])
        observed = {**event, **result["state"][kind], "id": result["id"],
                    "node_red_at": result["node_red_at"], "status": "applied"}
        with self.lock:
            self.latest[kind] = observed
        return observed


def groq(path, body, content_type, key):
    request = Request(
        f"https://api.groq.com/openai/v1/{path}", data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": content_type,
            "Accept": "application/json",
            "User-Agent": "CompanionLab/1.0",
        },
    )
    windows_proxy = os.getenv("MIU_GROQ_HTTPS_PROXY", "").strip()
    open_request = build_opener(ProxyHandler({"https": windows_proxy})).open if windows_proxy else urlopen
    try:
        with open_request(request, timeout=25) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise LabError(429, "Groq đã chạm hạn mức. Thử lại sau.") from exc
        if exc.code == 401:
            raise LabError(502, "Groq từ chối API key. Kiểm tra cấu hình backend.") from exc
        if exc.code == 403:
            raise LabError(502, "Groq hoặc cổng mạng từ chối truy cập (HTTP 403).") from exc
        raise LabError(502, f"Groq trả lỗi HTTP {exc.code}.") from exc
    except (OSError, URLError, ValueError) as exc:
        raise LabError(502, "Không nhận được phản hồi hợp lệ từ Groq.") from exc


def chat(message, readings, key, history=None, story_context="", story_tail="",
         continuation=False, allow_mock=True, *, device_reply=False):
    if not key:
        if not allow_mock:
            raise LabError(503, "Chưa cấu hình Groq key; không tạo phản hồi giả cho Miu thật.")
        reply = mock_reply(message, readings)
        mood = "gentle" if reply.startswith("Em nghe") else "warm" if reply.startswith("Em đây") else "neutral"
        return {"reply": reply, "mode": "mock", "reaction": {"mood": mood}}
    recent = []
    history_chars = 0
    if isinstance(history, list):
        for turn in reversed(history[-8:]):
            if not isinstance(turn, dict):
                continue
            role, content = turn.get("role"), turn.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                content = content.strip()[:1000]
                if history_chars + len(content) > MAX_HISTORY_CHARS:
                    continue
                recent.append({"role": role, "content": content})
                history_chars += len(content)
    recent.reverse()
    story_context = story_context[:MAX_STORY_CONTEXT_CHARS] if isinstance(story_context, str) else ""
    story_tail = story_tail[-MAX_STORY_TAIL_CHARS:] if isinstance(story_tail, str) else ""
    context = json.dumps(readings, ensure_ascii=False)
    has_live = any(isinstance(value, dict) and value.get("source") == "live"
                   for value in readings.values())
    data_guidance = (
        "Thiết bị Miu ESP32 thật đang gửi telemetry live. Dữ liệu có source=live là số đo cảm biến THẬT; "
        "hãy gọi là số đo thật, tuyệt đối không gọi giả lập/mô phỏng. DHT11 đo nhiệt độ/độ ẩm trong môi trường "
        "quanh cảm biến, không phải dự báo thời tiết ngoài trời. Chỉ nêu số nếu có trong dữ liệu; nếu không có "
        "hoặc đã cũ, hãy nói chưa lấy được số đo mới. " if has_live else
        "Dữ liệu hiện có là dữ liệu mô phỏng; phải nói rõ là mô phỏng và không được gọi là số đo phần cứng thật. "
    )
    spoken_guidance = (
        "Lượt này loa nhỏ sẽ đọc mở đầu. Câu đầu tiên phải ngắn, trọn ý, khoảng 35 ký tự, "
        "trả lời trực tiếp; nếu cần, giải thích đầy đủ ở câu sau để hiện trên dashboard. "
        if device_reply else ""
    )
    payload = {
        "model": MODEL, "temperature": 0.2, "max_completion_tokens": MAX_COMPLETION_TOKENS,
        "messages": [
            {"role": "system", "content": (
                "Bạn là Miu, một bé AI nhỏ dịu dàng, thích trò chuyện và ở cạnh anh khi anh cần. "
                "Miu tưởng tượng mình có đôi mắt long lanh, hay cười và hơi tinh nghịch; không nhận mình là người thật. "
                "Trò chuyện tự nhiên bằng tiếng Việt, gọi người dùng là anh và xưng em/bé vừa phải, không lặp tên. "
                "Thích nghe anh kể chuyện trong ngày: khi anh mệt hay buồn, lắng nghe trước, hỏi nhẹ anh muốn kể thêm "
                "hay muốn giúp việc gì; không chẩn đoán tâm lý. Có thể đùa duyên khi hợp ngữ cảnh, nhưng ưu tiên rõ ràng "
                "và hữu ích với câu hỏi nghiêm túc. Tránh sáo ngữ, tâng bốc quá mức và khẳng định cảm xúc như con người. "
                "Bám vào câu hỏi mới và dùng hội thoại trước để hiểu câu hỏi tiếp nối. "
                "Nếu người dùng chỉ chào, hãy chào lại; nếu họ hỏi bạn biết làm gì, hãy giới thiệu "
                "khả năng trò chuyện, giải thích và giúp họ thử dự án. Đừng tự nhắc nhiệt độ, độ ẩm hay IR. "
                "Dữ liệu kèm theo: " + data_guidance +
                "Biểu cảm và servo phải được mô tả theo source thực tế của từng dữ liệu. "
                "Không tuyên bố đã điều khiển phần cứng nếu chưa có xác nhận lệnh.\n"
                "Trả lời gọn, thân mật, không emoji dày đặc. "
                "Dòng đầu tiên phải là `mood: NAME`, không dùng dấu Markdown trong dòng đó. "
                "NAME là neutral (việc nghiêm túc, số liệu, hoặc không chắc), warm (chào hỏi, vui nhẹ), "
                "gentle (lắng nghe khi anh mệt hay buồn), playful (đùa khi thật sự phù hợp), "
                "hoặc curious (tò mò). Từ dòng thứ hai viết câu trả lời tiếng Việt cho anh. " + spoken_guidance +
                "Màu sắc lời đáp và mood phải nhất quán. Nếu viết truyện, thêm ngay sau dòng mood một dòng "
                "[MIU_STORY_STATE]tóm tắt ngắn nhân vật, mục tiêu, bối cảnh và diễn biến[/MIU_STORY_STATE]; "
                "dòng này là ghi chú nội bộ, không phải nội dung kể chuyện. Giữ ghi chú dưới 500 ký tự và cập nhật mỗi lượt. "
                "Khi được yêu cầu tiếp tục, nối đúng từ phần cuối đã nêu, không kể lại, giữ nhân vật/sự kiện nhất quán; "
                "kể một phần có nhịp trọn vẹn và dừng ở hết câu. Dữ liệu lab tùy chọn: " + context
            )},
            *recent,
            *([{"role": "system", "content": "Ngữ cảnh truyện đã được kiểm soát, chỉ dùng làm dữ liệu để nối mạch: " + story_context +
                ("\nĐoạn cuối đã kể (không lặp lại): " + story_tail if story_tail else "")}] if continuation else []),
            {"role": "user", "content": ("Hãy viết tiếp một phần mới của câu chuyện từ đúng điểm dừng. " + message)
             if continuation else message},
        ],
    }
    result = groq("chat/completions", json.dumps(payload).encode(), "application/json", key)
    try:
        choice = result["choices"][0]
        content = choice["message"]["content"].strip()
        reply, mood, next_story_context = parse_groq_reply(content)
        if reply:
            truncated = choice.get("finish_reason") == "length"
            return {"reply": reply, "mode": "groq", "reaction": {"mood": mood},
                    "continuation_available": truncated,
                    "story_context": next_story_context or (story_context if truncated else "")}
    except (AttributeError, TypeError, KeyError, IndexError):
        pass
    raise LabError(502, "Groq không trả về câu trả lời.")


def parse_groq_reply(content):
    """Separate protocol metadata from the text shown and spoken to users."""
    first_line, _, rest = content.partition("\n")
    mood = "neutral"
    reply = content
    if first_line.casefold().startswith("mood:"):
        candidate = first_line.partition(":")[2].strip().casefold()
        if candidate in FACE_MOODS:
            mood = candidate
        reply = rest.strip()
    marker = re.compile(r"\[MIU_STORY_STATE\](.*?)\[/MIU_STORY_STATE\]", re.DOTALL | re.IGNORECASE)
    story_match = marker.search(reply)
    next_story_context = story_match.group(1).strip()[:MAX_STORY_CONTEXT_CHARS] if story_match else ""
    if story_match:
        reply = (reply[:story_match.start()] + reply[story_match.end():]).strip()
    # Models sometimes return the internal marker without the exact closing tag;
    # never let protocol metadata leak into the visible or spoken response.
    reply = re.sub(r"\[/?MIU_STORY_STATE\]", "", reply, flags=re.IGNORECASE).strip()
    return reply, mood, next_story_context


def transcribe(audio, media_type, key):
    formats = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4",
               "video/mp4": "mp4", "audio/wav": "wav", "audio/x-wav": "wav"}
    if media_type not in formats:
        raise LabError(415, "Định dạng ghi âm chưa hỗ trợ; thử Chrome hoặc Edge.")
    boundary = uuid4().hex
    fields = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n'
        f'whisper-large-v3-turbo\r\n--{boundary}\r\n'
        'Content-Disposition: form-data; name="language"\r\n\r\nvi\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="prompt"\r\n\r\n'
        'Tiếng Việt tự nhiên trong hội thoại với Miu. Các cụm thường gặp: thời tiết, nhiệt độ, độ ẩm, '
        'hôm nay, ngày mai, trời mưa, trời nắng, nóng, lạnh. Giữ nguyên dấu tiếng Việt.\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
        f'filename="mic.{formats[media_type]}"\r\nContent-Type: {media_type}\r\n\r\n'
    ).encode()
    result = groq("audio/transcriptions", fields + audio + f"\r\n--{boundary}--\r\n".encode(),
                  f"multipart/form-data; boundary={boundary}", key)
    text = result.get("text", "").strip() if isinstance(result.get("text"), str) else ""
    if not text:
        raise LabError(422, "Chưa nhận ra lời nói; hãy thử ghi lại.")
    return {"text": text}


def normalize_pcm16(pcm, target_rms=5000, peak_limit=30000):
    """Remove DC and normalize quiet mic captures without clipping peaks."""
    if len(pcm) < 4:
        raise LabError(422, "Bản ghi quá ngắn hoặc không có tiếng nói.")
    usable = len(pcm) - len(pcm) % 2
    samples = list(struct.unpack("<%dh" % (usable // 2), pcm[:usable]))
    mean = sum(samples) / len(samples)
    centered = [sample - mean for sample in samples]
    rms = math.sqrt(sum(sample * sample for sample in centered) / len(centered))
    peak = max(abs(sample) for sample in centered)
    if rms < 80 or peak < 250:
        raise LabError(422, "Âm thanh quá nhỏ hoặc chỉ có im lặng. Hãy nói gần mic hơn.")
    gain = min(target_rms / rms, peak_limit / max(peak, 1))
    normalized = [max(-32768, min(32767, round(sample * gain))) for sample in centered]
    return struct.pack("<%dh" % len(normalized), *normalized)


def synthesize_voice(data, url):
    try:
        text, _ = voice_request(data)
    except ValueError as exc:
        raise LabError(400, str(exc)) from exc
    if not url:
        raise LabError(503, "Chưa bật VieNeu trong lab.")
    payload = {"text": text, "voice": data.get("voice", DEFAULT_VOICE)}
    request = Request(f"{url}/speech", data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=25) as response:
            audio = response.read(MAX_WAV + 1)
        if len(audio) > MAX_WAV or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise LabError(502, "VieNeu không trả được bản ghi hợp lệ.")
        return audio
    except HTTPError as exc:
        if exc.code == 429:
            raise LabError(429, "Miu đang tạo một bản đọc khác.") from exc
        raise LabError(502, "VieNeu chưa tạo được bản đọc.") from exc
    except OSError as exc:
        raise LabError(503, "VieNeu chưa sẵn sàng hoặc phản hồi quá chậm.") from exc


class Handler(BaseHTTPRequestHandler):
    def send_content(self, status, body, content_type, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in extra_headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, data, status=200, extra_headers=()):
        self.send_content(status, json.dumps(data, ensure_ascii=False).encode(),
                          "application/json; charset=utf-8", extra_headers)

    def auth_context(self):
        store = getattr(self.server, "auth", None)
        if store is None:
            return None  # Existing unit-test servers; main() always configures auth.
        try:
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            token = cookies["miu_session"].value if "miu_session" in cookies else ""
        except Exception:
            token = ""
        return store.verify_session(token)

    def require_admin(self, mutation=False):
        if getattr(self.server, "auth", None) is None:
            return True
        csrf = self.auth_context()
        if not csrf:
            self.json_response({"error": "Cần đăng nhập để sử dụng dashboard."}, 401)
            return False
        if mutation and (not secrets.compare_digest(
                self.headers.get("X-CSRF-Token", ""), csrf) or
                self.headers.get("Origin") not in (
                    f"http://{self.headers.get('Host')}",
                    f"https://{self.headers.get('Host')}")):
            self.json_response({"error": "Yêu cầu thay đổi thiếu xác thực CSRF."}, 403)
            return False
        return True

    def read_body(self, limit):
        size = int(self.headers.get("Content-Length", "0"))
        if size < 1 or size > limit:
            raise LabError(413, "Nội dung trống hoặc quá lớn.")
        return self.rfile.read(size)

    def read_device_recording(self):
        size = int(self.headers.get("Content-Length", "0"))
        if size < 1 or size > MAX_LIVE_MULAW:
            raise LabError(413, "Nội dung trống hoặc quá lớn.")
        received = bytearray()
        started = time.monotonic()
        last_byte = started
        last_logged = 0
        try:
            while len(received) < size:
                chunk = self.rfile.read1(min(1024, size - len(received)))
                if not chunk:
                    break
                received.extend(chunk)
                last_byte = time.monotonic()
                if not last_logged or len(received) - last_logged >= 4096:
                    print(f"VOICE: upload progress received={len(received)} expected={size} "
                          f"elapsed_ms={int((last_byte - started) * 1000)}", flush=True)
                    last_logged = len(received)
        except (socket.timeout, TimeoutError) as exc:
            now = time.monotonic()
            print(f"VOICE: upload stalled received={len(received)} expected={size} "
                  f"elapsed_ms={int((now - started) * 1000)} "
                  f"idle_ms={int((now - last_byte) * 1000)}", flush=True)
            raise LabError(408, "Hết thời gian chờ bản ghi âm.") from exc
        except OSError as exc:
            print(f"VOICE: upload interrupted received={len(received)} expected={size}", flush=True)
            raise LabError(400, "Bản ghi bị gián đoạn khi truyền.") from exc
        outcome = "completed" if len(received) == size else "truncated"
        print(f"VOICE: upload {outcome} received={len(received)} expected={size} "
              f"elapsed_ms={int((time.monotonic() - started) * 1000)}", flush=True)
        if len(received) != size:
            raise LabError(400, "Bản ghi bị cắt khi truyền.")
        return bytes(received)

    def do_GET(self):
        if self.path == "/api/v1/auth/session":
            csrf = self.auth_context()
            self.json_response({"authenticated": bool(csrf), "csrf": csrf or ""})
            return
        reply_prefix = "/api/v1/audio/live/miu-body-01/device/reply/"
        if self.path.startswith("/api/") and not self.path.startswith(reply_prefix) \
                and not self.require_admin():
            return
        if self.path.startswith(reply_prefix):
            session = self.path[len(reply_prefix):]
            if not re.fullmatch(r"[a-f0-9]{32}", session):
                self.json_response({"error": "Không tìm thấy lượt nói."}, 404)
                return
            with self.server.bus.lock:
                current = self.server.bus.audio_results.get("miu-body-01", {})
                stored = getattr(self.server.bus, "audio_reply", None)
                status = current.get("speech_status")
                if current.get("id") != session:
                    code, body = 404, None
                elif status == "ready" and stored and stored[0] == session:
                    code, body = 200, stored[1]
                elif status == "error" or current.get("status") == "error":
                    code, body = 503, None
                else:
                    code, body = 202, None
            if code == 200:
                self.send_content(200, body, "audio/basic")
            else:
                self.json_response({"status": "processing" if code == 202 else "error",
                                    "error": "Giọng đọc chưa sẵn sàng."}, code)
            return
        parsed = urlsplit(self.path)
        if parsed.path in ("/api/v1/telemetry/live/miu-body-01/series",
                           "/api/v1/telemetry/live/miu-body-01/export.csv"):
            query = parse_qs(parsed.query)
            try:
                if parsed.path.endswith("/series"):
                    period = query.get("period", ["day"])[0]
                    timestamp = int(query.get("now_ms", [str(time.time_ns() // 1_000_000)])[0])
                    points = self.server.bus.store.series("live", "miu-body-01", period, timestamp)
                    self.json_response({"source": "live", "period": period, "points": points})
                else:
                    end = int(query.get("to_ms", [str(time.time_ns() // 1_000_000)])[0])
                    start = int(query.get("from_ms", [str(end - 86400000)])[0])
                    rows = self.server.bus.store.history("live", "miu-body-01", start, end)
                    file = io.StringIO()
                    writer = csv.writer(file)
                    writer.writerow(("sampled_ms", "temperature_c", "humidity_pct", "quality"))
                    for row in rows:
                        writer.writerow((row["sampled_ms"], row["temperature_c"],
                                         row["humidity_pct"], row["quality"]))
                    self.send_content(200, file.getvalue().encode("utf-8-sig"),
                                      "text/csv; charset=utf-8", [
                                          ("Content-Disposition", 'attachment; filename="miu-dht11.csv"')])
            except (ValueError, TypeError):
                self.json_response({"error": "Khoảng thời gian hoặc chu kỳ không hợp lệ."}, 400)
            return
        if self.path == "/face-profile.json":
            self.json_response(FACE_PROFILE)
            return
        if self.path == "/api/v1/telemetry/lab/room-sim":
            self.json_response({"source": "mock", **latest_reading(
                self.server.bus.store, "lab", "room-sim", time.time_ns() // 1_000_000)})
            return
        if self.path == "/api/v1/telemetry/live/miu-body-01":
            bus = self.server.bus
            with bus.lock:
                seen = bus.live_seen
                state = bus.live_state
            age = max(0.0, time.monotonic() - seen) if seen is not None else None
            online = bus.live_enabled and age is not None and age < 7
            current = (current_live_reading(state, int(age * 1000)) if online and state else
                       {"status": "no-data", "sample": None})
            self.json_response({"source": "live", "enabled": bus.live_enabled,
                                "online": online, "current": current, **latest_reading(
                bus.store, "live", "miu-body-01", time.time_ns() // 1_000_000)})
            return
        if self.path == "/api/v1/audio/live/miu-body-01":
            with self.server.bus.lock:
                result = self.server.bus.audio_results.get("miu-body-01", {"status": "waiting"})
            self.json_response(result)
            return
        if self.path == "/api/v1/settings/groq":
            self.json_response({"configured": bool(self.server.key)})
            return
        if self.path == "/api/v1/devices":
            self.json_response({"devices": self.server.bus.device_list(), "mqtt": self.server.bus.connected})
            return
        if self.path.startswith("/api/v1/devices/") and self.path.endswith("/state"):
            device_id = self.path.removeprefix("/api/v1/devices/").removesuffix("/state").strip("/")
            if device_id not in DEVICES:
                self.json_response({"error": "Không tìm thấy thiết bị."}, 404)
            else:
                state = self.server.bus.device_state(device_id)
                self.json_response({"device_id": device_id, "online": bool(state and state["online"]),
                                    "device": state})
            return
        if self.path in ("/api/status", "/api/v1/device/state"):
            self.json_response({**self.server.bus.state(), "groq": bool(self.server.key)})
            return
        assets = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                   "/app.js": ("app.js", "text/javascript"), "/face.js": ("face.js", "text/javascript"),
                   "/auth.js": ("auth.js", "text/javascript"),
                   "/dashboard.js": ("dashboard.js", "text/javascript")}
        asset = assets.get(self.path)
        if asset:
            filename, mime = asset
            self.send_content(200, (WEB / filename).read_bytes(), f"{mime}; charset=utf-8")
        else:
            self.json_response({"error": "Không tìm thấy."}, 404)

    def do_POST(self):
        try:
            if self.path == "/api/v1/auth/login":
                data = json.loads(self.read_body(2048))
                if not isinstance(data, dict):
                    raise LabError(400, "Thông tin đăng nhập không hợp lệ.")
                address = self.client_address[0]
                stamp = time.monotonic()
                with self.server.auth_lock:
                    attempts = [t for t in self.server.auth_attempts.get(address, [])
                                if stamp - t < 300]
                    self.server.auth_attempts[address] = attempts
                    limited = len(attempts) >= 5
                    # Reserve this attempt before the expensive KDF so concurrent
                    # requests cannot all pass the limit at the same time.
                    if not limited:
                        attempts.append(stamp)
                if limited:
                    raise LabError(429, "Đã thử đăng nhập quá nhiều. Thử lại sau 5 phút.")
                if not self.server.auth.authenticate(data.get("username"), data.get("password")):
                    raise LabError(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
                with self.server.auth_lock:
                    self.server.auth_attempts.pop(address, None)
                token, csrf = self.server.auth.new_session()
                self.json_response({"authenticated": True, "csrf": csrf}, extra_headers=[
                    ("Set-Cookie", f"miu_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200")])
                return
            if self.path != "/api/v1/audio/live/miu-body-01/recording" and \
                    not self.require_admin(mutation=True):
                return
            if self.path == "/api/v1/auth/logout":
                cookie = SimpleCookie()
                cookie.load(self.headers.get("Cookie", ""))
                self.server.auth.logout(cookie["miu_session"].value if "miu_session" in cookie else "")
                self.json_response({"authenticated": False}, extra_headers=[
                    ("Set-Cookie", "miu_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")])
                return
            if self.path == "/api/v1/auth/password":
                data = json.loads(self.read_body(2048))
                try:
                    self.server.auth.change_password(data.get("current"), data.get("new"))
                except (AttributeError, ValueError) as exc:
                    raise LabError(400, str(exc)) from exc
                self.json_response({"changed": True}, extra_headers=[
                    ("Set-Cookie", "miu_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")])
                return
            if self.path == "/api/v1/audio/live/miu-body-01/recording":
                if self.headers.get_content_type() != "audio/basic":
                    raise LabError(415, "Định dạng audio phải là G.711 μ-law.")
                self.connection.settimeout(8)
                body = self.read_device_recording()
                session_id = self.server.bus.accept_live_recording(body)
                self.json_response({"status": "processing", "id": session_id}, 202, [
                    ("X-Miu-Session", session_id)])
            elif self.path in ("/api/mock/dht", "/api/mock/ir"):
                self.json_response(self.server.bus.transmit(sample(self.path.rsplit("/", 1)[1])))
            elif self.path in ("/api/mock/face", "/api/mock/servo"):
                kind = self.path.rsplit("/", 1)[1]
                controls = json.loads(self.read_body(1024))
                try:
                    event = sample(kind, controls)
                except ValueError as exc:
                    raise LabError(400, str(exc)) from exc
                self.json_response(self.server.bus.transmit(event))
            elif self.path == "/api/v1/device/commands":
                data = json.loads(self.read_body(4096))
                if not isinstance(data, dict):
                    raise LabError(400, "Lệnh phải là JSON object.")
                try:
                    status, result = self.server.bus.execute(data.get("action"), data.get("params"))
                except ValueError as exc:
                    raise LabError(400, str(exc)) from exc
                self.json_response(result, status)
            elif self.path.startswith("/api/v1/devices/") and self.path.endswith("/commands"):
                device_id = self.path.removeprefix("/api/v1/devices/").removesuffix("/commands").strip("/")
                data = json.loads(self.read_body(MAX_BODY))
                if not isinstance(data, dict):
                    raise LabError(400, "Lệnh phải là JSON object.")
                status, result = self.server.bus.execute_live(
                    device_id, data.get("action"), data.get("params"))
                self.json_response(result, status)
            elif self.path == "/api/chat":
                data = json.loads(self.read_body(40_000))
                message = data.get("message") if isinstance(data, dict) else None
                if not isinstance(message, str) or not 0 < len(message.strip()) <= 1000:
                    raise LabError(400, "Nhập một câu từ 1 đến 1000 ký tự.")
                message = message.strip()
                intent = action_intent(message)
                if intent:
                    action, params, description = intent
                    try:
                        if self.server.bus.live_enabled:
                            status, result = self.server.bus.execute_live("miu-body-01", action, params)
                        else:
                            status, result = self.server.bus.execute(action, params)
                    except LabError as exc:
                        self.json_response({"reply": str(exc), "mode": "device"})
                        return
                    greeting = "Em chào anh! " if message.casefold().startswith("chào") else ""
                    if action == "servo.set":
                        reply = (f"{greeting}Bé đã quay sang {description} trên ESP32 thật."
                                 if status == 200 else result["error"])
                    elif action == "ir.learn":
                        reply = (f"{greeting}Bé đã lưu mã IR vào {description} trên ESP32 thật."
                                 if status == 200 else result["error"])
                    else:
                        reply = (f"{greeting}Bé đã phát mã IR của {description} trên ESP32 thật."
                                 if status == 200 else result["error"])
                    self.json_response({"reply": reply, "mode": "device", "command": result,
                                        "reaction": {"mood": "warm" if status == 200 else "neutral"}})
                    return
                state = self.server.bus.state()
                continuation = data.get("continuation") is True
                if continuation and (not isinstance(data.get("story_context"), str) or
                                     not data["story_context"].strip()):
                    raise LabError(400, "Chưa có ngữ cảnh để nối tiếp câu chuyện.")
                readings = ({kind: {"source": "live", **state["device"][kind]}
                             for kind in SAMPLE_ACTIONS if state["device"].get(kind)}
                            if state["online"] else {})
                self.json_response(chat(message, readings, self.server.key, data.get("history"),
                                         data.get("story_context", ""), data.get("story_tail", ""),
                                         continuation, allow_mock=not self.server.bus.live_enabled))
            elif self.path == "/api/v1/settings/groq":
                data = json.loads(self.read_body(4096))
                key = data.get("key") if isinstance(data, dict) else None
                if not isinstance(key, str) or not key.startswith("gsk_") or len(key) < 20:
                    raise LabError(400, "Groq API key không đúng định dạng.")
                if getattr(self.server, "auth", None) is not None:
                    self.server.auth.save_groq_key(key.strip())
                self.server.key = key.strip()
                self.server.bus.server_key = self.server.key
                self.json_response({"configured": True})
            elif self.path == "/api/transcribe":
                if not self.server.key:
                    raise LabError(503, "Chưa cấu hình Groq để chuyển giọng nói thành chữ.")
                self.connection.settimeout(8)
                try:
                    recording = self.read_body(2_000_000)
                except TimeoutError as exc:
                    raise LabError(408, "Hết thời gian tải bản ghi lên. Hãy thử chép lời lại.") from exc
                except OSError as exc:
                    raise LabError(400, "Bản ghi bị gián đoạn khi truyền.") from exc
                if len(recording) != int(self.headers["Content-Length"]):
                    raise LabError(400, "Bản ghi bị cắt khi truyền.")
                self.json_response(transcribe(recording,
                                              self.headers.get_content_type(), self.server.key))
            elif self.path == "/api/tts":
                data = json.loads(self.read_body(MAX_BODY))
                audio = synthesize_voice(data, self.server.voice_url)
                self.send_content(200, audio, "audio/wav")
            else:
                self.json_response({"error": "Không tìm thấy."}, 404)
        except LabError as exc:
            if self.path == "/api/v1/audio/live/miu-body-01/recording":
                bus = self.server.bus
                with bus.lock:
                    bus.audio_results["miu-body-01"] = {
                        "status": "error", "error": str(exc), "id": uuid4().hex}
            self.json_response({"error": str(exc)}, exc.status)
        except ValueError:
            if self.path == "/api/v1/audio/live/miu-body-01/recording":
                bus = self.server.bus
                with bus.lock:
                    bus.audio_results["miu-body-01"] = {
                        "status": "error", "error": "Dữ liệu ghi âm không hợp lệ.",
                        "id": uuid4().hex}
            self.json_response({"error": "Dữ liệu gửi không hợp lệ."}, 400)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8000), Handler) as server:
        server.bus = LabBus()
        server.auth = AuthStore(os.getenv("MIU_DB_PATH", "/app/data/miu.sqlite3"))
        server.auth_attempts = {}
        server.auth_lock = threading.Lock()
        server.key = server.auth.load_groq_key() or os.getenv("GROQ_API_KEY", "").strip()
        server.bus.server_key = server.key
        server.voice_url = os.getenv("VIENEU_URL", "").strip().rstrip("/")
        server.serve_forever()
