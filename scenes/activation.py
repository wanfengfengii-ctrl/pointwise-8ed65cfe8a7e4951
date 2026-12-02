from dataclasses import asdict, dataclass

from lamp.gateway import LampUnavailable
from rig.ranges import BusinessError, require_identifier
from scenes.plans import evaluate_plan
from scenes.records import ActivationSource


@dataclass(frozen=True)
class ActivationResult:
    status: str
    source: ActivationSource | None = None


def confirm_source(source, session, scene, revision):
    if (source.session, source.scene, source.revision) != (session, scene, revision):
        raise BusinessError('session_conflict', 409)
    return source


def activate(registry, fixtures, gateway, session, scene, revision):
    session = require_identifier(session, 'session')
    scene = require_identifier(scene, 'scene')
    revision = require_identifier(revision, 'revision')
    known = registry.get_activation(session)
    if known is not None:
        return ActivationResult('applied', confirm_source(known, session, scene, revision))

    draft = registry.get_revision(scene, revision)
    plan = evaluate_plan(fixtures, draft)
    try:
        actual = gateway.get_activation(session)
    except LampUnavailable:
        return ActivationResult('pending')
    if actual is None:
        if not plan.is_valid:
            raise BusinessError('scene_preflight_failed', 422, [asdict(row) for row in plan.targets])
        try:
            actual = gateway.activate(session, scene, revision, plan.legal_bases())
        except LampUnavailable:
            return ActivationResult('pending')
    source = confirm_source(ActivationSource(**actual), session, scene, revision)
    return ActivationResult('applied', registry.record_activation(source))
