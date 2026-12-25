"""Obligations of the history test. Every rate here is made up."""

import inspect
import json
import math
import tempfile
import subprocess
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import daily
import history_test as t
import hygiene as h

ROOT = Path(__file__).resolve().parent


def series(n, start=date(2016, 1, 4)):
    days, closes, d = [], [], start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.isoformat())
            closes.append(round(1.1 + math.sin(len(days) * 0.7) / 20 + len(days) % 3 / 500, 6))
        d += timedelta(1)
    return days, closes


def xml(days, closes):
    body = "".join(f'<Cube time="{d}"><Cube currency="USD" rate="{c}"/></Cube>'
                   for d, c in reversed(list(zip(days, closes))))
    return ('<e:Envelope xmlns:e="x" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
            f"<Cube>{body}</Cube></e:Envelope>").encode()


class Rules(unittest.TestCase):
    def test_momentum_follows_the_five_session_move_and_reversal_mirrors_it(self):
        up, flat, down = [1, 9, 9, 9, 9, 2], [1, 9, 9, 9, 9, 1], [2, 9, 9, 9, 9, 1]
        self.assertEqual([t.momentum(x) for x in (up, flat, down)], [0.55, 0.45, 0.45])
        self.assertEqual([t.reversal(x) for x in (up, flat, down)], [0.45, 0.55, 0.55])

    def test_how_often_it_has_risen_counts_only_known_outcomes(self):
        # outcomes compare each close with the one before, from the third close on
        self.assertEqual(t.base_rate([1, 2]), 0.5)
        self.assertEqual(t.base_rate([5, 1, 2, 3, 2]), (1 + 2) / (2 + 3))

    def test_the_online_rule_is_the_daily_records_rule(self):
        import forward
        closes = series(400)[1]
        self.assertEqual(t.online(closes), forward.suggest(closes[-260:]))


class Timing(unittest.TestCase):
    def test_each_forecast_is_judged_from_the_next_day_to_the_one_after(self):
        days, closes = series(300)
        rows = t.walk(days, closes)
        self.assertEqual((rows[0]["day"], rows[0]["outcome_day"]), (days[259], days[261]))
        self.assertEqual(rows[-1]["outcome_day"], days[-1])
        for i, r in enumerate(rows, 259):
            self.assertEqual(r["outcome"], int(closes[i + 2] > closes[i + 1]))

    def test_no_forecast_changes_when_later_rates_change(self):
        days, closes = series(320)
        for cut in (259, 280, 310):
            self.assertFalse(t.looks_ahead(t.walk, days, closes, cut), cut)

    def test_a_planted_look_ahead_is_caught(self):
        days, closes = series(320)

        def peeking(d, c):
            return t.walk(d, c, visible=lambda seq, i: seq[:i + 3])

        self.assertTrue(t.looks_ahead(peeking, days, closes, 280))


def rows_with(p, outcomes):
    return [dict(day=str(i), outcome=y, p={n: p.get(n, 0.5) for n in t.RULES})
            for i, y in enumerate(outcomes)]


