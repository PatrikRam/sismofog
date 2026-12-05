import logging
import signal
import time

import paho.mqtt.client as mqtt
from config import (
    DEVICE_TIMEOUT_NS,
    MONITOR_INTERVAL_SECONDS,
    MQTT_CLIENT_ID,
    MQTT_HOST,
    MQTT_INPUT_TOPICS,
    MQTT_KEEPALIVE,
    MQTT_PORT,
)
from consenso import ConsensusDetector, ConsensusResult
from deduplicacion import SampleDeduplicator
from eventos import EventPublisher
from receptor import ValidationError, parse_message
from sta_lta import StaLtaManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)

# Detector components
sta_lta_manager = StaLtaManager()
consensus_detector = ConsensusDetector()
event_publisher = EventPublisher()
deduplicator = SampleDeduplicator()


# Device state
sample_counts: dict[tuple[str, str], int] = {}
device_sources: dict[str, str] = {}
last_seen: dict[str, int] = {}

# Application state
running = True


def reset_detector_state():
    sta_lta_manager.reset()
    consensus_detector.reset()
    event_publisher.reset()
    deduplicator.reset()

    sample_counts.clear()
    device_sources.clear()
    last_seen.clear()


def handle_consensus_result(
    client: mqtt.Client,
    result: ConsensusResult,
):
    if result.confirmed:
        logger.info(
            "CONSENSUS CONFIRMED | Devices: %s | "
            "Timestamp: %s | PGA: %.6f | R max: %.3f",
            ", ".join(result.devices),
            result.start_timestamp_ns,
            result.pga_max,
            result.r_max,
        )

    elif result.ended:
        logger.info(
            "CONSENSUS ENDED | Devices: %s | "
            "Duration: %.3f s | PGA: %.6f | "
            "R max: %.3f | Interrupted: %s",
            ", ".join(result.devices),
            result.duration_seconds,
            result.pga_max,
            result.r_max,
            result.interrupted,
        )

    event_publisher.process(client, result)


def monitor_devices(client: mqtt.Client):
    current_time_ns = time.monotonic_ns()

    expired_devices = [
        device_id
        for device_id, timestamp_ns in last_seen.items()
        if current_time_ns - timestamp_ns >= DEVICE_TIMEOUT_NS
    ]

    for device_id in expired_devices:
        last_timestamp_ns = last_seen.pop(device_id)

        elapsed_seconds = (
            current_time_ns - last_timestamp_ns
        ) / 1_000_000_000

        logger.warning(
            "DEVICE TIMEOUT | Device: %s | "
            "Inactive for: %.3f s",
            device_id,
            elapsed_seconds,
        )

        # Remove the device from the consensus
        result = consensus_detector.remove_device(
            device_id=device_id,
            timestamp_ns=time.time_ns(),
            monotonic_ns=current_time_ns,
        )

        handle_consensus_result(client, result)

        # Reset device detection state
        sta_lta_manager.remove_device(device_id)
        deduplicator.remove_device(device_id)

        # Release the device source
        device_sources.pop(device_id, None)

        # Remove sample counters
        for key in list(sample_counts):
            if key[1] == device_id:
                del sample_counts[key]

        logger.info(
            "DEVICE STATE RESET | Device: %s",
            device_id,
        )


def on_connect(
    client,
    userdata,
    flags,
    reason_code,
    properties,
):
    if reason_code.is_failure:
        logger.error(
            "MQTT connection failed: %s",
            reason_code,
        )
        return

    logger.info(
        "Connected to MQTT broker at %s:%s",
        MQTT_HOST,
        MQTT_PORT,
    )

    reset_detector_state()

    for topic in MQTT_INPUT_TOPICS:
        client.subscribe(topic, qos=0)

        logger.info(
            "Subscribed to topic: %s",
            topic,
        )


def on_disconnect(
    client,
    userdata,
    disconnect_flags,
    reason_code,
    properties,
):
    if reason_code.is_failure:
        logger.warning(
            "MQTT connection lost: %s",
            reason_code,
        )
    else:
        logger.info(
            "Disconnected from MQTT broker"
        )


def on_publish(
    client,
    userdata,
    mid,
    reason_code,
    properties,
):
    if reason_code.is_failure:
        logger.error(
            "MQTT publication rejected | "
            "MID: %s | Reason: %s",
            mid,
            reason_code,
        )
    else:
        logger.info(
            "MQTT publication acknowledged | MID: %s",
            mid,
        )


