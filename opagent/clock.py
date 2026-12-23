"""Simulated time as ISO strings (they sort and compare as text)."""
from datetime import datetime, timedelta

FMT = "%Y-%m-%dT%H:%M"


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s[:16])


def iso(d: datetime) -> str:
    return d.strftime(FMT)


def plus(s: str, **kw) -> str:
    return iso(dt(s) + timedelta(**kw))


def next_open(s: str, start: int, end: int) -> str:
    """The first moment at or after s inside the working window, Monday to Friday."""
    d = dt(s)
    if d.hour >= end:
        d = (d + timedelta(days=1)).replace(hour=start, minute=0)
    elif d.hour < start:
        d = d.replace(hour=start, minute=0)
    while d.weekday() > 4:
        d = (d + timedelta(days=1)).replace(hour=start, minute=0)
    return iso(d)


def human(s: str) -> str:
    d = dt(s)
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B')}"


def human_time(s: str) -> str:
    return f"{human(s)} at {dt(s).strftime('%H:%M')}"
