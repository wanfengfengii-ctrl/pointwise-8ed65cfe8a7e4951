from lamp.apply import apply_base_change
from rig.ranges import require_identifier, require_integer_level


def set_base(store, lamp, request_id, base):
    lamp = require_identifier(lamp, 'lamp')
    request_id = require_identifier(request_id, 'request_id')
    base = require_integer_level(base)
    return apply_base_change(store, lamp, request_id, base)