class Reading(unittest.TestCase):
    def test_the_pass_mark_is_corrected_for_all_ten_comparisons(self):
        self.assertEqual(len(t.RULES) + len(t.PAIRS), 10)
        self.assertAlmostEqual(t.ALPHA, 0.005)

    def test_a_rule_beats_only_below_the_coin_and_below_the_rise_frequency(self):
        always = [1] * 40
        result = t.compare(rows_with({"momentum-v1": 0.7, "base-rate-v1": 0.6}, always), 200)
        self.assertEqual(t.verdict(result, "momentum-v1"), "beats")
        self.assertEqual(t.verdict(result, "base-rate-v1"), "beats")
        self.assertEqual(t.verdict(result, "reversal-v1"), "no result")
        behind = t.compare(rows_with({"momentum-v1": 0.55, "base-rate-v1": 0.6}, always), 200)
        self.assertEqual(t.verdict(behind, "momentum-v1"), "no result")

    def test_a_rule_that_wins_in_one_half_only_does_not_beat(self):
        outcomes = [1] * 400 + ([0] * 8 + [1] * 17) * 16  # second half slightly behind the coin
        result = t.compare(rows_with({"momentum-v1": 0.9}, outcomes), 500)
        coin = result["coin"]["momentum-v1"]
        self.assertLess(coin["interval"][1], 0)  # the whole period alone would pass
        self.assertGreater(coin["second"], 0)
        self.assertEqual(t.verdict(result, "momentum-v1"), "no result")

    def test_a_rule_that_loses_the_first_half_does_not_beat(self):
        outcomes = ([0] * 8 + [1] * 17) * 16 + [1] * 400
        result = t.compare(rows_with({"momentum-v1": 0.9}, outcomes), 500)
        coin = result["coin"]["momentum-v1"]
        self.assertLess(coin["interval"][1], 0)
        self.assertGreater(coin["first"], 0)
        self.assertEqual(t.verdict(result, "momentum-v1"), "no result")

    def test_only_momentum_or_reversal_can_be_dropped_and_only_when_worse(self):
        result = t.compare(rows_with({n: 0.3 for n in t.RULES}, [1] * 40), 200)
        self.assertEqual(t.verdict(result, "online-v1"), "worse")
        self.assertEqual(t.dropped(result), ["momentum-v1", "reversal-v1"])
        fine = t.compare(rows_with({}, [1, 0] * 20), 200)
        self.assertEqual(t.dropped(fine), [])

    def test_the_final_part_starts_in_2019_and_shares_no_outcome_with_the_earlier(self):
        days, closes = series(900)
        earlier, final = t.split(t.walk(days, closes))
        self.assertLess(earlier[-1]["outcome_day"], "2019-01-01")
        self.assertGreaterEqual(final[0]["day"], "2019-01-01")
        self.assertLess(final[0]["day"], "2019-01-05")


