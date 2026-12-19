import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager

import paho.mqtt.client as mqtt
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from . import monitor


logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("coldchain")
mqtt_state = {"connected": False, "enabled": False}
mqtt_client = None


class ReadingPayload(BaseModel):
    sensor_id: str = Field(min_length=1, max_length=80)
    temperature_c: float = Field(ge=-50, le=80)
    humidity_pct: float = Field(ge=0, le=100)
    measured_at: str | None = None
    source: str = "mqtt"


class ThresholdPayload(BaseModel):
    temperature_min_c: float = Field(ge=-50, le=80)
    temperature_max_c: float = Field(ge=-50, le=80)
    humidity_min_pct: float = Field(ge=0, le=100)
    humidity_max_pct: float = Field(ge=0, le=100)


def _on_connect(client, _userdata, _flags, reason_code, _properties):
    if reason_code.is_failure:
        mqtt_state["connected"] = False
        logger.error("MQTT connection was rejected: %s", reason_code)
        return
    mqtt_state["connected"] = True
    topic = os.environ.get("MQTT_TOPIC", "coldchain/+/readings")
    result, _message_id = client.subscribe(topic)
    if result != mqtt.MQTT_ERR_SUCCESS:
        logger.error("Could not subscribe to MQTT topic %s (code %s)", topic, result)
    else:
        logger.info("Subscribed to MQTT topic %s", topic)


def _on_disconnect(_client, _userdata, _disconnect_flags, reason_code, _properties):
    mqtt_state["connected"] = False
    if reason_code.is_failure:
        logger.warning("MQTT connection lost: %s", reason_code)


def _on_message(_client, _userdata, message):
    try:
        payload = json.loads(message.payload.decode("utf-8"))
        reading = ReadingPayload.model_validate(payload)
        monitor.record_reading(reading.model_dump())
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        logger.error("Discarding invalid MQTT reading on %s: %s", message.topic, error)
    except (sqlite3.Error, OSError, TypeError, KeyError):
        logger.exception("Could not store MQTT reading from %s", message.topic)


@asynccontextmanager
async def lifespan(_app):
    global mqtt_client
    monitor.initialize_database()
    mqtt_enabled = os.environ.get("MQTT_ENABLED", "true").lower() == "true"
    mqtt_state["enabled"] = mqtt_enabled
    if mqtt_enabled:
        mqtt_client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="coldchain-api",
        )
        mqtt_client.on_connect = _on_connect
        mqtt_client.on_disconnect = _on_disconnect
        mqtt_client.on_message = _on_message
        host = os.environ.get("MQTT_HOST", "localhost")
        port = int(os.environ.get("MQTT_PORT", "1883"))
        try:
            mqtt_client.connect(host, port, keepalive=30)
            mqtt_client.loop_start()
        except OSError:
            mqtt_state["connected"] = False
            logger.exception("Could not connect to MQTT broker at %s:%s", host, port)
    yield
    if mqtt_client is not None:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()
        mqtt_client = None


app = FastAPI(title="ColdChain Monitor API", version="1.0.0", lifespan=lifespan)


@app.get("/api/health")
def health():
    return {"status": "ok", "mqtt": dict(mqtt_state)}


@app.get("/api/summary")
def summary():
    return monitor.get_summary()


@app.get("/api/readings")
def readings(limit: int = Query(default=100, ge=1, le=500)):
    return monitor.list_readings(limit)


@app.get("/api/alerts")
def alerts(limit: int = Query(default=50, ge=1, le=200)):
    return monitor.list_alerts(limit)


@app.get("/api/thresholds")
def thresholds():
    return monitor.get_thresholds()


@app.put("/api/thresholds")
def save_thresholds(payload: ThresholdPayload):
    try:
        return monitor.update_thresholds(payload.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
