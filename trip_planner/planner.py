"""
planner.py - The one function the outside world calls: plan_trip().

It wires the modules together and nothing more:

    load data -> check trip -> assign must-dos to days (day_assigner)
              -> schedule each day in order (scheduler)
              -> carry anything that didn't fit to the next day that visits its park

The CLI (cli.py) and the web page (app.py) both call plan_trip(), so they
always produce identical plans.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from typing import Iterable, Optional

from .day_assigner import assign_days
from .models import DayPlan, MustDo, Resort, Trip, TripPlan
from .loader import validate_trip
from .scheduler import DayScheduler
from .waits import EstimatedWaits, WaitProvider


def plan_trip(resort: Resort, trip: Trip, waits: Optional[WaitProvider] = None) -> TripPlan:
    problems = validate_trip(trip, resort)
    if problems:
        raise ValueError("Trip input problems:\n  " + "\n  ".join(problems))

    waits = waits or EstimatedWaits(resort)
    by_day, assign_warnings = assign_days(resort, trip)
    priority_of = {m.attraction_id: m for m in trip.must_dos}

    day_plans = []
    carry: list[MustDo] = []
    for i, day in enumerate(sorted(trip.days, key=lambda d: d.day)):
        # Carried-over items join this day only if this day visits their park.
        todays = by_day[day.day] + [m for m in carry
                                    if resort.attractions[m.attraction_id].park_id in day.parks]
        carry = [m for m in carry if m not in todays]

        plan = DayScheduler(resort, trip, day, todays, waits).run()
        if i == 0:
            plan.warnings = assign_warnings + plan.warnings
        day_plans.append(plan)

        leftovers = [priority_of[a] for a in plan.unscheduled]
        carry += leftovers
        # On every day except the last, unscheduled items will be retried later,
        # so only report them on the day they finally drop off.
        if i < len(trip.days) - 1:
            plan.warnings += [f"Moved to a later day: {resort.attractions[m.attraction_id].name}"
                              for m in leftovers]
            plan.unscheduled = []

    return TripPlan(trip=trip, days=day_plans, source_of_waits=waits.source)


def replan_day(resort: Resort, trip: Trip, day: date, now: datetime, location: str,
               done: Iterable[str] = (), meals_done: Iterable[str] = (),
               waits: Optional[WaitProvider] = None) -> DayPlan:
    """Re-plan the rest of one day from where you are standing, right now.

    This is the "I'm in the park" button. It reuses the same scheduler as the
    full plan; only the starting point changes:
      * the day starts at `now` (park clock) at `location` (land id or gate),
        with no hotel travel at the start;
      * must-dos already `done` and meals in `meals_done` are left out;
      * today's list = what the day assigner gave today, plus anything from
        EARLIER days that isn't done yet (you missed it, so try again today).
        Items assigned to later days stay there.
    """
    problems = validate_trip(trip, resort)
    if problems:
        raise ValueError("Trip input problems:\n  " + "\n  ".join(problems))
    trip_day = next((d for d in trip.days if d.day == day), None)
    if trip_day is None:
        raise ValueError(f"{day} is not one of the trip days")

    waits = waits or EstimatedWaits(resort)
    by_day, _ = assign_days(resort, trip)
    done = set(done)
    todays = [m for d, items in sorted(by_day.items()) if d <= day for m in items
              if m.attraction_id not in done]

    # If you're in a park this day didn't plan for, put it first so it's allowed.
    here_park = resort.lands[location].park_id if location in resort.lands else location.split(":", 1)[1]
    parks = trip_day.parks if here_park in trip_day.parks else [here_park, *trip_day.parks]
    live_day = replace(trip_day, arrive=now.strftime("%H:%M"), start_location=location, parks=parks)
    live_trip = replace(trip, meals=[m for m in trip.meals if m.label not in set(meals_done)])

    plan = DayScheduler(resort, live_trip, live_day, todays, waits).run()
    later = {m.attraction_id for d, items in by_day.items() if d > day for m in items}
    if plan.unscheduled:
        plan.warnings.append("Didn't fit in the rest of today: "
                             + ", ".join(resort.attractions[a].name for a in plan.unscheduled))
    if later - done:
        plan.warnings.append(f"{len(later - done)} must-dos are still planned for later days.")
    return plan
