"""Simulated industrial production line publishing periodic MQTT telemetry."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
import random
import signal
import sys
import time
from typing import Dict, List

import paho.mqtt.client as mqtt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [simulator] %(message)s",
)
logger = logging.getLogger("telemetry.simulator")


@dataclass
class MachineProfile:
    machine_id: str
    line_id: str
    base_temp_c: float
    base_pressure_bar: float
    base_rpm: float


DEFAULT_MACHINES: List[MachineProfile] = [
    MachineProfile("CNC-01", "line1", base_temp_c=64.0, base_pressure_bar=5.8, base_rpm=2800.0),
    MachineProfile("PRESS-02", "line1", base_temp_c=70.0, base_pressure_bar=6.9, base_rpm=1200.0),
    MachineProfile("PACK-03", "line2", base_temp_c=52.0, base_pressure_bar=4.5, base_rpm=1800.0),
]


def generate_telemetry(
    profile: MachineProfile, anomaly_probability: float = 0.12
) -> Dict[str, object]:
    """Generate a realistic telemetry reading with occasional threshold anomalies."""
    temp = profile.base_temp_c + random.uniform(-3.0, 4.0)
    pressure = profile.base_pressure_bar + random.uniform(-0.4, 0.5)
    rpm = max(0.0, profile.base_rpm + random.uniform(-150.0, 150.0))
    status = "RUNNING"

    if random.random() < anomaly_probability:
        anomaly_type = random.choice(["overheat", "overpressure", "overspeed", "fault"])
        if anomaly_type == "overheat":
            temp = random.uniform(86.0, 96.0)
        elif anomaly_type == "overpressure":
            pressure = random.uniform(8.7, 10.2)
        elif anomaly_type == "overspeed":
            rpm = random.uniform(4600.0, 5200.0)
        elif anomaly_type == "fault":
            status = "FAULT"
            rpm = 0.0

    return {
        "machine_id": profile.machine_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "temperature_c": round(temp, 2),
        "pressure_bar": round(pressure, 2),
        "status": status,
        "rpm": round(rpm, 1),
    }


def run_simulator(host: str, port: int, interval_seconds: float, anomaly_rate: float) -> None:
    running = True

    def _handle_signal(signum, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="factory-line-simulator",
    )

    while running:
        try:
            client.connect(host, port, keepalive=60)
            client.loop_start()
            logger.info("Connected to MQTT broker at %s:%d", host, port)
            break
        except Exception as exc:
            logger.warning("Broker not ready (%s). Retrying in 2s...", exc)
            time.sleep(2)

    try:
        while running:
            for profile in DEFAULT_MACHINES:
                topic = f"factory/{profile.line_id}/{profile.machine_id}/telemetry"
                payload = generate_telemetry(profile, anomaly_probability=anomaly_rate)
                encoded = json.dumps(payload)
                result = client.publish(topic, encoded, qos=1)
                if result.rc == mqtt.MQTT_ERR_SUCCESS:
                    logger.info("Published to %s: %s", topic, encoded)
                else:
                    logger.warning("Publish failed (rc=%s) for %s", result.rc, topic)
            time.sleep(interval_seconds)
    finally:
        client.loop_stop()
        client.disconnect()
        logger.info("Simulator stopped cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Publish simulated industrial machine telemetry over MQTT."
    )
    parser.add_argument(
        "--host", default=os.getenv("MQTT_HOST", "localhost"), help="MQTT broker host"
    )
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")), help="MQTT broker port"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.getenv("PUBLISH_INTERVAL_SECONDS", "3.0")),
        help="Seconds between publish cycles (default: 3.0)",
    )
    parser.add_argument(
        "--anomaly-rate",
        type=float,
        default=float(os.getenv("ANOMALY_PROBABILITY", "0.15")),
        help="Probability of injecting an anomaly per message (default: 0.15)",
    )
    args = parser.parse_args()
    run_simulator(args.host, args.port, args.interval, args.anomaly_rate)


if __name__ == "__main__":
    main()
