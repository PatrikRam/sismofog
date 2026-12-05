import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

import paho.mqtt.client as mqtt
from config import (
    FOG_NODE_ID,
    MQTT_EVENT_CONFIRMED_TOPIC,
    MQTT_EVENT_FINISHED_TOPIC,
    MQTT_EVENT_QOS,
)
from consenso import ConsensusResult

logger = logging.getLogger(__name__)


def timestamp_to_iso(timestamp_ns: int) -> str:
    """Convert a nanosecond timestamp to ISO 8601 UTC."""

    seconds, nanoseconds = divmod(
        timestamp_ns,
        1_000_000_000,
    )

    timestamp = datetime.fromtimestamp(
        seconds,
        tz=UTC,
    ).replace(microsecond=nanoseconds // 1_000)

    return timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventPublisher:
    """Generate and publish consensus events through MQTT."""

    def __init__(self, node_id: str = FOG_NODE_ID):
        self.node_id = node_id
        self.event_id: str | None = None

    def reset(self):
        """Reset the current event identifier."""

        self.event_id = None

    def _generate_event_id(self) -> str:
        """Generate a unique event identifier."""

        return f"{self.node_id}-{uuid4().hex}"

    def _build_payload(
        self,
        consensus: ConsensusResult,
        finished: bool = False,
    ) -> dict:
        """Build the event JSON payload."""

        if self.event_id is None:
            raise ValueError("No active event identifier")

        if consensus.start_timestamp_ns is None:
            raise ValueError("Missing event start timestamp")

        payload = {
            "evento_id": self.event_id,
            "nodo": self.node_id,
            "inicio": timestamp_to_iso(consensus.start_timestamp_ns),
            "celulares": list(consensus.devices),
            "pga_max": round(consensus.pga_max, 6),
            "r_max": round(consensus.r_max, 3),
        }

        if finished:
            payload["duracion_s"] = round(consensus.duration_seconds, 3)
            payload["interrumpido"] = consensus.interrupted

        return payload

    def _publish(
        self,
        client: mqtt.Client,
        topic: str,
        payload: dict,
    ) -> bool:
        """Queue an event for MQTT publication."""

        message = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
        )

        result = client.publish(
            topic=topic,
            payload=message,
            qos=MQTT_EVENT_QOS,
            retain=False,
        )

        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            logger.error(
                "Event publication failed | Topic: %s | Event ID: %s | Code: %s",
                topic,
                payload["evento_id"],
                result.rc,
            )

            return False

        logger.info(
            "EVENT QUEUED | Topic: %s | Payload: %s",
            topic,
            message,
        )

        return True

    def process(
        self,
        client: mqtt.Client,
        consensus: ConsensusResult,
    ):
        """Process consensus transitions."""

        if consensus.confirmed:
            self.event_id = self._generate_event_id()

            payload = self._build_payload(consensus)

            self._publish(
                client,
                MQTT_EVENT_CONFIRMED_TOPIC,
                payload,
            )

        elif consensus.ended:
            if self.event_id is None:
                logger.warning("Cannot finalize event without identifier")
                return

            payload = self._build_payload(
                consensus,
                finished=True,
            )

            self._publish(
                client,
                MQTT_EVENT_FINISHED_TOPIC,
                payload,
            )

            self.reset()
