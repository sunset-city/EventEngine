# Put the planner on your phone

The simplest free option is **Streamlit Community Cloud**. It runs `app.py`
straight from this GitHub repo and gives you a web address you open on your
phone. There's no app store and nothing to install on the phone.

Time needed: about 10 minutes, once.

## 1. Put your real trip in the repo (optional, recommended)

Copy `data/sample_trip.json` to `data/my_trip.json` and edit it: your
must-dos, party size, shortest rider's height, hotel travel time, and the real
park hours from the Disneyland app. Commit it. When `my_trip.json` exists, the
page and the CLI open with it, so you don't have to retype anything on a phone.

To undo: delete `my_trip.json` and the sample is used again.

## 2. Deploy (you do this; it needs your own sign-in)

1. Go to **share.streamlit.io** and sign in with GitHub.
2. Approve access to the `sunset-city/EventEngine` repo. Private repos need
   Streamlit's broader `repo` permission, and you must be an admin of the repo.
3. Click **Create app → Deploy a public app from GitHub** and fill in:
   - Repository: `sunset-city/EventEngine`
   - Branch: `main` once PR 1 is merged. Until then use `claude/project-thread-1eguae`.
   - Main file path: `trip_planner/app.py`
   - App URL: pick something short you'll remember.
4. Click **Deploy**. The first build takes a few minutes.

Streamlit reads `trip_planner/requirements.txt` (the one next to `app.py`)
before the repo-root one, so the root FastAPI requirements don't get in the way.

## 3. On your phone

1. Open the app URL in Safari or Chrome.
2. Use **Share → Add to Home Screen**, so it opens like an app.
3. Before the trip, tap **Plan my trip** and download the itinerary
   (Markdown) as an offline backup.

## 4. In the park

Scroll to **📍 I'm in the park now**, then:

1. Pick where you're standing.
2. The time defaults to park time now.
3. Tick what you've already done and which meals you've eaten.
4. Tap **Re-plan from here**.

Live waits come from Queue-Times. If they can't be reached, it says so and uses
estimates. Your "already done" list is saved in the page address, so it
survives the phone sleeping. Bookmark it again after you tick things if you
want to be extra safe.

## Good to know

- **Sleeping apps:** free apps that nobody opens for a while go to sleep. The
  first visit then shows a "wake up" button and takes about a minute. Open it
  once in the morning before you need it.
- **Updates:** every push to the deployed branch redeploys automatically.
  Rolling back means reverting that commit, and the app follows.
- **Privacy:** a public app's address can be opened by anyone who has it.
  The page holds only your must-do list, no personal details. You can also
  switch the app to private in Streamlit's settings.
- **No signal:** the page needs data. The downloaded itinerary is the offline
  fallback.
