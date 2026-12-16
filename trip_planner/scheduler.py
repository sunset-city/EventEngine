"""
scheduler.py - Put one day's must-dos in order, with times.

This is the heart of the planner. DESIGN.md ("The day scheduler") walks
through it with an example; the short version is below.

APPROACH: a greedy simulation of the day
----------------------------------------
We keep a clock (`now`) and a location, and repeat:

  1. If the Multi Pass allows a new booking, book the best remaining ride.
  2. List every OPTION we could do next: a ride (standby), using a Lightning
     Lane booking whose window is open, eating, heading to a show, or the
     midday break. For each we compute walk time, wait and end time.
  3. Throw away options that would make us miss a COMMITMENT: an LL window
     closing, the latest time for a meal, a show's arrive-by time, the break,
     or leaving the park.
  4. Do the highest-scoring option; move the clock and location forward.
  5. If nothing fits right now, wait (free time) until the next thing opens.

WHY GREEDY and not "find the perfect order"? A perfect search over 10-15
rides is possible but slow and fragile, and the inputs (wait guesses) are
rough anyway. Greedy-with-commitments is fast, easy to explain line by line,
and behaves like a sensible person with a phone. The scoring weights are
named constants below so they can be tuned without touching the logic.

SCORING a standby ride
----------------------
  score = PRIORITY_POINTS[priority]
        + SAVINGS_WEIGHT x (peak wait - wait right now)   # do it while it's cheap
        - COST_WEIGHT    x (walk + wait right now)        # prefer close & short
  - LL_STANDBY_PENALTY if the ride is Multi Pass eligible (we'd rather book it)
Fixed things (LL return, break, meals once their window opens) get very high
scores so they always win when they're due.

DEADLOCKS: two commitments can block each other (e.g. lunch must start by
1:30 but the LL window also ends at 1:55 in the other park). If no option fits,
we retry ignoring meal deadlines (eating late is the cheapest thing to give up),
then also LL windows. Leaving on time and shows are never relaxed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

from .lightning_lane import LightningLaneTracker, booking_line_wait
from .models import Attraction, DayPlan, MealPlan, MustDo, PlanItem, Resort, Trip, TripDay
from .timeutil import add_min, at, fmt
from .walking import gate, park_of, travel_minutes
from .waits import WaitProvider

# ---- tunable weights (see module docstring) ------------------------------
PRIORITY_POINTS = {1: 100, 2: 60, 3: 30}
SAVINGS_WEIGHT = 0.6
COST_WEIGHT = 0.4
SCORE_LL_RETURN = 1000      # a booked return window always comes first
SCORE_BREAK = 900
SCORE_MEAL = 500
SCORE_SHOW = 400
SHOW_EARLY_SLACK_MIN = 15   # how early (beyond stake-out time) we'll head to a show
LL_STANDBY_PENALTY = 30     # prefer to save Multi Pass rides for a booking, but standby them if nothing better
MEAL_GIVE_UP_MIN = 60       # if a meal is this late past its window, skip it (grab a snack instead)
# When nothing fits, relax commitments in this order (least important first).
RELAX_ORDER = (("meal",), ("meal", "ll"))
MAX_STEPS = 400             # safety net against an infinite loop


@dataclass
class Option:
    """One thing we could do next, with its timing already worked out."""
    kind: str                # "ride", "ll_return", "meal", "show", "break"
    title: str
    location: str            # where it happens (land id or gate)
    walk: int
    begin: datetime          # when the activity itself starts (after walk + any wait for it to open)
    end: datetime
    wait: int
    score: float
    commit_key: Optional[str] = None   # the commitment this option fulfils (not checked against itself)
    on_done: Optional[Callable[[], None]] = None
    attraction: Optional[Attraction] = None
    note: str = ""


@dataclass
class Commitment:
    """Something with a hard 'be there by' time."""
    key: str
    location: str
    deadline: datetime       # latest ARRIVAL time
    opens: datetime          # earliest useful time to set off for it


@dataclass
class _Show:
    attraction: Attraction
    time: datetime           # the showing we're aiming for


class DayScheduler:
    def __init__(self, resort: Resort, trip: Trip, day: TripDay,
                 must_dos: list[MustDo], waits: WaitProvider):
        self.resort, self.trip, self.day, self.waits = resort, trip, day, waits
        self.plan = DayPlan(day=day)
        self.now = at(day.day, day.arrive)
        self.leave = min(at(day.day, day.leave), at(day.day, day.park_close))
        self.location = day.start_location or gate(day.parks[0])
        self.hop_after = at(day.day, resort.rules["hop_allowed_after"])
        self.ll = LightningLaneTracker(resort, trip.has_multi_pass, day.crowd_factor)
        self.meals: list[MealPlan] = sorted(trip.meals, key=lambda m: m.earliest)
        self.break_done = trip.midday_break is None

        # Split must-dos into rides (flexible) and shows (fixed times).
        self.rides: dict[str, MustDo] = {}
        self.shows: dict[str, _Show] = {}
        for m in must_dos:
            a = resort.attractions[m.attraction_id]
            if a.kind == "show":
                showing = self._pick_showing(a)
                if showing:
                    self.shows[a.id] = _Show(a, showing)
                else:
                    self.plan.unscheduled.append(a.id)
            else:
                self.rides[a.id] = m

    # ======================================================================
    # Public entry point
    # ======================================================================
    def run(self) -> DayPlan:
        hotel = self.trip.hotel_to_gate_min
        if self.day.start_location is None:  # a mid-day re-plan starts where you stand
            self._add("travel", f"Travel from hotel to the {self.resort.parks[self.day.parks[0]].name} gate",
                      self.now - timedelta(minutes=hotel), self.now, location=self.location)

        for _ in range(MAX_STEPS):
            self._maybe_book_ll()
            if self.now + timedelta(minutes=travel_minutes(self.resort, self.location,
                                                           gate(park_of(self.resort, self.location)))) >= self.leave:
                break
            commitments = self._commitments()
            all_options = self._options()
            options = [o for o in all_options if self._fits(o, commitments)]
            for relaxed in RELAX_ORDER:
                if options or not all_options:
                    break
                options = [o for o in all_options if self._fits(o, commitments, ignore=relaxed)]
            if options:
                self._do(max(options, key=lambda o: o.score))
                continue
            # Nothing fits now: wait for the next thing to open, or finish the day.
            next_open = min((c.opens for c in commitments if c.opens > self.now and c.key != "leave"),
                            default=None)
            if self._has_work_left() and self.now < self.hop_after <= self.leave and len(self.day.parks) > 1:
                next_open = min(filter(None, [next_open, self.hop_after]))
            if next_open is None or next_open >= self.leave:
                break
            label = ("Free time until the next plan item (shops, snacks, rest)" if self._has_work_left()
                     else "Free time: repeat favorites, shop, snacks")
            self._add("free", label, self.now, next_open, location=self.location)
            self.now = next_open

        self._finish_day()
        return self.plan

    # ======================================================================
    # Building the option list
    # ======================================================================
    def _options(self) -> list[Option]:
        opts: list[Option] = []
        opts += self._ll_return_option()
        opts += self._break_option()
        opts += self._meal_option()
        opts += self._show_options()
        opts += self._ride_options()
        return opts

    def _ride_options(self) -> list[Option]:
        opts = []
        active = self.ll.active
        for m in self.rides.values():
            a = self.resort.attractions[m.attraction_id]
            if not self._park_allowed(a.park_id):
                continue
            if active and active.attraction.id == a.id:
                continue  # we hold a Lightning Lane for it; don't stand in standby
            walk = travel_minutes(self.resort, self.location, a.land_id)
            arrive = add_min(self.now, walk)
            wait = self.waits.wait(a, arrive, self.day.crowd_factor)
            end = add_min(arrive, wait + a.duration_min + self.resort.rules["ride_buffer_min"])
            peak = a.peak_wait_min * self.day.crowd_factor
            score = (PRIORITY_POINTS.get(m.priority, 30) + SAVINGS_WEIGHT * (peak - wait)
                     - COST_WEIGHT * (walk + wait))
            if self.ll.enabled and a.ll_type == "multi":
                score -= LL_STANDBY_PENALTY
            opts.append(Option("ride", a.name, a.land_id, walk, arrive, end, wait, score,
                               attraction=a, on_done=lambda i=a.id: self.rides.pop(i, None),
                               note=f"Standby, about {wait} min wait"))
        return opts

    def _ll_return_option(self) -> list[Option]:
        b = self.ll.active
        if not b:
            return []
        a = b.attraction
        walk = travel_minutes(self.resort, self.location, a.land_id)
        arrive = add_min(self.now, walk)
        if arrive < b.window_start or not self._park_allowed(a.park_id):
            return []
        line = booking_line_wait(self.resort)
        end = add_min(arrive, line + a.duration_min + self.resort.rules["ride_buffer_min"])

        def done(aid=a.id):
            self.ll.mark_used(aid)
            self.rides.pop(aid, None)
        return [Option("ll_return", f"{a.name} (Lightning Lane)", a.land_id, walk, arrive, end, line,
                       SCORE_LL_RETURN, commit_key=f"ll:{a.id}", attraction=a, on_done=done,
                       note=f"Return window {fmt(b.window_start)}-{fmt(b.window_end)}")]

    def _meal_option(self) -> list[Option]:
        meal = self.meals[0] if self.meals else None
        if not meal:
            return []
        spot = self._meal_spot(meal, self.location)
        if spot is None:
            return []
        walk = travel_minutes(self.resort, self.location, spot.land_id)
        arrive = add_min(self.now, walk)
        if arrive < at(self.day.day, meal.earliest):
            return []
        end = add_min(arrive, spot.typical_minutes)
        return [Option("meal", f"{meal.label} at {spot.name}", spot.land_id, walk, arrive, end, 0,
                       SCORE_MEAL, commit_key=f"meal:{meal.label}",
                       on_done=lambda: self.meals.pop(0), note=spot.notes)]

    def _show_options(self) -> list[Option]:
        opts = []
        for sid, show in self.shows.items():
            a = show.attraction
            if not self._park_allowed(a.park_id):
                continue
            stakeout = self.waits.wait(a, show.time, self.day.crowd_factor)
            walk = travel_minutes(self.resort, self.location, a.land_id)
            arrive = add_min(self.now, walk)
            arrive_by = show.time - timedelta(minutes=stakeout)
            if arrive < arrive_by - timedelta(minutes=SHOW_EARLY_SLACK_MIN) or arrive > show.time:
                continue
            end = add_min(show.time, a.duration_min)
            waited = max(0, int((show.time - arrive).total_seconds() // 60))
            opts.append(Option("show", f"{a.name} ({fmt(show.time)} show)", a.land_id, walk, arrive, end,
                               waited, SCORE_SHOW, commit_key=f"show:{sid}", attraction=a,
                               on_done=lambda i=sid: self.shows.pop(i, None),
                               note=f"Arrive about {stakeout} min early for a good spot"))
        return opts

    def _break_option(self) -> list[Option]:
        if self.break_done:
            return []
        start, end = (at(self.day.day, t) for t in self.trip.midday_break)
        here_gate = gate(park_of(self.resort, self.location))
        walk = travel_minutes(self.resort, self.location, here_gate)
        if add_min(self.now, walk) < start - timedelta(minutes=10):
            return []

        def done():
            self.break_done = True
        return [Option("break", "Midday break at the hotel", here_gate, walk, add_min(self.now, walk),
                       end + timedelta(minutes=self.trip.hotel_to_gate_min), 0, SCORE_BREAK,
                       commit_key="break", on_done=done,
                       note=f"Includes {self.trip.hotel_to_gate_min} min each way to the hotel")]

    # ======================================================================
    # Commitments and the "does it fit" check
    # ======================================================================
    def _commitments(self) -> list[Commitment]:
        out = []
        here_gate = gate(park_of(self.resort, self.location))
        out.append(Commitment("leave", here_gate, self.leave, self.leave))
        b = self.ll.active
        if b:
            walk = travel_minutes(self.resort, self.location, b.attraction.land_id)
            if add_min(self.now, walk) > b.window_end:
                # Missed it: give up the booking and let standby cover the ride.
                self.ll.mark_used(b.attraction.id)
                self.plan.warnings.append(f"Missed Lightning Lane window for {b.attraction.name}.")
            else:
                out.append(Commitment(f"ll:{b.attraction.id}", b.attraction.land_id, b.window_end,
                                      b.window_start - timedelta(minutes=walk)))
        while self.meals and self.now > at(self.day.day, self.meals[0].latest) + timedelta(minutes=MEAL_GIVE_UP_MIN):
            skipped = self.meals.pop(0)
            self.plan.warnings.append(f"No time for a sit-down {skipped.label.lower()}; grab a snack on the go.")
        if self.meals:
            meal = self.meals[0]
            spot = self._meal_spot(meal, self.location)
            if spot:
                latest = at(self.day.day, meal.latest)
                if latest > self.now:  # once past, the meal just happens next (no longer a constraint)
                    walk = travel_minutes(self.resort, self.location, spot.land_id)
                    out.append(Commitment(f"meal:{meal.label}", spot.land_id, latest,
                                          at(self.day.day, meal.earliest) - timedelta(minutes=walk)))
        for sid, show in list(self.shows.items()):
            a = show.attraction
            stakeout = self.waits.wait(a, show.time, self.day.crowd_factor)
            arrive_by = show.time - timedelta(minutes=stakeout)
            walk = travel_minutes(self.resort, self.location, a.land_id)
            if add_min(self.now, walk) > show.time:
                self.shows.pop(sid)
                self.plan.unscheduled.append(sid)
                self.plan.warnings.append(f"Could not make {a.name} at {fmt(show.time)}.")
                continue
            out.append(Commitment(f"show:{sid}", a.land_id, arrive_by,
                                  arrive_by - timedelta(minutes=SHOW_EARLY_SLACK_MIN + walk)))
        if not self.break_done:
            start = at(self.day.day, self.trip.midday_break[0])
            out.append(Commitment("break", here_gate, start,
                                  start - timedelta(minutes=10 + travel_minutes(self.resort, self.location, here_gate))))
        return out

    def _fits(self, option: Option, commitments: list[Commitment], ignore: tuple[str, ...] = ()) -> bool:
        """True if doing `option` still lets us reach every other commitment in time.

        `ignore` lists commitment types (the part of the key before ':') to skip
        when relaxing a deadlock.
        """
        if option.begin >= self.leave:
            return False
        for c in commitments:
            if c.key == option.commit_key or c.key.split(":")[0] in ignore:
                continue
            target = c.location
            if c.key == "leave":
                # Leaving happens from whichever park we're in after the option.
                target = gate(park_of(self.resort, option.location))
            if c.deadline <= self.now and c.key != "leave":
                continue  # already too late for it; don't let it block everything else
            if add_min(option.end, travel_minutes(self.resort, option.location, target)) > c.deadline:
                return False
        return True

    # ======================================================================
    # Doing things
    # ======================================================================
    def _do(self, o: Option) -> None:
        start = self.now
        if o.walk:
            dest_park = park_of(self.resort, o.location)
            kind = "hop" if dest_park != park_of(self.resort, self.location) else "walk"
            title = (f"Park hop to {self.resort.parks[dest_park].name}" if kind == "hop"
                     else f"Walk to {self._place_name(o.location)}")
            self._add(kind, title, start, add_min(start, o.walk), location=o.location, walk=o.walk)
        a = o.attraction
        item_kind = {"ll_return": "ride"}.get(o.kind, o.kind)
        self._add(item_kind, o.title, add_min(start, o.walk), o.end, location=o.location,
                  attraction_id=a.id if a else None, wait=o.wait, note=o.note)
        self.now, self.location = o.end, o.location
        if o.on_done:
            o.on_done()

    def _maybe_book_ll(self) -> None:
        if not self.ll.can_book(self.now):
            return
        candidates = [(self.resort.attractions[i], m.priority) for i, m in self.rides.items()
                      if self.resort.attractions[i].park_id in self.day.parks]
        choice = self.ll.choose(candidates, self.now, self._ll_usable)
        if choice:
            b = self.ll.book(choice, self.now)
            self._add("ll_book", f"Book Lightning Lane: {choice.name}", self.now, self.now,
                      location=self.location,
                      note=f"Estimated return {fmt(b.window_start)}-{fmt(b.window_end)}; use the real window the app gives you")

    def _ll_usable(self, a: Attraction, start: datetime, end: datetime) -> bool:
        """Could we realistically use a booking for `a` with this window?"""
        here = park_of(self.resort, self.location)
        set_off = self.now if a.park_id == here else max(self.now, self.hop_after)
        earliest_arrival = add_min(set_off, travel_minutes(self.resort, self.location, a.land_id))
        return earliest_arrival <= end and start <= self.leave - timedelta(minutes=30)

    def _finish_day(self) -> None:
        here_gate = gate(park_of(self.resort, self.location))
        walk = travel_minutes(self.resort, self.location, here_gate)
        to_gate_at = self.leave - timedelta(minutes=walk)
        if self.now < to_gate_at:
            label = ("Free time: repeat favorites, shop, snacks" if not self._has_work_left()
                     else "Free time (remaining must-dos didn't fit; see below)")
            self._add("free", label, self.now, to_gate_at, location=self.location)
            self.now = to_gate_at
        if walk:
            self._add("walk", "Walk to the exit", self.now, add_min(self.now, walk), location=here_gate, walk=walk)
            self.now = add_min(self.now, walk)
        self._add("travel", "Travel back to hotel", self.now,
                  add_min(self.now, self.trip.hotel_to_gate_min), location=None)
        # Anything still left goes back to planner.py to be tried on a later day.
        self.plan.unscheduled += list(self.rides.keys()) + list(self.shows.keys())

    # ======================================================================
    # Small helpers
    # ======================================================================
    def _park_allowed(self, park_id: str) -> bool:
        here = park_of(self.resort, self.location)
        return park_id in self.day.parks and (park_id == here or self.now >= self.hop_after)

    def _has_work_left(self) -> bool:
        return bool(self.rides or self.shows)

    def _pick_showing(self, a: Attraction) -> Optional[datetime]:
        """Aim for the LATEST showing that ends before we leave: keeps the
        morning free for rides, when lines are shortest."""
        times = [at(self.day.day, t) for t in a.show_times]
        ok = [t for t in times if t + timedelta(minutes=a.duration_min) <= self.leave]
        return max(ok) if ok else None

    def _meal_spot(self, meal: MealPlan, location: str):
        """The named restaurant, or else the nearest quick-service spot in the current park."""
        if meal.dining_id and meal.dining_id in self.resort.dining:
            spot = self.resort.dining[meal.dining_id]
            if self._park_allowed(spot.park_id):
                return spot
        park = park_of(self.resort, location)
        spots = [d for d in self.resort.dining.values() if d.park_id == park and d.style == "quick"]
        return min(spots, key=lambda d: travel_minutes(self.resort, location, d.land_id), default=None)

    def _place_name(self, location: str) -> str:
        if location in self.resort.lands:
            return self.resort.lands[location].name
        return f"the {self.resort.parks[park_of(self.resort, location)].name} gate"

    def _add(self, kind: str, title: str, start: datetime, end: datetime, location: Optional[str],
             attraction_id: Optional[str] = None, wait: int = 0, walk: int = 0, note: str = "") -> None:
        last = self.plan.items[-1] if self.plan.items else None
        if kind == "free" and last and last.kind == "free" and last.end == start:
            last.end = end  # merge back-to-back free time into one line
            return
        park = park_of(self.resort, location) if location else None
        land = location if location in self.resort.lands else None
        self.plan.items.append(PlanItem(start, end, kind, title, park, land, attraction_id,
                                        wait_min=wait, walk_min=walk, note=note))
