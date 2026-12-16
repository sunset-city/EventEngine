"""
day_assigner.py - Decide WHICH DAY each must-do goes on.

The scheduler (scheduler.py) then decides the order and times within a day.
Splitting the two questions keeps each one small and easy to reason about.

THE RULES, in order
-------------------
1. Rides the shortest rider is too short for are dropped (with a warning).
2. If you pinned a must-do to a day (preferred_day) and that day visits its
   park, it goes there.
3. Shows only go on days where the show ends before you leave.
4. Everything else goes, biggest first, to the day that is least full
   (estimated minutes / minutes available that day). "Biggest first" means
   priority 1 before 2 before 3, then longest typical wait first, so the hard
   items get spread out before the easy ones fill the gaps.

Anything that still doesn't fit on its day is carried to a later day by
planner.py, so nothing is silently lost.
"""

from __future__ import annotations

from datetime import date, timedelta

from .models import MustDo, Resort, Trip, TripDay
from .timeutil import at, minutes_between

# Rough cost of one must-do, used only to balance days (not for times).
AVERAGE_WALK_MIN = 8
AVERAGE_WAIT_SHARE = 0.7   # on average you wait ~70% of the peak wait


def estimated_cost(resort: Resort, must_do: MustDo) -> float:
    a = resort.attractions[must_do.attraction_id]
    return a.peak_wait_min * AVERAGE_WAIT_SHARE + a.duration_min + AVERAGE_WALK_MIN


def day_capacity(trip: Trip, day: TripDay) -> int:
    """Minutes available for attractions: time in the park minus meals."""
    total = minutes_between(at(day.day, day.arrive), at(day.day, day.leave))
    meal_time = 40 * len(trip.meals)
    return max(30, total - meal_time)


def show_fits(resort: Resort, attraction_id: str, day: TripDay) -> bool:
    a = resort.attractions[attraction_id]
    leave = at(day.day, day.leave)
    return any(at(day.day, t) + timedelta(minutes=a.duration_min) <= leave for t in a.show_times)


def assign_days(resort: Resort, trip: Trip) -> tuple[dict[date, list[MustDo]], list[str]]:
    """Return ({day: [must-dos]}, warnings)."""
    plan: dict[date, list[MustDo]] = {d.day: [] for d in trip.days}
    load: dict[date, float] = {d.day: 0.0 for d in trip.days}
    capacity = {d.day: day_capacity(trip, d) for d in trip.days}
    warnings: list[str] = []

    def eligible_days(m: MustDo) -> list[TripDay]:
        a = resort.attractions[m.attraction_id]
        days = [d for d in trip.days if a.park_id in d.parks]
        if a.kind == "show":
            days = [d for d in days if show_fits(resort, a.id, d)]
        return days

    ordered = sorted(trip.must_dos, key=lambda m: (m.priority, -resort.attractions[m.attraction_id].peak_wait_min))
    for m in ordered:
        a = resort.attractions[m.attraction_id]
        if trip.shortest_rider_in and a.min_height_in and trip.shortest_rider_in < a.min_height_in:
            warnings.append(f"Skipped {a.name}: needs {a.min_height_in} in, shortest rider is {trip.shortest_rider_in} in.")
            continue
        days = eligible_days(m)
        if not days:
            warnings.append(f"No day fits {a.name} (park not visited, or show is after you leave).")
            continue
        pinned = [d for d in days if d.day == m.preferred_day]
        if m.preferred_day and not pinned:
            warnings.append(f"{a.name}: preferred day {m.preferred_day} doesn't visit that park or ends too early; placed elsewhere.")
        # Shows are once per trip: don't stack two night shows on one day if avoidable.
        def fullness(d: TripDay) -> float:
            shows_today = sum(1 for x in plan[d.day] if resort.attractions[x.attraction_id].kind == "show")
            show_penalty = 0.5 * shows_today if a.kind == "show" else 0.0
            return load[d.day] / capacity[d.day] + show_penalty
        target = pinned[0] if pinned else min(days, key=fullness)
        plan[target.day].append(m)
        load[target.day] += estimated_cost(resort, m)

    for d in trip.days:
        if load[d.day] > capacity[d.day]:
            warnings.append(f"{d.day}: must-dos likely exceed the time available; some may move to later days.")
    return plan, warnings
