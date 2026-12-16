# Design: how the Disneyland trip planner works, and why

This document explains the logic and the reasoning behind every part of the
code. It's written to be read top to bottom by someone learning Python. Each
section names the file it describes, and each file's top comment points back
here.

---

## 1. The goal, at brass tacks

**Input:** who is going, which days and parks, what you want to do (with a
priority), and when you want to eat.

**Output:** for each day, an ordered list of *walk → wait → ride* steps with
clock times, Lightning Lane bookings, meals and shows, plus warnings for
anything that didn't fit.

**v1 deliberately skips:** user accounts, a graph database, saved preference
sets, food deals, and Individual Lightning Lane purchases. Those come after
the trip, when this becomes a profile of the general EventEngine.

## 2. Languages and platforms (and why each)

| Piece | Choice | Why |
|---|---|---|
| Planning logic | **Python 3.10+, standard library only** | Readable, the language you're learning first, and nothing to install to run the CLI. No third-party upgrade can break the planner. |
| Data | **JSON files** | Easy to read, edit by hand and review in GitHub diffs. Only `loader.py` knows about JSON, so swapping in a graph DB later touches one file. |
| Web page | **Streamlit** | Pure Python, works on a phone browser, free hosting on Streamlit Community Cloud from GitHub. |
| Live waits | **Queue-Times API** (free) | Public JSON of current waits; optional, the planner falls back to estimates. |
| Tests | **pytest** | The standard Python test runner. |
| Code home | **GitHub, EventEngine repo** | History, pull requests, and one-click reverts. |

## 3. Architecture: small modules, one direction

```
data/*.json ──> loader.py ──> models.py (shared shapes)
                                  │
          ┌───────────────┬───────┴───────┬───────────────┐
      walking.py       waits.py    lightning_lane.py  day_assigner.py
          └───────────────┴───────┬───────┴───────────────┘
                             scheduler.py   (one day)
                                  │
                             planner.py     (whole trip)  ← plan_trip()
                                  │
                             render.py      (Markdown / table rows)
                           ┌──────┴──────┐
                        cli.py         app.py
```

Rules that keep it modular:

1. **Everything talks in the dataclasses in `models.py`.** No module passes
   raw JSON or display strings to another.
2. **Dependencies only point down the diagram.** `walking.py` never imports
   `scheduler.py`, and so on. You can test or replace any lower box alone.
3. **One job per file.** If you can't describe a change in terms of one file,
   that's a sign it needs a new module rather than a bigger one.
4. **Front ends contain no decisions.** `cli.py` and `app.py` only collect
   input and show output; both call `plan_trip()`, so they can't disagree.
5. **Tunable numbers live in data or named constants**, never buried in logic:
   rules in `disneyland_resort.json`, scoring weights at the top of
   `scheduler.py`.

### How this maps to a knowledge graph later

Each dataclass is a node type and each id reference is an edge:
`Attraction -IN_LAND-> Land -IN_PARK-> Park`, `DiningSpot -IN_LAND-> Land`,
`Trip -WANTS{priority}-> Attraction`, `TripDay -VISITS{order}-> Park`,
`PlanItem -AT-> Land`. When the graph DB is chosen, `loader.py` gets a
`load_resort_from_graph()` twin and nothing else needs to change.

## 4. Park data (`data/disneyland_resort.json`, `models.py`, `loader.py`)

* **Coordinates, not a distance table.** Each land has an x/y centre in metres
  on a flat grid (Esplanade = 0,0; Disneyland north, DCA south). With N lands
  you edit N points instead of N×N distances, and a typo can't make A→B differ
  from B→A.
* **`peak_wait_min`** is the typical posted wait at the busiest hour of a
  holiday-season day. These are hand estimates; correct them as you learn.
* **`ll_type`**: `multi` (Multi Pass), `individual` (paid separately, not
  modelled), or `none`. **`ll_demand`** 1–5 drives how far out return times are.
* **Shows** have `show_times`; their `peak_wait_min` means "arrive this early
  for a good spot". All show times are placeholders until the app publishes
  them for your dates.
* **`loader.validate_resort()`** refuses to load data with a bad park or land
  reference, because a wrong id would otherwise quietly produce a 0-minute walk.

