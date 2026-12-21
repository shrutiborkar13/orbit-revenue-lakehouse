# Demo video script (about 4 minutes)

Record the screen with audio (Windows: Xbox Game Bar with Win+G, or Clipchamp; or Loom). Have every tab
open before you start: GitHub repo, Databricks pipeline graph, the Job's last run, the Orbit Revenue
dashboard, the Genie space, Power BI.

| Time | Screen | Say |
| --- | --- | --- |
| 0:00 | GitHub README, architecture diagram | "Orbit Cloud's billing, usage and CRM data live in separate systems, so finance reports three different revenue numbers. I built one Databricks lakehouse that gives a single, tested set of numbers." |
| 0:30 | Volume `orbit.landing.files` | "A Python generator writes a realistic day of messy data: duplicates, late events, out-of-order changes, deletes, three currencies." |
| 0:50 | Pipeline graph | "One Lakeflow pipeline: Auto Loader into bronze, AUTO CDC with SCD Type 2 into silver, quality rules with quarantine, then gold finance tables in SQL." |
| 1:30 | Job run: three or four green tasks | "A daily Job generates the day, updates the pipeline, then runs 13 reconciliation checks. If the MRR bridge doesn't balance, the run fails." |
| 1:50 | Dashboard, Executive then MRR bridge | "ARR, retention and DSO for the last complete month, and the bridge from opening to closing MRR." |
| 2:20 | Dashboard, Cash and risk, leakage table | "The leakage check found real under-billing: customers who changed plan mid-period were billed on the new plan for the whole period." |
| 2:50 | Genie: ask "Which region missed its revenue budget by the most last month?" | "Finance can ask in plain English. Genie uses the same metric definitions, and 10 benchmark questions check its answers." |
| 3:20 | Power BI waterfall | "Power BI reads the same gold tables, so the totals match." |
| 3:40 | `tests/` folder, check notebooks | "95 unit tests, plus checks that recompute every monthly number in plain Python and compare it with gold." |
