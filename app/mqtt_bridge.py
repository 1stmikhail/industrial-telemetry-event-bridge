"""MQTT subscriber bridge that ingests telemetry, runs rules, and persists state/alerts."""

import json
import logging
from typing import Optional

import paho.mqtt.client as mqtt

from app.config import Settings
from app.rules import EvaluationResult, process_raw_message
from app.storage import TelemetryStore

logger = logging.getLogger("telemetry.bridge")


class MQTTTelemetryBridge:
    """Connects an MQTT broker to the validation/rules engine and SQLite store."""

    def __init__(self, settings: Settings, store: TelemetryStore) -> None:
        self.settings = settings
        self.store = store
        self.connected: bool = False
        self.messages_processed: int = 0
        self.messages_rejected: int = 0
        self._client: Optional[mqtt.Client] = None

    def start(self) -> None:
        """Start the MQTT client background network loop (non-blocking)."""
        if not self.settings.mqtt_enabled:
            logger.info("MQTT bridge disabled via configuration (MQTT_ENABLED=false).")
            return

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.settings.mqtt_client_id,
        )
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=30)

        self._client = client
        try:
            # connect_async allows the REST API to start even if Mosquitto is still booting.
            client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=60)
            client.loop_start()
            logger.info(
                json.dumps(
                    {
                        "event": "mqtt_bridge_starting",
                        "host": self.settings.mqtt_host,
                        "port": self.settings.mqtt_port,
                        "topic": self.settings.mqtt_topic,
                    }
                )
            )
        except Exception as exc:
            logger.error("Failed to start MQTT bridge: %s", exc)

    def stop(self) -> None:
        """Gracefully stop the MQTT client loop and disconnect."""
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self.connected = False
            logger.info(json.dumps({"event": "mqtt_bridge_stopped"}))

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code == 0:
            self.connected = True
            client.subscribe(self.settings.mqtt_topic, qos=1)
            logger.info(
                json.dumps(
                    {
                        "event": "mqtt_connected",
                        "topic": self.settings.mqtt_topic,
                    }
                )
            )
        else:
            self.connected = False
            logger.warning(
                json.dumps(
                    {
                        "event": "mqtt_connect_failed",
                        "reason_code": str(reason_code),
                    }
                )
            )

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        self.connected = False
        logger.warning(
            json.dumps(
                {
                    "event": "mqtt_disconnected",
                    "reason_code": str(reason_code),
                }
            )
        )

    def _on_message(self, client, userdata, msg: mqtt.MQTTMessage) -> None:
        self.ingest_raw_payload(msg.payload, msg.topic)

    def ingest_raw_payload(self, raw_bytes: bytes, topic: str) -> EvaluationResult:
        """Core ingestion pipeline shared by live MQTT messages and demo/test endpoints."""
        result = process_raw_message(raw_bytes, topic, self.settings)

        if result.is_valid and result.payload is not None:
            self.messages_processed += 1
            self.store.upsert_machine_state(result.payload, topic)
            logger.info(
                json.dumps(
                    {
                        "event": "telemetry_ingested",
                        "machine_id": result.payload.machine_id,
                        "topic": topic,
                        "temperature_c": result.payload.temperature_c,
                        "pressure_bar": result.payload.pressure_bar,
                        "status": result.payload.status.value,
                        "rpm": result.payload.rpm,
                        "alerts_triggered": len(result.alerts),
                    }
                )
            )
        else:
            self.messages_rejected += 1
            logger.warning(
                json.dumps(
                    {
                        "event": "telemetry_rejected",
                        "topic": topic,
                        "reasons": [a.rule for a in result.alerts],
                    }
                )
            )

        if result.alerts:
            stored_alerts = self.store.add_alerts(result.alerts)
            result.alerts = stored_alerts
            for alert in stored_alerts:
                logger.warning(
                    json.dumps(
                        {
                            "event": "alert_recorded",
                            "alert_id": alert.id,
                            "machine_id": alert.machine_id,
                            "rule": alert.rule,
                            "severity": alert.severity.value,
                            "message": alert.message,
                        }
                    )
                )

        return result
