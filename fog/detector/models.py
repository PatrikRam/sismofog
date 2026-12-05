from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True, slots=True)
class AccelerationSample:
    """Represent a validated acceleration measurement."""

    device_id: str
    timestamp_ns: int
    x: float
    y: float
    z: float

    @property
    def magnitude(self) -> float:
        """Calculate the acceleration magnitude."""

        return hypot(self.x, self.y, self.z)
