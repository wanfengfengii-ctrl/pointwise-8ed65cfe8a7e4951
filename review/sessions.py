from dataclasses import dataclass

from rig.ranges import BusinessError, require_identifier
from scenes.records import ActivationSource


@dataclass(frozen=True)
class ShiftSelection:
    session: str
    lamp: str
    source: ActivationSource


def resolve_shift(fixtures, registry, gateway, session, lamp):
    session = require_identifier(session, 'session')
    lamp = require_identifier(lamp, 'lamp')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    source = registry.get_activation(session)
    if source is None:
        actual = gateway.get_activation(session)
        if actual is None:
            raise BusinessError('unknown_session', 404)
        source = ActivationSource(**actual)
    if lamp not in source.receipts:
        raise BusinessError('lamp_not_in_session', 404)
    return ShiftSelection(session, lamp, source)
