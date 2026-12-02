from desk.handoff import fetch_execution
from lamp.gateway import LampUnavailable
from lamp.receipts import matches_intent
from rig.ranges import BusinessError, require_identifier


def reconcile_outcome(ledger, intent, execution):
    if intent.execution is None and matches_intent(execution, intent.identity()):
        intent = ledger.store_outcome(intent, execution)
    return intent.as_result()


def submit_intent(ledger, gateway, intent, deliver):
    accepted = ledger.accept(intent)
    if accepted.execution is not None:
        return accepted.as_result()
    try:
        execution = deliver(gateway, accepted)
    except LampUnavailable:
        execution = None
    return reconcile_outcome(ledger, accepted, execution)


def lookup_current(fixtures, gateway, lamp):
    lamp = require_identifier(lamp, 'lamp')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    return gateway.get_current(lamp)


def lookup_request(ledger, gateway, request_id):
    request_id = require_identifier(request_id, 'request_id')
    intent = ledger.find(request_id)
    if intent is None:
        raise BusinessError('unknown_request', 404)
    if intent.execution is not None:
        return intent.as_result()
    try:
        execution = fetch_execution(gateway, intent)
    except LampUnavailable:
        execution = None
    return reconcile_outcome(ledger, intent, execution)
