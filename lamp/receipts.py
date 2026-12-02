from dataclasses import asdict, dataclass
import json

from rig.ranges import BusinessError


@dataclass(frozen=True)
class ActionReceipt:
    scope: str
    kind: str
    lamp: str
    request_id: str
    parameters: dict
    sequence: int
    brightness: int
    base: int
    session: str
    scene: str
    revision: str

    def identity(self):
        return {
            'lamp': self.lamp,
            'request_id': self.request_id,
            'kind': self.kind,
            'parameters': self.parameters,
        }

    def as_payload(self):
        return asdict(self)


def freeze_receipt(scope, identity, snapshot):
    return ActionReceipt(
        scope=scope,
        kind=identity['kind'],
        lamp=snapshot.lamp,
        request_id=identity['request_id'],
        parameters=dict(identity['parameters']),
        sequence=snapshot.sequence,
        brightness=snapshot.brightness,
        base=snapshot.base,
        session=snapshot.session,
        scene=snapshot.scene,
        revision=snapshot.revision,
    )


def encode_identity(identity):
    return json.dumps(identity, sort_keys=True, allow_nan=False, separators=(',', ':'))


def assert_same_request(stored, supplied):
    if encode_identity(stored) != encode_identity(supplied):
        raise BusinessError('request_conflict', 409)


def applied_execution(receipt):
    return {'intent': receipt.identity(), 'status': 'applied', 'receipt': receipt.as_payload()}


def rejected_execution(identity, error):
    return {'intent': identity, 'status': 'rejected', 'error': error.as_payload(), 'http_status': error.status}


def matches_intent(execution, identity):
    if not isinstance(execution, dict) or encode_identity(execution.get('intent')) != encode_identity(identity):
        return False
    if execution.get('status') == 'applied':
        try:
            receipt = ActionReceipt(**execution['receipt'])
        except (KeyError, TypeError):
            return False
        return (
            receipt.scope == 'desk'
            and encode_identity(receipt.identity()) == encode_identity(identity)
            and type(receipt.sequence) is int and receipt.sequence > 0
            and type(receipt.brightness) is int and 0 <= receipt.brightness <= 100
        )
    if execution.get('status') == 'rejected':
        error = execution.get('error')
        status = execution.get('http_status')
        return isinstance(error, dict) and isinstance(error.get('code'), str) and type(status) is int and 400 <= status < 500
    return False
