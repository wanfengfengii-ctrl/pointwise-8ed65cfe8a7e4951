from dataclasses import dataclass

from rig.readiness import TargetReadiness, check_targets
from scenes.drafts import SceneDraft


@dataclass(frozen=True)
class ScenePlan:
    draft: SceneDraft
    targets: tuple[TargetReadiness, ...]

    @property
    def is_valid(self):
        return all(target.error is None for target in self.targets)

    def legal_bases(self):
        return {target.lamp: target.expected_base for target in self.targets if target.error is None}


def evaluate_plan(fixtures, draft):
    results = check_targets(fixtures, ((target.lamp, target.base) for target in draft.targets))
    return ScenePlan(draft, results)
