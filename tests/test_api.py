"""Smoke and integration tests for the FastAPI REST endpoints."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_test_client(tmp_path) -> TestClient:
    settings = Settings(
        mqtt_enabled=False,
        db_path=str(tmp_path / "test_telemetry.db"),
    )
    app = create_app(settings=settings)
    return TestClient(app)


def test_health_endpoint(tmp_path):
    with _make_test_client(tmp_path) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["mqtt"]["enabled"] is False
        assert body["stats"]["machines_tracked"] == 0


def test_simulate_alert_updates_machines_and_alerts(tmp_path):
    with _make_test_client(tmp_path) as client:
        sim_resp = client.post(
            "/simulate/alert",
            json={
                "machine_id": "CNC-01",
                "temperature_c": 91.0,
                "pressure_bar": 9.0,
                "status": "RUNNING",
                "rpm": 2800.0,
            },
        )
        assert sim_resp.status_code == 200
        sim_body = sim_resp.json()
        assert sim_body["ingested"] is True
        assert len(sim_body["alerts_triggered"]) == 2

        machines_resp = client.get("/machines")
        assert machines_resp.status_code == 200
        machines = machines_resp.json()
        assert len(machines) == 1
        assert machines[0]["machine_id"] == "CNC-01"
        assert machines[0]["temperature_c"] == 91.0

        single_resp = client.get("/machines/CNC-01")
        assert single_resp.status_code == 200

        missing_resp = client.get("/machines/DOES-NOT-EXIST")
        assert missing_resp.status_code == 404

        alerts_resp = client.get("/alerts?severity=CRITICAL")
        assert alerts_resp.status_code == 200
        alerts = alerts_resp.json()
        assert len(alerts) == 2
        assert {a["rule"] for a in alerts} == {"HIGH_TEMPERATURE", "HIGH_PRESSURE"}
