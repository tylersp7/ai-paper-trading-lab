import unittest, copy, math
from pathlib import Path

import evaluate as e
import showcase


class Metrics(unittest.TestCase):
    def setUp(self):
        self.rows = e.fixture()

    def test_empty(self):
        self.assertEqual(e.score([])["weekly"], [])
        self.assertIn("No observations", e.markdown([], "EMPTY"))

    def test_tamper(self):
        for bad in [self.rows[:1] * 2, self.rows[::-1]]:
            with self.assertRaises(ValueError):
                e.score(bad)
        for field in ["nav", "exposure", "index", "weight", "traded"]:
            corrupt = copy.deepcopy(self.rows)
            corrupt[1]["arms"]["online"][field] += 0.2
            with self.assertRaises(ValueError):
                e.score(corrupt)

    def test_first_and_flat(self):
        r = e.simulate([("2026-01-08", 100, 0), ("2026-01-09", 100, 100)])
        self.assertAlmostEqual(r[0]["arms"]["passive"]["units"], 10 / 1.001)
        for w in e.score(r)["daily"]:
            if w["day"] == "2026-01-09":
                self.assertAlmostEqual(w["net"], 0)

    def test_weeks_and_attribution(self):
        z = e.score(self.rows)
        self.assertEqual(len(z["daily"]), len(self.rows) * 8)
        for d in z["daily"]:
            self.assertAlmostEqual(d["vs_fixed"], d["allocation"] + d["fee_gap"])
        for arm, a in self.rows[-1]["arms"].items():
            w = [t for t in z["weekly"] if t["arm"] == arm]
            self.assertAlmostEqual(math.prod(1 + t["net"] for t in w), a["index"])
            self.assertAlmostEqual(sum(t["gain"] for t in w), a["gain"])
            self.assertEqual(w[0]["week_status"], "partial")

    def test_prediction_clock(self):
        r = self.rows
        z = e.score(r)
        self.assertEqual(len(z["forecasts"]), len(r) - 10)
        self.assertEqual(sum(t["outcome"] is None for t in z["forecasts"]), 2)
        for i, t in enumerate(z["forecasts"][:-2], 10):
            self.assertEqual(t["resolution"], r[i + 2]["day"])
            self.assertAlmostEqual(
                t["error"],
                (r[i]["prob"] - (r[i + 2]["close"] > r[i + 1]["close"])) ** 2,
            )
        self.assertEqual(sum(t["n"] for t in z["calibration"]), len(r) - 12)

    def test_no_future(self):
        short = e.simulate(e.BARS[:14])
        self.assertEqual(short, self.rows[:14])

    def test_costs(self):
        self.assertLess(
            e.simulate(e.BARS, 25)[-1]["arms"]["fixed"]["nav"],
            e.simulate(e.BARS, 0)[-1]["arms"]["fixed"]["nav"],
        )

    def test_ordering(self):
        for week in set(w["week"] for w in e.score(self.rows)["weekly"]):
            group = [w for w in e.score(self.rows)["weekly"] if w["week"] == week]
            self.assertEqual(
                [w["risk_score"] for w in group],
                sorted([w["risk_score"] for w in group], reverse=True),
            )

    def test_reordered_records(self):
        # JSON objects can arrive in different orders, even within one week.
        changed = copy.deepcopy(self.rows)
        for i, row in enumerate(changed):
            names = sorted(row["arms"], reverse=bool(i % 2))
            row["arms"] = {key: row["arms"][key] for key in names}
        result = e.score(changed)
        for w in result["weekly"]:
            records = [r["arms"][w["arm"]] for r in changed
                       if e.week(r["day"]) == w["week"]]
            self.assertAlmostEqual(w["fees"], sum(a["fee"] for a in records))
        self.assertEqual(result, e.score(self.rows))
        self.assertEqual(e.markdown(changed, "Demo"), e.markdown(self.rows, "Demo"))
        del changed[1]["arms"]["online"]
        with self.assertRaises(ValueError):
            e.score(changed)

    def test_forecast_example(self):
        result = e.score(self.rows)
        call = next(f for f in result["forecasts"] if f["decision"] == "2026-02-20")
        self.assertEqual((call["entry"], call["resolution"]), ("2026-02-23", "2026-02-24"))
        self.assertAlmostEqual(call["probability_up"], 8 / 14)
        self.assertAlmostEqual(call["error"], (8 / 14) ** 2)
        day = next(d for d in result["daily"]
                   if d["day"] == call["resolution"] and d["arm"] == "online")
        self.assertAlmostEqual(day["allocation"], (1 - 2/3) * (101 / 104 - 1))

    def test_published_comparison(self):
        root = Path(__file__).resolve().parent
        self.assertEqual((root / "comparison.svg").read_text(), showcase.comparison())
        readme = (root / "README.md").read_text()
        cases = list(showcase.cost_rows())
        self.assertEqual([bp for bp, *_ in cases], [0, 10, 25])
        for bp, a, b, gap in cases:
            reference = e.simulate(e.BARS, bp)[-1]
            self.assertEqual(reference["paid"], 1100)
            self.assertEqual(a, reference["arms"]["online"])
            self.assertEqual(b, reference["arms"]["fixed"])
            self.assertAlmostEqual(gap, a["gain"] - b["gain"])
            self.assertLess(gap, 0)
            for account in (a, b):
                self.assertAlmostEqual(account["cost"], account["turnover"] * bp / 10000)
            row = (f"| {bp} bp | ${a['nav']:,.2f} | ${a['cost']:.2f} "
                   f"| ${b['nav']:,.2f} | ${b['cost']:.2f} | −${abs(gap):.2f} |")
            self.assertIn(row, readme.splitlines())
