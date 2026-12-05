import json
import math

from config import ALLOWED_DEVICES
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


def parse_sample(
    device_id: str,
    item: dict,
) -> AccelerationSample:
    """Validate and transform an accelerometer sample."""

    if not isinstance(item, dict):
        raise ValidationError("Invalid sample structure")

    if item.get("name") != "accelerometer":
        raise ValidationError("Invalid sensor name")

    timestamp = item.get("time")

    if type(timestamp) is not int or timestamp <= 0:
        raise ValidationError("Invalid timestamp")

    values = item.get("values")

    if not isinstance(values, dict):
        raise ValidationError("Invalid acceleration values")

    x = validate_number(values.get("x"), "x")
    y = validate_number(values.get("y"), "y")
    z = validate_number(values.get("z"), "z")

    sample = AccelerationSample(
        device_id=device_id,
        timestamp_ns=timestamp,
        x=x,
        y=y,
        z=z,
    )

    if not math.isfinite(sample.magnitude):
        raise ValidationError("Invalid acceleration magnitude")

    return sample


def parse_message(
    topic: str,
    payload: bytes,
) -> list[AccelerationSample]:
    """Parse and validate an incoming MQTT message."""

    device_id = validate_topic(topic)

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

    if data.get("deviceId") != device_id:
        raise ValidationError("Device ID does not match topic")

    items = data.get("payload")

    if not isinstance(items, list) or not items:
        raise ValidationError("Invalid or empty payload")

    samples = []

    for item in items:
        sample = parse_sample(device_id, item)
        samples.append(sample)

    return samples
