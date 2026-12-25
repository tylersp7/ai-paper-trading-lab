"""Red-first tests for the research hygiene bundle (hygiene.py).

Each probe is a test of the harness, not of any market. A probe must pass on
the real simulator AND fail on a deliberately broken copy (a mutant), so a
silent pass cannot be an empty check.
"""

import json
import math
import tempfile
import unittest
from pathlib import Path

import evaluate as e
import hygiene as h

ROOT = Path(__file__).resolve().parent


# ---- mutants: broken copies of the harness, each must be caught -------------


def peeking_simulator(bars, bp=10, overhead=0):
    """Look-ahead mutant: the trend rule holds whatever tomorrow's close rewards."""
    closes = [b[1] for b in bars]
    real = e.propose

    def peek(prices, returns):
        targets, why, prob = real(prices, returns)
        i = len(prices) - 1
        if i + 1 < len(closes):
            targets["trend"] = 1.0 if closes[i + 1] > closes[i] else 0.0
        return targets, why, prob

    e.propose = peek
    try:
        return e.simulate(bars, bp, overhead)
    finally:
        e.propose = real


def free_trading_simulator(bars, bp=10, overhead=0):
    """Cost-omission mutant: ignores the fee argument."""
    return e.simulate(bars, 0, overhead)


def leaky_labels(prices):
    """Leakage mutant: also trains on the forecast still waiting for its outcome."""
    return e.learner_labels(prices) + [(len(prices) - 2, prices[-1] > prices[-2])]


class LookAheadProbe(unittest.TestCase):
    def test_real_simulator_passes(self):
        self.assertEqual(h.probe_lookahead(e.simulate, e.BARS), [])

    def test_peeking_mutant_is_caught(self):
        found = h.probe_lookahead(peeking_simulator, e.BARS)
        self.assertTrue(found, "probe missed a simulator that reads tomorrow")

    def test_probe_changes_only_the_future(self):
        # The perturbation must leave every bar up to the cut untouched.
        cut = 12
        changed = h.perturb_future(e.BARS, cut)
        self.assertEqual(changed[: cut + 1], list(e.BARS[: cut + 1]))
        self.assertNotEqual(changed[cut + 1 :], list(e.BARS[cut + 1 :]))


class LeakageProbe(unittest.TestCase):
    def test_real_learner_uses_only_resolved_labels(self):
        self.assertEqual(h.probe_label_leakage(e.learner_labels, e.BARS), [])

    def test_labels_match_the_published_forecast(self):
        # Refactor guard: the 2026-02-20 forecast must still be 8/14.
        i = [b[0] for b in e.BARS].index("2026-02-20")
        prices = [b[1] for b in e.BARS[: i + 1]]
        labels = e.learner_labels(prices)
        sign = prices[-1] > prices[-4]
        self.assertEqual(len(labels), 4)
        self.assertAlmostEqual((5 + sum(y for _, y in labels)) / (10 + len(labels)), 8 / 14)
        self.assertFalse(sign)

    def test_leaky_mutant_is_caught(self):
        self.assertTrue(h.probe_label_leakage(leaky_labels, e.BARS))


class CostOmissionProbe(unittest.TestCase):
    def test_real_simulator_charges_costs(self):
        self.assertEqual(h.probe_cost_omission(e.simulate, e.BARS), [])

    def test_free_trading_mutant_is_caught(self):
        self.assertTrue(h.probe_cost_omission(free_trading_simulator, e.BARS))

    def test_cash_is_unaffected_by_fees(self):
        lo = e.simulate(e.BARS, 0)[-1]["arms"]["cash"]["nav"]
        hi = e.simulate(e.BARS, 25)[-1]["arms"]["cash"]["nav"]
        self.assertEqual(lo, hi)


