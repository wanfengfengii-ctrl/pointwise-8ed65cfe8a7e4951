from review.sessions import resolve_shift
from review.summary import summarize_shift
from review.timeline import build_timeline


def history(fixtures, registry, gateway, session, lamp):
    selection = resolve_shift(fixtures, registry, gateway, session, lamp)
    actual = gateway.get_history(selection.session, selection.lamp)
    return summarize_shift(selection, build_timeline(selection, actual))
