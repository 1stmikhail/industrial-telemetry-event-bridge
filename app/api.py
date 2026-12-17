"""REST API endpoints for inspecting machine telemetry, alerts, and bridge health."""

from datetime import datetime, timezone
import json
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app.models import AlertEvent, AlertSeverity, MachineState, SimulateAlertRequest

router = APIRouter()


@router.get("/health", tags=["System"])
def health(request: Request) -> dict:
    """Return service health, MQTT broker connectivity, and ingestion counters."""
    store = request.app.state.store
    bridge = request.app.state.bridge
    settings = request.app.state.settings
    return {
        "status": "ok",
        "mqtt": {
            "enabled": settings.mqtt_enabled,
            "connected": bridge.connected,
            "broker": f"{settings.mqtt_host}:{settings.mqtt_port}",
            "topic": settings.mqtt_topic,
        },
        "stats": {
            "machines_tracked": store.count_machines(),
            "alerts_recorded": store.count_alerts(),
            "messages_processed": bridge.messages_processed,
            "messages_rejected": bridge.messages_rejected,
        },
    }


@router.get("/machines", response_model=List[MachineState], tags=["Telemetry"])
def list_machines(request: Request) -> List[MachineState]:
    """Return the latest recorded telemetry and operational status for every machine."""
    return request.app.state.store.list_machines()


@router.get("/machines/{machine_id}", response_model=MachineState, tags=["Telemetry"])
def get_machine(machine_id: str, request: Request) -> MachineState:
    """Return the latest state for a single machine by ID."""
    machine = request.app.state.store.get_machine(machine_id)
    if machine is None:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found.")
    return machine


@router.get("/alerts", response_model=List[AlertEvent], tags=["Alerts"])
def list_alerts(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    machine_id: Optional[str] = Query(default=None),
    severity: Optional[AlertSeverity] = Query(default=None),
) -> List[AlertEvent]:
    """Return recent threshold breach and validation alerts, newest first."""
    return request.app.state.store.list_alerts(
        limit=limit, machine_id=machine_id, severity=severity
    )


@router.post("/simulate/alert", tags=["Demo"])
def simulate_alert(body: SimulateAlertRequest, request: Request) -> dict:
    """Inject a synthetic telemetry payload through the live validation/rules pipeline.

    Useful for demos and smoke testing without waiting for a real threshold spike.
    """
    bridge = request.app.state.bridge
    topic = f"factory/line1/{body.machine_id}/telemetry"
    payload_dict = {
        "machine_id": body.machine_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "temperature_c": body.temperature_c,
        "pressure_bar": body.pressure_bar,
        "status": body.status.value,
        "rpm": body.rpm,
    }
    raw = json.dumps(payload_dict).encode("utf-8")
    result = bridge.ingest_raw_payload(raw, topic)

    return {
        "ingested": result.is_valid,
        "topic": topic,
        "alerts_triggered": [alert.model_dump() for alert in result.alerts],
    }
