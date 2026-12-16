# Changelog: trip_planner

Every change gets an entry here and lands through its own pull request, so any
change can be undone on its own. See DESIGN.md "Undoing a change".

## 0.1.0 (2026-12-16)
- First prototype: park data for Disneyland + California Adventure, estimated
  and live (Queue-Times) waits, walking/hop model, Lightning Lane Multi Pass,
  day assignment, greedy day scheduler, Markdown output, CLI, Streamlit page,
  13 tests.
- Added as a new self-contained `trip_planner/` folder. No existing repo files
  were changed. To remove it entirely: revert the PR, or delete the folder.