def on_message(client, userdata, message):
    if message.retain:
        logger.debug(
            "Ignoring retained message | Topic: %s",
            message.topic,
        )
        return

    try:
        samples = parse_message(
            message.topic,
            message.payload,
        )

    except ValidationError as exc:
        logger.warning(
            "Rejected message | Topic: %s | Reason: %s",
            message.topic,
            exc,
        )
        return

    for sample in samples:
        device_id = sample.device_id
        source = sample.source

        previous_source = device_sources.get(device_id)

        # Prevent mixing different sources for the same device
        if (
            previous_source is not None
            and previous_source != source
        ):
            logger.debug(
                "Ignoring conflicting source | "
                "Device: %s | Source: %s",
                device_id,
                source,
            )
            continue

        if deduplicator.is_duplicate(sample):
            duplicates = deduplicator.total_duplicates

            if duplicates == 1 or duplicates % 50 == 0:
                logger.info(
                    "DUPLICATE SAMPLE | Device: %s | "
                    "Source: %s | Total duplicates: %d",
                    device_id,
                    source,
                    duplicates,
                )

            continue

        # Register newly connected devices
        if device_id not in last_seen:
            logger.info(
                "DEVICE CONNECTED | Device: %s | Source: %s",
                device_id,
                source,
            )

        device_sources[device_id] = source

        last_seen[device_id] = (
            sample.received_monotonic_ns
            if sample.received_monotonic_ns is not None
            else time.monotonic_ns()
        )

        # Count accepted samples
        key = (source, device_id)

        sample_counts[key] = sample_counts.get(key, 0) + 1

        count = sample_counts[key]

        if count == 1 or count % 250 == 0:
            logger.info(
                "SAMPLE RECEIVED | Source: %s | "
                "Device: %s | Count: %d | "
                "X: %.6f | Y: %.6f | Z: %.6f | "
                "Magnitude: %.6f",
                source,
                device_id,
                count,
                sample.x,
                sample.y,
                sample.z,
                sample.magnitude,
            )

        # Individual vibration detection
        result = sta_lta_manager.process(sample)

        logger.debug(
            "STA/LTA | Device: %s | Ready: %s | "
            "STA: %.6f | LTA: %.6f | Ratio: %.3f",
            device_id,
            result.ready,
            result.sta,
            result.lta,
            result.ratio,
        )

        if result.interrupted:
            logger.warning(
                "DETECTION INTERRUPTED | Device: %s",
                device_id,
            )

        if result.triggered:
            logger.info(
                "Vibration detected | Device: %s | "
                "Timestamp: %s | Ratio: %.3f | "
                "Magnitude: %.6f",
                device_id,
                result.timestamp_ns,
                result.ratio,
                result.magnitude,
            )

        if result.ended:
            logger.info(
                "Vibration ended | Device: %s | "
                "Timestamp: %s | Ratio: %.3f",
                device_id,
                result.timestamp_ns,
                result.ratio,
            )

        # Multi-device consensus
        consensus_result = consensus_detector.process(
            result
        )

        handle_consensus_result(
            client,
            consensus_result,
        )


def handle_shutdown(signum, frame):
    global running

    logger.info("Shutdown signal received")

    running = False


def main():
    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=MQTT_CLIENT_ID,
    )

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.on_publish = on_publish

    reconnect_delay = 1
    last_monitor_time = time.monotonic()

    logger.info("Starting SismoFog detector")

    try:
        while running:
            try:
                if not client.is_connected():
                    client.connect(
                        MQTT_HOST,
                        MQTT_PORT,
                        MQTT_KEEPALIVE,
                    )

                    # Wait for the MQTT connection acknowledgment
                    connection_deadline = (
                        time.monotonic() + 5
                    )

                    while (
                        running
                        and not client.is_connected()
                        and time.monotonic() < connection_deadline
                    ):
                        rc = client.loop(timeout=0.2)

                        if rc != mqtt.MQTT_ERR_SUCCESS:
                            raise ConnectionError(
                                f"MQTT connection error: {rc}"
                            )

                    if not running:
                        break

                    if not client.is_connected():
                        raise ConnectionError(
                            "MQTT connection timeout"
                        )

                    reconnect_delay = 1

                rc = client.loop(timeout=0.1)

                if rc != mqtt.MQTT_ERR_SUCCESS:
                    raise ConnectionError(
                        f"MQTT loop error: {rc}"
                    )

                current_time = time.monotonic()

                if (
                    current_time - last_monitor_time
                    >= MONITOR_INTERVAL_SECONDS
                ):
                    monitor_devices(client)

                    last_monitor_time = current_time

            except (OSError, ConnectionError) as exc:
                logger.warning(
                    "MQTT connection error: %s | "
                    "Retrying in %s seconds",
                    exc,
                    reconnect_delay,
                )

                client.disconnect()

                retry_deadline = (
                    time.monotonic() + reconnect_delay
                )

                while (
                    running
                    and time.monotonic() < retry_deadline
                ):
                    time.sleep(0.1)

                reconnect_delay = min(
                    reconnect_delay * 2,
                    30,
                )

    finally:
        client.disconnect()

        logger.info("SismoFog detector stopped")

if __name__ == "__main__":
    main()
