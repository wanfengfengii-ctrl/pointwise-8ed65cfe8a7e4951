from dataclasses import dataclass

from rig.ranges import BrightnessRange, BusinessError, require_identifier


@dataclass(frozen=True)
class CalibrationResult:
    lamp: str
    lower: int
    upper: int


def calibrate(fixtures, lamp, lower, upper):
    lamp = require_identifier(lamp, 'lamp')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    bounds = BrightnessRange(lower, upper)
    saved = fixtures.save_calibration(lamp, bounds)
    return CalibrationResult(saved.lamp, bounds.lower, bounds.upper)
