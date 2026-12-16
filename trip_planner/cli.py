"""
cli.py - Run the planner from a terminal.

    python -m trip_planner.cli                         # sample trip, estimated waits
    python -m trip_planner.cli --trip my_trip.json     # your own trip file
    python -m trip_planner.cli --live                  # use live waits for today
    python -m trip_planner.cli --out plan.md           # save the itinerary

Run it from the repository root (the folder that contains trip_planner/).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .loader import DEFAULT_RESORT_FILE, default_trip_file, load_resort, load_trip
from .planner import plan_trip
from .render import to_markdown
from .waits import EstimatedWaits, LiveWaits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan a Disneyland Resort trip.")
    parser.add_argument("--trip", default=str(default_trip_file()),
                        help="trip JSON file (default: data/my_trip.json if it exists, else the sample)")
    parser.add_argument("--resort", default=str(DEFAULT_RESORT_FILE), help="park data JSON file")
    parser.add_argument("--live", action="store_true", help="use live wait times for today")
    parser.add_argument("--out", help="write the itinerary to this Markdown file")
    args = parser.parse_args(argv)

    resort = load_resort(args.resort)
    trip = load_trip(args.trip)
    waits = LiveWaits(resort) if args.live else EstimatedWaits(resort)
    if getattr(waits, "error", None):
        print(waits.error)

    text = to_markdown(plan_trip(resort, trip, waits), resort)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Saved itinerary to {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