## 5. Walking times (`walking.py`)

```
minutes = straight-line metres × path_factor (1.35) ÷ walking speed (70 m/min)
```

`path_factor` covers paths curving around buildings; 70 m/min is a slow,
crowded pace. A **park hop** is: walk to your gate + Esplanade + `gate_minutes`
(10, exiting and tapping in) + walk from the other gate.

The scheduler tracks *where you are* as one string: a land id
(`DL.tomorrowland`) or a gate (`gate:DCA`). `travel_minutes(from, to)` answers
any pair. **Why so simple:** a full footpath graph is more accurate but far
harder to build and check by hand, and this is usually within a few minutes,
less than the error in wait guesses.

## 6. Wait times (`waits.py`)

```
estimated wait = peak_wait × hourly curve(time) × crowd factor(day)
```

* The **hourly curve** (in the data file) is the share of peak crowd by hour:
  about 0.45 at 8 AM, 1.0 from noon to 2 PM, falling in the evening. Minutes
  between hours are blended (9:30 is halfway between 9:00 and 10:00).
* The **crowd factor** per day lets you mark Dec 23–24 busier than Dec 20.
* **Live waits:** `LiveWaits` fetches Queue-Times once. A live number only
  describes *now*, so it's used only for today, projected along the curve
  (40 min now, and the curve says 20% busier later, so about 48 later). Any
  network error falls back to estimates with a message, never a crash.

Both providers have the same `wait()` method, so the scheduler doesn't know
which it has. A third (e.g. historical averages) would plug in the same way.

## 7. Lightning Lane Multi Pass (`lightning_lane.py`)

Modelled rules (numbers under `rules.ll` in the data file):

* One booking at a time. Book the next after you **use** it, or
  **120 minutes after booking**, whichever is first.
* Return window is **60 minutes**; the LL line itself is about **10 minutes**.
* **Return-time estimate:** `ll_demand × 25 min × curve(now) × crowd`. A
  demand-5 ride booked at 8 AM returns in about an hour; at noon about two.
* **Which ride to book:** the remaining one with the biggest
  `peak_wait × priority weight` (3/2/1), because that's where skipping the line
  saves the most. It skips rides you couldn't reach in their window (e.g. the
  other park before hopping is allowed).

Always use the **real** window the app gives you; the plan shows estimates.

## 8. Which day (`day_assigner.py`)

Separate from "what order", because two small questions are easier to get
right than one big one.

1. Drop rides the shortest rider can't do (with a warning).
2. A pinned `preferred_day` wins if that day visits the park.
3. Shows only go on days where they end before you leave.
4. Everything else, **hardest first** (priority, then longest wait), goes to
   the **least full** eligible day (estimated minutes ÷ minutes available).
   Placing big items first spreads them out; small ones fill gaps. A second
   night show on the same day gets a penalty so shows spread across nights.

`planner.py` carries anything that doesn't fit to the next day that visits its
park, so nothing is silently lost. Only items that never fit are reported as
"didn't fit".

## 9. The day scheduler (`scheduler.py`)

A **greedy simulation**: keep a clock and a location, and repeat:

1. If the Multi Pass allows, **book** the best remaining ride.
2. List every **option**: standby ride, LL return (window open), meal (window
   open), heading to a show, midday break. Work out walk, wait and end time.
3. Drop options that would make you miss a **commitment**: LL window closing,
   latest meal time, a show's arrive-by time, the break, or leaving.
4. Do the **highest-scoring** option; advance clock and location.
5. If nothing fits now, add **free time** until the next thing opens, or end
   the day.

**Ride score:**

```
PRIORITY_POINTS[priority]                    # 100 / 60 / 30
+ 0.6 × (peak wait − wait right now)         # do it while it's cheap
− 0.4 × (walk + wait right now)              # prefer close and short
− 30 if Multi Pass eligible                  # rather save it for a booking
```

Fixed things get scores that always win when due: LL return 1000, break 900,
meal 500, show 400.

