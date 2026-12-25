import contextlib
import io
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import daily
import forward
import history_test
import reading

N = 40  # stands for 250 in these logs; the second reading is then 80
NAMES = daily.RULES


def pattern(good, bad, length, high=0.7, low=0.3):
    """`good` forecasts that come true, then `bad` that miss, over and over."""
    return ([high] * good + [low] * bad) * (length // (good + bad))


GOOD = [0.95] * N                    # far better than a coin
BAD = [0.02] * N                     # far worse than a coin
MIXED = pattern(14, 6, N)            # a little better than a coin, too noisy to say
EVEN = pattern(10, 10, N)            # its own half is no better than a coin


class Log:
    """A made-up log in the recorder's format. Every price move goes up, so p near 1 is right."""

    def __init__(self, path):
        self.path, self.rows, self.forecasts = Path(path), [], 0

    def add(self, **record):
        record["prev_hash"] = self.rows[-1]["hash"] if self.rows else forward.GENESIS
        record["hash"] = forward._hash(record)
        self.rows.append(record)

    def forecast(self, rule, day, p, series=daily.SERIES, demo=False):
        self.forecasts += 1
        d = date(2020, 1, 1) + timedelta(days=3 * day)
        ref, out = d + timedelta(days=1), d + timedelta(days=2)
        self.add(kind="forecast", id=self.forecasts, logged_at=f"{d}T17:00:00Z", series=series,
                 forecaster=rule, as_of=str(d), prior_close=1.0, reference_date=str(ref),
                 resolves_on=str(out), p_up=p, baseline_p=0.5, demo=demo, note="", question="q")
        return self.forecasts, out

    def resolve(self, made, outcome=1):
        number, out = made
        self.add(kind="resolution", forecast=number, close=1.2 if outcome else 1.0,
                 reference_close=1.1, outcome=outcome, resolved_at=f"{out}T17:00:00Z")

    def save(self):
        self.path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in self.rows))
        assert forward.verify(self.path) == []
        return self.path


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "forward_log.jsonl"
        patch = mock.patch.object(forward, "MIN_RESOLVED", N)
        patch.start()
        self.addCleanup(patch.stop)

    def log(self, days):
        """days: one dict {rule: p} per day, scored in the order given."""
        log = Log(self.path)
        for i, day in enumerate(days):
            for made in [log.forecast(rule, i, p) for rule, p in day.items()]:
                log.resolve(made)
        return log

    def made_up(self, **columns):
        names = {"online": "online", "reversal": "reversal-v1", "base": "base-rate-v1"}
        length = max(len(v) for v in columns.values())
        return self.log([{names[k]: v[i] for k, v in columns.items() if i < len(v)}
                         for i in range(length)]).save()

    def read(self, rule="online"):
        return {r["rule"]: r for r in reading.read_rules(self.path, boots=500)}[rule]

    def states(self, found):
        return found["comparisons"]["coin"]["state"], found["comparisons"]["base"]["state"]


class Mark(unittest.TestCase):
    def test_the_pass_mark_is_the_history_tests(self):
        self.assertEqual((history_test.ALPHA, history_test.BLOCK, history_test.BOOTS),
                         (0.005, 5, 10000))


