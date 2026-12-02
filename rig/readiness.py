from dataclasses import dataclass


@dataclass(frozen=True)
class TargetReadiness:
    lamp: str
    requested: object
    expected_base: int | None
    error: str | None


def check_targets(fixtures, targets):
    targets = tuple(targets)
    facts = fixtures.read_many(lamp for lamp, _ in targets)
    results = []
    for lamp, value in targets:
        fixture = facts.get(lamp)
        if fixture is None:
            error = 'unknown_fixture'
        elif not fixture.is_ready:
            error = 'fixture_not_calibrated'
        elif type(value) is not int:
            error = 'base_not_integer'
        elif not fixture.calibrated_range.contains(value):
            error = 'outside_calibrated_range'
        else:
            error = None
        results.append(TargetReadiness(lamp, value, value if error is None else None, error))
    return tuple(results)
