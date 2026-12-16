# Changelog: trip_planner

Every change gets an entry here and lands through its own pull request, so any
change can be undone on its own. See DESIGN.md "Undoing a change".

## 0.2.0 (2026-12-16): phone use in the park
- "📍 I'm in the park now" section: re-plan the rest of today from your
  location and time, skipping done items and eaten meals (`planner.replan_day`).
- Park-local clock (`timeutil.park_now`, `timezone` in the data file) so a
  UTC server doesn't plan "tomorrow" in the evening.
- `data/my_trip.json` is used as the default trip if it exists; a trip JSON
  can also be uploaded from the sidebar.
- Phone-friendly step list instead of a wide table; "done" list kept in the URL.
- DEPLOY.md: Streamlit Community Cloud steps. `tzdata` added to requirements.
- 3 new tests (16 total).
- To undo: revert this commit; 0.1.0 behaviour returns unchanged.

## 0.1.0 (2026-12-16)
- First prototype: park data for Disneyland + California Adventure, estimated
  and live (Queue-Times) waits, walking/hop model, Lightning Lane Multi Pass,
  day assignment, greedy day scheduler, Markdown output, CLI, Streamlit page,
  13 tests.
- Added as a new self-contained `trip_planner/` folder. No existing repo files
  were changed. To remove it entirely: revert the PR, or delete the folder.
