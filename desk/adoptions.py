from lamp.gateway import LampUnavailable
from lamp.receipts import ActionReceipt, assert_same_request, encode_identity
from rig.ranges import BusinessError, require_identifier, require_integer_level
from scenes.records import ActivationSource
from scenes.drafts import build_draft


def _envelope(record, policy):
    payload = {
        'request_id': record['request_id'],
        'lamp': record['lamp'],
        'scene': record['scene'],
        'revision': record['revision'],
        'adjustment_id': record['identity']['parameters']['adjustment_id'],
        'policy': policy,
    }
    execution = record['execution']
    if record['status'] == 'pending' or execution is None:
        return 202, {**payload, 'status': 'pending'}
    if execution['status'] == 'applied':
        return 200, {**payload, 'status': 'applied', 'receipt': execution['receipt']}
    return execution['http_status'], {
        **payload, 'status': 'rejected', 'error': execution['error'],
    }


def _identity(lamp, request_id, adjustment_id, session, seen_base, lower, upper, revision):
    return {
        'lamp': lamp,
        'request_id': request_id,
        'kind': 'adopt',
        'parameters': {
            'adjustment_id': adjustment_id,
            'session': session,
            'seen_base': seen_base,
            'lower': lower,
            'upper': upper,
            'revision': revision,
        },
    }


def _find_session_source(registry, gateway, session):
    source = registry.get_activation(session)
    if source is None:
        actual = gateway.get_activation(session)
        if actual is None:
            raise BusinessError('unknown_session', 404)
        source = ActivationSource(**actual)
    return source


def _settle(adoptions, registry, record, execution, policy):
    identity = record['identity']
    if execution['status'] == 'applied':
        receipt = ActionReceipt(**execution['receipt'])
        registry.save_draft(
            build_draft(record['scene'], record['revision'], {record['lamp']: receipt.base}),
        )
        record = adoptions.finish(record['request_id'], identity, execution, 'applied')
    else:
        record = adoptions.finish(record['request_id'], identity, execution, 'rejected')
    return _envelope(record, policy)


def adopt(fixtures, registry, ledger, adoptions, gateway, policy,
          request_id, lamp, session, adjustment_id, seen_base, lower, upper, revision):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    session = require_identifier(session, 'session')
    adjustment_id = require_identifier(adjustment_id, 'adjustment_id')
    revision = require_identifier(revision, 'revision')
    seen_base = require_integer_level(seen_base)
    lower = require_integer_level(lower, 'invalid_adoption_interval')
    upper = require_integer_level(upper, 'invalid_adoption_interval')
    if lower > upper:
        raise BusinessError('invalid_adoption_interval')
    if fixtures.get(lamp) is None:
        raise BusinessError('unknown_fixture', 404)
    source = _find_session_source(registry, gateway, session)
    if lamp not in source.receipts:
        raise BusinessError('lamp_not_in_session', 404)
    scene = source.scene
    if ledger.find_adjustment(lamp, adjustment_id) is None:
        raise BusinessError('unknown_adjustment', 404)
    fixture = fixtures.get(lamp)
    if not fixture.is_ready or not fixture.calibrated_range.contains(lower) \
            or not fixture.calibrated_range.contains(upper):
        raise BusinessError('outside_calibrated_range')
    identity = _identity(lamp, request_id, adjustment_id, session, seen_base, lower, upper, revision)
    approved = {'seen_base': seen_base, 'lower': lower, 'upper': upper}

    existing = adoptions.find(request_id)
    if existing is not None:
        assert_same_request(existing['identity'], identity)
        if existing['status'] != 'pending':
            return _envelope(existing, policy)
        record = existing
    else:
        record = {
            'request_id': request_id,
            'lamp': lamp,
            'scene': scene,
            'revision': revision,
            'identity': identity,
            'approved': approved,
        }
        adoptions.insert_pending(record)

    try:
        execution = gateway.apply_adoption(
            lamp, request_id, adjustment_id, session, policy, seen_base, lower, upper, revision,
        )
    except LampUnavailable:
        return _envelope(adoptions.find(request_id), policy)
    return _settle(adoptions, registry, record, execution, policy)


def lookup_adoption(adoptions, registry, gateway, policy, request_id):
    request_id = require_identifier(request_id, 'request_id')
    record = adoptions.find(request_id)
    if record is None:
        raise BusinessError('unknown_request', 404)
    if record['status'] != 'pending':
        return _envelope(record, policy)
    identity = record['identity']
    try:
        execution = gateway.get_receipt(request_id)
    except LampUnavailable:
        return _envelope(record, policy)
    if execution is not None and encode_identity(execution.get('intent')) == encode_identity(identity):
        return _settle(adoptions, registry, record, execution, policy)
    return _envelope(record, policy)
