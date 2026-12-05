from collections import deque
from dataclasses import dataclass

import numpy as np

from config import (
    LTA_SAMPLES,
    STA_LTA_EPSILON,
    STA_LTA_OFF_THRESHOLD,
    STA_LTA_THRESHOLD,
    STA_SAMPLES,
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


class StaLtaDetector:
    """Process acceleration measurements from one device."""

    def __init__(self, device_id: str):
        self.device_id = device_id

        self.sta_buffer = deque(maxlen=STA_SAMPLES)
        self.lta_buffer = deque(maxlen=LTA_SAMPLES)

        self.active = False

    @property
    def ready(self) -> bool:
        """Check if the long-term window is complete."""

        return len(self.lta_buffer) == LTA_SAMPLES

    def reset(self):
        """Reset the detector state."""

        self.sta_buffer.clear()
        self.lta_buffer.clear()
        self.active = False

    def process(
        self,
        sample: AccelerationSample,
    ) -> StaLtaResult:
        """Process a validated acceleration sample."""

        if sample.device_id != self.device_id:
            raise ValueError("Sample belongs to another device")

        magnitude = sample.magnitude

        self.sta_buffer.append(magnitude)
        self.lta_buffer.append(magnitude)

        sta = float(np.mean(self.sta_buffer))
        lta = float(np.mean(self.lta_buffer))

        ratio = 0.0
        triggered = False
        ended = False

        if self.ready:
            ratio = sta / max(lta, STA_LTA_EPSILON)

            if not self.active and ratio >= STA_LTA_THRESHOLD:
                self.active = True
                triggered = True

            elif self.active and ratio <= STA_LTA_OFF_THRESHOLD:
                self.active = False
                ended = True

        return StaLtaResult(
            device_id=self.device_id,
            timestamp_ns=sample.timestamp_ns,
            magnitude=magnitude,
            sta=sta,
            lta=lta,
            ratio=ratio,
            ready=self.ready,
            active=self.active,
            triggered=triggered,
            ended=ended,
        )


class StaLtaManager:
    """Manage independent detectors for multiple devices."""

    def __init__(self):
        self.detectors: dict[str, StaLtaDetector] = {}

    def process(
        self,
        sample: AccelerationSample,
    ) -> StaLtaResult:
        """Process a sample using its corresponding detector."""

        device_id = sample.device_id

        if device_id not in self.detectors:
            self.detectors[device_id] = StaLtaDetector(device_id)

        detector = self.detectors[device_id]

        return detector.process(sample)

    def reset(self):
        """Reset all device detectors."""

        self.detectors.clear()
