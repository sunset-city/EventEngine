"""
waits.py - How long the line will be for an attraction at a given time.

TWO PROVIDERS, ONE INTERFACE
----------------------------
`EstimatedWaits`  - always available. Uses each attraction's typical peak wait
                    (from the data file) x the hourly crowd curve x that day's
                    crowd factor.
`LiveWaits`       - optional. Pulls current waits from the free Queue-Times
                    API (https://queue-times.com/pages/api). Live numbers only
                    describe *right now*, so they are used only when you plan
                    for today; future days fall back to the estimate.

Both have the same `wait(attraction, when, crowd_factor)` method, so the
scheduler never knows which one it has. That makes it easy to add a third
provider later (e.g. historical averages) without touching the scheduler.

Shows: the "wait" for a show means how early to arrive for a good spot.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional, Protocol

from .models import Attraction, Resort
from .timeutil import park_now

QUEUE_TIMES_URL = "https://queue-times.com/parks/{park_id}/queue_times.json"


class WaitProvider(Protocol):
    """Anything with this method can be handed to the scheduler."""
    source: str

    def wait(self, attraction: Attraction, when: datetime, crowd_factor: float = 1.0) -> int: ...


def curve_value(resort: Resort, when: datetime) -> float:
    """Fraction of peak crowd at a moment, blending between whole hours.

    Example: curve says 9:00 = 0.6 and 10:00 = 0.8, so 9:30 = 0.7.
    Hours missing from the curve count as 0.5 (a middling guess).
    """
    curve = resort.hourly_wait_curve
    here = curve.get(when.hour, 0.5)
    nxt = curve.get((when.hour + 1) % 24, here)
    frac = when.minute / 60
    return here + (nxt - here) * frac


class EstimatedWaits:
    source = "estimate"

    def __init__(self, resort: Resort):
        self.resort = resort

    def wait(self, attraction: Attraction, when: datetime, crowd_factor: float = 1.0) -> int:
        if attraction.kind == "show":
            # Arrive-early time does not follow the ride curve; it scales with crowds only.
            return round(attraction.peak_wait_min * crowd_factor)
        return max(5, round(attraction.peak_wait_min * curve_value(self.resort, when) * crowd_factor))


class LiveWaits:
    """Live waits for today, estimates for everything else.

    If the API cannot be reached (no internet, site down, blocked network) this
    quietly behaves exactly like EstimatedWaits and sets `self.error`.
    """
    source = "live"

    def __init__(self, resort: Resort, now: Optional[datetime] = None, timeout: float = 8.0):
        self.resort = resort
        self.fallback = EstimatedWaits(resort)
        self.now = now or park_now(resort.timezone)
        self.error: Optional[str] = None
        self.live: dict[str, int] = {}   # attraction id -> minutes, as of self.now
        try:
            self._fetch(timeout)
        except Exception as exc:  # network problems must never stop planning
            self.error = f"Live waits unavailable ({exc}); using estimates."
            self.source = "estimate"

    def _fetch(self, timeout: float) -> None:
        # Match API ride names to our ids (case-insensitive; data file can override names).
        by_name = {(a.queue_times_name or a.name).lower(): a.id for a in self.resort.attractions.values()}
        for park in self.resort.parks.values():
            if park.queue_times_id is None:
                continue
            url = QUEUE_TIMES_URL.format(park_id=park.queue_times_id)
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                payload = json.load(resp)
            rides = [r for land in payload.get("lands", []) for r in land.get("rides", [])]
            rides += payload.get("rides", [])
            for ride in rides:
                attraction_id = by_name.get(ride.get("name", "").lower())
                if attraction_id and ride.get("is_open"):
                    self.live[attraction_id] = int(ride.get("wait_time", 0))

    def wait(self, attraction: Attraction, when: datetime, crowd_factor: float = 1.0) -> int:
        if when.date() != self.now.date() or attraction.id not in self.live:
            return self.fallback.wait(attraction, when, crowd_factor)
        # Project today's live number forward/backward along the hourly curve:
        # if it's 40 min now and the curve says later is 20% busier, expect ~48.
        ratio = curve_value(self.resort, when) / max(0.05, curve_value(self.resort, self.now))
        return max(5, round(self.live[attraction.id] * ratio))
