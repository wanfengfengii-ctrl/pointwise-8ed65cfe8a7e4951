from dataclasses import dataclass

from rig.ranges import BusinessError, require_identifier


@dataclass(frozen=True)
class DraftTarget:
    lamp: str
    base: object


@dataclass(frozen=True)
class SceneDraft:
    scene: str
    revision: str
    targets: tuple[DraftTarget, ...]

    def as_payload(self):
        return {
            'scene': self.scene,
            'revision': self.revision,
            'targets': {target.lamp: target.base for target in self.targets},
        }


def build_draft(scene, revision, targets):
    scene = require_identifier(scene, 'scene')
    revision = require_identifier(revision, 'revision')
    if not isinstance(targets, dict) or not targets:
        raise BusinessError('invalid_draft_targets')
    rows = [DraftTarget(require_identifier(lamp, 'lamp'), base) for lamp, base in targets.items()]
    return SceneDraft(scene, revision, tuple(sorted(rows, key=lambda row: row.lamp)))
