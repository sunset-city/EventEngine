"""
Tests for the trip planner. Run from the repository root:

    python -m pytest trip_planner/tests -q

Each test checks one promise the planner makes (see DESIGN.md "What the tests
guarantee"), so if a change breaks a promise you know exactly which one.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime

import pytest

from trip_planner.loader import SAMPLE_TRIP_FILE, load_resort, trip_from_dict, validate_resort
from trip_planner.planner import plan_trip
from trip_planner.render import to_markdown
from trip_planner.waits import EstimatedWaits, curve_value
from trip_planner.walking import gate, travel_minutes


@pytest.fixture(scope="module")
def resort():
    return load_resort()


@pytest.fixture()
def raw_trip():
    return json.loads(SAMPLE_TRIP_FILE.read_text())


@pytest.fixture()
def plan(resort, raw_trip):
    return plan_trip(resort, trip_from_dict(raw_trip))


# ---- data ---------------------------------------------------------------

def test_resort_data_is_consistent(resort):
    validate_resort(resort)  # raises on any bad reference
    assert {"DL", "DCA"} <= set(resort.parks)


# ---- walking ------------------------------------------------------------

def test_walking_is_symmetric_and_hop_costs_more(resort):
    a, b = "DL.tomorrowland", "DL.galaxys_edge"
    assert travel_minutes(resort, a, b) == travel_minutes(resort, b, a) > 0
    same_park = travel_minutes(resort, "DL.main_street", "DL.tomorrowland")
    hop = travel_minutes(resort, "DL.main_street", "DCA.buena_vista")
    assert hop > same_park
    assert travel_minutes(resort, gate("DL"), gate("DL")) == 0


# ---- waits --------------------------------------------------------------

def test_waits_follow_the_crowd_curve(resort):
    waits = EstimatedWaits(resort)
    space = resort.attractions["space_mountain"]
    morning = waits.wait(space, datetime(2026, 12, 20, 8, 0))
    noon = waits.wait(space, datetime(2026, 12, 20, 12, 0))
    assert morning < noon
    assert waits.wait(space, datetime(2026, 12, 20, 12, 0), crowd_factor=1.2) > noon
    assert 0.6 < curve_value(resort, datetime(2026, 12, 20, 9, 30)) < 0.8


# ---- whole-plan promises -----------------------------------------------

def test_items_are_in_order_and_never_overlap(plan):
    for day in plan.days:
        for prev, nxt in zip(day.items, day.items[1:]):
            assert prev.start <= prev.end, prev
            assert prev.end <= nxt.start, (prev, nxt)


def test_day_ends_by_leave_time(plan):
    for day in plan.days:
        last_in_park = [i for i in day.items if i.kind != "travel"][-1]
        leave = datetime.combine(day.day.day, datetime.strptime(day.day.leave, "%H:%M").time())
        assert last_in_park.end <= leave


def test_every_must_do_is_scheduled_once_or_reported(plan, raw_trip):
    scheduled = [i.attraction_id for d in plan.days for i in d.items
                 if i.kind in ("ride", "show") and i.attraction_id]
    assert len(scheduled) == len(set(scheduled)), "something was scheduled twice"
    reported = {a for d in plan.days for a in d.unscheduled}
    for m in raw_trip["must_dos"]:
        assert m["attraction_id"] in scheduled or m["attraction_id"] in reported


def test_pinned_show_lands_on_its_day(plan):
    dec20 = plan.days[0]
    assert any(i.attraction_id == "fantasmic" for i in dec20.items)


def test_lightning_lane_used_inside_its_window(plan):
    for day in plan.days:
        for item in day.items:
            if "(Lightning Lane)" in item.title:
                assert "Return window" in item.note


def test_no_multi_pass_means_no_bookings(resort, raw_trip):
    raw_trip["has_multi_pass"] = False
    plan = plan_trip(resort, trip_from_dict(raw_trip))
    assert not any(i.kind == "ll_book" for d in plan.days for i in d.items)


def test_no_park_hop_before_allowed_time(plan, resort):
    hop_after = resort.rules["hop_allowed_after"]
    for day in plan.days:
        for item in day.items:
            if item.kind == "hop":
                assert item.start.strftime("%H:%M") >= hop_after


def test_height_filter_drops_rides(resort, raw_trip):
    raw_trip["shortest_rider_in"] = 41
    plan = plan_trip(resort, trip_from_dict(raw_trip))
    ridden = {i.attraction_id for d in plan.days for i in d.items}
    assert "indiana_jones" not in ridden  # 46 in
    assert any("indiana" in w.lower() for d in plan.days for w in d.warnings)


def test_bad_attraction_id_is_rejected(resort, raw_trip):
    bad = copy.deepcopy(raw_trip)
    bad["must_dos"].append({"attraction_id": "not_a_ride"})
    with pytest.raises(ValueError):
        plan_trip(resort, trip_from_dict(bad))


def test_markdown_renders(plan, resort):
    text = to_markdown(plan, resort)
    assert text.startswith("# ") and "Fantasmic" in text


# ---- in-the-park re-planning ------------------------------------------

def test_replan_starts_where_you_are_and_skips_done(resort, raw_trip):
    from trip_planner.planner import replan_day
    trip = trip_from_dict(raw_trip)
    day = trip.days[0].day
    now = datetime.combine(day, datetime.strptime("13:10", "%H:%M").time())
    plan = replan_day(resort, trip, day, now, "DL.tomorrowland",
                      done={"rise_of_resistance"}, meals_done={"Lunch"})
    assert plan.items[0].start >= now
    assert plan.items[0].kind != "travel"            # no trip from the hotel
    ids = {i.attraction_id for i in plan.items}
    assert "rise_of_resistance" not in ids           # already done
    assert not any(i.title.startswith("Lunch") for i in plan.items)


def test_replan_in_unplanned_park_still_works(resort, raw_trip):
    from trip_planner.planner import replan_day
    trip = trip_from_dict(raw_trip)
    day = trip.days[0].day                           # a Disneyland-only day
    now = datetime.combine(day, datetime.strptime("10:00", "%H:%M").time())
    plan = replan_day(resort, trip, day, now, "DCA.cars_land")
    assert plan.items and plan.items[0].park_id == "DCA"


def test_park_now_is_park_local():
    from datetime import timezone as tz
    from zoneinfo import ZoneInfo
    from trip_planner.timeutil import park_now
    expected = datetime.now(tz.utc).astimezone(ZoneInfo("America/Los_Angeles")).replace(tzinfo=None)
    assert abs((park_now("America/Los_Angeles") - expected).total_seconds()) < 5
