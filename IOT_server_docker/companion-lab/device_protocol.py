"""Versioned contract shared by the lab gateway and the simulated device."""

import random
import re
import time
from uuid import uuid4

TOPIC = "smartroom/lab/companion"
DEVICE_ID = "companion_lab"
DEVICES = {"miu-body-sim": "body", "room-sim": "room"}
EXPRESSIONS = ("normal", "blink", "happy", "surprised", "sleepy", "alert")
IR_SLOTS = (1, 2, 3, 4)


def clock_ms():
    return time.time_ns() // 1_000_000


def validate_action(action, params):
    if isinstance(params, dict):
        if action == "face.set" and set(params) == {"expression"}:
            if params["expression"] in EXPRESSIONS:
                return params.copy()
        if action == "servo.set" and params and set(params) <= {"pan_angle", "tilt_angle"}:
            if all(type(value) is int and 60 <= value <= 120 for value in params.values()):
                return params.copy()
        if action in ("dht.sample", "ir.receive") and not params:
            return {}
        if action == "audio.error" and not params:
            return {}
        if action in ("ir.learn", "ir.replay") and set(params) == {"slot"} and \
                type(params["slot"]) is int and params["slot"] in IR_SLOTS:
            return params.copy()
    raise ValueError("Lệnh hoặc tham số không hợp lệ; góc servo phải là số nguyên 60–120°.")


def command(action, params, device_id=None):
    sent = clock_ms()
    device_id = device_id or DEVICE_ID
    return {"v": 1, "device_id": device_id, "id": uuid4().hex, "action": action,
            "params": validate_action(action, params), "sent_ms": sent,
            "expires_ms": sent + 5000}


def motion_intent(text):
    """Recognize explicit Vietnamese move commands, not descriptions or questions."""
    match = re.fullmatch(
        r"(?:(?:chào bé|chào bạn|companion|bé ơi)[,!.\s]+)?"
        r"(?:bé\s+)?(?:nhìn|quay đầu|quay)(?:\s+sang)?\s+(trái|phải|giữa|lên|xuống)"
        r"(?:\s+(?:đi|nhé|nha|giúp mình))*[!.]*",
        text.casefold().strip(),
    )
    if not match:
        return None
    direction = match[1]
    presets = {"trái": {"pan_angle": 65}, "phải": {"pan_angle": 115},
               "giữa": {"pan_angle": 90}, "lên": {"tilt_angle": 110},
               "xuống": {"tilt_angle": 70}}
    return presets[direction], direction


def action_intent(text):
    """Recognize only explicit, positive Vietnamese lab actions."""
    value = text.casefold().strip()
    if value.startswith(("đừng ", "không ", "tại sao", "bé đang", "anh nói ")) or value.endswith("?"):
        return None
    motion = motion_intent(value)
    if motion:
        params, direction = motion
        return "servo.set", params, f"sang {direction}" if direction in ("trái", "phải", "giữa") else direction
    direction = re.fullmatch(r"(?:bé\s+)?(?:ngẩng|cúi|nhìn)\s+(lên|xuống)(?:\s+nhé|\s+nha)?[!.]*", value)
    if direction:
        return "servo.set", {"tilt_angle": {"lên": 110, "xuống": 70}[direction[1]]}, direction[1]
    learn = re.fullmatch(r"(?:học|lưu)\s+(?:remote\s+)?(?:tivi|tv)?\s*(?:vào\s+)?slot\s+([1-4])[!.]*", value)
    if learn:
        return "ir.learn", {"slot": int(learn[1])}, f"slot {learn[1]}"
    replay = re.fullmatch(r"(?:bật|tắt|phát)\s+(?:tivi|tv)\s+(?:bằng\s+)?(?:mã\s+)?slot\s+([1-4])[!.]*", value)
    if replay:
        return "ir.replay", {"slot": int(replay[1])}, f"slot {replay[1]}"
    return None


class Simulator:
    def __init__(self, device_id=DEVICE_ID):
        if device_id not in (*DEVICES, DEVICE_ID):
            raise ValueError("Unknown simulated device.")
        self.device_id = device_id
        self.role = DEVICES.get(device_id, "combined")
        self.boot_id = uuid4().hex
        self.boot_ms = clock_ms()
        self.revision = 0
        self.expression = "normal"
        self.servo = {"pan_angle": 90, "tilt_angle": 90}
        self.dht = None
        self.ir = None
        self.ir_slots = {}
        self.ir_last_tx = None
        self.results = {}

    def snapshot(self):
        state = {"v": 1, "device_id": self.device_id, "role": self.role, "source": "mock",
                "boot_id": self.boot_id, "revision": self.revision,
                "uptime_ms": max(0, clock_ms() - self.boot_ms)}
        if self.role in ("body", "combined"):
            state.update(face={"expression": self.expression}, servo=self.servo.copy())
        if self.role in ("room", "combined"):
            state.update(dht=self.dht, ir=self.ir, ir_slots=sorted(self.ir_slots), ir_last_tx=self.ir_last_tx)
        return state

    def read_dht(self):
        if self.role == "body":
            return
        self.dht = {"temperature_c": random.randint(265, 305) / 10,
                    "humidity_pct": random.randint(55, 76), "sampled_ms": clock_ms()}
        self.revision += 1

    def apply(self, request):
        if (not isinstance(request, dict) or request.get("v") != 1 or
                request.get("device_id") != self.device_id or
                not isinstance(request.get("id"), str)):
            return None
        request_id = request["id"]
        if request_id in self.results:
            return self.results[request_id]
        action = request.get("action")
        result = {"v": 1, "device_id": self.device_id, "id": request_id,
                  "action": action, "finished_ms": clock_ms(), "status": "rejected"}
        try:
            if type(request.get("expires_ms")) is not int or request["expires_ms"] <= clock_ms():
                raise ValueError("Lệnh đã hết hạn.")
            params = validate_action(action, request.get("params"))
            if self.role == "body" and action not in ("face.set", "servo.set"):
                raise ValueError("Capability này không có trên Miu Body.")
            if self.role == "room" and action not in ("dht.sample", "ir.receive", "ir.learn", "ir.replay"):
                raise ValueError("Capability này không có trên Room.")
            if action == "face.set":
                self.expression = params["expression"]
            elif action == "servo.set":
                self.servo.update(params)
            elif action == "dht.sample":
                self.read_dht()
            elif action == "ir.receive":
                self.ir = {"protocol": "NEC", "address": "0x00FF",
                           "command": random.choice(["0x45", "0x46", "0x47"])}
            elif action == "ir.learn":
                if self.ir is None:
                    raise ValueError("Chưa có mã IR giả lập để học; hãy thu mã trước.")
                self.ir_slots[params["slot"]] = self.ir.copy()
            elif action == "ir.replay":
                if params["slot"] not in self.ir_slots:
                    raise ValueError("Slot IR chưa có mã đã học.")
                self.ir_last_tx = {"slot": params["slot"], **self.ir_slots[params["slot"]]}
            if action != "dht.sample":
                self.revision += 1
            result.update(status="applied", state=self.snapshot())
        except ValueError as exc:
            result["error"] = str(exc)
        self.results[request_id] = result
        if len(self.results) > 128:
            del self.results[next(iter(self.results))]
        return result
