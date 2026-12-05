import os

# MQTT configuration
MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TOPIC = os.getenv("MQTT_TOPIC", "sismo/+/acc")
MQTT_CLIENT_ID = os.getenv("MQTT_CLIENT_ID", "sismofog-detector")
MQTT_KEEPALIVE = 60

# Device configuration
ALLOWED_DEVICES = frozenset(
    device.strip()
    for device in os.getenv("ALLOWED_DEVICES", "A,B,C").split(",")
    if device.strip()
)
