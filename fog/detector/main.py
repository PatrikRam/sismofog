import logging
import signal

import paho.mqtt.client as mqtt
from config import (
    MQTT_CLIENT_ID,
    MQTT_HOST,
    MQTT_KEEPALIVE,
    MQTT_PORT,
    MQTT_TOPIC,
)
from consenso import ConsensusDetector
from eventos import EventPublisher
from receptor import ValidationError, parse_message
from sta_lta import StaLtaManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)

detector_manager = StaLtaManager()
consensus_detector = ConsensusDetector()
event_publisher = EventPublisher()


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        logger.info("Connected to MQTT broker")

        detector_manager.reset()
        consensus_detector.reset()
        event_publisher.reset()

        client.subscribe(MQTT_TOPIC)

        logger.info("Subscribed to topic: %s", MQTT_TOPIC)
    else:
        logger.error("Connection failed: %s", reason_code)


def on_publish(
    client,
    userdata,
    mid,
    reason_code,
    properties,
):
    if reason_code.is_failure:
        logger.error(
            "MQTT publication rejected | MID: %s | Reason: %s",
            mid,
            reason_code,
        )
    else:
        logger.info(
            "MQTT publication acknowledged | MID: %s",
            mid,
        )


def on_message(client, userdata, message):
    try:
        samples = parse_message(
            topic=message.topic,
            payload=message.payload,
        )

    except ValidationError as exc:
        logger.warning(
            "Rejected message | Topic: %s | Reason: %s",
            message.topic,
            exc,
        )
        return

    for sample in samples:
        result = detector_manager.process(sample)

        logger.debug(
            "STA/LTA | Device: %s | "
            "Magnitude: %.6f | "
            "STA: %.6f | LTA: %.6f | "
            "Ratio: %.3f | Ready: %s | Active: %s",
            result.device_id,
            result.magnitude,
            result.sta,
            result.lta,
            result.ratio,
            result.ready,
            result.active,
        )

        if result.triggered:
            logger.info(
                "Vibration detected | Device: %s | "
                "Timestamp: %d | Ratio: %.3f | "
                "Magnitude: %.6f",
                result.device_id,
                result.timestamp_ns,
                result.ratio,
                result.magnitude,
            )

        elif result.ended:
            logger.info(
                "Vibration ended | Device: %s | Timestamp: %d | Ratio: %.3f",
                result.device_id,
                result.timestamp_ns,
                result.ratio,
            )

        consensus = consensus_detector.process(result)

        if consensus.confirmed:
            logger.info(
                "CONSENSUS CONFIRMED | "
                "Devices: %s | "
                "Start: %d | "
                "PGA: %.6f | R max: %.3f",
                ", ".join(consensus.devices),
                consensus.start_timestamp_ns,
                consensus.pga_max,
                consensus.r_max,
            )

        elif consensus.ended:
            logger.info(
                "CONSENSUS ENDED | "
                "Devices: %s | "
                "Duration: %.3f s | "
                "PGA max: %.6f | R max: %.3f",
                ", ".join(consensus.devices),
                consensus.duration_seconds,
                consensus.pga_max,
                consensus.r_max,
            )

        event_publisher.process(
            client,
            consensus,
        )


def main():
    logger.info("Starting SismoFog detector")

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=MQTT_CLIENT_ID,
    )

    client.on_connect = on_connect
    client.on_message = on_message
    client.on_publish = on_publish

    client.reconnect_delay_set(
        min_delay=1,
        max_delay=30,
    )

    def shutdown(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)

    client.connect_async(
        MQTT_HOST,
        MQTT_PORT,
        MQTT_KEEPALIVE,
    )

    try:
        client.loop_forever(retry_first_connection=True)

    except (KeyboardInterrupt, SystemExit):
        logger.info("Stopping SismoFog detector")

    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
