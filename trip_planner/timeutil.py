"""
timeutil.py - Tiny helpers for clock times.

All trip times in the JSON files are "HH:MM" strings because they are easy to
type and read. The planner itself works in real datetime objects so that adding
minutes is never off by an hour. "24:00" (midnight) is allowed and means the end
of that day, which is how park hours are usually written.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def at(day: date, hhmm: str) -> datetime:
    """Turn a date plus "HH:MM" into a datetime. "24:00" rolls to next midnight."""
    hours, minutes = (int(part) for part in hhmm.split(":"))
    extra_days, hours = divmod(hours, 24)
    return datetime.combine(day, time(hours, minutes)) + timedelta(days=extra_days)


def add_min(moment: datetime, minutes: float) -> datetime:
    """Add a (possibly fractional) number of minutes, rounded to whole minutes."""
    return moment + timedelta(minutes=round(minutes))


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from start to end (negative if end is earlier)."""
    return int((end - start).total_seconds() // 60)


def fmt(moment: datetime) -> str:
    """Format a datetime as a friendly 12-hour clock time, e.g. '9:05 AM'."""
    return moment.strftime("%I:%M %p").lstrip("0")


def park_now(timezone: str) -> datetime:
    """The current time on the park's clock, as a plain (naive) datetime.

    WHY: hosting services usually run on UTC, which is 8 hours ahead of
    Disneyland in December. Without this, "now" at 5 PM in the park would look
    like 1 AM tomorrow. Everything else in the planner uses naive park-local
    times, so we drop the timezone label after converting.
    """
    return datetime.now(ZoneInfo(timezone)).replace(tzinfo=None)
