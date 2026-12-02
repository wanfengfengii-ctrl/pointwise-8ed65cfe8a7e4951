from dataclasses import dataclass

from lamp.gateway import LampUnavailable
from review.timeline import TimelineEntry


@dataclass(frozen=True)
class ShiftRecord:
    session: str
    lamp: str
    scene: str
    revision: str
    activation: dict
    timeline: tuple[TimelineEntry, ...]


def summarize_shift(selection, timeline):
    source = selection.source
    activation = source.receipts[selection.lamp]
    if not timeline or timeline[0].kind != 'activate' or timeline[0].sequence != activation['sequence']:
        raise LampUnavailable('actual shift history is missing its activation')
    return ShiftRecord(selection.session, selection.lamp, source.scene, source.revision, activation, timeline)
