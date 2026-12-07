import os

# MQTT configuration
MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TOPIC = os.getenv("MQTT_TOPIC", "sismo/+/acc")
MQTT_CLIENT_ID = os.getenv("MQTT_CLIENT_ID", "sismofog-detector")
MQTT_KEEPALIVE = 60

# MQTT sensorcast configuration
MQTT_SENSORCAST_TOPIC = os.getenv(
    "MQTT_SENSORCAST_TOPIC",
    "sensorcast/+/+",
)

MQTT_INPUT_TOPICS = (
    MQTT_TOPIC,
    MQTT_SENSORCAST_TOPIC,
)

# Device configuration
ALLOWED_DEVICES = frozenset(
    device.strip()
    for device in os.getenv("ALLOWED_DEVICES", "A,B,C").split(",")
    if device.strip()
)

# SensorCast configuration
SENSORCAST_CLIENT_PREFIX = "sismofog-phone-"
SENSORCAST_SENSOR_TYPE = 10  # Linear Acceleration (sin gravedad)
# Accelerometer (incluye gravedad). Se acepta para celulares sin giroscopio,
# que no ofrecen Linear Acceleration; el detector le resta la gravedad.
SENSORCAST_ACCELEROMETER_TYPE = 1
SENSORCAST_SOURCE_ACCELEROMETER = "sensorcast-acc"

# Filtro de gravedad: constante de tiempo del pasa-bajos que estima la
# gravedad. Debe ser mucho mayor que el periodo de las vibraciones (~0.1 s)
# para no "comérselas".
GRAVITY_TIME_CONSTANT_SECONDS = float(os.getenv("GRAVITY_TIME_CONSTANT_SECONDS", "1.0"))

# STA/LTA configuration
SAMPLE_RATE = 50

STA_WINDOW_SECONDS = 0.5
LTA_WINDOW_SECONDS = 10

STA_SAMPLES = int(SAMPLE_RATE * STA_WINDOW_SECONDS)
LTA_SAMPLES = int(SAMPLE_RATE * LTA_WINDOW_SECONDS)

STA_LTA_THRESHOLD = 3.0
STA_LTA_OFF_THRESHOLD = 1.5

STA_LTA_EPSILON = 1e-10

# Time-based STA/LTA windows
STA_WINDOW_NS = int(STA_WINDOW_SECONDS * 1_000_000_000)
LTA_WINDOW_NS = int(LTA_WINDOW_SECONDS * 1_000_000_000)

# Minimum sample coverage
MIN_SAMPLE_COVERAGE = 0.8

STA_MIN_SAMPLES = int(STA_SAMPLES * MIN_SAMPLE_COVERAGE)
LTA_MIN_SAMPLES = int(LTA_SAMPLES * MIN_SAMPLE_COVERAGE)

# Maximum interval between consecutive samples
MAX_SAMPLE_GAP_SECONDS = 0.5
MAX_SAMPLE_GAP_NS = int(MAX_SAMPLE_GAP_SECONDS * 1_000_000_000)

# Device monitoring configuration
DEVICE_TIMEOUT_SECONDS = 2.0

DEVICE_TIMEOUT_NS = int(DEVICE_TIMEOUT_SECONDS * 1_000_000_000)

MONITOR_INTERVAL_SECONDS = 0.5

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
