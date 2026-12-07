import json
import math
import time

from config import (
    ALLOWED_DEVICES,
    SENSORCAST_ACCELEROMETER_TYPE,
    SENSORCAST_CLIENT_PREFIX,
    SENSORCAST_SENSOR_TYPE,
    SENSORCAST_SOURCE_ACCELEROMETER,
)
from models import AccelerationSample


class ValidationError(ValueError):
    """Raised when an MQTT message is invalid."""


def validate_topic(topic: str) -> str:
    """Validate the MQTT topic and extract the device ID."""

    parts = topic.split("/")

    if len(parts) != 3 or parts[0] != "sismo" or parts[2] != "acc":
        raise ValidationError("Invalid MQTT topic")

    device_id = parts[1]

    if device_id not in ALLOWED_DEVICES:
        raise ValidationError(f"Unknown device: {device_id}")

    return device_id


def validate_sensorcast_topic(topic: str) -> tuple[str, str]:
    parts = topic.split("/")

    if len(parts) != 3 or parts[0] != "sensorcast":
        raise ValidationError("Invalid SensorCast topic")

    client_id = parts[1]
    sensor_name = parts[2]

    if not client_id.startswith(SENSORCAST_CLIENT_PREFIX):
        raise ValidationError("Invalid SensorCast client identifier")

    device_id = client_id[len(SENSORCAST_CLIENT_PREFIX) :]

    if device_id not in ALLOWED_DEVICES:
        raise ValidationError(f"Unknown device: {device_id}")

    if not sensor_name.strip():
        raise ValidationError("Missing sensor name")

    return device_id, sensor_name


def validate_number(value, field: str) -> float:
    """Validate a numeric acceleration value."""

    if type(value) not in (int, float):
        raise ValidationError(f"Invalid numeric value: {field}")

    try:
        number = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValidationError(f"Invalid numeric value: {field}") from exc

    if not math.isfinite(number):
        raise ValidationError(f"Non-finite value: {field}")

    return number


def parse_values(values: dict) -> tuple[float, float, float]:
    if not isinstance(values, dict):
        raise ValidationError("Invalid acceleration values")

    x = validate_number(values.get("x"), "x")
    y = validate_number(values.get("y"), "y")
    z = validate_number(values.get("z"), "z")

    if not math.isfinite(math.hypot(x, y, z)):
        raise ValidationError("Invalid acceleration magnitude")

    return x, y, z


def decode_payload(payload: bytes) -> dict:
    try:
        data = json.loads(payload.decode("utf-8"))
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
    ) as exc:
        raise ValidationError("Invalid JSON payload") from exc

    if not isinstance(data, dict):
        raise ValidationError("Invalid message structure")

    return data


def parse_sample(
    device_id: str,
    item: dict,
    received_monotonic_ns: int,
) -> AccelerationSample:
    """Validate and transform an accelerometer sample."""

    if not isinstance(item, dict):
        raise ValidationError("Invalid sample structure")

    if item.get("name") != "accelerometer":
        raise ValidationError("Invalid sensor name")

    timestamp = item.get("time")

    if type(timestamp) is not int or timestamp <= 0:
        raise ValidationError("Invalid timestamp")

    x, y, z = parse_values(item.get("values"))

    return AccelerationSample(
        device_id=device_id,
        timestamp_ns=timestamp,
        x=x,
        y=y,
        z=z,
        source="simulator",
        source_timestamp=timestamp,
        received_monotonic_ns=received_monotonic_ns,
    )


def parse_simulator_message(
    topic: str,
    data: dict,
    received_monotonic_ns: int,
) -> list[AccelerationSample]:

    device_id = validate_topic(topic)

    if data.get("deviceId") != device_id:
        raise ValidationError("Device ID does not match topic")

    items = data.get("payload")

    if not isinstance(items, list) or not items:
        raise ValidationError("Invalid or empty payload")

    return [
        parse_sample(
            device_id,
            item,
            received_monotonic_ns,
        )
        for item in items
    ]


def parse_sensorcast_message(
    topic: str,
    data: dict,
    received_timestamp_ns: int,
    received_monotonic_ns: int,
) -> list[AccelerationSample]:

    device_id, sensor_name = validate_sensorcast_topic(topic)

    sensor_type = data.get("type")

    if type(sensor_type) is not int:
        raise ValidationError("Invalid sensor type")

    # Linear Acceleration se usa tal cual; Accelerometer trae gravedad y se
    # marca con otra fuente para que el detector se la reste. El resto se ignora.
    if sensor_type == SENSORCAST_SENSOR_TYPE:
        source = "sensorcast"
    elif sensor_type == SENSORCAST_ACCELEROMETER_TYPE:
        source = SENSORCAST_SOURCE_ACCELEROMETER
    else:
        return []

    if data.get("sensor") != sensor_name:
        raise ValidationError("Sensor name does not match topic")

    source_timestamp = data.get("timestamp")

    if type(source_timestamp) is not int or source_timestamp < 0:
        raise ValidationError("Invalid SensorCast timestamp")

    x, y, z = parse_values(data.get("values"))

    sample = AccelerationSample(
        device_id=device_id,
        timestamp_ns=received_timestamp_ns,
        x=x,
        y=y,
        z=z,
        source=source,
        source_timestamp=source_timestamp,
        received_monotonic_ns=received_monotonic_ns,
    )

    return [sample]


def parse_message(
    topic: str,
    payload: bytes,
) -> list[AccelerationSample]:
    """Parse and validate an incoming MQTT message."""

    received_timestamp_ns = time.time_ns()
    received_monotonic_ns = time.monotonic_ns()

    data = decode_payload(payload)

    if topic.startswith("sensorcast/"):
        return parse_sensorcast_message(
            topic,
            data,
            received_timestamp_ns,
            received_monotonic_ns,
        )

    if topic.startswith("sismo/"):
        return parse_simulator_message(
            topic,
            data,
            received_monotonic_ns,
        )

    raise ValidationError("Unsupported MQTT topic")
