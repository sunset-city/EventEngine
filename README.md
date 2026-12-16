# EventEngine

> A personal event intelligence engine that turns preferences into sequenced
> plans for local arts events, sports, and trips, delivered through WordPress,
> the web and mobile.

## What it is

**EventEngine** is Sunset City's personal event intelligence engine. It turns
what you care about into saved preference sets and plans events in the order
that works best, factoring in requirements, time estimates, travel and live
conditions. Each use case plugs in as a profile: Arizona arts events for the
Phoenix/Mesa community and the zine, team activity for sports, and trip
planning for places like Disneyland. Garza Intelligence Labs' Living Knowledge
Graph feeds into it as a data source. Results reach people through a WordPress
calendar widget, a web app, and later a phone app.

## How the pieces fit

| Layer | What it does | Where it lives today |
|---|---|---|
| Inputs | Event sources (curator scraping, community submissions), live conditions (e.g. wait times), and Garza Intelligence Labs' Living Knowledge Graph as a data source | `scraper_service.py`, `instagram_scraper.py`, `event_submission_form.html`, `trip_planner/waits.py` |
| Preferences | What a person cares about, saved as a reusable preference set | `trip_planner/data/` (per profile, JSON for now) |
| Engine | Filters, scores and sequences events using requirements, time estimates and travel | `pipeline.py`, `trip_planner/planner.py` |
| Profiles | One plug-in per use case | Arts events (root files), trips (`trip_planner/`), sports (planned) |
| Delivery | Where people see results | WordPress widget (`arizona_events_calendar_widget.html`), web app (`trip_planner/app.py`), phone app (later) |

## Profiles

1. **Arizona arts events** for the Phoenix/Mesa community and the 2027 zine.
   The original discovery and moderation pipeline (scraper, admin dashboard,
   WordPress calendar widget) lives in the repository root.
2. **Trip planning**, starting with Disneyland. See
   [`trip_planner/README.md`](trip_planner/README.md).
3. **Sports team activity.** Planned.

## Delivery channels

- **WordPress calendar widget**: embeds the approved event feed on a WordPress site.
- **Web app**: a browser front end (the trip planner already runs as one).
- **Phone app**: later; the web app is phone-friendly in the meantime.

## Changes

Every change is listed in [CHANGELOG.md](CHANGELOG.md) and lands through its
own pull request, so any change can be undone on its own.
