import math


def intervals(value):
    if not isinstance(value, list):
        raise ValueError("expected list")
    for pair in value:
        if not isinstance(pair, list) or len(pair) != 2 or not all(
            type(x) in (int, float) and math.isfinite(x) for x in pair
        ) or not 0 <= pair[0] < pair[1]:
            raise ValueError("bad interval")
    return value
