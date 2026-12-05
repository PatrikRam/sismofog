from dataclasses import dataclass

from config import (
    CONSENSUS_MIN_DEVICES,
    CONSENSUS_WINDOW_NS,
)
from sta_lta import StaLtaResult


@dataclass(frozen=True, slots=True)
class ConsensusResult:
    """Represent the current consensus state."""

    active: bool
    confirmed: bool
    ended: bool

    devices: tuple[str, ...]

    start_timestamp_ns: int | None
    end_timestamp_ns: int | None

    pga_max: float
    r_max: float

    @property
    def duration_seconds(self) -> float:
        """Calculate the event duration."""

        if self.start_timestamp_ns is None or self.end_timestamp_ns is None:
            return 0.0

        return max(
            0.0,
            (self.end_timestamp_ns - self.start_timestamp_ns) / 1_000_000_000,
        )


class ConsensusDetector:
    """Confirm shared vibrations across multiple devices."""

    def __init__(self):
        self.reset()

    def reset(self):
        """Reset all consensus state."""

        self.pending: dict[str, StaLtaResult] = {}
        self.active_devices: set[str] = set()
        self.event_devices: set[str] = set()

        self.active = False

        self.start_timestamp_ns = None
        self.end_timestamp_ns = None

        self.pga_max = 0.0
        self.r_max = 0.0

    def _remove_expired(self, timestamp_ns: int):
        """Remove detections outside the consensus window."""

        expired = [
            device_id
            for device_id, result in self.pending.items()
            if (timestamp_ns - result.timestamp_ns > CONSENSUS_WINDOW_NS)
        ]

        for device_id in expired:
            del self.pending[device_id]

    def _update_peaks(self, result: StaLtaResult):
        """Update maximum acceleration and ratio."""

        self.pga_max = max(
            self.pga_max,
            result.magnitude,
        )

        self.r_max = max(
            self.r_max,
            result.ratio,
        )

    def _snapshot(
        self,
        confirmed: bool = False,
        ended: bool = False,
    ) -> ConsensusResult:
        """Return a snapshot of the consensus state."""

        return ConsensusResult(
            active=self.active,
            confirmed=confirmed,
            ended=ended,
            devices=tuple(sorted(self.event_devices)),
            start_timestamp_ns=self.start_timestamp_ns,
            end_timestamp_ns=self.end_timestamp_ns,
            pga_max=self.pga_max,
            r_max=self.r_max,
        )

    def process(
        self,
        result: StaLtaResult,
    ) -> ConsensusResult:
        """Process an individual STA/LTA result."""

        if not result.ready:
            return self._snapshot()

        device_id = result.device_id
        timestamp_ns = result.timestamp_ns

        # Process an already confirmed event.
        if self.active:
            if (
                result.triggered
                and self.start_timestamp_ns is not None
                and 0 <= timestamp_ns - self.start_timestamp_ns <= CONSENSUS_WINDOW_NS
            ):
                self.event_devices.add(device_id)
                self.active_devices.add(device_id)

            if device_id in self.event_devices:
                self._update_peaks(result)

                if result.active:
                    self.active_devices.add(device_id)

                elif result.ended:
                    self.active_devices.discard(device_id)

                    if not self.active_devices:
                        self.active = False
                        self.end_timestamp_ns = timestamp_ns

                        final_result = self._snapshot(ended=True)

                        self.reset()

                        return final_result

            return self._snapshot()

        # Remove old individual detections.
        self._remove_expired(timestamp_ns)

        # Remove devices that are no longer detecting.
        if result.ended:
            self.pending.pop(device_id, None)

        # Register a new individual detection.
        if result.triggered:
            self.pending[device_id] = result

            candidates = {
                device: detection
                for device, detection in self.pending.items()
                if (0 <= timestamp_ns - detection.timestamp_ns <= CONSENSUS_WINDOW_NS)
            }

            if len(candidates) >= CONSENSUS_MIN_DEVICES:
                self.active = True

                self.event_devices = set(candidates)
                self.active_devices = set(candidates)

                self.start_timestamp_ns = min(
                    detection.timestamp_ns for detection in candidates.values()
                )

                for detection in candidates.values():
                    self._update_peaks(detection)

                self.pending.clear()

                return self._snapshot(confirmed=True)

        return self._snapshot()
