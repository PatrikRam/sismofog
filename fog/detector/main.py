import logging

import paho.mqtt.client as mqtt

from config import (
    MQTT_CLIENT_ID,
    MQTT_HOST,
    MQTT_KEEPALIVE,
    MQTT_PORT,
    MQTT_TOPIC,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        logger.info("Connected to MQTT broker")

        client.subscribe(MQTT_TOPIC)

        logger.info("Subscribed to topic: %s", MQTT_TOPIC)
    else:
        logger.error("Connection failed: %s", reason_code)


def on_message(client, userdata, message):
    logger.info(
        "Received message | Topic: %s | Payload: %s",
        message.topic,
        message.payload.decode("utf-8", errors="replace"),
    )


def main():
    logger.info("Starting SismoFog detector")

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=MQTT_CLIENT_ID,
    )

    client.on_connect = on_connect
    client.on_message = on_message

    client.reconnect_delay_set(
        min_delay=1,
        max_delay=30,
    )

    client.connect_async(
        MQTT_HOST,
        MQTT_PORT,
        MQTT_KEEPALIVE,
    )

    try:
        client.loop_forever(retry_first_connection=True)
    except KeyboardInterrupt:
        logger.info("Stopping SismoFog detector")
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()