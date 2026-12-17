"""Unit tests for telemetry payload validation and threshold breach rules."""

import json

from app.config import Settings
from app.models import AlertSeverity
from app.rules import process_raw_message

TOPIC = "factory/line1/CNC-01/telemetry"


def _encode(payload: dict) -> bytes:
    return json.dumps(payload).encode("utf-8")


def test_valid_nominal_payload_produces_no_alerts():
    settings = Settings()
    raw = _encode(
        {
            "machine_id": "CNC-01",
            "timestamp": "2026-12-17T10:00:00Z",
            "temperature_c": 65.2,
            "pressure_bar": 6.0,
            "status": "RUNNING",
            "rpm": 2500.0,
        }
    )

    result = process_raw_message(raw, TOPIC, settings)

    assert result.is_valid is True
    assert result.payload is not None
    assert result.payload.machine_id == "CNC-01"
    assert result.alerts == []


def test_malformed_json_is_handled_gracefully():
    settings = Settings()

    result = process_raw_message(b"{not-valid-json", TOPIC, settings)

    assert result.is_valid is False
    assert result.payload is None
    assert len(result.alerts) == 1
    assert result.alerts[0].rule == "MALFORMED_JSON"
    assert result.alerts[0].machine_id == "CNC-01"


def test_missing_required_field_produces_schema_error():
    settings = Settings()
    raw = _encode({"machine_id": "CNC-01", "temperature_c": 60.0})

    result = process_raw_message(raw, TOPIC, settings)

    assert result.is_valid is False
    assert result.payload is None
    assert result.alerts[0].rule == "SCHEMA_VALIDATION_ERROR"


def test_out_of_range_sensor_reading_is_rejected():
    settings = Settings()
    raw = _encode(
        {
            "machine_id": "CNC-01",
            "temperature_c": 999.0,
            "pressure_bar": -5.0,
            "status": "RUNNING",
            "rpm": 1200.0,
        }
    )

    result = process_raw_message(raw, TOPIC, settings)

    assert result.is_valid is False
    assert result.payload is None
    assert len(result.alerts) == 2
    assert all(a.rule == "SENSOR_OUT_OF_RANGE" for a in result.alerts)
    assert all(a.severity == AlertSeverity.CRITICAL for a in result.alerts)


def test_threshold_breaches_and_fault_status_trigger_alerts():
    settings = Settings()
    raw = _encode(
        {
            "machine_id": "PRESS-02",
            "temperature_c": 91.5,
            "pressure_bar": 8.9,
            "status": "FAULT",
            "rpm": 4700.0,
        }
    )

    result = process_raw_message(raw, "factory/line1/PRESS-02/telemetry", settings)

    assert result.is_valid is True
    rules_triggered = {a.rule for a in result.alerts}
    assert rules_triggered == {
        "HIGH_TEMPERATURE",
        "HIGH_PRESSURE",
        "OVERSPEED_RPM",
        "MACHINE_FAULT_STATUS",
    }
    assert all(a.severity == AlertSeverity.CRITICAL for a in result.alerts)


def test_warning_thresholds_trigger_warning_severity():
    settings = Settings()
    raw = _encode(
        {
            "machine_id": "CNC-01",
            "temperature_c": 78.0,
            "pressure_bar": 7.8,
            "status": "RUNNING",
            "rpm": 2000.0,
        }
    )

    result = process_raw_message(raw, TOPIC, settings)

    assert result.is_valid is True
    assert len(result.alerts) == 2
    assert all(a.severity == AlertSeverity.WARNING for a in result.alerts)
