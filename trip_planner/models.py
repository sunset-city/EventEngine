"""
models.py - The plain data shapes the whole planner passes around.

WHY THIS FILE EXISTS
--------------------
Every other module (loading, waits, walking, Lightning Lane, scheduling,
rendering) talks in these shapes and nothing else. Keeping them in one place
means:
  * a module can be swapped (e.g. live waits instead of estimates) without
    touching the others, as long as it returns the same shapes;
  * the shapes map one-to-one onto a future knowledge graph:
    each dataclass is a node type, and each "id" reference is an edge
    (Attraction -IN_LAND-> Land -IN_PARK-> Park, Trip -WANTS-> Attraction ...).

Only the standard library is used here on purpose, so this file never breaks
because of a third-party upgrade.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


# --------------------------------------------------------------------------
# Park data (comes from data/disneyland_resort.json)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Point:
    """A rough position on the resort map, in metres from an arbitrary origin.

    We only need distances, not real GPS, so a flat x/y grid is enough and is
    much easier to edit by hand than latitude/longitude.
    """
    x: float
    y: float


@dataclass(frozen=True)
class Park:
    id: str                 # short key, e.g. "DL" or "DCA"
    name: str
    gate: Point             # where you enter/exit the park
    queue_times_id: Optional[int] = None   # id on queue-times.com, for live waits


@dataclass(frozen=True)
class Land:
    id: str                 # e.g. "DL.tomorrowland"
    park_id: str            # edge: Land -IN_PARK-> Park
    name: str
    center: Point           # walking times are measured between land centres


@dataclass(frozen=True)
class Attraction:
    id: str                 # e.g. "space_mountain"
    name: str
    park_id: str
    land_id: str            # edge: Attraction -IN_LAND-> Land
    kind: str               # "ride", "show" or "character"
    duration_min: int       # time on the ride / in the show itself
    peak_wait_min: int      # typical posted wait at the busiest hour
    ll_type: str = "none"   # "multi", "individual" or "none"
    ll_demand: int = 3      # 1 (easy) .. 5 (sells out); drives return-time estimates
    min_height_in: Optional[int] = None
    show_times: tuple[str, ...] = ()   # "HH:MM" for fixed-time shows
    queue_times_name: Optional[str] = None  # exact name on queue-times.com if different
    notes: str = ""


@dataclass(frozen=True)
class DiningSpot:
    id: str
    name: str
    park_id: str
    land_id: str
    style: str              # "quick" or "table"
    typical_minutes: int    # order + eat
    notes: str = ""


@dataclass
class Resort:
    """Everything we know about the resort, indexed by id for fast lookup."""
    name: str
    parks: dict[str, Park]
    lands: dict[str, Land]
    attractions: dict[str, Attraction]
    dining: dict[str, DiningSpot]
    rules: dict                  # resort rules (hopping, LL, walking speed...)
    hourly_wait_curve: dict[int, float]  # hour -> fraction of peak wait
    data_as_of: str = ""
    timezone: str = "America/Los_Angeles"   # park clock; servers often run on UTC


# --------------------------------------------------------------------------
# Trip / preference data (comes from the form, the CLI, or a trip JSON file)
# --------------------------------------------------------------------------

@dataclass
class MustDo:
    """One thing the party wants to do, with how much they care about it."""
    attraction_id: str
    priority: int = 2            # 1 = must, 2 = want, 3 = nice to have
    preferred_day: Optional[date] = None   # pin it to a day if they care


@dataclass
class MealPlan:
    label: str                   # "Lunch", "Dinner"...
    earliest: str                # "HH:MM"
    latest: str                  # "HH:MM"
    dining_id: Optional[str] = None   # a specific spot, or None = nearest quick service


@dataclass
class TripDay:
    day: date
    parks: list[str]             # e.g. ["DL"] or ["DCA", "DL"] (order = hop order)
    arrive: str                  # "HH:MM" you reach the gate
    leave: str                   # "HH:MM" you want to leave
    park_open: str = "08:00"
    park_close: str = "23:00"
    crowd_factor: float = 1.0    # 1.0 = normal holiday crowd; >1 busier
    # Set only when re-planning mid-day: where you are now (a land id or
    # "gate:DL"). The plan then starts here at `arrive` instead of at the hotel.
    start_location: Optional[str] = None


@dataclass
class Trip:
    name: str
    party_size: int
    shortest_rider_in: Optional[int]       # for height filtering
    hotel_to_gate_min: int                 # travel time hotel -> esplanade
    has_multi_pass: bool
    days: list[TripDay]
    must_dos: list[MustDo]
    meals: list[MealPlan] = field(default_factory=list)
    midday_break: Optional[tuple[str, str]] = None   # ("13:30", "15:00") back to hotel


# --------------------------------------------------------------------------
# Planner output
# --------------------------------------------------------------------------

@dataclass
class PlanItem:
    """One line of the itinerary."""
    start: datetime
    end: datetime
    kind: str            # "travel", "walk", "ride", "show", "meal", "ll_book", "break", "hop", "free"
    title: str
    park_id: Optional[str] = None
    land_id: Optional[str] = None
    attraction_id: Optional[str] = None
    wait_min: int = 0
    walk_min: int = 0
    note: str = ""


@dataclass
class DayPlan:
    day: TripDay
    items: list[PlanItem] = field(default_factory=list)
    unscheduled: list[str] = field(default_factory=list)  # must-dos that did not fit
    warnings: list[str] = field(default_factory=list)


@dataclass
class TripPlan:
    trip: Trip
    days: list[DayPlan]
    source_of_waits: str      # "estimate" or "live"