class Once(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        days, closes = series(1100)
        (self.dir / "h.xml").write_bytes(xml(days, closes))
        self.ledger = self.dir / "trials.jsonl"
        committed = (ROOT / "trials.jsonl").read_text().splitlines(True)
        # After the real run the committed ledger holds its result rows.
        self.ledger.write_text("".join(x for x in committed if "final_brier" not in x))
        self.out = self.dir / "result.md"
        # The made-up series is short; the real limits have their own tests.
        for name, value in (("FIRST_DAY", days[0]), ("code_commit", lambda: "abc123")):
            patch = mock.patch.object(t, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.days, self.closes = days, closes

    def go(self, downloaded=None):
        return t.run(self.dir / "h.xml", downloaded or self.days[-1], self.out, self.ledger,
                     boots=100)

    def test_one_run_writes_the_result_and_one_ledger_row_per_rule(self):
        before = h.trial_count(self.ledger)
        self.go()
        rows = h.read_trials(self.ledger)[before:]
        self.assertEqual([r["arm"] for r in rows], list(t.RULES))
        self.assertEqual([r["trial"] for r in rows], list(range(before + 1, before + 5)))
        self.assertTrue(all(r["data"].startswith("ecb-eurusd-") for r in rows))
        text = self.out.read_text()
        self.assertTrue(all((r["commit"], r["block"], r["resamples"], r["seed"])
                            == ("abc123", 5, 100, 1) for r in rows))
        for needed in ("SHA-256", self.days[-1], "Source: ECB statistics", "scored once",
                       "abc123", "blocks of 5, 100 resamples, seed 1", "are not in the file"):
            self.assertIn(needed, text)

    def test_it_cannot_be_scored_twice_even_if_the_result_file_is_removed(self):
        self.go()
        with self.assertRaisesRegex(ValueError, "once"):
            self.go()
        self.out.unlink()
        with self.assertRaisesRegex(ValueError, "once"):
            self.go()


    def test_both_outputs_are_replaced_whole(self):
        with mock.patch.object(daily, "write_atomic") as write:
            self.go()
        self.assertEqual([c.args[0] for c in write.call_args_list], [self.ledger, self.out])
        self.assertFalse(self.out.exists())

    def test_a_result_file_alone_blocks_a_second_run(self):
        self.out.write_text("an earlier result")
        before = self.ledger.read_bytes()
        with self.assertRaisesRegex(ValueError, "once"):
            self.go()
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_stale_or_cut_file_is_refused_before_anything_is_written(self):
        before = self.ledger.read_bytes()
        week_on = (date.fromisoformat(self.days[-1]) + timedelta(8)).isoformat()
        with self.assertRaisesRegex(ValueError, "ends"):
            self.go(week_on)
        with self.assertRaisesRegex(ValueError, "ends"):
            self.go(self.days[-2])
        (self.dir / "h.xml").write_bytes(xml(self.days[1:], self.closes[1:]))
        with self.assertRaisesRegex(ValueError, "starts"):
            self.go()
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertFalse(self.out.exists())

    def test_the_verdicts_and_the_drop_list_come_from_the_final_part_only(self):
        def part(year, outcome):
            return [dict(day=f"{year}-{i:03}", outcome_day=f"{year}-{i:03}", outcome=outcome,
                         p=dict({n: 0.5 for n in t.RULES}, **{"momentum-v1": 0.7,
                                                             "reversal-v1": 0.3}))
                    for i in range(40)]

        before = h.trial_count(self.ledger)
        with mock.patch.object(t, "walk", lambda d, c: part("2010", 0) + part("2020", 1)):
            self.go()
        text = self.out.read_text()
        self.assertIn("(not to be added): reversal-v1.", text)
        self.assertIn("- momentum-v1: beats", text)
        self.assertIn("- reversal-v1: worse", text)
        rows = {r["arm"]: r["verdict"] for r in h.read_trials(self.ledger)[before:]}
        self.assertEqual((rows["momentum-v1"], rows["reversal-v1"]), ("beats", "worse"))


class Fixed(unittest.TestCase):
    """What was written in the plan before any real rate was seen."""

    def test_every_interval_uses_the_corrected_level_blocks_of_five_and_ten_thousand(self):
        with mock.patch.object(h, "block_bootstrap_ci", return_value=(-1, 1)) as spy:
            t.compare(rows_with({}, [1, 0] * 20))
        self.assertEqual(spy.call_count, 10)
        for call in spy.call_args_list:
            self.assertEqual((call.args[1], call.kwargs["n_boot"], call.kwargs["seed"]),
                             (5, 10000, 1))
            self.assertAlmostEqual(call.kwargs["alpha"], 0.005)
        self.assertEqual(inspect.signature(t.run).parameters["boots"].default, 10000)

    def test_the_file_limits_are_the_ones_in_the_plan(self):
        self.assertEqual((t.FIRST_DAY, t.MAX_AGE), ("1999-01-04", 7))

    def test_absent_dates_are_counted(self):
        self.assertEqual(t.absent_days(["2026-12-23", "2026-12-24", "2026-12-28"]), 0)
        self.assertEqual(t.absent_days(["2026-12-21", "2026-12-24"]), 2)


class Provenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.dir), "-c", "user.name=t", "-c",
                               "user.email=t@example.invalid", *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_the_commit_is_recorded_and_changed_code_is_marked(self):
        self.git("init", "-q")
        (self.dir / "a.py").write_text("x = 1\n")
        self.git("add", "a.py")
        self.git("commit", "-qm", "a")
        head = self.git("rev-parse", "HEAD")
        with mock.patch.object(t, "ROOT", self.dir):
            (self.dir / "notes.md").write_text("not code")
            self.assertEqual(t.code_commit(), head)
            (self.dir / "a.py").write_text("x = 2\n")
            self.assertEqual(t.code_commit(), head + " with uncommitted code changes")

    def test_no_readable_commit_is_a_refusal(self):
        with mock.patch.object(t, "ROOT", self.dir), \
                self.assertRaisesRegex(ValueError, "code commit"):
            t.code_commit()

    def test_a_file_that_cannot_be_read_is_refused_without_a_traceback(self):
        # A copy with no result yet, so the run gets as far as reading the file.
        for code in ROOT.glob("*.py"):
            (self.dir / code.name).write_text(code.read_text())
        source = self.dir / "h.xml"
        source.write_text("x")
        source.chmod(0)
        done = subprocess.run([sys.executable, "-B", str(self.dir / "history_test.py"), "--file",
                               str(source), "--downloaded", "2026-12-24"],
                              capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(done.returncode, 1)
        self.assertTrue(done.stderr.startswith("refused: "), done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_a_wrong_file_path_is_refused_in_words(self):
        with self.assertRaisesRegex(ValueError, "no file at"):
            t.main(["--file", str(self.dir / "nope.xml"), "--downloaded", "2026-12-24"])


class Registered(unittest.TestCase):
    def test_every_rule_is_in_the_trial_ledger(self):
        arms = {r["arm"] for r in h.read_trials(ROOT / "trials.jsonl")}
        self.assertLessEqual(set(t.RULES), arms)


if __name__ == "__main__":
    unittest.main()
