from dataclasses import dataclass

from rig.ranges import require_identifier
from rig.readiness import TargetReadiness
from scenes.plans import evaluate_plan


@dataclass(frozen=True)
class PreviewResult:
    scene: str
    revision: str
    valid: bool
    targets: tuple[TargetReadiness, ...]


def preview(registry, fixtures, scene, revision):
    scene = require_identifier(scene, 'scene')
    revision = require_identifier(revision, 'revision')
    draft = registry.get_revision(scene, revision)
    plan = evaluate_plan(fixtures, draft)
    return PreviewResult(scene, revision, plan.is_valid, plan.targets)
