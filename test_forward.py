"""Red-first tests for the hand-run forward forecast log (forward.py)."""

import contextlib
import fcntl
import io
import json
import shlex
import tempfile
import threading
import time
import unittest
from unittest import mock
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
        self.assertEqual(f.read(self.path), [])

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

    def test_one_price_move_cannot_be_logged_twice_by_changing_as_of(self):
        self.predict(as_of="2026-12-21", reference_date="2026-12-22", resolves="2026-12-23")
        for as_of in ("2026-12-20", "2026-12-19"):
            with self.assertRaises(ValueError):
                self.predict(as_of=as_of, reference_date="2026-12-22", resolves="2026-12-23",
                             p_up=0.7)
        # a different forecaster, series, reference date or resolution date is a new question
        self.predict(as_of="2026-12-21", reference_date="2026-12-22", resolves="2026-12-23",
                     forecaster="constant")
        self.predict(as_of="2026-12-21", reference_date="2026-12-22", resolves="2026-12-23",
                     series="other")
        self.predict(as_of="2026-12-21", reference_date="2026-12-21", resolves="2026-12-23")
        self.predict(as_of="2026-12-21", reference_date="2026-12-22", resolves="2026-12-24")
        self.assertEqual(len(f.read(self.path)), 5)

    def test_only_canonical_iso_dates_are_accepted(self):
        # Newer Pythons parse 20261223 and 2026-W52-3 as that same day.
        for bad in ("20261223", "2026-W52-3", " 2026-12-23", "2026-12-23 ", "2026-12-23T00:00",
                    "2026-12-3", "2026-12-23\n"):
            for field in ("as_of", "resolves_on", "reference_date"):
                kw = {"as_of": "2026-12-21", "resolves": "2026-12-24"}
                if field == "reference_date":
                    kw["reference_date"] = bad
                elif field == "as_of":
                    kw["as_of"] = bad
                else:
                    kw["resolves"] = bad
                with self.assertRaises(ValueError, msg=f"{field}={bad!r}"):
                    self.predict(**kw)
        self.assertEqual(f.read(self.path), [])

    def test_a_second_spelling_of_the_same_day_is_not_a_new_question(self):
        self.predict(resolves="2026-12-24")
        with self.assertRaises(ValueError):
            self.predict(resolves="20261224")
        self.assertEqual(len(f.read(self.path)), 1)

    def test_requires_a_forecaster_and_series(self):
        for field in ("forecaster", "series"):
            with self.assertRaises(ValueError):
                self.predict(**{field: " "})


