# Disneyland trip planner (EventEngine test profile #2)

A working v1 prototype that turns your must-dos into a day-by-day, minute-by-minute
plan for Disneyland and Disney California Adventure, using estimated (or live)
wait times, walking times, Lightning Lane Multi Pass bookings, meals and shows.

**Read [DESIGN.md](DESIGN.md) first.** It explains how every part works and why.
**To use it on your phone, follow [DEPLOY.md](DEPLOY.md).**

## Quick start

From the repository root (the folder that contains `trip_planner/`):

```bash
# 1. Plan the sample trip in the terminal (no installs needed, Python 3.10+)
python -m trip_planner.cli

# 2. Use your own trip file and save the result
python -m trip_planner.cli --trip my_trip.json --out itinerary.md

# 3. Phone-friendly web page
pip install -r trip_planner/requirements.txt
streamlit run trip_planner/app.py

# 4. Tests
python -m pytest trip_planner/tests -q
```

## What to edit

| You want to change... | Edit this |
|---|---|
| Your must-dos, days, hours, meals | `data/my_trip.json` (copy of the sample; used automatically if present) or the web form |
| Ride waits, heights, locations, show times | `data/disneyland_resort.json` |
| Walking speed, hop rules, Lightning Lane rules | `rules` in `data/disneyland_resort.json` |
| How rides are prioritised | constants at the top of `scheduler.py` |

## Folder map

```
trip_planner/
  DESIGN.md           how it works and why (start here)
  DEPLOY.md           put it on your phone (Streamlit Community Cloud)
  CHANGELOG.md        every change, and how to undo it
  data/               park data + sample trip (JSON)
  models.py           the data shapes everything shares
  loader.py           JSON -> models (the only file that knows about JSON)
  timeutil.py         "HH:MM" helpers
  walking.py          walking and park-hop times
  waits.py            estimated and live wait times
  lightning_lane.py   Multi Pass booking rules
  day_assigner.py     which day each must-do goes on
  scheduler.py        the order and times within a day
  planner.py          wires it all together: plan_trip()
  render.py           Markdown / table output
  cli.py              terminal entry point
  app.py              Streamlit web page
  tests/              pytest tests
```

This folder is self-contained: it doesn't import or change anything else in the repo.
