"""SQLite storage layer for latest machine states and alert history."""

from datetime import datetime, timezone
import sqlite3
import threading
from typing import List, Optional

from app.models import AlertEvent, AlertSeverity, MachineState, TelemetryPayload


class TelemetryStore:
    """Thread-safe SQLite repository used by both the MQTT worker and FastAPI routes."""

    def __init__(self, db_path: str = "telemetry.db") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS machine_state (
                    machine_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    temperature_c REAL NOT NULL,
                    pressure_bar REAL NOT NULL,
                    status TEXT NOT NULL,
                    rpm REAL NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    machine_id TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    rule TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    value REAL,
                    threshold REAL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts (id DESC)"
            )

    def upsert_machine_state(self, payload: TelemetryPayload, topic: str) -> MachineState:
        now = datetime.now(timezone.utc).isoformat()
        ts_iso = payload.timestamp.isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO machine_state (
                    machine_id, topic, timestamp, temperature_c, pressure_bar, status, rpm, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(machine_id) DO UPDATE SET
                    topic = excluded.topic,
                    timestamp = excluded.timestamp,
                    temperature_c = excluded.temperature_c,
                    pressure_bar = excluded.pressure_bar,
                    status = excluded.status,
                    rpm = excluded.rpm,
                    updated_at = excluded.updated_at
                """,
                (
                    payload.machine_id,
                    topic,
                    ts_iso,
                    payload.temperature_c,
                    payload.pressure_bar,
                    payload.status.value,
                    payload.rpm,
                    now,
                ),
            )
        return MachineState(
            machine_id=payload.machine_id,
            topic=topic,
            timestamp=ts_iso,
            temperature_c=payload.temperature_c,
            pressure_bar=payload.pressure_bar,
            status=payload.status.value,
            rpm=payload.rpm,
            updated_at=now,
        )

    def add_alerts(self, alerts: List[AlertEvent]) -> List[AlertEvent]:
        if not alerts:
            return []

        stored: List[AlertEvent] = []
        with self._lock, self._conn:
            for alert in alerts:
                cursor = self._conn.execute(
                    """
                    INSERT INTO alerts (
                        machine_id, topic, rule, severity, message, value, threshold, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        alert.machine_id,
                        alert.topic,
                        alert.rule,
                        alert.severity.value,
                        alert.message,
                        alert.value,
                        alert.threshold,
                        alert.created_at,
                    ),
                )
                stored.append(alert.model_copy(update={"id": cursor.lastrowid}))
        return stored

    def list_machines(self) -> List[MachineState]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM machine_state ORDER BY machine_id ASC"
            ).fetchall()
        return [MachineState(**dict(row)) for row in rows]

    def get_machine(self, machine_id: str) -> Optional[MachineState]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM machine_state WHERE machine_id = ?", (machine_id,)
            ).fetchone()
        return MachineState(**dict(row)) if row else None

    def list_alerts(
        self,
        limit: int = 50,
        machine_id: Optional[str] = None,
        severity: Optional[AlertSeverity] = None,
    ) -> List[AlertEvent]:
        query = "SELECT * FROM alerts WHERE 1=1"
        params: list = []

        if machine_id:
            query += " AND machine_id = ?"
            params.append(machine_id)
        if severity:
            query += " AND severity = ?"
            params.append(severity.value)

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            rows = self._conn.execute(query, params).fetchall()

        return [
            AlertEvent(
                id=row["id"],
                machine_id=row["machine_id"],
                topic=row["topic"],
                rule=row["rule"],
                severity=AlertSeverity(row["severity"]),
                message=row["message"],
                value=row["value"],
                threshold=row["threshold"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def count_machines(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM machine_state").fetchone()
        return int(row["cnt"])

    def count_alerts(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM alerts").fetchone()
        return int(row["cnt"])

    def close(self) -> None:
        with self._lock:
            self._conn.close()