class UnderTheLock(LogCase):
    """The clock is read and the date rules are applied while the lock is held."""

    def watch_clock(self):
        held, real = [], f._stamp

        def stamp(now):
            if not self.path.exists():
                held.append(False)
            else:
                with open(self.path) as other:
                    try:
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        fcntl.flock(other, fcntl.LOCK_UN)
                        held.append(False)
                    except BlockingIOError:
                        held.append(True)
            return real(now)

        return held, mock.patch.object(f, "_stamp", stamp)

    def test_predict_stamps_logged_at_under_the_lock(self):
        held, patch = self.watch_clock()
        with patch:
            self.predict()
        self.assertTrue(held)
        self.assertTrue(all(held), "logged_at was read before the lock was taken")

    def test_resolve_stamps_resolved_at_under_the_lock(self):
        self.predict()
        held, patch = self.watch_clock()
        with patch:
            f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        self.assertTrue(held)
        self.assertTrue(all(held), "resolved_at was read before the lock was taken")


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

    def forge(self, records):
        """Write records with a valid hash chain, as a careful editor of the file would."""
        prev, lines = f.GENESIS, []
        for r in records:
            r = dict(r, prev_hash=prev)
            r["hash"] = f._hash(r)
            prev = r["hash"]
            lines.append(json.dumps(r, sort_keys=True))
        self.path.write_text("\n".join(lines) + "\n")

    def forecast_row(self, **kw):
        row = dict(kind="forecast", id=1, logged_at="2026-12-21T12:00:00Z", series="s",
                   forecaster="online", as_of="2026-12-21", prior_close=100.0,
                   reference_date="2026-12-21", resolves_on="2026-12-23", p_up=0.6,
                   baseline_p=0.5, demo=False, note="", question="q")
        row.update(kw)
        return row

    def resolution_row(self, **kw):
        row = dict(kind="resolution", forecast=1, close=101.0, reference_close=100.0,
                   outcome=1, resolved_at="2026-12-23T22:00:00Z")
        row.update(kw)
        return row

    def test_a_correctly_chained_but_early_resolution_is_flagged(self):
        self.forge([self.forecast_row(), self.resolution_row()])
        self.assertEqual(f.verify(self.path), [])
        self.forge([self.forecast_row(), self.resolution_row(resolved_at="2026-12-22T22:00:00Z")])
        self.assertTrue(any("before it was allowed" in p for p in f.verify(self.path)))

    def test_a_resolution_stamped_before_its_forecast_is_flagged(self):
        self.forge([self.forecast_row(logged_at="2026-12-21T12:00:00Z"),
                    self.resolution_row(resolved_at="2026-12-21T09:00:00Z")])
        self.assertTrue(any("before it was allowed" in p for p in f.verify(self.path)))

    def test_a_forecast_logged_on_its_resolution_date_is_flagged(self):
        self.forge([self.forecast_row(logged_at="2026-12-23T08:00:00Z")])
        self.assertTrue(any("on or after" in p for p in f.verify(self.path)))

    def test_duplicate_ids_are_flagged_not_replaced(self):
        self.forge([self.forecast_row(), self.forecast_row(as_of="2026-12-22",
                    reference_date="2026-12-22", logged_at="2026-12-22T12:00:00Z")])
        self.assertTrue(any("duplicate id" in p for p in f.verify(self.path)))

    def test_verify_flags_a_repeated_question_in_a_forged_log(self):
        self.forge([self.forecast_row(),
                    self.forecast_row(id=2, as_of="2026-12-20", logged_at="2026-12-21T13:00:00Z")])
        self.assertTrue(any("same question" in p for p in f.verify(self.path)))

    def test_a_final_line_without_a_newline_is_rejected(self):
        self.predict()
        self.predict(resolves="2026-12-23")
        text = self.path.read_text()
        self.path.write_text(text.rstrip("\n"))
        self.assertTrue(any("newline" in p for p in f.verify(self.path)))
        with self.assertRaises(ValueError):
            self.predict(resolves="2026-12-24")
        with self.assertRaises(ValueError):
            f.score(self.path)
        self.assertEqual(self.path.read_text(), text.rstrip("\n"))  # nothing was joined on

    def test_verify_rejects_a_stored_row_with_a_non_canonical_date(self):
        for field, bad in (("resolves_on", "20261223"), ("as_of", "2026-W52-1"),
                           ("reference_date", "20261221"), ("logged_at", "2026-12-21T12:00:00"),
                           ("logged_at", "20261221T120000Z")):
            self.forge([self.forecast_row(**{field: bad})])
            self.assertTrue(any("not canonical" in p for p in f.verify(self.path)),
                            f"{field}={bad!r} passed verify")

    def test_the_same_day_spelled_two_ways_is_flagged_as_one_question(self):
        self.forge([self.forecast_row(),
                    self.forecast_row(id=2, resolves_on="20261223",
                                      logged_at="2026-12-21T13:00:00Z")])
        self.assertTrue(any("not canonical" in p for p in f.verify(self.path)))

    def test_a_log_ending_in_a_bare_carriage_return_is_rejected(self):
        self.predict()
        raw = self.path.read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        bad = raw[:-1] + b"\r"
        self.path.write_bytes(bad)
        self.assertTrue(any("newline" in p for p in f.verify(self.path)))
        with self.assertRaises(ValueError):
            self.predict(resolves="2026-12-23")
        with self.assertRaises(ValueError):
            f.score(self.path)
        self.assertEqual(self.path.read_bytes(), bad)  # refused: nothing appended

    def test_a_crlf_terminator_is_still_a_newline(self):
        self.predict()
        self.path.write_bytes(self.path.read_bytes()[:-1] + b"\r\n")
        self.assertEqual([p for p in f.verify(self.path) if "newline" in p], [])

    def test_ids_must_run_in_sequence(self):
        self.forge([self.forecast_row(id=2)])
        self.assertTrue(any("sequence" in p for p in f.verify(self.path)))


