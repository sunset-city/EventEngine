"""
render.py - Turn a TripPlan into something a person reads.

Two outputs, same content:
  * to_markdown(): a printable/phone-readable itinerary (also used for download)
  * to_rows():     simple dicts for tables in the web page

Keeping presentation here means the planner never formats strings for
display, and a new output (calendar file, PDF, graph export) is a new
function in this file, not a change to the planner.
"""

from __future__ import annotations

from .models import DayPlan, Resort, TripPlan
from .timeutil import fmt

ICONS = {"travel": "🚌", "walk": "🚶", "hop": "🔁", "ride": "🎢", "show": "🎆",
         "meal": "🍽️", "ll_book": "⚡", "break": "🛏️", "free": "☕"}


def to_rows(day: DayPlan) -> list[dict]:
    rows = []
    for it in day.items:
        rows.append({
            "Time": fmt(it.start) if it.start == it.end else f"{fmt(it.start)}–{fmt(it.end)}",
            "": ICONS.get(it.kind, ""),
            "What": it.title,
            "Wait (min)": it.wait_min or None,
            "Notes": it.note,
        })
    return rows


def to_phone_markdown(day: DayPlan) -> str:
    """One short line per step, for narrow phone screens (tables get cut off)."""
    lines = []
    for it in day.items:
        if it.kind == "walk":
            continue  # walking is folded into the next line to keep the list short
        extra = [f"{it.wait_min} min wait"] if it.wait_min else []
        if it.kind in ("ll_book", "show") and it.note:
            extra.append(it.note)
        tail = f"  \n<small>{' · '.join(extra)}</small>" if extra else ""
        lines.append(f"**{fmt(it.start)}** {ICONS.get(it.kind, '')} {it.title}{tail}")
    return "\n\n".join(lines)


def day_summary(day: DayPlan) -> dict:
    rides = [i for i in day.items if i.kind == "ride"]
    return {
        "rides": len(rides),
        "wait_min": sum(i.wait_min for i in rides),
        "walk_min": sum(i.walk_min for i in day.items),
        "ll_used": sum(1 for i in rides if "Lightning Lane" in i.title),
    }


def to_markdown(plan: TripPlan, resort: Resort) -> str:
    out = [f"# {plan.trip.name}", "",
           f"Wait times: **{plan.source_of_waits}**. Park data: {resort.data_as_of}.",
           "All times are planning estimates; check the Disneyland app on the day.", ""]
    for day in plan.days:
        parks = " → ".join(resort.parks[p].name for p in day.day.parks)
        s = day_summary(day)
        out += [f"## {day.day.day.strftime('%A, %b %d')} — {parks}", "",
                f"{s['rides']} rides · ~{s['wait_min']} min in lines · ~{s['walk_min']} min walking"
                f" · {s['ll_used']} Lightning Lane{'' if s['ll_used'] == 1 else 's'}", "",
                "| Time | | What | Wait | Notes |", "|---|---|---|---|---|"]
        for r in to_rows(day):
            out.append(f"| {r['Time']} | {r['']} | {r['What']} | {r['Wait (min)'] or ''} | {r['Notes']} |")
        if day.unscheduled:
            names = ", ".join(resort.attractions[a].name for a in day.unscheduled)
            out += ["", f"**Didn't fit anywhere in the trip:** {names}"]
        if day.warnings:
            out += [""] + [f"- ⚠️ {w}" for w in day.warnings]
        out.append("")
    return "\n".join(out)
