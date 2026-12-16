# Server_Disk_Capacity_Monitor

## Historical disk alerts

Run from this folder with Python 3.10 or later. Only the standard library is used.

    python alerter.py usage.csv rules.json
    python -m unittest -v

Omitting both paths uses those same filenames in the current directory.
Alerts go to stdout, separated into fields by two spaces. No matches means
empty stdout and exit 0. Input errors go to stderr with exit 2.

## Phase 1 - Inputs

Run python -m unittest -v test_alerter.Inputs to check sorting and validation.
Use the exact usage.csv header, ISO calendar dates, positive capacity,
used GB between zero and capacity, and inode percentages from 0 to 100.
Duplicate host/date pairs are errors. The loader groups and sorts rows in memory.

Use rules.json as a template. IDs are unique nonempty strings. Hosts match
case-sensitively. Thresholds are nonnegative, percentages are capped at 100,
and window lengths are positive integers. An absent host generates no events.

## Phase 2 - Rules

Run python -m unittest -v test_alerter.Engine for boundary and recovery tests.
Each rule scans its host independently. Fraction arithmetic preserves exact
decimal thresholds. Missing days are never filled in.

- Utilization may fire on the first reading. Only a reading strictly below
  threshold minus hysteresis rearms it, even across gaps.
- Growth counts consecutive qualifying calendar-day increases. Two increases
  require three readings. A shortfall or gap restarts the count.
- Forecasting needs N consecutive daily changes (N+1 readings). The changes
  sum to today's usage minus usage N days ago. Divide that sum by N for
  average growth. Nonpositive growth, a gap, or a forecast above the limit
  resets the alert. The code cross-multiplies to compare without rounding.
- Inode divergence requires an observed crossing from below yesterday to
  at or above the limit today. An initially high gap produces no event.

## Phase 3 - CLI

Run python -m unittest -v test_alerter.CLI for subprocess checks of exact
output, silence, malformed JSON, independent rules and same-day ordering.
Events sort by date, then numeric IDs by value, then other IDs alphabetically.
Equal numeric values use the original ID string as a tie-breaker.

The mock CSV extends the four supplied rows and deliberately mixes dates.
Check the expected alerts by hand against test_example.

| September 2026 | Rule | Calculation |
| --- | --- | --- |
| 3 | 1 | 865 / 1000 = 86.5% |
| 5 | 2 | 250 to 290 to 330 GB gives two 40 GB increases. The third on September 6 stays silent. |
| 6 | 3 | September 5 gives 150 / 27.5 = 5.45 days rounded. September 6 gives 100 / 27.5 = 3.64 days rounded. |
| 8 | 4 | Disk stays at 70%. Inodes rise from 94% to 95%, moving the gap from 24 to 25 percentage points. |

## Edge cases covered by automated tests

Run `python -m unittest -v` to check these cases in [test_alerter.py](test_alerter.py).

| Edge case | Expected behavior | Test |
| --- | --- | --- |
| Dates out of order across hosts | Sort each host's readings independently before evaluating rules. | `test_fixtures`, `test_example` |
| Duplicate host and date, impossible date, blank host or missing column | Reject the input and report the CSV line number. | `test_bad_csv` |
| Zero capacity, negative usage, usage above capacity, NaN or inode usage above 100% | Reject the reading before calculating percentages. | `test_bad_csv` |
| Duplicate rule ID, unknown type, missing field, negative threshold or invalid streak length | Reject the configuration. A Boolean cannot serve as a day count. | `test_bad_rules` |
| First reading at 85% with 3 percentage points of hysteresis | Fire at 85%. Neither 82% nor a missing day rearms the rule. A drop to 81.99% allows another alert at 85%. | `test_hysteresis` |
| Growth continues beyond the required streak | Fire once when the streak reaches the target. A shortfall or missing day breaks the streak. | `test_growth` |
| Usage rises from 0.1 to 0.3 GB | The increase meets a 0.2 GB threshold exactly. | `test_decimal_growth` |
| Forecast equals the limit | Fire once if average growth is positive. A later crossing can fire again after recovery. | `test_forecast` |
| Flat or declining usage | Suppress the forecast even if the disk is full and growth is zero. | `test_forecast` |
| Insufficient history at startup or after a gap | Wait for a complete window. A two-day lookback needs three consecutive readings. | `test_forecast_gap` |
| Inode gap starts high or is high after a missing day | Wait for an observed crossing. A rise from 24.9 to 25 percentage points qualifies at a limit of 25. Staying above it produces no repeat. | `test_inode` |
| Empty rules or no matching host | Print nothing and exit with code 0. | `test_custom_rules` |
| Multiple rules fire for one host on the same day | Print each alert independently, with IDs ordered as `2`, `10`, then `a`. | `test_custom_rules` |
| Malformed JSON | Write an error to stderr, leave stdout empty and exit with code 2. | `test_custom_rules` |

## Project prompt

1. **Working directory**
   Use `E:\Projects\CLI Based disk alerter`.

2. **Objective**
   Build a small command-line tool that reads historical daily disk and inode
   snapshots across production servers, evaluates configurable capacity rules,
   and reports which alerts fired on each day.

3. **Mock snapshots**
   Create `usage.csv` with one row per host per day. Dates may be out of order.

   ```csv
   date,host,used_gb,total_gb,inode_pct
   2026-09-01,db-prod-01,740,1000,62.0
   2026-09-01,app-node-02,310,500,78.5
   2026-09-02,db-prod-01,790,1000,64.0
   2026-09-03,db-prod-01,865,1000,66.5
   ```

4. **Rule configuration**
   Create `rules.json` as a JSON array that can contain any number of rules.

   ```json
   [
     {"id": "1", "host": "db-prod-01", "type": "utilization_pct", "threshold_pct": 85, "hysteresis_pct": 3},
     {"id": "2", "host": "app-node-02", "type": "daily_growth_gb", "min_delta_gb": 40, "streak_days": 2},
     {"id": "3", "host": "db-prod-01", "type": "days_to_full", "lookback_days": 4, "max_days_left": 5},
     {"id": "4", "host": "app-node-02", "type": "inode_divergence", "min_gap_pct": 25}
   ]
   ```

5. **Alert conditions**
   - **Utilization** fires when `(used_gb / total_gb) * 100 >= threshold_pct`.
     It can fire again only after utilization drops strictly below
     `threshold_pct - hysteresis_pct`.
   - **Daily growth** fires when the daily increase in `used_gb` reaches or
     exceeds `min_delta_gb` for `streak_days` consecutive days. Fire once
     when the streak first reaches that length.
   - **Days to full** uses average daily GB growth over the last
     `lookback_days` transitions. Fire on the first day growth is positive
     and `remaining_gb / avg_daily_growth <= max_days_left`.
   - **Inode divergence** fires when `inode_pct - disk_util_pct >= min_gap_pct`
     and the gap was below the threshold on the previous day.

6. **Expected output**
   Print one line per alert, ordered by date and then rule ID. Skip days
   with no alerts. The example below uses additional mock snapshots beyond
   the four rows shown above.

   ```text
   2026-09-03  1  db-prod-01   utilization_pct >= 85%
   2026-09-05  2  app-node-02  daily_growth_gb >= 40GB (2d)
   2026-09-06  3  db-prod-01   days_to_full <= 5d (4d)
   2026-09-08  4  app-node-02  inode_divergence >= 25%
   ```

7. **Scope**
   Evaluate historical data supplied by the company. A frontend, REST API,
   database, live monitoring system and notification service are out of scope.

8. **Development and testing**
   Divide the project into phases. Complete and test each phase, including
   edge cases, before moving to the next.
