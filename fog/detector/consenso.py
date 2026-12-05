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
    start_monotonic_ns: int | None = None
    end_monotonic_ns: int | None = None
    interrupted: bool = False

    @property
    def duration_seconds(self) -> float:
        if self.start_monotonic_ns is not None and self.end_monotonic_ns is not None:
            return max(
                0.0,
                (self.end_monotonic_ns - self.start_monotonic_ns) / 1_000_000_000,
            )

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
        self.interrupted = False

        self.start_timestamp_ns = None
        self.end_timestamp_ns = None

        self.start_monotonic_ns = None
        self.end_monotonic_ns = None

        self.pga_max = 0.0
        self.r_max = 0.0

    @staticmethod
    def _get_time_ns(result: StaLtaResult) -> int:
        if result.received_monotonic_ns is not None:
            return result.received_monotonic_ns

        return result.timestamp_ns

    def _remove_expired(self, current_time_ns: int):
        """Remove detections outside the consensus window."""

        expired = [
            device_id
            for device_id, result in self.pending.items()
            if (current_time_ns - self._get_time_ns(result) > CONSENSUS_WINDOW_NS)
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
            start_monotonic_ns=self.start_monotonic_ns,
            end_monotonic_ns=self.end_monotonic_ns,
            interrupted=self.interrupted,
        )

    def _finish_event(
        self,
        timestamp_ns: int,
        monotonic_ns: int,
    ) -> ConsensusResult:
        self.active = False

        self.end_timestamp_ns = timestamp_ns
        self.end_monotonic_ns = monotonic_ns

        final_result = self._snapshot(ended=True)

        self.reset()

        return final_result

    def remove_device(
        self,
        device_id: str,
        timestamp_ns: int,
        monotonic_ns: int,
    ) -> ConsensusResult:
        self.pending.pop(device_id, None)

        if self.active and device_id in self.active_devices:
            self.interrupted = True

            self.active_devices.discard(device_id)

            if not self.active_devices:
                return self._finish_event(
                    timestamp_ns,
                    monotonic_ns,
                )

        return self._snapshot()

    def process(
        self,
        result: StaLtaResult,
    ) -> ConsensusResult:
        device_id = result.device_id
        timestamp_ns = result.timestamp_ns
        current_time_ns = self._get_time_ns(result)

        # Handle interruptions before checking readiness
        if result.interrupted:
            return self.remove_device(
                device_id,
                timestamp_ns,
                current_time_ns,
            )

        if not result.ready:
            self.pending.pop(device_id, None)
            return self._snapshot()

        # Process an already confirmed event
        if self.active:
            if (
                result.triggered
                and self.start_monotonic_ns is not None
                and 0
                <= current_time_ns - self.start_monotonic_ns
                <= CONSENSUS_WINDOW_NS
            ):
                self.event_devices.add(device_id)
                self.active_devices.add(device_id)

            if device_id in self.active_devices:
                self._update_peaks(result)

                if result.ended:
                    self.active_devices.discard(device_id)

                    if not self.active_devices:
                        return self._finish_event(
                            timestamp_ns,
                            current_time_ns,
                        )

            return self._snapshot()

        # Remove expired individual detections
        self._remove_expired(current_time_ns)

        if result.ended:
            self.pending.pop(device_id, None)

        # Register a new individual detection
        if result.triggered:
            self.pending[device_id] = result

            candidates = {
                device: detection
                for device, detection in self.pending.items()
                if (
                    0
                    <= current_time_ns - self._get_time_ns(detection)
                    <= CONSENSUS_WINDOW_NS
                )
            }

            # Confirm consensus
            if len(candidates) >= CONSENSUS_MIN_DEVICES:
                self.active = True

                self.event_devices = set(candidates)
                self.active_devices = set(candidates)

                first_detection = min(
                    candidates.values(),
                    key=self._get_time_ns,
                )

                self.start_timestamp_ns = first_detection.timestamp_ns

                self.start_monotonic_ns = self._get_time_ns(first_detection)

                for detection in candidates.values():
                    self._update_peaks(detection)

                self.pending.clear()

                return self._snapshot(confirmed=True)

        return self._snapshot()
