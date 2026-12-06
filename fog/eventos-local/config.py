import os

# Activación de MQTT
MQTT_ENABLED = os.getenv(
    "MQTT_ENABLED", "false"
).strip().lower() in {"true", "1", "yes", "on"}


# Configuración del broker MQTT
MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

MQTT_CLIENT_ID = os.getenv(
    "MQTT_CLIENT_ID",
    "sismofog-eventos-local",
)

MQTT_KEEPALIVE = 60


# Configuración de eventos MQTT
MQTT_EVENT_CONFIRMED_TOPIC = os.getenv(
    "MQTT_EVENT_CONFIRMED_TOPIC",
    "sismo/eventos/confirmado",
)

MQTT_EVENT_FINISHED_TOPIC = os.getenv(
    "MQTT_EVENT_FINISHED_TOPIC",
    "sismo/eventos/finalizado",
)

MQTT_EVENT_QOS = 1


# Configuración de reconexión
MQTT_RECONNECT_MIN_DELAY = 1
MQTT_RECONNECT_MAX_DELAY = 30

# Vigencia de las alertas MQTT
MQTT_ALERT_MAX_AGE_SECONDS = 10
MQTT_ALERT_FUTURE_TOLERANCE_SECONDS = 2