
from models import AccelerationSample


class SampleDeduplicator:

    def __init__(self):
        self.last_samples: dict[
            tuple[str, str],
            tuple[int, float, float, float],
        ] = {}

        self.duplicates: dict[
            tuple[str, str],
            int,
        ] = {}

    def reset(self):
        self.last_samples.clear()
        self.duplicates.clear()

    def remove_device(self, device_id: str):
        for key in list(self.last_samples):
            if key[1] == device_id:
                del self.last_samples[key]

        for key in list(self.duplicates):
            if key[1] == device_id:
                del self.duplicates[key]

    def is_duplicate(
        self,
        sample: AccelerationSample,
    ) -> bool:

        if sample.source_timestamp is None:
            return False

        key = (
            sample.source,
            sample.device_id,
        )

        signature = (
            sample.source_timestamp,
            sample.x,
            sample.y,
            sample.z,
        )

        previous = self.last_samples.get(key)

        if previous == signature:
            self.duplicates[key] = (
                self.duplicates.get(key, 0) + 1
            )

            return True

        self.last_samples[key] = signature

        return False

    @property
    def total_duplicates(self) -> int:
        return sum(self.duplicates.values())
