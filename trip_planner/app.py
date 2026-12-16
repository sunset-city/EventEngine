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
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

# Streamlit runs this file as a script, so make the package importable.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trip_planner.loader import default_trip_file, load_resort, trip_from_dict  # noqa: E402
from trip_planner.planner import plan_trip, replan_day  # noqa: E402
from trip_planner.timeutil import park_now  # noqa: E402
from trip_planner.render import day_summary, to_markdown, to_phone_markdown, to_rows  # noqa: E402
from trip_planner.waits import EstimatedWaits, LiveWaits  # noqa: E402

st.set_page_config(page_title="Disneyland trip planner", page_icon="🏰", layout="centered")


@st.cache_resource
def get_resort():
    return load_resort()


resort = get_resort()
# Starting values for the form: an uploaded trip file wins, then data/my_trip.json
# (committed to the repo, so the phone opens with your real trip), then the sample.
uploaded = st.sidebar.file_uploader("Load a saved trip file (JSON)", type="json")
sample = json.load(uploaded) if uploaded else json.loads(default_trip_file().read_text(encoding="utf-8"))

# Lookup tables between the friendly names shown in the form and data ids.
name_of = {a.id: f"{a.name} ({a.park_id})" for a in resort.attractions.values()}
id_of = {v: k for k, v in name_of.items()}
park_names = {p.id: p.name for p in resort.parks.values()}

st.title("🏰 Disneyland trip planner")
st.caption(f"Prototype v0.2 · park data: {resort.data_as_of}. Times are estimates; "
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
            st.markdown(to_phone_markdown(day), unsafe_allow_html=True)
            with st.expander("Full table"):
                st.dataframe(pd.DataFrame(to_rows(day)), hide_index=True, width="stretch")
            for w in day.warnings:
                st.warning(w)
            if day.unscheduled:
                st.error("Didn't fit: " + ", ".join(resort.attractions[a].name for a in day.unscheduled))

    st.download_button("Download itinerary (Markdown)", to_markdown(plan, resort), "itinerary.md")
    # Saving the exact input makes any plan reproducible (and easy to roll back to).
    st.download_button("Download my trip input (JSON)", json.dumps(trip_dict, indent=2), "my_trip.json")


# ------------------------------------------------------- in the park now ----
# Re-plans the rest of ONE day from where you're standing. Same scheduler as
# the full plan (planner.replan_day); this block only collects the inputs.
st.divider()
st.header("📍 I'm in the park now")
st.caption("Re-plan the rest of today from where you are. Live wait times are used when they can be reached.")

trip_dict_now = form_to_trip_dict()
trip_days = [date.fromisoformat(d["day"]) for d in trip_dict_now["days"]]
now = park_now(resort.timezone)
if trip_days:
    today_idx = trip_days.index(now.date()) if now.date() in trip_days else 0
    live_day = st.selectbox("Day", trip_days, index=today_idx, format_func=lambda d: d.strftime("%a %b %d"))

    # Every place you could be standing: the two gates, then every land.
    places = {f"gate:{p.id}": f"{p.name} entrance" for p in resort.parks.values()}
    places |= {l.id: f"{l.name} ({l.park_id})" for l in resort.lands.values()}
    here = st.selectbox("Where are you?", list(places), format_func=places.get)

    default_time = (now + timedelta(minutes=(-now.minute) % 5)).time().replace(second=0, microsecond=0)
    clock = st.time_input("Time now (park time)", default_time, step=300)

    # Done items are kept in the page address (?done=...), so reopening the
    # page or the phone going to sleep doesn't lose them.
    must_ids = [m["attraction_id"] for m in trip_dict_now["must_dos"]]
    saved_done = [i for i in st.query_params.get_all("done") if i in must_ids]
    done = st.multiselect("Already done", must_ids, default=saved_done, format_func=lambda i: resort.attractions[i].name)
    st.query_params["done"] = done
    meals_done = st.multiselect("Meals already eaten", [m["label"] for m in trip_dict_now["meals"]])
    use_live = st.checkbox("Use live wait times", True)

    if st.button("Re-plan from here", type="primary", width="stretch"):
        try:
            waits = LiveWaits(resort, now=now) if use_live else EstimatedWaits(resort)
            if getattr(waits, "error", None):
                st.info(waits.error)
            elif use_live:
                st.success(f"Live waits loaded for {len(waits.live)} attractions.")
            day_plan = replan_day(resort, trip_from_dict(trip_dict_now), live_day,
                                  datetime.combine(live_day, clock), here, done, meals_done, waits)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()
        st.markdown(to_phone_markdown(day_plan), unsafe_allow_html=True)
        for w in day_plan.warnings:
            st.warning(w)
