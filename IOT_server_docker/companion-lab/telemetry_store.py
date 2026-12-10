"""Bounded sensor history. Test data and live readings never share a source label."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path


DHT_FRESH_MS = 7000


def valid_dht_values(temperature_c, humidity_pct):
    return (type(temperature_c) in (int, float) and 0 <= temperature_c <= 50 and
            type(humidity_pct) in (int, float) and 10 <= humidity_pct <= 95)


def live_sample_age_ms(body):
    dht = body.get("dht")
    if not isinstance(dht, dict) or dht.get("quality") != "valid" or not valid_dht_values(
            dht.get("temperature_c"), dht.get("humidity_pct")):
        return None
    uptime = body.get("uptime_ms")
    sampled = dht.get("sampled_uptime_ms")
    if type(uptime) is not int or type(sampled) is not int or not 0 <= sampled <= uptime:
        return None
    return uptime - sampled


def current_live_reading(body, heartbeat_age_ms):
    age_ms = live_sample_age_ms(body)
    if age_ms is None:
        dht = body.get("dht")
        status = "stale" if isinstance(dht, dict) and dht.get("quality") == "stale" else "no-data"
        return {"status": status, "sample": None}
    age_ms += heartbeat_age_ms
    if age_ms >= DHT_FRESH_MS:
        return {"status": "stale", "sample": None}
    dht = body["dht"]
    return {"status": "fresh", "age_ms": age_ms, "sample": {
        "temperature_c": dht["temperature_c"], "humidity_pct": dht["humidity_pct"],
        "quality": "valid",
    }}


class TelemetryStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS samples ("
                    "environment TEXT NOT NULL, device_id TEXT NOT NULL, "
                    "boot_id TEXT NOT NULL, sampled_ms INTEGER NOT NULL, "
                    "temperature_c REAL NOT NULL, humidity_pct REAL NOT NULL, "
                    "quality TEXT NOT NULL, "
                    "PRIMARY KEY(environment, device_id, boot_id, sampled_ms))"
                )
                conn.execute("CREATE INDEX IF NOT EXISTS sample_age ON samples(sampled_ms)")
                conn.execute("CREATE INDEX IF NOT EXISTS sample_device_age "
                             "ON samples(environment,device_id,sampled_ms)")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=3)

    def record_sample(self, env: str, device_id: str, boot_id: str, sample_ms: int,
                      temperature_c: float, humidity_pct: float, quality: str) -> None:
        if env not in ("lab", "live") or not device_id or not boot_id or \
                type(sample_ms) is not int or sample_ms < 0 or quality not in ("valid", "synthetic"):
            raise ValueError("Invalid telemetry metadata.")
        if (env == "live" and quality != "valid") or (env == "lab" and quality != "synthetic"):
            raise ValueError("Source and measurement quality do not agree.")
        if not valid_dht_values(temperature_c, humidity_pct):
            raise ValueError("Invalid DHT11 measurement.")
        with closing(self._connect()) as conn:
            with conn:
                if env == "live":
                    previous = conn.execute(
                        "SELECT MAX(sampled_ms) FROM samples WHERE environment=? AND device_id=?",
                        (env, device_id),
                    ).fetchone()[0]
                    if previous is not None and sample_ms - previous < 60000:
                        return
                conn.execute(
                    "INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?,?)",
                    (env, device_id, boot_id, sample_ms, temperature_c, humidity_pct, quality),
                )
                conn.execute(
                    "DELETE FROM samples WHERE environment=? AND device_id=? AND sampled_ms < ?",
                    (env, device_id, sample_ms - 396 * 86400000),
                )

    def recent_samples(self, env: str, device_id: str, limit: int = 20) -> list[dict]:
        if env not in ("lab", "live") or not device_id or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid history query.")
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT boot_id,sampled_ms,temperature_c,humidity_pct,quality "
                "FROM samples WHERE environment=? AND device_id=? "
                "ORDER BY sampled_ms DESC LIMIT ?",
                (env, device_id, limit),
            ).fetchall()
        return [dict(zip(("boot_id", "sampled_ms", "temperature_c", "humidity_pct", "quality"), row))
                for row in rows]

    def history(self, env, device_id, since_ms, until_ms, limit=50000):
        if env not in ("live", "lab") or not device_id or \
                type(since_ms) is not int or type(until_ms) is not int or \
                since_ms < 0 or until_ms < since_ms or until_ms - since_ms > 31 * 86400000 or \
                type(limit) is not int or not 1 <= limit <= 50000:
            raise ValueError("Invalid telemetry history range.")
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT sampled_ms,temperature_c,humidity_pct,quality FROM samples "
                "WHERE environment=? AND device_id=? AND sampled_ms BETWEEN ? AND ? "
                "ORDER BY sampled_ms ASC LIMIT ?",
                (env, device_id, since_ms, until_ms, limit),
            ).fetchall()
        return [dict(zip(("sampled_ms", "temperature_c", "humidity_pct", "quality"), row))
                for row in rows]

    def series(self, env, device_id, period, now_ms):
        choices = {"hour": (3600000, 60000), "day": (86400000, 3600000),
                   "month": (30 * 86400000, 86400000)}
        if period not in choices or env not in ("live", "lab") or type(now_ms) is not int:
            raise ValueError("Invalid telemetry series request.")
        window, bucket = choices[period]
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT (sampled_ms / ?) * ? AS bucket_ms, "
                "AVG(temperature_c),AVG(humidity_pct),COUNT(*) FROM samples "
                "WHERE environment=? AND device_id=? AND sampled_ms BETWEEN ? AND ? "
                "GROUP BY bucket_ms ORDER BY bucket_ms LIMIT 800",
                (bucket, bucket, env, device_id, now_ms - window, now_ms),
            ).fetchall()
        return [{"sampled_ms": stamp, "temperature_c": round(temp, 2),
                 "humidity_pct": round(humidity, 2), "count": count}
                for stamp, temp, humidity, count in rows]


def ingest_state(topic: str, body: dict, store: TelemetryStore,
                 received_ms: int | None = None) -> bool:
    """Accept only a validated state forwarded by the appropriate Node-RED path."""
    if not isinstance(body, dict) or body.get("v") != 1:
        return False
    device_id = body.get("device_id")
    env = ("lab" if topic == "smartroom/lab/companion/room-sim/ingest" else
           "live" if topic == "miu/v1/live/miu-body-01/ingest" else None)
    expected_id = "room-sim" if env == "lab" else "miu-body-01"
    if env is None or device_id != expected_id or body.get("source") != (
            "mock" if env == "lab" else "live"):
        return False
    dht = body.get("dht")
    if not isinstance(dht, dict):
        return False
    try:
        if env == "live":
            age_ms = live_sample_age_ms(body)
            if age_ms is None or age_ms >= DHT_FRESH_MS:
                return False
            observed_ms = received_ms if received_ms is not None else time.time_ns() // 1_000_000
            sample_ms = observed_ms - age_ms
        else:
            sample_ms = dht["sampled_ms"]
        store.record_sample(env, device_id, body["boot_id"], sample_ms,
                            dht["temperature_c"], dht["humidity_pct"],
                            "synthetic" if env == "lab" else "valid")
    except (ValueError, KeyError, TypeError):
        return False
    return True


def latest_reading(store: TelemetryStore, env: str, device_id: str,
                   current_ms: int) -> dict:
    rows = store.recent_samples(env, device_id, 1)
    if not rows:
        return {"status": "no-data", "sample": None}
    sample = rows[0]
    age_ms = max(0, current_ms - sample["sampled_ms"])
    return {"status": "fresh" if age_ms < 15000 else "stale",
            "sample": sample, "age_ms": age_ms}
