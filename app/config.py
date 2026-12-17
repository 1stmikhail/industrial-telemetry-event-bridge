"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    # MQTT broker settings
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    mqtt_topic: str = os.getenv("MQTT_TOPIC", "factory/+/+/telemetry")
    mqtt_client_id: str = os.getenv("MQTT_CLIENT_ID", "telemetry-event-bridge")
    mqtt_enabled: bool = os.getenv("MQTT_ENABLED", "true").lower() == "true"

    # Storage
    db_path: str = os.getenv("DB_PATH", "telemetry.db")
    max_alerts_default: int = int(os.getenv("MAX_ALERTS_DEFAULT", "50"))

    # Alert thresholds (industrial operating limits)
    temp_warning_c: float = float(os.getenv("TEMP_WARNING_C", "75.0"))
    temp_critical_c: float = float(os.getenv("TEMP_CRITICAL_C", "85.0"))
    pressure_warning_bar: float = float(os.getenv("PRESSURE_WARNING_BAR", "7.5"))
    pressure_critical_bar: float = float(os.getenv("PRESSURE_CRITICAL_BAR", "8.5"))
    rpm_critical: float = float(os.getenv("RPM_CRITICAL", "4500.0"))

    # Physical sensor sanity bounds (outside these indicates sensor/payload fault)
    temp_min_c: float = -40.0
    temp_max_c: float = 200.0
    pressure_min_bar: float = 0.0
    pressure_max_bar: float = 25.0
    rpm_min: float = 0.0
    rpm_max: float = 10000.0


def get_settings() -> Settings:
    return Settings()
