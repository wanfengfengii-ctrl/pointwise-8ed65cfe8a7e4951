from dataclasses import dataclass

from rig.ranges import BrightnessRange


@dataclass(frozen=True)
class Fixture:
    lamp: str
    calibrated_range: BrightnessRange | None

    @property
    def is_ready(self):
        return self.calibrated_range is not None
