"""Parsing helpers for the Companion's line-oriented serial protocol."""

from ipaddress import IPv4Address
import json
import re


SETTING_KEYS = ("dht", "mic", "ir_rx", "oled", "ir_tx")
SERVO_STATUS = re.compile(
    r"(SERVO boot: )?SERVO: s1=(off|[0-9]{2,3}) s2=(off|[0-9]{2,3}) "
    r"uptime_ms=([0-9]+) reset_reason=([0-9]+) brownout=([01])"
)
WIFI_STATES = {
    "current", "trying", "ready", "saved", "restored", "timeout",
    "not_ready", "save_failed", "voice_busy", "invalid", "trial_active", "mqtt_missing",
}


def wifi_trial_command(ssid, password, broker):
    if not 1 <= len(ssid.encode("utf-8")) <= 32:
        raise ValueError("Tên Wi-Fi phải chứa 1–32 byte.")
    if not 8 <= len(password.encode("utf-8")) <= 63:
        raise ValueError("Mật khẩu Wi-Fi phải chứa 8–63 byte.")
    if any(ord(char) < 32 or ord(char) == 127 for char in ssid + password):
        raise ValueError("Tên và mật khẩu Wi-Fi không được chứa tab hay ký tự điều khiển.")
    try:
        address = IPv4Address(broker.strip())
        if address.packed[0] == 0:
            raise ValueError
    except ValueError:
        raise ValueError("Nhập địa chỉ IPv4 hợp lệ của máy chủ.") from None
    return f"wifi try {address}\t{ssid}\t{password}"


def parse_wifi_status(line):
    fields = line.split()
    if len(fields) != 4 or fields[0] != "WIFI_CONFIG" or fields[1] not in WIFI_STATES:
        return None
    _, state, local_ip, broker = fields
    try:
        local_ip = IPv4Address(local_ip)
        broker = IPv4Address(broker)
    except ValueError:
        return None
    if state in ("ready", "saved") and (local_ip.is_unspecified or broker.is_unspecified):
        return None
    return state, str(local_ip), str(broker)


def servo_move_command(target, *angles):
    angles = [angle.strip() for angle in angles]
    expected = {"1": 1, "2": 1, "both": 2}
    if expected.get(target) != len(angles) or any(
        not re.fullmatch(r"[0-9]{2,3}", angle) or not 60 <= int(angle) <= 120
        for angle in angles
    ):
        raise ValueError("Nhập góc nguyên từ 60° đến 120°.")
    return f"servo {target} " + " ".join(str(int(angle)) for angle in angles)


def parse_servo_status(line):
    match = SERVO_STATUS.fullmatch(line)
    if match is None:
        return None
    boot, servo1, servo2, uptime, reason, brownout = match.groups()
    return servo1, servo2, int(uptime), int(reason), brownout == "1", bool(boot)


def parse_settings_line(line):
    """Return a validated settings snapshot, or None for any other line.

    Machine lines are deliberately strict: they must begin with ``SETTINGS ``,
    contain JSON, have exactly the known keys, and use real JSON booleans.
    """
    if isinstance(line, bytes):
        try:
            line = line.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(line, str):
        return None

    line = line.rstrip("\r\n")
    if not line.startswith("SETTINGS "):
        return None
    try:
        value = json.loads(line[len("SETTINGS "):])
    except (TypeError, ValueError):
        return None
    if not isinstance(value, dict) or set(value) != set(SETTING_KEYS):
        return None
    if any(type(value[key]) is not bool for key in SETTING_KEYS):
        return None
    return {key: value[key] for key in SETTING_KEYS}
