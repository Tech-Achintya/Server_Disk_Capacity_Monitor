Prompt:

1.
Task :
Build a small command-line tool that reads daily disk and inode usage snapshots across production servers, evaluates capacity exhaustion rules from a
configuration file, and prints which alerts fired on which day. You may use any programming language and any AI assistant; we expect you to. What we
evaluate is how you verified the result and how well you understand what you submit.
Inputs
Disk usage file (CSV, one row per host per day, dates may be out of order):
date,host,used_gb,total_gb,inode_pct
2026-09-01,db-prod-01,740,1000,62.0
2026-09-01,app-node-02,310,500,78.5
2026-09-02,db-prod-01,790,1000,64.0
2026-09-03,db-prod-01,865,1000,66.5
Rules file (JSON, any number of rules):
[
{"id": "1", "host": "db-prod-01", "type": 
"utilization_pct",
"threshold_pct": 85, "hysteresis_pct": 3},
{"id": "2", "host": "app-node-02", "type": 
"daily_growth_gb",
"min_delta_gb": 40, "streak_days": 2},
{"id": "3", "host": "db-prod-01", "type": "days_to_full",
"lookback_days": 4, "max_days_left": 5},
{"id": "4", "host": "app-node-02", "type": 
"inode_divergence",
"min_gap_pct": 25}
]
utilization_pct: fires when (used_gb / total_gb * 100) >=
threshold_pct; will not re-fire until utilization drops strictly below
(threshold_pct - hysteresis_pct).
daily_growth_gb: fires on the day daily increase in used_gb is ≥
min_delta_gb for streak_days consecutive days (and streak was not active
the prior day).
days_to_full: using average daily GB growth over the last lookback_days
transitions, fires on the first day (remaining_gb / avg_daily_growth) <=
max_days_left (only when growth > 0).
inode_divergence: fires on the first day (inode_pct - disk_util_pct) >=
min_gap_pct after being below min_gap_pct the previous day.
Output
2026-09-03  1  db-prod-01   utilization_pct >= 85%
2026-09-05  2  app-node-02  daily_growth_gb >= 40GB (2d)
2026-09-06  3  db-prod-01   days_to_full <= 5d (4d)
2026-09-08  4  app-node-02  inode_divergence >= 25%
One line per alert, ordered by date then rule id. Print nothing for days on which no
rule fires.

You don't need to build a frontend, REST API, database, live server monitoring system, or notification service.

**Essentially, you are building a historical, rule-based server capacity alert engine.** The company provides the historical data and warning conditions, and your application identifies when those warnings should have been triggered.
Divide this project in multiple phases and work phase by phase .
Do proper testing for each phase and include the edge cases .
make usage.csv for mock server data rules.json configuration rules