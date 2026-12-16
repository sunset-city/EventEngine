"""
app.py - Phone-friendly web page for the planner (Streamlit).

Run from the repository root:

    pip install -r trip_planner/requirements.txt
    streamlit run trip_planner/app.py

WHY STREAMLIT: it's pure Python (no separate JavaScript front end to learn
yet), it works on a phone browser, and it deploys free on Streamlit
Community Cloud straight from GitHub. This file ONLY collects input and shows
output: every decision is made by planner.plan_trip(), the same function the
CLI uses. That means the page can be replaced later (FastAPI + HTML, a mobile
app, a chat) without touching the planning logic.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

# Streamlit runs this file as a script, so make the package importable.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trip_planner.loader import SAMPLE_TRIP_FILE, load_resort, trip_from_dict  # noqa: E402
from trip_planner.planner import plan_trip  # noqa: E402
from trip_planner.render import day_summary, to_markdown, to_rows  # noqa: E402
from trip_planner.waits import EstimatedWaits, LiveWaits  # noqa: E402

st.set_page_config(page_title="Disneyland trip planner", page_icon="🏰", layout="centered")


@st.cache_resource
def get_resort():
    return load_resort()


resort = get_resort()
sample = json.loads(SAMPLE_TRIP_FILE.read_text(encoding="utf-8"))

# Lookup tables between the friendly names shown in the form and data ids.
name_of = {a.id: f"{a.name} ({a.park_id})" for a in resort.attractions.values()}
id_of = {v: k for k, v in name_of.items()}
park_names = {p.id: p.name for p in resort.parks.values()}

st.title("🏰 Disneyland trip planner")
st.caption(f"Prototype v0.1 · park data: {resort.data_as_of}. Times are estimates; "
           "always check the Disneyland app for real hours, show times and return windows.")

# ---------------------------------------------------------------- input ----
with st.expander("1. Your party", expanded=False):
    name = st.text_input("Trip name", sample["name"])
    party = st.number_input("Party size", 1, 20, sample["party_size"])
    shortest = st.number_input("Shortest rider's height in inches (0 = no limit)", 0, 80,
                               sample["shortest_rider_in"] or 0)
    hotel = st.number_input("Minutes from hotel to the park entrance", 0, 90, sample["hotel_to_gate_min"])
    multi = st.checkbox("We have Lightning Lane Multi Pass", sample["has_multi_pass"])
    live = st.checkbox("Use live wait times (only affects today)", False)

with st.expander("2. Days and parks", expanded=False):
    st.write("Parks: **DL** = Disneyland, **DCA** = California Adventure. "
             "For a hopper day write both, in the order you'll visit, e.g. `DCA,DL`.")
    days_df = pd.DataFrame([{**d, "day": date.fromisoformat(d["day"]), "parks": ",".join(d["parks"])}
                            for d in sample["days"]])
    days_df = st.data_editor(days_df, num_rows="dynamic", width="stretch", hide_index=True,
                             column_config={"day": st.column_config.DateColumn("Day"),
                                            "crowd_factor": st.column_config.NumberColumn("Crowd", min_value=0.5, max_value=2.0, step=0.05)})

with st.expander("3. Must-dos", expanded=True):
    st.write("Priority: **1** = must, **2** = want, **3** = nice to have. "
             "Pin a day only if it matters (e.g. a show on a certain night).")
    must_df = pd.DataFrame([{"attraction": name_of[m["attraction_id"]],
                             "priority": m.get("priority", 2),
                             "preferred_day": date.fromisoformat(m["preferred_day"]) if m.get("preferred_day") else None}
                            for m in sample["must_dos"]])
    must_df = st.data_editor(must_df, num_rows="dynamic", width="stretch", hide_index=True,
                             column_config={
                                 "attraction": st.column_config.SelectboxColumn("Attraction", options=sorted(name_of.values()), required=True),
                                 "priority": st.column_config.NumberColumn("Priority", min_value=1, max_value=3, step=1),
                                 "preferred_day": st.column_config.DateColumn("Pin to day"),
                             })

with st.expander("4. Meals", expanded=False):
    meals_df = st.data_editor(pd.DataFrame(sample["meals"]), num_rows="dynamic",
                              width="stretch", hide_index=True)


def form_to_trip_dict() -> dict:
    """Collect the form into the same dict shape as data/sample_trip.json."""
    def clean_date(v):
        return None if v is None or pd.isna(v) else pd.Timestamp(v).date().isoformat()
    return {
        "name": name, "party_size": int(party),
        "shortest_rider_in": int(shortest) or None,
        "hotel_to_gate_min": int(hotel), "has_multi_pass": bool(multi),
        "days": [{**{k: row[k] for k in ("arrive", "leave", "park_open", "park_close")},
                  "day": clean_date(row["day"]),
                  "parks": [p.strip().upper() for p in str(row["parks"]).split(",") if p.strip()],
                  "crowd_factor": float(row["crowd_factor"])}
                 for _, row in days_df.dropna(subset=["day"]).iterrows()],
        "must_dos": [{"attraction_id": id_of[row["attraction"]], "priority": int(row["priority"] or 2),
                      "preferred_day": clean_date(row["preferred_day"])}
                     for _, row in must_df.dropna(subset=["attraction"]).iterrows()],
        "meals": [{k: row[k] for k in ("label", "earliest", "latest")}
                  for _, row in meals_df.dropna(subset=["label"]).iterrows()],
        "midday_break": None,
    }


# --------------------------------------------------------------- output ----
if st.button("Plan my trip", type="primary", width="stretch"):
    trip_dict = form_to_trip_dict()
    try:
        waits = LiveWaits(resort) if live else EstimatedWaits(resort)
        if getattr(waits, "error", None):
            st.info(waits.error)
        plan = plan_trip(resort, trip_from_dict(trip_dict), waits)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

    tabs = st.tabs([d.day.day.strftime("%a %d") for d in plan.days])
    for tab, day in zip(tabs, plan.days):
        with tab:
            s = day_summary(day)
            st.subheader(" → ".join(park_names[p] for p in day.day.parks))
            c1, c2, c3 = st.columns(3)
            c1.metric("Rides", s["rides"])
            c2.metric("In lines", f"{s['wait_min']} min")
            c3.metric("Walking", f"{s['walk_min']} min")
            st.dataframe(pd.DataFrame(to_rows(day)), hide_index=True, width="stretch")
            for w in day.warnings:
                st.warning(w)
            if day.unscheduled:
                st.error("Didn't fit: " + ", ".join(resort.attractions[a].name for a in day.unscheduled))

    st.download_button("Download itinerary (Markdown)", to_markdown(plan, resort), "itinerary.md")
    # Saving the exact input makes any plan reproducible (and easy to roll back to).
    st.download_button("Download my trip input (JSON)", json.dumps(trip_dict, indent=2), "my_trip.json")
