"""Payload parsing, sensor range validation, and threshold breach rules."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import List, Optional, Tuple

from pydantic import ValidationError

from app.config import Settings
from app.models import AlertEvent, AlertSeverity, MachineStatus, TelemetryPayload


@dataclass
class EvaluationResult:
    """Outcome of processing one raw telemetry message."""

    payload: Optional[TelemetryPayload]
    alerts: List[AlertEvent]
    is_valid: bool


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_machine_id_from_topic(topic: str) -> str:
    """Best-effort machine ID fallback when a raw payload cannot be parsed."""
    parts = [p for p in topic.split("/") if p]
    if len(parts) >= 3:
        return parts[-2]
    return "UNKNOWN"


def parse_and_validate_raw(
    raw_bytes: bytes, topic: str, settings: Settings
) -> Tuple[Optional[TelemetryPayload], List[AlertEvent]]:
    """Parse raw MQTT bytes into TelemetryPayload and check physical sensor bounds.

    Returns (payload, validation_alerts). If invalid, payload is None and at least one
    VALIDATION_ERROR alert is returned so the caller can log/store it without crashing.
    """
    now = _utc_now_iso()
    fallback_machine = _extract_machine_id_from_topic(topic)

    try:
        decoded = raw_bytes.decode("utf-8")
        data = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [
            AlertEvent(
                machine_id=fallback_machine,
                topic=topic,
                rule="MALFORMED_JSON",
                severity=AlertSeverity.WARNING,
                message=f"Malformed JSON payload: {exc}",
                created_at=now,
            )
        ]

    if not isinstance(data, dict):
        return None, [
            AlertEvent(
                machine_id=fallback_machine,
                topic=topic,
                rule="INVALID_PAYLOAD_TYPE",
                severity=AlertSeverity.WARNING,
                message="Expected JSON object for telemetry payload.",
                created_at=now,
            )
        ]

    try:
        payload = TelemetryPayload.model_validate(data)
    except ValidationError as exc:
        machine_id = str(data.get("machine_id") or fallback_machine)
        first_error = exc.errors()[0]
        field = ".".join(str(loc) for loc in first_error.get("loc", []))
        msg = first_error.get("msg", "Validation error")
        return None, [
            AlertEvent(
                machine_id=machine_id,
                topic=topic,
                rule="SCHEMA_VALIDATION_ERROR",
                severity=AlertSeverity.WARNING,
                message=f"Invalid field '{field}': {msg}",
                created_at=now,
            )
        ]

    # Physical range checks catch broken sensors (e.g. -999 C or negative RPM).
    range_alerts: List[AlertEvent] = []
    if not (settings.temp_min_c <= payload.temperature_c <= settings.temp_max_c):
        range_alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="SENSOR_OUT_OF_RANGE",
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"Temperature {payload.temperature_c} C is outside physical sensor range "
                    f"[{settings.temp_min_c}, {settings.temp_max_c}] C."
                ),
                value=payload.temperature_c,
                created_at=now,
            )
        )

    if not (settings.pressure_min_bar <= payload.pressure_bar <= settings.pressure_max_bar):
        range_alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="SENSOR_OUT_OF_RANGE",
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"Pressure {payload.pressure_bar} bar is outside physical sensor range "
                    f"[{settings.pressure_min_bar}, {settings.pressure_max_bar}] bar."
                ),
                value=payload.pressure_bar,
                created_at=now,
            )
        )

    if not (settings.rpm_min <= payload.rpm <= settings.rpm_max):
        range_alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="SENSOR_OUT_OF_RANGE",
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"RPM {payload.rpm} is outside physical sensor range "
                    f"[{settings.rpm_min}, {settings.rpm_max}]."
                ),
                value=payload.rpm,
                created_at=now,
            )
        )

    if range_alerts:
        return None, range_alerts

    return payload, []


def evaluate_thresholds(
    payload: TelemetryPayload, topic: str, settings: Settings
) -> List[AlertEvent]:
    """Evaluate operational thresholds on a validated telemetry payload."""
    now = _utc_now_iso()
    alerts: List[AlertEvent] = []

    # Temperature rules (Critical takes precedence over Warning)
    if payload.temperature_c >= settings.temp_critical_c:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="HIGH_TEMPERATURE",
                severity=AlertSeverity.CRITICAL,
                message=f"Temperature {payload.temperature_c:.1f} C exceeded critical limit ({settings.temp_critical_c:.1f} C).",
                value=payload.temperature_c,
                threshold=settings.temp_critical_c,
                created_at=now,
            )
        )
    elif payload.temperature_c >= settings.temp_warning_c:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="HIGH_TEMPERATURE",
                severity=AlertSeverity.WARNING,
                message=f"Temperature {payload.temperature_c:.1f} C exceeded warning limit ({settings.temp_warning_c:.1f} C).",
                value=payload.temperature_c,
                threshold=settings.temp_warning_c,
                created_at=now,
            )
        )

    # Pressure rules
    if payload.pressure_bar >= settings.pressure_critical_bar:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="HIGH_PRESSURE",
                severity=AlertSeverity.CRITICAL,
                message=f"Pressure {payload.pressure_bar:.2f} bar exceeded critical limit ({settings.pressure_critical_bar:.2f} bar).",
                value=payload.pressure_bar,
                threshold=settings.pressure_critical_bar,
                created_at=now,
            )
        )
    elif payload.pressure_bar >= settings.pressure_warning_bar:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="HIGH_PRESSURE",
                severity=AlertSeverity.WARNING,
                message=f"Pressure {payload.pressure_bar:.2f} bar exceeded warning limit ({settings.pressure_warning_bar:.2f} bar).",
                value=payload.pressure_bar,
                threshold=settings.pressure_warning_bar,
                created_at=now,
            )
        )

    # Overspeed rule
    if payload.rpm >= settings.rpm_critical:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="OVERSPEED_RPM",
                severity=AlertSeverity.CRITICAL,
                message=f"Spindle/line speed {payload.rpm:.0f} RPM exceeded limit ({settings.rpm_critical:.0f} RPM).",
                value=payload.rpm,
                threshold=settings.rpm_critical,
                created_at=now,
            )
        )

    # Machine fault status rule
    if payload.status == MachineStatus.FAULT:
        alerts.append(
            AlertEvent(
                machine_id=payload.machine_id,
                topic=topic,
                rule="MACHINE_FAULT_STATUS",
                severity=AlertSeverity.CRITICAL,
                message=f"Machine {payload.machine_id} reported FAULT status.",
                created_at=now,
            )
        )

    return alerts


def process_raw_message(
    raw_bytes: bytes, topic: str, settings: Settings
) -> EvaluationResult:
    """Run full validation and threshold evaluation on a raw MQTT payload."""
    payload, validation_alerts = parse_and_validate_raw(raw_bytes, topic, settings)
    if payload is None:
        return EvaluationResult(payload=None, alerts=validation_alerts, is_valid=False)

    threshold_alerts = evaluate_thresholds(payload, topic, settings)
    return EvaluationResult(payload=payload, alerts=threshold_alerts, is_valid=True)
