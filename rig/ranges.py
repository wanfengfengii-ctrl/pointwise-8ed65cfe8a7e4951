from dataclasses import dataclass


MIN_LEVEL = 0
MAX_LEVEL = 100


class BusinessError(Exception):
    def __init__(self, code, status=400, details=None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.details = details

    def as_payload(self):
        payload = {'code': self.code}
        if self.details is not None:
            payload['details'] = self.details
        return payload


def require_identifier(value, field):
    if not isinstance(value, str) or not value.isprintable() or value.strip() != value:
        raise BusinessError('invalid_identifier', details={'field': field})
    return value


def require_integer_level(value, code='invalid_base'):
    if type(value) is not int or not MIN_LEVEL <= value <= MAX_LEVEL:
        raise BusinessError(code)
    return value


@dataclass(frozen=True)
class BrightnessRange:
    lower: int
    upper: int

    def __post_init__(self):
        require_integer_level(self.lower, 'invalid_calibration')
        require_integer_level(self.upper, 'invalid_calibration')
        if self.lower > self.upper:
            raise BusinessError('invalid_calibration')

    def contains(self, value):
        return type(value) is int and self.lower <= value <= self.upper