class FirstPeriodLossPeak(unittest.TestCase):
    def test_first_drop_is_the_max_drawdown(self):
        rows = e.simulate([("2026-01-08", 100, 0), ("2026-01-09", 90, 0)], 0)
        a = rows[-1]["arms"]["passive"]
        self.assertAlmostEqual(a["maxdd"], 0.10)
        self.assertAlmostEqual(a["maxdd"], -a["twr"])

    def test_probe_passes_real_and_fails_mutant(self):
        self.assertEqual(h.probe_first_period_peak(e.simulate), [])
        self.assertTrue(h.probe_first_period_peak(h.mutant_peak_after_first_bar))

    def test_fee_on_first_bar_counts_as_loss(self):
        rows = e.simulate([("2026-01-08", 100, 0), ("2026-01-09", 100, 0)], 25)
        a = rows[-1]["arms"]["passive"]
        self.assertGreater(a["maxdd"], 0)
        self.assertAlmostEqual(a["maxdd"], -a["twr"])


class BlockBootstrap(unittest.TestCase):
    def test_constant_series_has_zero_width(self):
        lo, hi = h.block_bootstrap_ci([0.01] * 20, block=4, n_boot=200, seed=1)
        self.assertAlmostEqual(lo, 0.01)
        self.assertAlmostEqual(hi, 0.01)

    def test_seeded_and_ordered(self):
        xs = [0.01, -0.02, 0.03, -0.01, 0.0, 0.02, -0.03, 0.01, 0.0, 0.02]
        a = h.block_bootstrap_ci(xs, block=3, n_boot=300, seed=7)
        b = h.block_bootstrap_ci(xs, block=3, n_boot=300, seed=7)
        self.assertEqual(a, b)
        self.assertLessEqual(a[0], a[1])
        self.assertLess(a[0], sum(xs) / len(xs))
        self.assertGreater(a[1], sum(xs) / len(xs))

    def test_blocks_keep_runs_together(self):
        # With block == len(series) every resample is a rotation of the series,
        # so the mean can never move.
        xs = [0.05, -0.04, 0.02, 0.01, -0.03]
        lo, hi = h.block_bootstrap_ci(xs, block=len(xs), n_boot=100, seed=3)
        self.assertAlmostEqual(lo, sum(xs) / 5)
        self.assertAlmostEqual(hi, sum(xs) / 5)

    def test_bad_inputs_are_unknown_not_zero(self):
        self.assertIsNone(h.block_bootstrap_ci([], block=2))
        self.assertIsNone(h.block_bootstrap_ci([0.1, 0.2], block=5))
        with self.assertRaises(ValueError):
            h.block_bootstrap_ci([0.1, 0.2, 0.3], block=0)

    def test_fixture_interval_brackets_its_mean(self):
        z = h.fixture_interval()
        self.assertEqual(z["n"], len(e.BARS))
        self.assertLess(z["low"], z["mean"])
        self.assertGreater(z["high"], z["mean"])
        self.assertLess(z["high"], 0.05)  # a plausible daily scale, not a unit error


class BreakEven(unittest.TestCase):
    def test_arithmetic(self):
        # $10 of gross edge over $1,000 of extra trading = 100 bp.
        self.assertAlmostEqual(h.break_even_bp(10.0, 1000.0), 100.0)

    def test_no_edge_means_no_break_even(self):
        self.assertIsNone(h.break_even_bp(-64.73, 1865.0))
        self.assertIsNone(h.break_even_bp(0.0, 1865.0))

    def test_no_extra_trading_means_unbounded(self):
        self.assertEqual(h.break_even_bp(5.0, 0.0), math.inf)
        self.assertEqual(h.break_even_bp(5.0, -10.0), math.inf)

    def test_fixture_learner_never_breaks_even(self):
        row = h.fixture_break_even("online")
        self.assertAlmostEqual(row["gross_excess"], -64.73, places=2)
        self.assertIsNone(row["break_even_bp"])
        for r in h.fixture_break_evens():
            self.assertIn(r["arm"], e.NAMES)