**Deadlocks:** two commitments can block each other (lunch must start by 1:30,
but the LL window in the other park closes at 1:55). If nothing fits, the
scheduler retries ignoring meal deadlines (eating late is the cheapest thing to
give up), then also LL windows. Leaving on time and shows are never relaxed. A
meal more than 60 minutes past its window is skipped with a "grab a snack"
warning.

**Shows:** aim for the **latest** showing that ends before you leave, so the
morning stays free for rides while lines are short.

**Park hops:** before `hop_allowed_after` (11:00) only the first park is
allowed; after that, rides in the day's other park are options, and the walk
time (including the hop) is part of their cost, so the plan hops only when it's
worth it.

**Why greedy, not "the perfect order"?** A perfect search is slower and fragile,
and the inputs are rough estimates anyway. Greedy-with-commitments is fast, can
be explained step by step, and behaves like a sensible person with a phone. If
plans look wrong, tune the named constants first.

### Example (Dec 20 in the sample)

At 8:00 at the Disneyland gate, the pass books Smugglers Run (return about
8:25). Rise of the Resistance scores highest for standby (priority 1, and it
saves about 40 minutes versus noon), so we walk 14 minutes and wait about 36.
At 9:13 the Smugglers window is open: LL return scores 1000, so we ride it,
which frees the pass to book "it's a small world". And so on.

## 10. Output (`render.py`, `cli.py`, `app.py`)

`render.py` makes Markdown (download, print, read on a phone) and table rows
(web page). Each day shows rides, minutes in lines, minutes walking and LL uses.
The web page also lets you **download your exact trip input as JSON**, so any
plan can be reproduced later.

## 10b. Live use in the park (`planner.replan_day`, `timeutil.park_now`)

**Re-plan from here** runs the *same* scheduler for one day, but starts at
your current location and time instead of at the hotel gate in the morning.
* Must-dos you've ticked as done, and meals you've eaten, are left out.
* Today's list is what the day assigner gave today, **plus** anything from
  earlier days that still isn't done (you missed it, so try again today).
  Items planned for later days stay there, so today isn't overloaded.
* If you're in a park this day didn't plan for, that park is added first.

**Park time:** hosting servers run on UTC (8 hours ahead of Disneyland in
December). `park_now()` converts to the resort's `timezone`
(`America/Los_Angeles`, set in the data file), so "now" is park time.
Otherwise the evening would look like tomorrow and live waits would be ignored.

**Phone layout:** tables get cut off on narrow screens, so the page shows one
short line per step (`render.to_phone_markdown`), with the full table in an
expander. The "already done" list is kept in the page address (`?done=...`),
so a sleeping phone or a reload doesn't lose it.

Hosting steps are in [DEPLOY.md](DEPLOY.md).

## 11. What the tests guarantee (`tests/test_planner.py`)

Data references are valid; walking is symmetric and hopping costs more; waits
follow the curve and crowd factor; items never overlap; each day ends by the
leave time; every must-do is scheduled exactly once or reported; pinned shows
land on their day; LL rides happen with a window; no pass means no bookings;
no hop before 11:00; the height filter works; bad ids are rejected; Markdown
renders; a re-plan starts where you are with no hotel trip and skips what's
done; a re-plan works from a park the day didn't plan; "now" is park time.

## 12. Undoing a change

* This folder is **self-contained**: nothing else in the repo imports it, and
  it changed no existing file. Deleting `trip_planner/` removes it completely.
* **One change = one pull request = one CHANGELOG entry.** To undo a merged
  change, use GitHub's **Revert** button on that PR (or
  `git revert <merge-commit>`); it creates a new commit, so history is kept.
* Behaviour knobs are data (JSON rules, named constants), so most tuning is a
  one-line change that's equally easy to undo.
* The trip input JSON download means you can always regenerate an old plan.

## 13. Known limits and next steps

* All waits, show times and LL return times are **estimates**: check the app.
* Individual Lightning Lane (Rise, Radiator Springs) isn't modelled; those
  rides are planned as standby, which lands them early in the morning.
* Walking uses straight lines, not real paths.
* Next: food deals near the resort; saved preference sets; a graph database
  once the Garza partner's stack is known; the same engine for other trips
  (e.g. national parks) by swapping the data file.
