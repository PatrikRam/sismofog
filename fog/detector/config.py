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

# STA/LTA configuration
SAMPLE_RATE = 50

STA_WINDOW_SECONDS = 0.5
LTA_WINDOW_SECONDS = 10

STA_SAMPLES = int(SAMPLE_RATE * STA_WINDOW_SECONDS)
LTA_SAMPLES = int(SAMPLE_RATE * LTA_WINDOW_SECONDS)

STA_LTA_THRESHOLD = 3.0
STA_LTA_OFF_THRESHOLD = 1.5

STA_LTA_EPSILON = 1e-10

# Consensus configuration
CONSENSUS_MIN_DEVICES = 2
CONSENSUS_WINDOW_SECONDS = 1.0

CONSENSUS_WINDOW_NS = int(CONSENSUS_WINDOW_SECONDS * 1_000_000_000)


# Event configuration
FOG_NODE_ID = os.getenv("FOG_NODE_ID", "fog-1")

MQTT_EVENT_CONFIRMED_TOPIC = os.getenv(
    "MQTT_EVENT_CONFIRMED_TOPIC",
    "sismo/eventos/confirmado",
)

MQTT_EVENT_FINISHED_TOPIC = os.getenv(
    "MQTT_EVENT_FINISHED_TOPIC",
    "sismo/eventos/finalizado",
)

MQTT_EVENT_QOS = 1
