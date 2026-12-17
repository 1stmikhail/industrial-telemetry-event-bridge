# Industrial Telemetry Event Bridge

A clean, modular Proof of Concept (POC) demonstrating an **OT-to-IT telemetry pipeline**: simulated factory-floor machines publish JSON sensor readings over **MQTT** to an **Eclipse Mosquitto** broker, a Python bridge validates payloads and evaluates industrial alarm thresholds, persists latest state and alert history in **SQLite**, and exposes a **FastAPI** REST API for dashboards or downstream systems.

Designed to be read, run, and explained end-to-end in under a week.

## Architecture Overview

```text
+-----------------------+        MQTT (QoS 1)         +--------------------+
|  Simulated Machines   |  factory/<line>/<id>/...    | Eclipse Mosquitto  |
|  CNC-01, PRESS-02,    +---------------------------->+   MQTT Broker      |
|  PACK-03 (publisher)  |                             |   (port 1883)      |
+-----------------------+                             +---------+----------+
                                                                |
                                                     Subscribe: | factory/+/+/telemetry
                                                                v
                                              +-----------------+-----------------+
                                              |    Telemetry Event Bridge (App)   |
                                              |  1. mqtt_bridge.py  (subscriber)  |
                                              |  2. rules.py (validate + alarms)  |
                                              |  3. storage.py (SQLite state/log) |
                                              |  4. api.py (FastAPI REST :8000)   |
                                              +-----------------+-----------------+
                                                                |
                                                                v
                                                HTTP Clients / Dashboards / cURL
                                                GET /health, /machines, /alerts
                                                POST /simulate/alert
```

## Project Structure

```text
industrial-telemetry-event-bridge/
├── app/
│   ├── config.py          # Environment variables & alarm thresholds
│   ├── models.py          # Pydantic schemas (TelemetryPayload, MachineState, AlertEvent)
│   ├── rules.py           # JSON parsing, physical sensor range checks & threshold rules
│   ├── storage.py         # Thread-safe SQLite repository (latest state + alert history)
│   ├── mqtt_bridge.py     # paho-mqtt subscriber connecting broker -> rules -> SQLite
│   ├── api.py             # FastAPI REST endpoints
│   └── main.py            # App factory & lifespan startup/shutdown wiring
├── simulator/
│   └── publisher.py       # Simulated factory line publishing periodic MQTT telemetry
├── mosquitto/
│   └── config/mosquitto.conf
├── tests/
│   ├── test_rules.py      # Unit tests for validation, malformed JSON & threshold breaches
│   ├── test_storage.py    # Unit tests for SQLite upserts & alert filtering
│   └── test_api.py        # FastAPI TestClient smoke & integration tests
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## MQTT Topics & Payload Format

**Topic hierarchy:** `factory/<line_id>/<machine_id>/telemetry`

Examples:
- `factory/line1/CNC-01/telemetry`
- `factory/line1/PRESS-02/telemetry`
- `factory/line2/PACK-03/telemetry`

**JSON Payload Example:**

```json
{
  "machine_id": "CNC-01",
  "timestamp": "2026-12-17T10:15:30.123456+00:00",
  "temperature_c": 68.4,
  "pressure_bar": 6.1,
  "status": "RUNNING",
  "rpm": 2785.0
}
```

### Validation & Default Alarm Rules

- **Malformed JSON / missing fields** -> logged & recorded as `MALFORMED_JSON` or `SCHEMA_VALIDATION_ERROR` (`WARNING`) without crashing the bridge.
- **Physical sensor sanity bounds** (e.g., `temperature_c` outside `[-40, 200]`, `pressure_bar` outside `[0, 25]`, `rpm` outside `[0, 10000]`) -> rejected & recorded as `SENSOR_OUT_OF_RANGE` (`CRITICAL`).
- **Operational thresholds** (configurable via environment variables):
  - Temperature: `>= 75.0 C` (`WARNING`), `>= 85.0 C` (`CRITICAL`)
  - Pressure: `>= 7.5 bar` (`WARNING`), `>= 8.5 bar` (`CRITICAL`)
  - Speed: `>= 4500 RPM` (`CRITICAL`)
  - Machine status `FAULT` -> `MACHINE_FAULT_STATUS` (`CRITICAL`)

## REST API Endpoints

Interactive Swagger UI is available at `http://localhost:8000/docs`.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health, MQTT connection status, and message counters |
| `GET` | `/machines` | Latest telemetry and operational status for all tracked machines |
| `GET` | `/machines/{machine_id}` | Latest telemetry for a specific machine |
| `GET` | `/alerts` | Recent alerts (newest first). Supports `?limit=50`, `?machine_id=CNC-01`, `?severity=CRITICAL` |
| `POST` | `/simulate/alert` | Inject a test telemetry payload directly through the validation/rules pipeline for demos |

**Quick demo with `curl`:**

```bash
curl http://localhost:8000/health
curl http://localhost:8000/machines
curl "http://localhost:8000/alerts?limit=10"

# Trigger a synthetic overheat + overpressure alert
curl -X POST http://localhost:8000/simulate/alert \
  -H "Content-Type: application/json" \
  -d '{"machine_id":"CNC-01","temperature_c":92.5,"pressure_bar":9.1,"status":"RUNNING","rpm":3100}'
```

## Running the Project

### Option 1: Docker Compose (Recommended)

Starts Mosquitto, the FastAPI + MQTT bridge, and the factory simulator together:

```bash
docker compose up --build
```

Then open:
- API docs: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/health`

Stop everything with `Ctrl+C` or `docker compose down`.

### Option 2: Run Locally (Without Docker)

1. Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Start a local Mosquitto broker on `localhost:1883` (or run only Mosquitto via Docker: `docker run -p 1883:1883 -v "$PWD/mosquitto/config/mosquitto.conf:/mosquitto/config/mosquitto.conf" eclipse-mosquitto:2.0`).

   *(You can also run the API without a broker for testing by setting `MQTT_ENABLED=false` and using `POST /simulate/alert`.)*

3. Start the bridge API:

   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

4. In a second terminal, start the simulated factory line:

   ```bash
   python -m simulator.publisher --host localhost --port 1883 --interval 3
   ```

## Running Tests

Tests run completely offline without needing Mosquitto or Docker:

```bash
pytest -v
```

## Key Engineering Trade-Offs

- **SQLite vs. Time-Series DB (TimescaleDB / InfluxDB):** SQLite keeps the POC zero-setup and easy to inspect, storing only latest machine state + alert history. In production with high-frequency sensors (100+ Hz across hundreds of assets), you would write raw telemetry to a time-series database and keep hot state in Redis.
- **In-Process MQTT Subscriber vs. Separate Worker Service:** Running `paho-mqtt`'s background thread inside the FastAPI process keeps deployment simple (one container). In production, separating the ingestion worker from the REST API lets you scale API replicas without duplicating MQTT subscriptions (or requires MQTT v5 shared subscriptions `$share/<group>/<topic>`).
- **QoS 1 (At-Least-Once) Delivery:** Both publisher and subscriber use MQTT QoS 1 so transient disconnects don't silently drop alarms. Downstream alert handlers should therefore treat duplicate deliveries idempotently.
- **Local Security:** Mosquitto is configured with `allow_anonymous true` over plain TCP (`1883`) for local onboarding. Production deployments should enforce TLS (`8883`), client certificates or username/password ACLs, and topic-level authorization per machine.

## License

MIT License — see [LICENSE](LICENSE).
