"""Duration string parsing."""


def parse_duration(text):
    """Convert a duration string such as "90s", "5m" or "2h" into seconds.

    BUG (bug03): only handles a single unit. A combined duration such as
    "1h30m" falls through to the minutes branch and raises on int().
    """
    if text.endswith("h"):
        return int(text[:-1]) * 3600
    if text.endswith("m"):
        return int(text[:-1]) * 60
    if text.endswith("s"):
        return int(text[:-1])
    raise ValueError("unrecognised duration: " + text)
