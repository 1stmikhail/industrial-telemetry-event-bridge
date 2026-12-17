"""Data models for telemetry payloads, machine state, and alert events."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class MachineStatus(str, Enum):
    RUNNING = "RUNNING"
    IDLE = "IDLE"
    MAINTENANCE = "MAINTENANCE"
    FAULT = "FAULT"


class AlertSeverity(str, Enum):
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class TelemetryPayload(BaseModel):
    """Schema for incoming machine telemetry JSON messages."""

    machine_id: str = Field(..., min_length=1, examples=["CNC-01"])
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        examples=["2026-12-17T10:00:00Z"],
    )
    temperature_c: float = Field(..., examples=[68.4])
    pressure_bar: float = Field(..., examples=[6.1])
    status: MachineStatus = Field(..., examples=["RUNNING"])
    rpm: float = Field(..., examples=[2400.0])


class MachineState(BaseModel):
    """Latest known state for a machine stored by the bridge."""

    machine_id: str
    topic: str
    timestamp: str
    temperature_c: float
    pressure_bar: float
    status: str
    rpm: float
    updated_at: str


class AlertEvent(BaseModel):
    """Alert generated from a threshold breach, machine fault, or invalid payload."""

    id: Optional[int] = None
    machine_id: str
    topic: str
    rule: str
    severity: AlertSeverity
    message: str
    value: Optional[float] = None
    threshold: Optional[float] = None
    created_at: str


class SimulateAlertRequest(BaseModel):
    """Request body for POST /simulate/alert to trigger a test event during demos."""

    machine_id: str = Field(default="CNC-01", min_length=1)
    temperature_c: float = Field(default=92.5)
    pressure_bar: float = Field(default=9.1)
    status: MachineStatus = Field(default=MachineStatus.RUNNING)
    rpm: float = Field(default=3200.0)
