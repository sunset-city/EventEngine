"""
walking.py - How long it takes to get from one place to another.

THE MODEL (see DESIGN.md "Walking times")
-----------------------------------------
* Every land has a rough centre point on a flat map (metres).
* Walking minutes = straight-line distance x path_factor / walking speed.
  path_factor (about 1.35) accounts for paths that curve around buildings
  and crowds; walking speed (about 70 m/min) is a slow, crowded pace.
* Going between parks ("hopping") = walk to your park's gate, gate_minutes to
  exit and tap in, then walk from the other gate.

WHY so simple: a full path graph of the resort would be more accurate but
much harder to build and check by hand. This model is usually within a few
minutes, which is smaller than the error in wait-time guesses anyway. If we
later want exact paths, replace `walk_minutes` and nothing else changes.
"""

from __future__ import annotations

import math

from .models import Point, Resort


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _minutes_for(distance_m: float, resort: Resort) -> int:
    speed = resort.rules["walk_speed_m_per_min"]
    factor = resort.rules["path_factor"]
    return max(1, round(distance_m * factor / speed)) if distance_m > 0 else 0


def walk_minutes(resort: Resort, from_land: str | None, to_land: str) -> int:
    """Minutes to walk between two lands, including park hops if needed.

    from_land=None means "standing at the gate of to_land's park" (you just
    entered), which is how each day and each hop starts.
    """
    target = resort.lands[to_land]
    if from_land is None:
        gate = resort.parks[target.park_id].gate
        return _minutes_for(_distance(gate, target.center), resort)

    origin = resort.lands[from_land]
    if origin.park_id == target.park_id:
        return _minutes_for(_distance(origin.center, target.center), resort)

    # Different parks: out one gate, across the Esplanade, in the other gate.
    return (gate_to_land_minutes(resort, from_land)
            + hop_gate_minutes(resort, origin.park_id, target.park_id)
            + gate_to_land_minutes(resort, to_land))


def gate_to_land_minutes(resort: Resort, land_id: str) -> int:
    """Minutes between a land and its own park's gate (same either direction)."""
    land = resort.lands[land_id]
    return _minutes_for(_distance(resort.parks[land.park_id].gate, land.center), resort)


def hop_gate_minutes(resort: Resort, from_park: str, to_park: str) -> int:
    """Minutes from one park gate to the other, including exiting and tapping in."""
    a, b = resort.parks[from_park].gate, resort.parks[to_park].gate
    return _minutes_for(_distance(a, b), resort) + int(resort.rules["gate_minutes"])


# --------------------------------------------------------------------------
# Locations: the scheduler tracks "where are we" as a single string that is
# either a land id ("DL.tomorrowland") or a park gate ("gate:DL"). This one
# function answers "how long from here to there" for any pair of them.
# --------------------------------------------------------------------------

GATE_PREFIX = "gate:"


def gate(park_id: str) -> str:
    """Location string for a park's entrance."""
    return GATE_PREFIX + park_id


def park_of(resort: Resort, location: str) -> str:
    """Which park a location string is in."""
    if location.startswith(GATE_PREFIX):
        return location[len(GATE_PREFIX):]
    return resort.lands[location].park_id


def travel_minutes(resort: Resort, from_loc: str, to_loc: str) -> int:
    """Minutes between any two locations (lands or gates), hops included."""
    if from_loc == to_loc:
        return 0
    from_park, to_park = park_of(resort, from_loc), park_of(resort, to_loc)
    from_gate, to_gate = from_loc.startswith(GATE_PREFIX), to_loc.startswith(GATE_PREFIX)

    if not from_gate and not to_gate:
        return walk_minutes(resort, from_loc, to_loc)

    # At least one end is a gate: break the trip into
    # (from -> own gate) + (gate -> gate, if hopping) + (gate -> to).
    leg1 = 0 if from_gate else gate_to_land_minutes(resort, from_loc)
    leg2 = 0 if from_park == to_park else hop_gate_minutes(resort, from_park, to_park)
    leg3 = 0 if to_gate else gate_to_land_minutes(resort, to_loc)
    return leg1 + leg2 + leg3