class Concurrent(LogCase):
    def test_overlapping_predictions_get_unique_ids_and_a_valid_chain(self):
        real_read = f.read

        def slow_read(path):
            rows = real_read(path)
            time.sleep(0.03)  # widens the read-then-append window
            return rows

        errors = []

        def work(day):
            try:
                self.predict(resolves="2026-12-%02d" % day)
            except Exception as err:  # noqa: BLE001 - report every failure
                errors.append(err)

        with mock.patch.object(f, "read", slow_read):
            threads = [threading.Thread(target=work, args=(d,)) for d in range(22, 30)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
        self.assertEqual(errors, [])
        rows = real_read(self.path)
        self.assertEqual([r["id"] for r in rows], list(range(1, 9)))
        self.assertEqual(f.verify(self.path), [])

    def test_a_failed_append_leaves_the_log_unchanged(self):
        self.predict()
        before = self.path.read_text()
        with self.assertRaises(ValueError):
            self.predict()  # duplicate question
        self.assertEqual(self.path.read_text(), before)


class Score(LogCase):
    def test_scores_only_resolved_forward_rows_against_the_baseline(self):
        self.predict(p=0.8)  # id 1, right
        self.predict(p=0.8, resolves="2026-12-23")  # id 2, wrong
        self.predict(p=0.8, resolves="2026-12-24")  # id 3, unresolved
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        f.resolve(self.path, 2, 99.0, at("2026-12-23", 22))
        with mock.patch.object(f, "MIN_RESOLVED", 2):
            z = f.score(self.path)
        self.assertEqual((z["resolved"], z["unresolved"]), (2, 1))
        self.assertAlmostEqual(z["brier"], (0.04 + 0.64) / 2)
        self.assertAlmostEqual(z["baseline_brier"], 0.25)
        self.assertLess(z["skill"], 0)
        z = f.score(self.path)  # 2 of 250: a Python caller reads no score either
        self.assertFalse(z["enough"])
        self.assertIn("too few", z["verdict"])
        for found in (z, *f.score_all(self.path).values()):
            self.assertEqual([found[k] for k in ("brier", "baseline_brier", "skill", "interval",
                                                 "report")], [None] * 5)

    def test_two_forecasters_do_not_pool_toward_the_gate(self):
        with mock.patch.object(f, "MIN_RESOLVED", 4):
            for who in ("online", "constant"):
                for d in (22, 23):
                    self.predict(forecaster=who, resolves="2026-12-%d" % d)
            for fid in range(1, 5):
                day = "2026-12-22" if fid in (1, 3) else "2026-12-23"
                f.resolve(self.path, fid, 101.0, at(day, 22))
            for who in ("online", "constant"):
                z = f.score(self.path, forecaster=who)
                self.assertEqual(z["resolved"], 2)
                self.assertFalse(z["enough"], "125 + 125 must not read as 250")
            with self.assertRaises(ValueError):
                f.score(self.path)  # pooled across forecasters: refused
            groups = f.score_all(self.path)
            self.assertEqual(sorted(k[1] for k in groups), ["constant", "online"])

    def test_two_series_do_not_pool_either(self):
        self.predict(series="A")
        self.predict(series="B")
        with self.assertRaises(ValueError):
            f.score(self.path)
        self.assertEqual(f.score(self.path, series="A", forecaster="online")["unresolved"], 1)

    def test_score_refuses_a_log_that_fails_verification(self):
        self.predict(p=0.6)
        f.resolve(self.path, 1, 101.0, at("2026-12-22", 22))
        self.path.write_text(self.path.read_text().replace("0.6", "0.9"))
        with self.assertRaises(ValueError) as cm:
            f.score(self.path)
        self.assertIn("verification", str(cm.exception))
        with self.assertRaises(ValueError):
            f.score_all(self.path)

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


class NoInterimScore(unittest.TestCase):
    def cli(self, needed):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "log.jsonl")
            for who in ("online", "reversal-v1"):
                f.predict(log, "s", 1.0, "2026-12-21", "2026-12-23", 0.7, who,
                          now=at("2026-12-21", 22), reference_date="2026-12-22")
            for i in (1, 2):
                f.resolve(log, i, 1.2, now=at("2026-12-23", 22), reference_close=1.1)
            out = io.StringIO()
            with mock.patch.object(f, "MIN_RESOLVED", needed), contextlib.redirect_stdout(out):
                f._cli(["--log", log, "score"])
            return json.loads(out.getvalue())

    def test_nothing_about_the_score_is_printed_before_the_minimum(self):
        results = self.cli(250)
        self.assertEqual(len(results), 2)
        for z in results:
            self.assertEqual(set(z), {"series", "forecaster", "resolved", "unresolved", "needed",
                                      "enough", "verdict"})
            self.assertIn("too few", z["verdict"])

    def test_no_interval_for_a_python_caller_even_with_enough_results_to_draw_one(self):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "log.jsonl")
            for i in range(12):
                f.predict(log, "s", 1.0, "2026-12-01", f"2026-12-{3 + i:02d}", 0.7, "online",
                          now=at("2026-12-01", 22), reference_date="2026-12-02")
                f.resolve(log, i + 1, 1.2, now=at("2026-12-31", 22), reference_close=1.1)
            for found in (f.score(log), *f.score_all(log).values()):
                self.assertEqual((found["resolved"], found["interval"]), (12, None))
            with mock.patch.object(f, "MIN_RESOLVED", 12):
                self.assertIsNotNone(f.score(log)["interval"])

    def test_between_the_two_readings_the_first_one_stays_and_nothing_newer_shows(self):
        # With a minimum of 2: read at 2 and at 4. The first two forecasts come true,
        # the later ones do not, so any later result changes the score.
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "log.jsonl")
            seen = []
            for i in range(5):
                f.predict(log, "s", 1.0, "2026-12-21", f"2026-12-{23 + i}", 0.7, "online",
                          now=at("2026-12-21", 22), reference_date="2026-12-22")
                f.resolve(log, i + 1, 1.2 if i < 2 else 1.0, now=at("2026-12-31", 22),
                          reference_close=1.1)
                both = []
                for extra in ([], ["--forecaster", "online"]):  # the README gives the plain form
                    out = io.StringIO()
                    with mock.patch.object(f, "MIN_RESOLVED", 2), contextlib.redirect_stdout(out):
                        f._cli(["--log", log, "score", *extra])
                    both.append(json.loads(out.getvalue()))
                self.assertEqual(both[0], both[1])
                (z,) = both[0]
                if z["enough"]:
                    self.assertIn("against the coin only, at 95%", z["verdict"])
                    self.assertIn("not the pass reading in docs/RESEARCH-PLAN.md", z["verdict"])
                self.assertEqual(z["resolved"], i + 1)
                seen.append((z.get("read_at"), round(z.get("brier", -1), 4)))
        self.assertEqual(seen, [(None, -1), (2, 0.09), (2, 0.09), (4, 0.29), (4, 0.29)])

    def test_the_first_scored_are_counted_not_the_first_logged(self):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "log.jsonl")
            for i in range(3):
                f.predict(log, "s", 1.0, "2026-12-21", f"2026-12-{23 + i}", 0.7, "online",
                          now=at("2026-12-21", 22), reference_date="2026-12-22")
            # The first forecast is scored last, as when its rate is published late.
            for forecast, close in ((2, 1.2), (3, 1.2), (1, 1.0)):
                f.resolve(log, forecast, close, now=at("2026-12-31", 22), reference_close=1.1)
            with mock.patch.object(f, "MIN_RESOLVED", 2):
                z = f.score(log)
            self.assertEqual((z["resolved"], z["read_at"]), (3, 2))
            self.assertAlmostEqual(z["brier"], 0.09)

    def test_the_score_is_printed_from_the_minimum_on(self):
        for z in self.cli(1):
            self.assertAlmostEqual(z["brier"], 0.09)


