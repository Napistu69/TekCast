"""m:ss / h:mm:ss for the time labels."""


def fmt_time(seconds: float, hours: bool = False) -> str:
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h or hours:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


def fmt_duration(seconds: float) -> str:
    """'1 h 05 min' / '42 min' for episode lists ('' when unknown)."""
    s = int(seconds or 0)
    if s <= 0:
        return ""
    h, rem = divmod(s, 3600)
    m = rem // 60
    return f"{h} h {m:02d} min" if h else f"{max(1, m)} min"