class FirstReading(Case):
    # state against the coin, state against base-rate-v1: (rule p, base p)
    COMBOS = {
        ("passes", "passes"): (GOOD, [0.5] * N),
        ("passes", "undecided"): (GOOD, GOOD),
        ("passes", "above"): ([0.7] * N, [0.9] * N),
        ("undecided", "passes"): ([0.5] * N, [0.3] * N),
        ("undecided", "undecided"): ([0.5] * N, [0.5] * N),
        ("undecided", "above"): ([0.5] * N, [0.7] * N),
        ("above", "passes"): ([0.3] * N, [0.1] * N),
        ("above", "undecided"): ([0.3] * N, [0.3] * N),
        ("above", "above"): ([0.3] * N, [0.5] * N),
    }

    def test_every_pair_of_results_gives_the_outcome_the_plan_names(self):
        for (coin, base), (rule_p, base_p) in self.COMBOS.items():
            with self.subTest(coin=coin, base=base):
                self.made_up(online=rule_p, base=base_p)
                found = self.read()
                self.assertEqual(self.states(found), (coin, base))
                expected = ("stops" if "above" in (coin, base) else
                            "passes" if (coin, base) == ("passes", "passes") else "extend to 500")
                self.assertEqual((found["outcome"], found["read_at"]), (expected, N))

    def test_the_benchmark_is_judged_against_the_coin_alone(self):
        for p, state, outcome in ((0.95, "passes", "passes"), (0.5, "undecided", "extend to 500"),
                                  (0.3, "above", "stops")):
            with self.subTest(state=state):
                self.made_up(base=[p] * N)
                found = self.read("base-rate-v1")
                self.assertEqual(list(found["comparisons"]), ["coin"])
                self.assertEqual((found["comparisons"]["coin"]["state"], found["outcome"]),
                                 (state, outcome))

    def test_a_whole_interval_below_zero_does_not_pass_if_one_half_is_not(self):
        self.made_up(base=[0.95] * (N // 2) + [0.49] * (N // 2))
        coin = self.read("base-rate-v1")["comparisons"]["coin"]
        self.assertLess(coin["interval"][1], 0)
        self.assertGreater(coin["second"], 0)
        self.assertEqual(coin["state"], "undecided")


class SecondReading(Case):
    # What each comparison shows at 500, and the (rule, base) forecasts that get there.
    # Each starts from a first reading that extends.
    COMBOS = {
        ("passes", "passes"): ((MIXED, [0.2] * N), (GOOD, [0.02] * N)),
        ("passes", "undecided"): ((MIXED, MIXED), (GOOD, GOOD)),
        ("passes", "above"): ((MIXED, MIXED), (GOOD, [0.999] * N)),
        ("undecided", "passes"): ((MIXED, [0.2] * N), (EVEN, [0.02] * N)),
        ("undecided", "undecided"): ((MIXED, MIXED), (EVEN, EVEN)),
        ("undecided", "above"): ((MIXED, MIXED), (EVEN, [0.999] * N)),
        ("above", "passes"): ((MIXED, [0.2] * N), (BAD, [0.001] * N)),
        ("above", "undecided"): ((MIXED, MIXED), (BAD, BAD)),
        ("above", "above"): ((MIXED, MIXED), (BAD, [0.999] * N)),
    }

    def test_every_pair_of_results_at_500_gives_the_outcome_the_plan_names(self):
        for (coin, base), (first, second) in self.COMBOS.items():
            with self.subTest(coin=coin, base=base):
                self.made_up(online=first[0], base=first[1])
                self.assertEqual(self.read()["outcome"], "extend to 500")
                self.made_up(online=first[0] + second[0], base=first[1] + second[1])
                found = self.read()
                self.assertEqual(found["read_at"], 2 * N)
                self.assertEqual(self.states(found), (coin, base))
                if (coin, base) == ("passes", "passes"):
                    expected = ("passes", "")
                elif "above" in (coin, base):
                    expected = ("stops", "stops the rule")
                else:
                    expected = ("stops", "no result")
                self.assertEqual((found["outcome"], found["label"]), expected)

    def test_the_halves_at_500_are_the_first_and_second_250(self):
        self.made_up(base=MIXED + GOOD)
        coin = self.read("base-rate-v1")["comparisons"]["coin"]
        self.assertAlmostEqual(coin["first"], -0.04)
        self.assertAlmostEqual(coin["second"], -0.2475)


class Counting(Case):
    def test_a_reading_that_is_final_never_changes_with_later_results(self):
        for p, outcome in ((0.95, "passes"), (0.3, "stops")):
            with self.subTest(outcome=outcome):
                self.made_up(base=[p] * N)
                first = self.read("base-rate-v1")
                self.made_up(base=[p] * N + [1.0 - p] * (2 * N))
                later = self.read("base-rate-v1")
                self.assertEqual((later["outcome"], later["read_at"]), (outcome, N))
                self.assertEqual(later["comparisons"], first["comparisons"])

    def test_nothing_after_the_first_250_shows_before_500_is_complete(self):
        self.made_up(base=MIXED)
        first = self.read("base-rate-v1")
        self.made_up(base=MIXED + BAD[:-1])
        later = self.read("base-rate-v1")
        self.assertEqual((later["outcome"], later["read_at"]), ("extend to 500", N))
        self.assertEqual(later["comparisons"], first["comparisons"])

    def test_a_rule_waits_until_both_comparisons_have_enough(self):
        self.made_up(online=GOOD, base=[0.5] * (N - 1))  # the benchmark missed one day
        found = self.read()
        self.assertEqual((found["outcome"], found["read_at"], found["results"], found["paired"]),
                         ("not ready yet", None, N, N - 1))
        self.assertEqual(found["comparisons"], {})

    def test_a_pair_needs_the_same_price_move_not_the_same_position(self):
        log = Log(self.path)
        for i in range(N):
            log.resolve(log.forecast("online", i, 0.95))
            log.resolve(log.forecast("base-rate-v1", i + 1, 0.5))  # one day later each time
        log.save()
        self.assertEqual(self.read()["paired"], N - 1)

    def test_a_pair_counts_from_the_later_of_its_two_lines(self):
        # Day 0 of the benchmark is scored last, as when a rate is published late, so day 0
        # is the last pair and falls outside the first N.
        log = Log(self.path)
        late = None
        for i in range(N + 1):
            mine = log.forecast("online", i, 0.02 if i == 0 else 0.95)
            base = log.forecast("base-rate-v1", i, 0.5)
            log.resolve(mine)
            if i == 0:
                late = base
            else:
                log.resolve(base)
        log.resolve(late)
        log.save()
        found = self.read()
        self.assertAlmostEqual(found["comparisons"]["base"]["mean"], 0.0025 - 0.25)
        self.assertGreater(found["comparisons"]["coin"]["mean"], 0.0025 - 0.25)  # day 0 is in

    def test_the_first_scored_count_not_the_first_forecast(self):
        log = Log(self.path)
        made = [log.forecast("base-rate-v1", i, 0.02 if i == 0 else 0.95) for i in range(N + 1)]
        for one in made[1:] + made[:1]:
            log.resolve(one)
        log.save()
        self.assertAlmostEqual(self.read("base-rate-v1")["comparisons"]["coin"]["mean"],
                               0.0025 - 0.25)

    def test_demo_rows_other_series_and_other_rules_never_count(self):
        log = self.log([{"base-rate-v1": 0.95}] * (N - 1))
        log.resolve(log.forecast("base-rate-v1", N, 0.95, demo=True))
        log.resolve(log.forecast("base-rate-v1", N + 1, 0.95, series="another series"))
        log.resolve(log.forecast("momentum-v1", N + 2, 0.95))
        log.save()
        found = self.read("base-rate-v1")
        self.assertEqual((found["outcome"], found["results"]), ("not ready yet", N - 1))
        self.assertEqual([r["rule"] for r in reading.read_rules(self.path)], list(NAMES))

    def test_two_outcomes_for_one_price_move_are_refused(self):
        log = Log(self.path)
        mine, base = log.forecast("online", 0, 0.7), log.forecast("base-rate-v1", 0, 0.5)
        log.resolve(mine, 1)
        log.resolve(base, 0)
        log.save()
        with self.assertRaisesRegex(ValueError, "different outcomes"):
            reading.read_rules(self.path)

    def test_a_log_that_fails_verification_is_refused(self):
        self.made_up(base=GOOD)
        self.path.write_text(self.path.read_text().replace("0.95", "0.96", 1))
        with self.assertRaisesRegex(ValueError, "verification"):
            reading.read_rules(self.path)


class Command(Case):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            reading.main(["--log", str(self.path), *argv])
        return out.getvalue().splitlines()

    def test_before_a_reading_is_due_only_counts_are_printed(self):
        self.made_up(online=GOOD[:-1], reversal=BAD[:-1], base=[0.5] * (N - 1))
        lines = self.run_cli()
        counts = f"Results: {N - 1} of {N}; paired with base-rate-v1: {N - 1} of {N}."
        self.assertEqual(lines[:3], [f"online: not ready yet. {counts}",
                                     f"reversal-v1: not ready yet. {counts}",
                                     f"base-rate-v1: not ready yet. Results: {N - 1} of {N}."])
        self.assertEqual(len(lines), 4)
        self.assertIn("not advice", lines[3])

    def test_a_reading_prints_rounded_numbers_and_one_outcome_per_rule(self):
        self.made_up(online=[0.95] * N, base=[0.5] * N)
        lines = self.run_cli()
        self.assertEqual(lines[:3], [
            f"online: passes (read at {N}). Results: {N}; paired with base-rate-v1: {N}.",
            "  against a coin: mean -0.2475, 99.5% interval -0.2475 to -0.2475, "
            "halves -0.2475 and -0.2475: passes",
            "  against base-rate-v1: mean -0.2475, 99.5% interval -0.2475 to -0.2475, "
            "halves -0.2475 and -0.2475: passes"])

    def test_an_extension_counts_toward_500(self):
        self.made_up(base=[0.5] * (N + 3))
        line = [x for x in self.run_cli() if x.startswith("base-rate-v1")][0]
        self.assertEqual(line, f"base-rate-v1: extend to 500 (read at {N}). "
                               f"Results: {N + 3} of {2 * N}.")

    def test_a_missing_file_is_refused_not_read_as_empty(self):
        with self.assertRaisesRegex(ValueError, "no file at"):
            self.run_cli()


if __name__ == "__main__":
    unittest.main()