class ReadmeWorkflow(unittest.TestCase):
    """Run the commands in README.md exactly as written, with an injected clock."""

    def commands(self):
        text = (ROOT / "README.md").read_text()
        block = text.split("```sh")[-1].split("```")[0].replace("\\\n", " ")
        return [shlex.split(line)[3:] for line in block.splitlines()
                if line.startswith("python3 -B forward.py")]

    def test_documented_run_compares_with_the_next_close_not_the_decision_close(self):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "log.jsonl")
            clocks = {"predict": at("2026-12-21", 22), "resolve": at("2026-12-23", 22)}
            ran = []
            for argv in self.commands():
                if argv[0] in ("suggest", "score", "verify") or argv[0] in clocks:
                    ran.append(argv[0])
                    with contextlib.redirect_stdout(io.StringIO()):
                        f._cli(["--log", log] + argv, now=clocks.get(argv[0]))
            self.assertEqual(ran, ["suggest", "predict", "resolve", "score", "verify"])
            rows = f.read(log)
            forecast, res = rows
            self.assertEqual(forecast["as_of"], "2026-12-21")
            self.assertEqual(forecast["reference_date"], "2026-12-22")
            self.assertEqual(forecast["resolves_on"], "2026-12-23")
            # Lab semantics: decide at close d, enter at d+1, resolve at d+2 against d+1.
            self.assertNotEqual(res["reference_close"], forecast["prior_close"])
            self.assertEqual(res["outcome"], int(res["close"] > res["reference_close"]))
            self.assertEqual(f.verify(log), [])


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
