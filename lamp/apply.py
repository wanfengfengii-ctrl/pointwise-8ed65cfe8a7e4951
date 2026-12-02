from lamp.blend import blend_level
from lamp.receipts import applied_execution, assert_same_request, freeze_receipt, rejected_execution
from lamp.store import LampSnapshot
from rig.ranges import BusinessError, require_identifier, require_integer_level


def _identity(lamp, request_id, kind, parameters):
    return {'lamp': lamp, 'request_id': request_id, 'kind': kind, 'parameters': parameters}


def _commit_action(store, connection, previous, scope, identity, base, active, session, scene, revision):
    snapshot = LampSnapshot(
        lamp=identity['lamp'],
        base=base,
        brightness=blend_level(base, active.values()),
        sequence=1 if previous is None else previous.sequence + 1,
        session=session,
        scene=scene,
        revision=revision,
        active=active,
    )
    receipt = freeze_receipt(scope, identity, snapshot)
    store.write_effect(connection, snapshot, receipt)
    return receipt


def apply_activation(store, session, scene, revision, targets):
    session = require_identifier(session, 'session')
    scene = require_identifier(scene, 'scene')
    revision = require_identifier(revision, 'revision')
    if not isinstance(targets, dict) or not targets:
        raise BusinessError('invalid_activation_targets')
    targets = {
        require_identifier(lamp, 'lamp'): require_integer_level(base)
        for lamp, base in targets.items()
    }
    source = {'session': session, 'scene': scene, 'revision': revision, 'targets': targets}
    with store.transaction(write=True) as connection:
        original = store.find_activation(connection, session)
        if original is not None:
            if any(original[key] != value for key, value in source.items()):
                raise BusinessError('session_conflict', 409)
            return original
        actual = {}
        for lamp, base in sorted(targets.items()):
            previous = store.read_state(connection, lamp)
            identity = _identity(lamp, session, 'activate', {'base': base})
            receipt = _commit_action(
                store, connection, previous, 'activation', identity, base,
                previous.active if previous is not None else {}, session, scene, revision,
            )
            actual[lamp] = receipt.as_payload()
        source['receipts'] = actual
        store.save_activation(connection, session, source)
        return source


def apply_base_change(store, lamp, request_id, base):
    identity = _identity(lamp, request_id, 'base', {'base': base})
    with store.transaction(write=True) as connection:
        original = store.find_receipt(connection, 'base', request_id)
        if original is not None:
            assert_same_request(original.identity(), identity)
            return original
        previous = store.read_state(connection, lamp)
        if previous is None:
            raise BusinessError('lamp_not_active', 404)
        return _commit_action(
            store, connection, previous, 'base', identity, base, previous.active,
            previous.session, previous.scene, previous.revision,
        )


def _add_contribution(active, parameters):
    adjustment_id = parameters['adjustment_id']
    if adjustment_id in active:
        raise BusinessError('adjustment_already_active', 409)
    active[adjustment_id] = parameters['delta']


def _remove_contribution(active, parameters):
    adjustment_id = parameters['adjustment_id']
    if adjustment_id not in active:
        raise BusinessError('adjustment_not_active', 409)
    del active[adjustment_id]


def _apply_desk_action(store, identity, change_contributions):
    with store.transaction(write=True) as connection:
        request_id = identity['request_id']
        original = store.find_execution(connection, request_id)
        if original is not None:
            assert_same_request(original['intent'], identity)
            return original
        previous = store.read_state(connection, identity['lamp'])
        try:
            if previous is None:
                raise BusinessError('lamp_not_active', 404)
            active = dict(previous.active)
            change_contributions(active, identity['parameters'])
        except BusinessError as error:
            execution = rejected_execution(identity, error)
            store.save_rejection(connection, request_id, execution)
            return execution
        receipt = _commit_action(
            store, connection, previous, 'desk', identity, previous.base, active,
            previous.session, previous.scene, previous.revision,
        )
        return applied_execution(receipt)


def apply_adjustment(store, lamp, request_id, adjustment_id, delta):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    adjustment_id = require_identifier(adjustment_id, 'adjustment_id')
    if adjustment_id != request_id:
        raise BusinessError('invalid_adjustment_identity')
    if type(delta) is not int:
        raise BusinessError('invalid_delta')
    identity = _identity(lamp, request_id, 'adjust', {'adjustment_id': adjustment_id, 'delta': delta})
    return _apply_desk_action(store, identity, _add_contribution)


def apply_withdrawal(store, lamp, request_id, adjustment_id):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    adjustment_id = require_identifier(adjustment_id, 'adjustment_id')
    identity = _identity(lamp, request_id, 'withdraw', {'adjustment_id': adjustment_id})
    return _apply_desk_action(store, identity, _remove_contribution)


ADOPTION_POLICIES = ('fixed', 'onsite')


def apply_adoption(
    store, lamp, request_id, adjustment_id, session, policy, seen_base, lower, upper, revision,
):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    adjustment_id = require_identifier(adjustment_id, 'adjustment_id')
    session = require_identifier(session, 'session')
    revision = require_identifier(revision, 'revision')
    if policy not in ADOPTION_POLICIES:
        raise BusinessError('invalid_adoption_policy')
    seen_base = require_integer_level(seen_base)
    lower = require_integer_level(lower, 'invalid_adoption_interval')
    upper = require_integer_level(upper, 'invalid_adoption_interval')
    if lower > upper:
        raise BusinessError('invalid_adoption_interval')
    identity = _identity(lamp, request_id, 'adopt', {
        'adjustment_id': adjustment_id,
        'session': session,
        'seen_base': seen_base,
        'lower': lower,
        'upper': upper,
        'revision': revision,
    })
    receipt_identity = _identity(lamp, request_id, 'adopt', {'adjustment_id': adjustment_id})
    with store.transaction(write=True) as connection:
        original = store.find_execution(connection, request_id)
        if original is not None:
            assert_same_request(original['intent'], identity)
            return original
        previous = store.read_state(connection, lamp)
        try:
            if previous is None:
                raise BusinessError('lamp_not_active', 404)
            if previous.session != session:
                raise BusinessError('session_changed', 409)
            if adjustment_id not in previous.active:
                raise BusinessError('adjustment_not_active', 409)
            delta = previous.active[adjustment_id]
            if policy == 'fixed' and previous.base != seen_base:
                raise BusinessError('adoption_base_changed', 409)
            candidate = (seen_base if policy == 'fixed' else previous.base) + delta
            if not lower <= candidate <= upper:
                raise BusinessError('adoption_out_of_range', 409)
        except BusinessError as error:
            execution = rejected_execution(identity, error)
            store.save_rejection(connection, request_id, execution)
            return execution
        active = dict(previous.active)
        del active[adjustment_id]
        snapshot = LampSnapshot(
            lamp=lamp,
            base=candidate,
            brightness=blend_level(candidate, active.values()),
            sequence=previous.sequence + 1,
            session=previous.session,
            scene=previous.scene,
            revision=previous.revision,
            active=active,
        )
        receipt = freeze_receipt('desk', receipt_identity, snapshot)
        store.write_effect(connection, snapshot, receipt)
        execution = applied_execution(receipt)
        execution['intent'] = identity
        store.save_execution_detail(connection, request_id, execution)
        return execution
