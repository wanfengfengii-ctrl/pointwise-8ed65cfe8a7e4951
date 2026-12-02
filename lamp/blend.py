from rig.ranges import MAX_LEVEL, MIN_LEVEL


def blend_level(base, contributions):
    combined = base + sum(contributions)
    return max(MIN_LEVEL, min(MAX_LEVEL, combined))
