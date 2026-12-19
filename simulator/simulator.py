import json
import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone

import paho.mqtt.client as mqtt


logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("coldchain-simulator")
BROKER = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
TOPIC = os.environ.get("MQTT_TOPIC", "coldchain/demo-cold-room-01/readings")
INTERVAL = max(1, float(os.environ.get("PUBLISH_INTERVAL_SECONDS", "5")))
SENSOR_ID = "demo-cold-room-01"


def make_reading(index, measured_at=None):
    excursion = 12 <= index % 36 < 18
    temperature = 4.6 + math.sin(index / 3) * 0.35
    humidity = 56 + math.sin(index / 5) * 4
    if excursion:
        temperature = 9.2 + math.sin(index) * 0.5
        humidity = 68 + math.sin(index / 2) * 3
    return {
        "sensor_id": SENSOR_ID,
        "temperature_c": round(temperature, 2),
        "humidity_pct": round(humidity, 2),
        "measured_at": (measured_at or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "source": "synthetic",
    }


def main():
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="coldchain-demo-simulator",
    )
    delay = 1
    while True:
        try:
            client.connect(BROKER, PORT, keepalive=30)
            break
        except OSError as error:
            logger.warning("MQTT broker unavailable at %s:%s: %s; retrying", BROKER, PORT, error)
            time.sleep(delay)
            delay = min(delay * 2, 15)

    client.loop_start()
    for index in range(36):
        timestamp = datetime.now(timezone.utc) - timedelta(minutes=(35 - index) * 5)
        client.publish(TOPIC, json.dumps(make_reading(index, timestamp)), qos=1).wait_for_publish()
    logger.info("Published 36 synthetic history readings for %s", SENSOR_ID)

    index = 36
    try:
        while True:
            result = client.publish(TOPIC, json.dumps(make_reading(index)), qos=1)
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error("MQTT publish failed with code %s", result.rc)
            index += 1
            time.sleep(INTERVAL)
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