class BrierSplit(unittest.TestCase):
    def forecasts(self):
        return [
            dict(probability_up=p, outcome=y, confidence=max(p, 1 - p))
            for p, y in [(0.6, 1), (0.6, 0), (0.6, 1), (0.4, 0), (0.4, 1), (0.9, 1)]
        ]

    def test_hand_computed_values(self):
        z = h.brier_report(self.forecasts())
        # (0.4^2 + 0.6^2 + 0.4^2 + 0.4^2 + 0.6^2 + 0.1^2) / 6
        self.assertAlmostEqual(z["brier"], (0.16 + 0.36 + 0.16 + 0.16 + 0.36 + 0.01) / 6)
        self.assertEqual(z["n"], 6)
        self.assertAlmostEqual(z["base_rate"], 4 / 6)
        self.assertAlmostEqual(z["uncertainty"], (4 / 6) * (2 / 6))

    def test_murphy_identity(self):
        z = h.brier_report(self.forecasts())
        self.assertAlmostEqual(z["brier"], z["reliability"] - z["resolution"] + z["uncertainty"])

    def test_identity_on_the_fixture(self):
        z = h.brier_report(e.score(e.fixture())["forecasts"])
        self.assertAlmostEqual(z["brier"], z["reliability"] - z["resolution"] + z["uncertainty"])
        self.assertEqual(z["n"], 18)
        self.assertAlmostEqual(z["brier"], 0.26962, places=5)

    def test_split_by_confidence_band(self):
        z = h.brier_report(self.forecasts())
        names = [b["band"] for b in z["bands"]]
        self.assertEqual(names, [b["band"] for b in e.score(e.fixture())["calibration"]])
        self.assertEqual(sum(b["n"] for b in z["bands"]), z["n"])
        high = [b for b in z["bands"] if b["band"] == "65% or more"][0]
        self.assertEqual(high["n"], 1)
        self.assertAlmostEqual(high["brier"], 0.01)

    def test_unresolved_and_empty(self):
        rows = self.forecasts() + [dict(probability_up=0.7, outcome=None, confidence=0.7)]
        self.assertEqual(h.brier_report(rows)["n"], 6)
        z = h.brier_report([])
        self.assertEqual(z["n"], 0)
        self.assertIsNone(z["brier"])  # unknown, not zero

    def test_skill_against_neutral_forecast(self):
        z = h.brier_report([dict(probability_up=0.5, outcome=1, confidence=0.5)] * 4)
        self.assertAlmostEqual(z["skill"], 0.0)


