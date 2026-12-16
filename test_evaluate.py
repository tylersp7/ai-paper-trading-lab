import unittest, copy, math
import evaluate as e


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
