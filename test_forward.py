"""Red-first tests for the hand-run forward forecast log (forward.py)."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import evaluate as e
import forward as f

ROOT = Path(__file__).resolve().parent


def at(day, hour=12):
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour, tzinfo=timezone.utc)


class LogCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "log.jsonl"

    def tearDown(self):
        self.dir.cleanup()

    def predict(self, p=0.6, now="2026-12-21", resolves="2026-12-22", **kw):
        args = dict(series="demo series", prior_close=100.0, as_of="2026-12-21",
                    resolves_on=resolves, p_up=p, forecaster="online", now=at(now))
        args.update(kw)
        return f.predict(self.path, **args)


class Predict(LogCase):
    def test_record_is_timestamped_and_hashed(self):
        r = self.predict()
        self.assertEqual(r["id"], 1)
        self.assertEqual(r["logged_at"], "2026-12-21T12:00:00Z")
        self.assertEqual(r["baseline_p"], 0.5)
        self.assertEqual(r["kind"], "forecast")
        self.assertEqual(r["prev_hash"], f.GENESIS)

    def test_cannot_log_a_forecast_that_is_already_resolvable(self):
        for resolves in ("2026-12-21", "2026-12-20"):
            with self.assertRaises(ValueError):
                self.predict(resolves=resolves)
        self.assertFalse(self.path.exists())

    def test_cannot_log_for_a_past_date(self):
        with self.assertRaises(ValueError):
            self.predict(now="2026-12-23", resolves="2026-12-22")

    def test_probability_must_be_inside_zero_one(self):
        for p in (0, 1, -0.1, 1.5, float("nan"), "0.6", True):
            with self.assertRaises(ValueError):
                self.predict(p=p)

    def test_one_first_forecast_per_question_and_forecaster(self):
        self.predict()
        with self.assertRaises(ValueError):
            self.predict(p=0.7)  # revision of the same question: refused
        self.predict(forecaster="constant")  # another forecaster is fine
        self.predict(resolves="2026-12-23")  # another question is fine
        self.assertEqual(len(f.read(self.path)), 3)

    def test_requires_a_forecaster_and_series(self):
        for field in ("forecaster", "series"):
            with self.assertRaises(ValueError):
                self.predict(**{field: " "})


class Resolve(LogCase):
    def test_resolution_is_a_separate_appended_record(self):
        self.predict()
        before = self.path.read_text()
        r = f.resolve(self.path, 1, close=101.0, now=at("2026-12-22", 22))
        self.assertTrue(self.path.read_text().startswith(before))
        self.assertEqual((r["kind"], r["outcome"], r["forecast"]), ("resolution", 1, 1))
        self.assertEqual(r["resolved_at"], "2026-12-22T22:00:00Z")

    def test_flat_close_counts_as_no_increase(self):
        self.predict()
        self.assertEqual(f.resolve(self.path, 1, 100.0, at("2026-12-22", 22))["outcome"], 0)

    def test_cannot_resolve_before_the_resolution_date(self):
        self.predict(resolves="2026-12-23")
        with self.assertRaises(ValueError):
            f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))

    def test_cannot_resolve_twice_or_unknown(self):
        self.predict()
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        with self.assertRaises(ValueError):
            f.resolve(self.path, 1, 99.0, at("2026-12-23"))
        with self.assertRaises(ValueError):
            f.resolve(self.path, 9, 99.0, at("2026-12-23"))

    def test_bad_close_refused(self):
        self.predict()
        for close in (0, -1, float("inf"), float("nan"), "101"):
            with self.assertRaises(ValueError):
                f.resolve(self.path, 1, close, at("2026-12-22", 22))


class Chain(LogCase):
    def test_verify_passes_on_untouched_log(self):
        self.predict()
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        self.assertEqual(f.verify(self.path), [])

    def test_editing_an_earlier_line_is_detected(self):
        self.predict(p=0.6)
        self.predict(p=0.7, resolves="2026-12-23")
        lines = self.path.read_text().splitlines()
        row = json.loads(lines[0])
        row["p_up"] = 0.99
        lines[0] = json.dumps(row, sort_keys=True)
        self.path.write_text("\n".join(lines) + "\n")
        self.assertTrue(f.verify(self.path))

    def test_deleting_a_line_is_detected(self):
        self.predict()
        self.predict(resolves="2026-12-23")
        self.predict(resolves="2026-12-24")
        lines = self.path.read_text().splitlines()
        self.path.write_text(lines[0] + "\n" + lines[2] + "\n")
        self.assertTrue(f.verify(self.path))

    def test_append_refuses_a_broken_chain(self):
        self.predict()
        self.path.write_text(self.path.read_text().replace("0.6", "0.9"))
        with self.assertRaises(ValueError):
            self.predict(resolves="2026-12-23")

    def test_resolution_before_forecast_time_is_detected(self):
        self.predict()
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        rows = f.read(self.path)
        self.assertLess(rows[0]["logged_at"], rows[1]["resolved_at"])


class Score(LogCase):
    def test_scores_only_resolved_forward_rows_against_the_baseline(self):
        self.predict(p=0.8)  # id 1, right
        self.predict(p=0.8, resolves="2026-12-23")  # id 2, wrong
        self.predict(p=0.8, resolves="2026-12-24")  # id 3, unresolved
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        f.resolve(self.path, 2, 99.0, at("2026-12-23", 22))
        z = f.score(self.path)
        self.assertEqual((z["resolved"], z["unresolved"]), (2, 1))
        self.assertAlmostEqual(z["brier"], (0.04 + 0.64) / 2)
        self.assertAlmostEqual(z["baseline_brier"], 0.25)
        self.assertLess(z["skill"], 0)
        self.assertFalse(z["enough"])
        self.assertIn("too few", z["verdict"])

    def test_empty_log_is_unknown_not_zero(self):
        z = f.score(self.path)
        self.assertEqual(z["resolved"], 0)
        self.assertIsNone(z["brier"])
        self.assertIsNone(z["skill"])

    def test_committed_log_exists_and_verifies(self):
        self.assertEqual(f.verify(ROOT / "forward_log.jsonl"), [])

    def test_committed_log_holds_no_demo_rows(self):
        for row in f.read(ROOT / "forward_log.jsonl"):
            self.assertNotEqual(row.get("series"), "fixture demo")


class FixtureRun(LogCase):
    """A full by-hand run on the fixture. Replay, so never evidence."""

    def test_suggest_matches_the_published_forecast(self):
        closes = [b[1] for b in e.BARS]
        i = [b[0] for b in e.BARS].index("2026-02-20")
        self.assertAlmostEqual(f.suggest(closes[: i + 1]), 8 / 14)
        self.assertIsNone(f.suggest(closes[:5]))  # warmup: no forecast

    def test_full_cycle_on_fixture_closes(self):
        closes = [b[1] for b in e.BARS]
        days = [b[0] for b in e.BARS]
        rows = e.score(e.fixture())["forecasts"]
        for k, row in enumerate(rows[:-2][:5]):
            i = days.index(row["decision"])
            p = f.suggest(closes[: i + 1])
            self.assertAlmostEqual(p, row["probability_up"])
            f.predict(self.path, series="fixture demo", prior_close=closes[i],
                      as_of=days[i], reference_date=days[i + 1], resolves_on=days[i + 2],
                      p_up=p, forecaster="online", now=at(days[i], 22), demo=True)
            res = f.resolve(self.path, k + 1, closes[i + 2], at(days[i + 2], 22),
                            reference_close=closes[i + 1])
            self.assertEqual(res["outcome"], row["outcome"])
        z = f.score(self.path, include_demo=True)
        self.assertEqual(z["resolved"], 5)
        self.assertEqual(f.verify(self.path), [])
        # Demo rows never count unless asked.
        self.assertEqual(f.score(self.path)["resolved"], 0)


if __name__ == "__main__":
    unittest.main()