class TrialLedger(unittest.TestCase):
    def test_every_rule_and_cost_case_is_recorded(self):
        trials = h.fixture_trials()
        seen = {(t["arm"], t["cost_bp"]) for t in trials}
        self.assertEqual(seen, {(n, bp) for n in e.NAMES for bp in (0, 10, 25)})
        self.assertEqual(len({t["trial"] for t in trials}), len(trials))

    def test_committed_ledger_matches_the_code(self):
        committed = [json.loads(l) for l in (ROOT / "trials.jsonl").read_text().splitlines() if l]
        self.assertEqual(committed[: len(h.fixture_trials())], h.fixture_trials())

    def test_parameters_are_recorded(self):
        p = h.PARAMETERS
        for key in ("base_weight", "trend_lookback", "vol_target", "warmup",
                    "learner_prior", "up_threshold", "down_threshold", "label_lookback"):
            self.assertIn(key, p)

    def test_append_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            first = h.record_trial(path, arm="online", cost_bp=10, note="a", outcome="kept")
            before = path.read_text()
            second = h.record_trial(path, arm="online", cost_bp=10, note="b", outcome="abandoned")
            self.assertEqual(path.read_text()[: len(before)], before)
            self.assertEqual((first["trial"], second["trial"]), (1, 2))
            with self.assertRaises(ValueError):
                h.record_trial(path, arm="online", cost_bp=10, note="", outcome="kept", trial=1)

    def test_abandoned_trials_count(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            for outcome in ("kept", "abandoned", "abandoned"):
                h.record_trial(path, arm="trend", cost_bp=0, note="x", outcome=outcome)
            self.assertEqual(h.trial_count(path), 3)

    def test_a_winner_claim_must_carry_the_trial_count(self):
        text = h.winner_claim("online", 24)
        self.assertIn("1 of 24", text)
        self.assertIn("not evidence", text)
        with self.assertRaises(ValueError):
            h.winner_claim("online", 0)

    def ledger_with_extras(self, d):
        path = Path(d) / "t.jsonl"
        path.write_text((ROOT / "trials.jsonl").read_text())
        h.record_trial(path, arm="online-v2", cost_bp=10, note="lower turnover", outcome="kept",
                       metric="final_gain_usd", value=999.0)
        h.record_trial(path, arm="online-v3", cost_bp=10, note="tried, dropped", outcome="abandoned")
        return path

    def test_report_counts_and_ranks_from_the_ledger_not_the_original_grid(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.ledger_with_extras(d)
            out = h.report(path)
            n = h.trial_count()  # the committed ledger holds more than the fixture grid
            self.assertIn(f"{n + 2} trials recorded", out)
            self.assertIn(f"1 of {n + 2} trials", out)
            self.assertNotIn(f"1 of {n} trials", out)
            self.assertIn("online-v2", out)  # the appended winner, not the original grid's
            self.assertIn("1 abandoned", out)

    def test_abandoned_trials_cannot_win_and_still_count(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.jsonl"
            h.record_trial(path, arm="a", cost_bp=0, note="", outcome="kept",
                           metric="final_gain_usd", value=1.0)
            h.record_trial(path, arm="b", cost_bp=0, note="", outcome="abandoned",
                           metric="final_gain_usd", value=50.0)
            out = h.report(path)
            self.assertIn("1 of 2 trials", out)
            self.assertIn("'a'", out)

    def test_missing_ledger_means_no_winner_claim(self):
        with tempfile.TemporaryDirectory() as d:
            out = h.report(Path(d) / "none.jsonl")
            self.assertIn("No trials recorded", out)
            self.assertNotIn("Best result", out)

    def test_report_lists_the_count(self):
        out = h.report()
        self.assertIn(f"{h.trial_count()} trials", out)
        self.assertIn("Simulation only", out)


class Docs(unittest.TestCase):
    def test_docs_exist_and_agree_with_the_code(self):
        import forward
        plan = (ROOT / "docs" / "RESEARCH-PLAN.md").read_text()
        personal = (ROOT / "docs" / "PERSONAL-USE.md").read_text()
        readme = (ROOT / "README.md").read_text()
        self.assertIn(str(forward.MIN_RESOLVED), plan)
        self.assertIn(f"0 of {forward.MIN_RESOLVED}", personal)
        self.assertIn("not investment advice", personal)
        self.assertIn("makes no recommendation to trade", personal)
        self.assertIn("docs/PERSONAL-USE.md", readme)
        self.assertIn("docs/RESEARCH-PLAN.md", readme)

    def test_no_network_or_broker_imports(self):
        for name in ("evaluate.py", "hygiene.py", "forward.py", "showcase.py"):
            text = (ROOT / name).read_text()
            for banned in ("import socket", "import urllib", "import http", "import requests",
                           "import subprocess", "import sched", "import threading"):
                self.assertNotIn(banned, text, f"{name}: {banned}")


class Report(unittest.TestCase):
    def test_report_is_stable_and_has_every_section(self):
        out = h.report()
        self.assertEqual(out, h.report())
        for heading in ("Trial ledger", "Probes", "Interval", "Break-even", "Brier", "Peak"):
            self.assertIn(heading, out)

    def test_no_investment_language(self):
        out = h.report().lower()
        for word in ("you should buy", "recommend buying", "guaranteed"):
            self.assertNotIn(word, out)


if __name__ == "__main__":
    unittest.main()
