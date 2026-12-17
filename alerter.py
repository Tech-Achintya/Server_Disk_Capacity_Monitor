import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction


@dataclass(frozen=True)
class Snapshot:
    day: date
    used: Fraction
    total: Fraction
    inode: Fraction

    @property
    def utilization(self):
        return 100 * Fraction(self.used, self.total)


def read_usage(stream):
    reader = csv.reader(stream, strict=True)
    columns = ["date", "host", "used_gb", "total_gb", "inode_pct"]
    if next(reader, None) != columns:
        raise ValueError("Expected CSV header " + ",".join(columns))
    hosts = defaultdict(list)
    seen = set()
    for row in reader:
        if not row:
            continue
        try:
            raw, host, *numbers = map(str.strip, row)
            day = date.fromisoformat(raw)
            if day.isoformat() != raw or not host:
                raise ValueError("Expected YYYY-MM-DD and a host")
            used, total, inode = (Fraction(Decimal(n)) for n in numbers)
            if not (0 <= used <= total and total > 0 and 0 <= inode <= 100):
                raise ValueError("Invalid usage, capacity or inode percentage")
            if (host, day) in seen:
                raise ValueError(f"Duplicate snapshot for {host} on {day}")
            seen.add((host, day))
            hosts[host].append(Snapshot(day, used, total, inode))
        except (ValueError, InvalidOperation, OverflowError) as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    for rows in hosts.values():
        rows.sort(key=lambda row: row.day)
    return hosts


FIELDS = {
    "utilization_pct": ("threshold_pct", "hysteresis_pct"),
    "daily_growth_gb": ("min_delta_gb", "streak_days"),
    "days_to_full": ("lookback_days", "max_days_left"),
    "inode_divergence": ("min_gap_pct",),
}


def read_rules(stream):
    rules = json.load(stream, parse_float=Decimal)
    if not isinstance(rules, list):
        raise ValueError("Expected a JSON array of rules")
    seen = set()
    for index, rule in enumerate(rules, 1):
        if not isinstance(rule, dict):
            raise ValueError(f"Rule {index} must be an object")
        for key in ("id", "host", "type"):
            value = rule.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Rule {index}: invalid {key}")
            rule[key] = value.strip()
        rid = rule["id"]
        if rid in seen:
            raise ValueError(f"Duplicate rule id {rid}")
        seen.add(rid)
        if rule["type"] not in FIELDS:
            raise ValueError(f"Rule {rid}: unknown type {rule['type']}")
        for key in FIELDS[rule["type"]]:
            value = rule.get(key)
            if key in ("streak_days", "lookback_days"):
                valid = type(value) is int and value > 0
            else:
                valid = type(value) in (int, Decimal) and value >= 0
                if key.endswith("_pct"):
                    valid = valid and value <= 100
            if not valid:
                raise ValueError(f"Rule {rid}: missing or invalid {key}")
    return rules


def firing_days(rows, rule):
    kind = rule["type"]
    active = False
    streak = 0
    start = 0
    for i, row in enumerate(rows):
        adjacent = i > 0 and (row.day - rows[i - 1].day).days == 1
        if not adjacent:
            start = i
            streak = 0
            if kind != "utilization_pct":
                active = False

        if kind == "utilization_pct":
            threshold = Fraction(rule["threshold_pct"])
            if active:
                active = row.utilization >= threshold - Fraction(rule["hysteresis_pct"])
                continue
            matches = row.utilization >= threshold
        elif kind == "daily_growth_gb":
            if adjacent and row.used - rows[i - 1].used >= rule["min_delta_gb"]:
                streak += 1
            else:
                streak = 0
            matches = streak >= rule["streak_days"]
        elif kind == "days_to_full":
            n = rule["lookback_days"]
            if i - start < n:
                continue
            # Daily deltas telescope. Cross-multiply to avoid rounded forecasts.
            growth = row.used - rows[i - n].used
            matches = growth > 0 and (row.total - row.used) * n <= growth * Fraction(rule["max_days_left"])
        elif kind == "inode_divergence":
            matches = row.inode - row.utilization >= rule["min_gap_pct"]
            if not adjacent:
                active = matches
        else:
            raise ValueError(f"Unknown rule type {kind}")

        if matches and not active:
            yield row.day
        active = matches


MESSAGES = {
    "utilization_pct": ">= {threshold_pct}%",
    "daily_growth_gb": ">= {min_delta_gb}GB ({streak_days}d)",
    "days_to_full": "<= {max_days_left}d ({lookback_days}d)",
    "inode_divergence": ">= {min_gap_pct}%",
}


def alert_lines(hosts, rules):
    events = []
    for rule in rules:
        rid, host, kind = rule["id"], rule["host"], rule["type"]
        order = (0, int(rid), rid) if rid.isdecimal() else (1, 0, rid)
        message = MESSAGES[kind].format(**rule)
        for day in firing_days(hosts.get(host, []), rule):
            events.append((day, order, f"{day}  {rid}  {host}  {kind} {message}"))
    for _, _, line in sorted(events):
        yield line


def main():
    parser = argparse.ArgumentParser(description="Replay daily disk and inode alerts.")
    parser.add_argument("usage", nargs="?", default="usage.csv")
    parser.add_argument("rules", nargs="?", default="rules.json")
    args = parser.parse_args()
    try:
        with open(args.usage, encoding="utf-8-sig", newline="") as stream:
            hosts = read_usage(stream)
        with open(args.rules, encoding="utf-8-sig") as stream:
            rules = read_rules(stream)
        for line in alert_lines(hosts, rules):
            print(line)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
