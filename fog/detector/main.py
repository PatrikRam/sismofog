import logging
import signal
import time
from dataclasses import dataclass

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
from gravedad import GravedadManager
from receptor import ValidationError, parse_message
from salud import EstadoDetector, servidor_salud  #importado de salud.py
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
gravedad_manager = GravedadManager()


# Device state
@dataclass(slots=True)
class DeviceState:
    source: str
    last_seen_ns: int
    sample_count: int = 0


devices: dict[str, DeviceState] = {}

# Application state
running = True


def reset_detector_state():
    sta_lta_manager.reset()
    consensus_detector.reset()
    event_publisher.reset()
    deduplicator.reset()
    gravedad_manager.reset()
    devices.clear()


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
        for device_id, state in devices.items()
        if current_time_ns - state.last_seen_ns >= DEVICE_TIMEOUT_NS
    ]

    for device_id in expired_devices:
        state = devices.pop(device_id)

        elapsed_seconds = (current_time_ns - state.last_seen_ns) / 1_000_000_000

        logger.warning(
            "DEVICE TIMEOUT | Device: %s | Inactive for: %.3f s",
            device_id,
            elapsed_seconds,
        )

        result = consensus_detector.remove_device(
            device_id=device_id,
            timestamp_ns=time.time_ns(),
            monotonic_ns=current_time_ns,
        )

        handle_consensus_result(client, result)

        sta_lta_manager.remove_device(device_id)
        deduplicator.remove_device(device_id)
        gravedad_manager.remove_device(device_id)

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
        logger.info("Disconnected from MQTT broker")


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

        state = devices.get(device_id)

        # Prevent mixing sources for the same device
        if state is not None and state.source != source:
            logger.debug(
                "Ignoring conflicting source | Device: %s | Source: %s",
                device_id,
                source,
            )
            continue

        if deduplicator.is_duplicate(sample):
            duplicates = deduplicator.total_duplicates

            if duplicates == 1 or duplicates % 50 == 0:
                logger.info(
                    "DUPLICATE SAMPLE | Device: %s | Source: %s | Total duplicates: %d",
                    device_id,
                    source,
                    duplicates,
                )

            continue

        # Register newly connected devices
        if state is None:
            state = DeviceState(
                source=source,
                last_seen_ns=sample.received_monotonic_ns,
            )

            devices[device_id] = state

            logger.info(
                "DEVICE CONNECTED | Device: %s | Source: %s",
                device_id,
                source,
            )

        state.last_seen_ns = sample.received_monotonic_ns
        state.sample_count += 1

        # Accelerometer (con gravedad) -> aceleración lineal
        sample = gravedad_manager.process(sample)

        if state.sample_count == 1 or state.sample_count % 250 == 0:
            logger.info(
                "SAMPLE RECEIVED | Source: %s | "
                "Device: %s | Count: %d | "
                "X: %.6f | Y: %.6f | Z: %.6f | "
                "Magnitude: %.6f",
                source,
                device_id,
                state.sample_count,
                sample.x,
                sample.y,
                sample.z,
                sample.magnitude,
            )

        # Individual vibration detection
        result = sta_lta_manager.process(sample)

        logger.debug(
            "STA/LTA | Device: %s | Ready: %s | STA: %.6f | LTA: %.6f | Ratio: %.3f",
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
                "Timestamp: %s | Ratio: %.3f | Magnitude: %.6f",
                device_id,
                result.timestamp_ns,
                result.ratio,
                result.magnitude,
            )

        if result.ended:
            logger.info(
                "Vibration ended | Device: %s | Timestamp: %s | Ratio: %.3f",
                device_id,
                result.timestamp_ns,
                result.ratio,
            )

        # Multi-device consensus
        consensus_result = consensus_detector.process(result)

        handle_consensus_result(client, consensus_result)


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

    estado_salud = EstadoDetector(tiempo_maximo=10.0)

    logger.info("Starting SismoFog detector")

    with servidor_salud(estado_salud):
        logger.info("Health server started on port 8081")

        try:
            while running:
                try:
                    if not client.is_connected():
                        estado_salud.marcar_no_operativo()

                        client.connect(
                            MQTT_HOST,
                            MQTT_PORT,
                            MQTT_KEEPALIVE,
                        )

                        # Wait for the MQTT connection acknowledgment
                        connection_deadline = time.monotonic() + 5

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
                        raise ConnectionError(f"MQTT loop error: {rc}")

                    current_time = time.monotonic()

                    if current_time - last_monitor_time >= MONITOR_INTERVAL_SECONDS:
                        monitor_devices(client)

                        last_monitor_time = current_time

                    if running and client.is_connected():
                        estado_salud.marcar_operativo()
                    else:
                        estado_salud.marcar_no_operativo()

                except (OSError, ConnectionError) as exc:
                    estado_salud.marcar_no_operativo()

                    logger.warning(
                        "MQTT connection error: %s | Retrying in %s seconds",
                        exc,
                        reconnect_delay,
                    )

                    client.disconnect()

                    retry_deadline = time.monotonic() + reconnect_delay

                    while running and time.monotonic() < retry_deadline:
                        time.sleep(0.1)

                    reconnect_delay = min(
                        reconnect_delay * 2,
                        30,
                    )

        finally:
            estado_salud.marcar_no_operativo()

            client.disconnect()

            logger.info("SismoFog detector stopped")

if __name__ == "__main__":
    main()
