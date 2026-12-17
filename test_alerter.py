import subprocess
import sys
import tempfile
import json
import unittest
from io import StringIO
from pathlib import Path

import alerter as a

ROOT = Path(__file__).resolve().parent
HEADER = "date,host,used_gb,total_gb,inode_pct\n"


class Inputs(unittest.TestCase):
    def test_fixtures(self):
        with (ROOT / "usage.csv").open() as stream:
            hosts = a.read_usage(stream)
        self.assertEqual([s.day.day for s in hosts["db-prod-01"]], list(range(1, 7)))
        self.assertEqual(len(hosts["app-node-02"]), 8)
        with (ROOT / "rules.json").open() as stream:
            self.assertEqual(len(a.read_rules(stream)), 4)

    def test_bad_csv(self):
        for row in ["bad,a,1,2,3", "2026-02-30,a,1,2,3", "2026-01-01,,1,2,3",
                    "2026-01-01,a,1,2,3\n2026-01-01,a,1,2,3"] + [
                        "2026-01-01,a," + s for s in
                        ["0,0,0", "2,1,1", "-1,2,3", "1,2,101", "NaN,2,1", "1,2"]]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "CSV line"):
                a.read_usage(StringIO(HEADER + row))

    def test_bad_rules(self):
        r = dict(id="1", host="a", type="daily_growth_gb", min_delta_gb=1, streak_days=2)
        for data in [{}, [r, r], [{}], [dict(r, type="unknown")], [dict(r, streak_days=0)],
                     [dict(r, streak_days=True)], [dict(r, min_delta_gb=-1)], [dict(r, type="days_to_full")]]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                a.read_rules(StringIO(json.dumps(data)))


def days(values, kind, **params):
    data = HEADER
    for day, value in enumerate(values, 1):
        if value is not None:
            used, inode = value if isinstance(value, tuple) else (value, 0)
            data += f"2026-01-{day:02},h,{used},100,{inode}\n"
    rows = a.read_usage(StringIO(data))["h"]
    rule = a.read_rules(StringIO(json.dumps([dict(id="1", host="h", type=kind, **params)])))[0]
    return [day.day for day in a.firing_days(rows, rule)]


class Engine(unittest.TestCase):
    def test_hysteresis(self):
        self.assertEqual(days([85, 82, 90, None, 90, 81.99, 85], "utilization_pct",
                              threshold_pct=85, hysteresis_pct=3), [1, 7])

    def test_growth(self):
        self.assertEqual(days([0, 10, 20, 30, 29, 39, 49, None, 69, 79, 89],
                              "daily_growth_gb", min_delta_gb=10, streak_days=2), [3, 7, 11])

    def test_decimal_growth(self):
        self.assertEqual(days([0.1, 0.3, 0.5], "daily_growth_gb",
                              min_delta_gb=0.2, streak_days=1), [2])

    def test_forecast(self):
        params = dict(lookback_days=2, max_days_left=2)
        self.assertEqual(days([60, 90, 80, 95, 80, 79, 90], "days_to_full", **params), [3, 7])
        self.assertEqual(days([100, 100, 100, 90, None, 100, 100], "days_to_full", **params), [])

    def test_forecast_gap(self):
        self.assertEqual(days([70, 80, 90, None, 70, 80, 90], "days_to_full",
                              lookback_days=2, max_days_left=1), [3, 7])

    def test_inode(self):
        self.assertEqual(days([(50, 75), (50, 76), (50, 74.9), (50, 75), (50, 80),
                               (50, 70), None, (50, 90), (50, 70), (50, 75)],
                              "inode_divergence", min_gap_pct=25), [4, 10])


class CLI(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-B", "alerter.py", *args], cwd=ROOT,
                              capture_output=True, text=True)

    def test_example(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, """2026-09-03  1  db-prod-01  utilization_pct >= 85%
2026-09-05  2  app-node-02  daily_growth_gb >= 40GB (2d)
2026-09-06  3  db-prod-01  days_to_full <= 5d (4d)
2026-09-08  4  app-node-02  inode_divergence >= 25%
""")

    def test_custom_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "custom.json"
            rule = dict(host="db-prod-01", type="utilization_pct", threshold_pct=85, hysteresis_pct=0)
            for config in [[], [dict(rule, id="1", host="absent")]]:
                path.write_text(json.dumps(config))
                result = self.invoke("usage.csv", path)
                self.assertEqual((result.returncode, result.stdout), (0, ""))
            path.write_text(json.dumps([dict(rule, id=k) for k in ["10", "2", "a"]]))
            result = self.invoke("usage.csv", path)
            self.assertEqual([line.split()[1] for line in result.stdout.splitlines()],
                             ["2", "10", "a"] * 2)
            path.write_text("[")
            result = self.invoke("usage.csv", path)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("error", result.stderr)
