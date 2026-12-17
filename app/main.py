"""FastAPI application entrypoint wiring config, SQLite storage, and the MQTT bridge."""

from contextlib import asynccontextmanager
import logging
from typing import Optional

from fastapi import FastAPI

from app.api import router
from app.config import Settings, get_settings
from app.mqtt_bridge import MQTTTelemetryBridge
from app.storage import TelemetryStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Application factory so production and pytest can inject isolated settings."""
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = TelemetryStore(db_path=app_settings.db_path)
        bridge = MQTTTelemetryBridge(settings=app_settings, store=store)
        app.state.settings = app_settings
        app.state.store = store
        app.state.bridge = bridge

        bridge.start()
        try:
            yield
        finally:
            bridge.stop()
            store.close()

    app = FastAPI(
        title="Industrial Telemetry Event Bridge",
        description=(
            "MQTT-to-REST telemetry bridge with payload validation, threshold alerting, "
            "and SQLite state persistence."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    app.include_router(router)
    return app


app = create_app()
