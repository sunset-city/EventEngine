"""
loader.py - Read the JSON files and turn them into the dataclasses in models.py.

WHY: JSON is the storage format for v1 (easy to read, edit and diff in GitHub).
Every place that touches the raw JSON lives here, so when we move to a graph
database later only this file has to change. Nothing else in the planner knows
the data came from JSON.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from .models import (
    Attraction, DiningSpot, Land, MealPlan, MustDo, Park, Point, Resort, Trip, TripDay,
)

# Default file locations, relative to this package, so the CLI and the web
# page work no matter which folder you run them from.
DATA_DIR = Path(__file__).parent / "data"
DEFAULT_RESORT_FILE = DATA_DIR / "disneyland_resort.json"
SAMPLE_TRIP_FILE = DATA_DIR / "sample_trip.json"
# Your real trip. If this file exists, the CLI and the web page use it instead
# of the sample, so you never have to retype your trip on a phone.
MY_TRIP_FILE = DATA_DIR / "my_trip.json"


def default_trip_file() -> Path:
    return MY_TRIP_FILE if MY_TRIP_FILE.exists() else SAMPLE_TRIP_FILE


def _point(raw: dict[str, Any]) -> Point:
    return Point(float(raw["x"]), float(raw["y"]))


def load_resort(path: Path | str = DEFAULT_RESORT_FILE) -> Resort:
    """Load the park data file and check its internal references."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))

    parks = {p["id"]: Park(p["id"], p["name"], _point(p["gate"]), p.get("queue_times_id"))
             for p in raw["parks"]}
    lands = {l["id"]: Land(l["id"], l["park_id"], l["name"], _point(l["center"]))
             for l in raw["lands"]}
    attractions = {}
    for a in raw["attractions"]:
        attractions[a["id"]] = Attraction(
            id=a["id"], name=a["name"], park_id=a["park_id"], land_id=a["land_id"],
            kind=a["kind"], duration_min=int(a["duration_min"]),
            peak_wait_min=int(a["peak_wait_min"]),
            ll_type=a.get("ll_type", "none"), ll_demand=int(a.get("ll_demand", 3)),
            min_height_in=a.get("min_height_in"),
            show_times=tuple(a.get("show_times", [])),
            queue_times_name=a.get("queue_times_name"),
            notes=a.get("notes", ""),
        )
    dining = {d["id"]: DiningSpot(d["id"], d["name"], d["park_id"], d["land_id"], d["style"],
                                  int(d["typical_minutes"]), d.get("notes", ""))
              for d in raw["dining"]}
    # JSON keys are always strings; the curve is keyed by hour number.
    curve = {int(hour): float(v) for hour, v in raw["hourly_wait_curve"].items()}

    resort = Resort(raw["name"], parks, lands, attractions, dining, raw["rules"], curve,
                    raw.get("data_as_of", ""), raw.get("timezone", "America/Los_Angeles"))
    validate_resort(resort)
    return resort


def validate_resort(resort: Resort) -> None:
    """Fail loudly on a typo in the data file instead of planning nonsense.

    A wrong land id would otherwise silently give a walking time of zero.
    """
    problems = []
    for land in resort.lands.values():
        if land.park_id not in resort.parks:
            problems.append(f"land {land.id}: unknown park {land.park_id}")
    for item in [*resort.attractions.values(), *resort.dining.values()]:
        if item.park_id not in resort.parks:
            problems.append(f"{item.id}: unknown park {item.park_id}")
        land = resort.lands.get(item.land_id)
        if land is None:
            problems.append(f"{item.id}: unknown land {item.land_id}")
        elif land.park_id != item.park_id:
            problems.append(f"{item.id}: land {item.land_id} is not in park {item.park_id}")
    for a in resort.attractions.values():
        if a.ll_type not in ("none", "multi", "individual"):
            problems.append(f"{a.id}: bad ll_type {a.ll_type}")
        if a.kind == "show" and not a.show_times:
            problems.append(f"{a.id}: show without show_times")
    if problems:
        raise ValueError("Park data problems:\n  " + "\n  ".join(problems))


def trip_from_dict(raw: dict[str, Any]) -> Trip:
    """Build a Trip from a plain dict (from a JSON file or from the web form)."""
    days = [TripDay(day=date.fromisoformat(d["day"]), parks=list(d["parks"]),
                    arrive=d["arrive"], leave=d["leave"],
                    park_open=d.get("park_open", "08:00"), park_close=d.get("park_close", "23:00"),
                    crowd_factor=float(d.get("crowd_factor", 1.0)))
            for d in raw["days"]]
    must_dos = [MustDo(m["attraction_id"], int(m.get("priority", 2)),
                       date.fromisoformat(m["preferred_day"]) if m.get("preferred_day") else None)
                for m in raw["must_dos"]]
    meals = [MealPlan(m["label"], m["earliest"], m["latest"], m.get("dining_id"))
             for m in raw.get("meals", [])]
    brk = raw.get("midday_break")
    return Trip(name=raw.get("name", "My trip"), party_size=int(raw.get("party_size", 1)),
                shortest_rider_in=raw.get("shortest_rider_in"),
                hotel_to_gate_min=int(raw.get("hotel_to_gate_min", 15)),
                has_multi_pass=bool(raw.get("has_multi_pass", False)),
                days=days, must_dos=must_dos, meals=meals,
                midday_break=tuple(brk) if brk else None)


def load_trip(path: Path | str = SAMPLE_TRIP_FILE) -> Trip:
    return trip_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def validate_trip(trip: Trip, resort: Resort) -> list[str]:
    """Return human-readable problems with a trip (empty list = fine)."""
    problems = []
    for m in trip.must_dos:
        if m.attraction_id not in resort.attractions:
            problems.append(f"Unknown attraction id '{m.attraction_id}'")
    for d in trip.days:
        for p in d.parks:
            if p not in resort.parks:
                problems.append(f"{d.day}: unknown park '{p}'")
    if not trip.days:
        problems.append("Trip has no days")
    return problems
