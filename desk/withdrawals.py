from desk.handoff import send_withdrawal
from desk.ledger import DeskIntent
from desk.outcomes import submit_intent
from rig.ranges import BusinessError, require_identifier


def withdraw(fixtures, ledger, gateway, lamp, request_id, adjustment_id):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    adjustment_id = require_identifier(adjustment_id, 'adjustment_id')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    intent = DeskIntent(lamp, request_id, 'withdraw', {'adjustment_id': adjustment_id})
    return submit_intent(ledger, gateway, intent, send_withdrawal)
