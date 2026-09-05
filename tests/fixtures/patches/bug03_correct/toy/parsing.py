"""Duration string parsing."""

import re

_COMPONENT = re.compile(r"(\d+)([hms])")
_UNIT_SECONDS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text):
    """Convert a duration string such as "90s", "5m", "2h" or "1h30m" into seconds.

    FIX (bug03, correct): every unit component is parsed and summed, so combined
    durations work for any combination rather than one.
    """
    components = _COMPONENT.findall(text)
    if not components or "".join(a + b for a, b in components) != text:
        raise ValueError("unrecognised duration: " + text)
    return sum(int(amount) * _UNIT_SECONDS[unit] for amount, unit in components)
