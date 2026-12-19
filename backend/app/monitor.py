from contextlib import contextmanager
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_THRESHOLDS = {
    "temperature_min_c": 2.0,
    "temperature_max_c": 8.0,
    "humidity_min_pct": 30.0,
    "humidity_max_pct": 80.0,
}


def _database_path():
    return Path(os.environ.get("DATABASE_PATH", "/data/coldchain.db"))


@contextmanager
def _connect():
    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database():
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sensor_id TEXT NOT NULL,
                temperature_c REAL NOT NULL,
                humidity_pct REAL NOT NULL,
                measured_at TEXT NOT NULL,
                source TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS readings_measured_at_idx
                ON readings(measured_at);
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sensor_id TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('active', 'resolved')),
                opened_at TEXT NOT NULL,
                resolved_at TEXT
            );
            CREATE INDEX IF NOT EXISTS alerts_opened_at_idx
                ON alerts(opened_at);
            CREATE TABLE IF NOT EXISTS thresholds (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                temperature_min_c REAL NOT NULL,
                temperature_max_c REAL NOT NULL,
                humidity_min_pct REAL NOT NULL,
                humidity_max_pct REAL NOT NULL
            );
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO thresholds (
                id, temperature_min_c, temperature_max_c,
                humidity_min_pct, humidity_max_pct
            ) VALUES (1, ?, ?, ?, ?)
            """,
            tuple(DEFAULT_THRESHOLDS.values()),
        )


def get_thresholds():
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT temperature_min_c, temperature_max_c,
                   humidity_min_pct, humidity_max_pct
            FROM thresholds WHERE id = 1
            """
        ).fetchone()
    return dict(row)


def update_thresholds(values):
    expected_keys = set(DEFAULT_THRESHOLDS)
    if set(values) != expected_keys:
        raise ValueError("All four threshold values are required.")
    if values["temperature_min_c"] >= values["temperature_max_c"]:
        raise ValueError("Minimum temperature must be below maximum temperature.")
    if values["humidity_min_pct"] >= values["humidity_max_pct"]:
        raise ValueError("Minimum humidity must be below maximum humidity.")
    with _connect() as connection:
        connection.execute(
            """
            UPDATE thresholds
            SET temperature_min_c = ?, temperature_max_c = ?,
                humidity_min_pct = ?, humidity_max_pct = ?
            WHERE id = 1
            """,
            tuple(values[key] for key in DEFAULT_THRESHOLDS),
        )
    return get_thresholds()


def _alert_message(reading, thresholds):
    violations = []
    temperature = reading["temperature_c"]
    humidity = reading["humidity_pct"]
    if temperature < thresholds["temperature_min_c"]:
        violations.append(
            f"Temperature {temperature:.1f}°C below "
            f"{thresholds['temperature_min_c']:.1f}°C"
        )
    elif temperature > thresholds["temperature_max_c"]:
        violations.append(
            f"Temperature {temperature:.1f}°C above "
            f"{thresholds['temperature_max_c']:.1f}°C"
        )
    if humidity < thresholds["humidity_min_pct"]:
        violations.append(
            f"Humidity {humidity:.1f}% below {thresholds['humidity_min_pct']:.1f}%"
        )
    elif humidity > thresholds["humidity_max_pct"]:
        violations.append(
            f"Humidity {humidity:.1f}% above {thresholds['humidity_max_pct']:.1f}%"
        )
    return " · ".join(violations)


def record_reading(reading):
    measured_at = reading.get("measured_at")
    if measured_at is None:
        measured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    else:
        measured_at = measured_at.isoformat() if isinstance(measured_at, datetime) else str(measured_at)
    normalized = {
        "sensor_id": reading["sensor_id"],
        "temperature_c": float(reading["temperature_c"]),
        "humidity_pct": float(reading["humidity_pct"]),
        "measured_at": measured_at,
        "source": reading.get("source", "mqtt"),
    }

    with _connect() as connection:
        thresholds_row = connection.execute(
            """
            SELECT temperature_min_c, temperature_max_c,
                   humidity_min_pct, humidity_max_pct
            FROM thresholds WHERE id = 1
            """
        ).fetchone()
        thresholds = dict(thresholds_row)
        cursor = connection.execute(
            """
            INSERT INTO readings (
                sensor_id, temperature_c, humidity_pct, measured_at, source
            ) VALUES (?, ?, ?, ?, ?)
            """,
            tuple(normalized.values()),
        )
        normalized["id"] = cursor.lastrowid

        message = _alert_message(normalized, thresholds)
        active = connection.execute(
            "SELECT id FROM alerts WHERE status = 'active' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if message and active is None:
            connection.execute(
                """
                INSERT INTO alerts (sensor_id, message, status, opened_at)
                VALUES (?, ?, 'active', ?)
                """,
                (normalized["sensor_id"], message, measured_at),
            )
        elif message:
            connection.execute(
                "UPDATE alerts SET message = ? WHERE id = ?",
                (message, active["id"]),
            )
        elif active is not None:
            connection.execute(
                """
                UPDATE alerts
                SET status = 'resolved', resolved_at = ?
                WHERE id = ?
                """,
                (measured_at, active["id"]),
            )
    return normalized


def list_readings(limit=100):
    limit = max(1, min(int(limit), 500))
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, sensor_id, temperature_c, humidity_pct, measured_at, source
            FROM readings ORDER BY measured_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def list_alerts(limit=50):
    limit = max(1, min(int(limit), 200))
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, sensor_id, message, status, opened_at, resolved_at
            FROM alerts ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_summary():
    with _connect() as connection:
        latest = connection.execute(
            """
            SELECT id, sensor_id, temperature_c, humidity_pct, measured_at, source
            FROM readings ORDER BY measured_at DESC, id DESC LIMIT 1
            """
        ).fetchone()
        count = connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        active_count = connection.execute(
            "SELECT COUNT(*) FROM alerts WHERE status = 'active'"
        ).fetchone()[0]
    return {
        "latest": dict(latest) if latest else None,
        "reading_count": count,
        "active_alerts": active_count,
    }
