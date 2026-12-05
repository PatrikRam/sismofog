from collections import deque
from dataclasses import dataclass

import numpy as np
from config import (
    LTA_MIN_SAMPLES,
    LTA_WINDOW_NS,
    MAX_SAMPLE_GAP_NS,
    STA_LTA_EPSILON,
    STA_LTA_OFF_THRESHOLD,
    STA_LTA_THRESHOLD,
    STA_MIN_SAMPLES,
    STA_WINDOW_NS,
)
from models import AccelerationSample


@dataclass(frozen=True, slots=True)
class StaLtaResult:
    """Represent the STA/LTA processing result."""

    device_id: str
    timestamp_ns: int
    magnitude: float
    sta: float
    lta: float
    ratio: float
    ready: bool
    active: bool
    triggered: bool
    ended: bool
    received_monotonic_ns: int | None = None
    interrupted: bool = False


class StaLtaDetector:
    """Process acceleration measurements from one device."""

    def __init__(self, device_id: str):
        self.device_id = device_id
        self.sta_buffer: deque[tuple[int, float]] = deque()
        self.lta_buffer: deque[tuple[int, float]] = deque()

        self.active = False
        self.first_timestamp_ns: int | None = None
        self.last_timestamp_ns: int | None = None

    @property
    def ready(self) -> bool:
        """Check if the long-term window is complete."""

        if (
            self.first_timestamp_ns is None
            or self.last_timestamp_ns is None
        ):
            return False

        elapsed_ns = (
            self.last_timestamp_ns - self.first_timestamp_ns
        )

        return (
            elapsed_ns >= LTA_WINDOW_NS
            and len(self.sta_buffer) >= STA_MIN_SAMPLES
            and len(self.lta_buffer) >= LTA_MIN_SAMPLES
        )

    def reset(self):
        """Reset the detector state."""

        self.sta_buffer.clear()
        self.lta_buffer.clear()

        self.active = False
        self.first_timestamp_ns = None
        self.last_timestamp_ns = None

    @staticmethod
    def _remove_expired_samples(
        buffer: deque[tuple[int, float]],
        timestamp_ns: int,
        window_ns: int,
    ):
        cutoff_ns = timestamp_ns - window_ns

        while buffer and buffer[0][0] <= cutoff_ns:
            buffer.popleft()

    @staticmethod
    def _calculate_average(
        buffer: deque[tuple[int, float]],
    ) -> float:
        if not buffer:
            return 0.0

        return float(
            np.mean([magnitude for _, magnitude in buffer])
        )

    def process(
        self,
        sample: AccelerationSample,
    ) -> StaLtaResult:
        """Process a validated acceleration sample."""

        if sample.device_id != self.device_id:
            raise ValueError(
                "Sample belongs to another device"
            )

        timestamp_ns = (
            sample.received_monotonic_ns
            if sample.received_monotonic_ns is not None
            else sample.timestamp_ns
        )

        magnitude = sample.magnitude
        interrupted = False
        triggered = False
        ended = False

        # Detect interruptions or invalid time progression
        if self.last_timestamp_ns is not None:
            gap_ns = (
                timestamp_ns - self.last_timestamp_ns
            )

            if (
                gap_ns < 0
                or gap_ns > MAX_SAMPLE_GAP_NS
            ):
                interrupted = True
                ended = self.active
                self.reset()

        # Initialize the observation period
        if self.first_timestamp_ns is None:
            self.first_timestamp_ns = timestamp_ns

        self.last_timestamp_ns = timestamp_ns

        # Add the new sample
        self.sta_buffer.append(
            (timestamp_ns, magnitude)
        )

        self.lta_buffer.append(
            (timestamp_ns, magnitude)
        )

        # Remove samples outside each time window
        self._remove_expired_samples(
            self.sta_buffer,
            timestamp_ns,
            STA_WINDOW_NS,
        )

        self._remove_expired_samples(
            self.lta_buffer,
            timestamp_ns,
            LTA_WINDOW_NS,
        )

        # Calculate STA and LTA
        sta = self._calculate_average(
            self.sta_buffer
        )

        lta = self._calculate_average(
            self.lta_buffer
        )

        ratio = 0.0
        ready = self.ready

        # Evaluate vibration only with sufficient coverage
        if ready:
            ratio = sta / max(
                lta,
                STA_LTA_EPSILON,
            )

            if (
                not self.active
                and ratio >= STA_LTA_THRESHOLD
            ):
                self.active = True
                triggered = True

            elif (
                self.active
                and ratio <= STA_LTA_OFF_THRESHOLD
            ):
                self.active = False
                ended = True

        elif self.active:
            self.active = False
            ended = True
            interrupted = True

        return StaLtaResult(
            device_id=self.device_id,
            timestamp_ns=sample.timestamp_ns,
            magnitude=magnitude,
            sta=sta,
            lta=lta,
            ratio=ratio,
            ready=ready,
            active=self.active,
            triggered=triggered,
            ended=ended,
            received_monotonic_ns=(
                sample.received_monotonic_ns
            ),
            interrupted=interrupted,
        )


class StaLtaManager:
    """Manage independent detectors for multiple devices."""

    def __init__(self):
        self.detectors: dict[
            str, StaLtaDetector
        ] = {}

    def process(
        self,
        sample: AccelerationSample,
    ) -> StaLtaResult:
        """Process a sample using its corresponding detector."""

        device_id = sample.device_id

        if device_id not in self.detectors:
            self.detectors[device_id] = (
                StaLtaDetector(device_id)
            )

        detector = self.detectors[device_id]

        return detector.process(sample)

    def remove_device(self, device_id: str):
        self.detectors.pop(device_id, None)

    def reset(self):
        """Reset all device detectors."""

        self.detectors.clear()
