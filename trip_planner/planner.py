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

from typing import Optional

from .day_assigner import assign_days
from .models import MustDo, Resort, Trip, TripPlan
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
