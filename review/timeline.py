from dataclasses import dataclass

from lamp.gateway import LampUnavailable
from lamp.receipts import ActionReceipt


@dataclass(frozen=True)
class TimelineEntry:
    sequence: int
    request_id: str
    kind: str
    lamp: str
    session: str
    scene: str
    revision: str
    brightness: int
    base: int
    parameters: dict


def build_timeline(selection, actions):
    entries = []
    for data in actions:
        receipt = ActionReceipt(**data)
        if (receipt.session, receipt.lamp) != (selection.session, selection.lamp):
            raise LampUnavailable('lamp returned an action outside the selected shift')
        entries.append(TimelineEntry(
            receipt.sequence, receipt.request_id, receipt.kind,
            receipt.lamp, receipt.session, receipt.scene, receipt.revision,
            receipt.brightness, receipt.base, receipt.parameters,
        ))
    entries.sort(key=lambda entry: entry.sequence)
    return tuple(entries)
