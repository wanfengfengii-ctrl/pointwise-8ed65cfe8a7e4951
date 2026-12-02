from desk.handoff import send_adjustment
from desk.ledger import DeskIntent
from desk.outcomes import submit_intent
from rig.ranges import BusinessError, require_identifier


def adjust(fixtures, ledger, gateway, lamp, request_id, delta):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    if type(delta) is not int:
        raise BusinessError('invalid_delta')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    intent = DeskIntent(lamp, request_id, 'adjust', {'adjustment_id': request_id, 'delta': delta})
    return submit_intent(ledger, gateway, intent, send_adjustment)
