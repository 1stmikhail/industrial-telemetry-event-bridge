"""Unit tests for the SQLite telemetry and alert store."""

from datetime import datetime, timezone

from app.models import AlertEvent, AlertSeverity, MachineStatus, TelemetryPayload
from app.storage import TelemetryStore


def test_upsert_machine_state_keeps_latest_values():
    store = TelemetryStore(db_path=":memory:")
    try:
        first = TelemetryPayload(
            machine_id="CNC-01",
            timestamp=datetime.now(timezone.utc),
            temperature_c=60.0,
            pressure_bar=5.5,
            status=MachineStatus.RUNNING,
            rpm=2000.0,
        )
        second = TelemetryPayload(
            machine_id="CNC-01",
            timestamp=datetime.now(timezone.utc),
            temperature_c=72.5,
            pressure_bar=6.2,
            status=MachineStatus.IDLE,
            rpm=0.0,
        )

        store.upsert_machine_state(first, "factory/line1/CNC-01/telemetry")
        store.upsert_machine_state(second, "factory/line1/CNC-01/telemetry")

        machines = store.list_machines()
        assert len(machines) == 1
        assert machines[0].temperature_c == 72.5
        assert machines[0].status == "IDLE"
    finally:
        store.close()


def test_alerts_are_stored_newest_first_and_filterable():
    store = TelemetryStore(db_path=":memory:")
    try:
        now = datetime.now(timezone.utc).isoformat()
        store.add_alerts(
            [
                AlertEvent(
                    machine_id="CNC-01",
                    topic="factory/line1/CNC-01/telemetry",
                    rule="HIGH_TEMPERATURE",
                    severity=AlertSeverity.WARNING,
                    message="Temp warning",
                    value=77.0,
                    threshold=75.0,
                    created_at=now,
                ),
                AlertEvent(
                    machine_id="PRESS-02",
                    topic="factory/line1/PRESS-02/telemetry",
                    rule="HIGH_PRESSURE",
                    severity=AlertSeverity.CRITICAL,
                    message="Pressure critical",
                    value=9.2,
                    threshold=8.5,
                    created_at=now,
                ),
            ]
        )

        all_alerts = store.list_alerts(limit=10)
        assert len(all_alerts) == 2
        assert all_alerts[0].machine_id == "PRESS-02"

        critical_only = store.list_alerts(severity=AlertSeverity.CRITICAL)
        assert len(critical_only) == 1
        assert critical_only[0].rule == "HIGH_PRESSURE"

        cnc_only = store.list_alerts(machine_id="CNC-01")
        assert len(cnc_only) == 1
        assert cnc_only[0].severity == AlertSeverity.WARNING
    finally:
        store.close()
