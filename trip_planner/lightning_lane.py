"""
lightning_lane.py - Lightning Lane Multi Pass bookings for one day.

THE RULES WE MODEL (simplified; numbers live in the data file under rules.ll)
-------------------------------------------------------------------------
* Multi Pass lets you hold one booking at a time for "multi" attractions.
* You can book the next one as soon as you use the current one, OR
  `rebook_after_min` (120) minutes after you booked, whichever comes first.
* A booking gives a return window `return_window_min` (60) minutes long.
* In the Lightning Lane line you still wait about `ll_line_wait_min` (10).
* Individual Lightning Lanes (Rise of the Resistance, Radiator Springs) are a
  separate purchase and are NOT modelled in v1: those rides are planned as
  standby, which the scheduler naturally puts early in the morning.

HOW WE GUESS RETURN TIMES
-------------------------
Real return times depend on demand that day, which we can't see in advance.
Estimate: delay = ll_demand (1..5) x return_delay_per_demand_min (25)
                  x hourly crowd curve x day crowd factor.
So a high-demand ride booked at 8 AM returns in about an hour, but the same
ride booked at noon returns in about 2 hours. Good enough to sequence a day;
the real app will show the actual window when you book.

WHICH RIDE TO BOOK
------------------
Always the remaining ride that would cost the most standby time, weighted by
how much you care (priority). That is where a skip-the-line pass saves most.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Optional

from .models import Attraction, Resort
from .waits import curve_value

PRIORITY_WEIGHT = {1: 3.0, 2: 2.0, 3: 1.0}


@dataclass
class Booking:
    attraction: Attraction
    booked_at: datetime
    window_start: datetime
    window_end: datetime
    used: bool = False


class LightningLaneTracker:
    """Keeps the Multi Pass state for one park day."""

    def __init__(self, resort: Resort, enabled: bool, crowd_factor: float = 1.0):
        self.resort = resort
        self.enabled = enabled
        self.crowd_factor = crowd_factor
        self.rules = resort.rules["ll"]
        self.bookings: list[Booking] = []

    # ---- state questions -------------------------------------------------
    @property
    def active(self) -> Optional[Booking]:
        """The booking not yet used (we only ever hold one), if any."""
        return next((b for b in self.bookings if not b.used), None)

    def can_book(self, now: datetime) -> bool:
        if not self.enabled:
            return False
        last = self.bookings[-1] if self.bookings else None
        if last is None or last.used:
            return True
        return now >= last.booked_at + timedelta(minutes=self.rules["rebook_after_min"])

    # ---- actions ---------------------------------------------------------
    def estimate_window(self, attraction: Attraction, now: datetime) -> tuple[datetime, datetime]:
        delay = (attraction.ll_demand * self.rules["return_delay_per_demand_min"]
                 * curve_value(self.resort, now) * self.crowd_factor)
        start = now + timedelta(minutes=delay)
        # Real windows start on 5-minute marks; round up.
        start = start.replace(second=0, microsecond=0)
        start += timedelta(minutes=(-start.minute) % 5)
        return start, start + timedelta(minutes=self.rules["return_window_min"])

    def choose(self, candidates: list[tuple[Attraction, int]], now: datetime,
               usable: Callable[[Attraction, datetime, datetime], bool]) -> Optional[Attraction]:
        """Pick which ride to book from (attraction, priority) pairs.

        Skips rides already booked today, and rides where `usable(ride,
        window_start, window_end)` says we couldn't get there in time (e.g. it's
        in the other park and hopping isn't allowed yet, or we'll have left).
        The scheduler supplies `usable` because only it knows where we are.
        """
        booked = {b.attraction.id for b in self.bookings}
        ranked = sorted(
            (c for c in candidates if c[0].ll_type == "multi" and c[0].id not in booked),
            key=lambda c: c[0].peak_wait_min * PRIORITY_WEIGHT.get(c[1], 1.0),
            reverse=True,
        )
        for attraction, _priority in ranked:
            start, end = self.estimate_window(attraction, now)
            if usable(attraction, start, end):
                return attraction
        return None

    def book(self, attraction: Attraction, now: datetime) -> Booking:
        start, end = self.estimate_window(attraction, now)
        booking = Booking(attraction, now, start, end)
        self.bookings.append(booking)
        return booking

    def mark_used(self, attraction_id: str) -> None:
        for b in self.bookings:
            if b.attraction.id == attraction_id and not b.used:
                b.used = True


def booking_line_wait(resort: Resort) -> int:
    """Minutes spent in the Lightning Lane line itself."""
    return int(math.ceil(resort.rules["ll"]["ll_line_wait_min"]))
