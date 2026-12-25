"""Obligations of the daily recorder. Every rate here is made up; nothing is fetched."""

import fcntl
import gzip
import json
import plistlib
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import daily
import forward
import history_test

HERE = Path(__file__).resolve().parent


def utc(day, hour, minute=0):
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hour, minute, tzinfo=timezone.utc)


def history(newest, n=None, change=None, order=None):
    """A made-up ECB history file, newest day first. Like the real one it always starts on the
    same date; n keeps only the newest n days."""
    d, days = date.fromisoformat(newest), []
    while d >= date(2025, 1, 2):
        if daily.is_ecb_day(d):
            days.append(d)
        d -= timedelta(1)
    days = days[:n]
    rates = {x.isoformat(): 1.1 + ((x.toordinal() * 7) % 13) / 1000 for x in days}
    rates.update(change or {})
    keys = order or sorted(rates, reverse=True)
    body = "".join(f'<Cube time="{k}"><Cube currency="USD" rate="{rates[k]}"/>'
                   f'<Cube currency="JPY" rate="160.1"/></Cube>' for k in keys)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<gesmes:Envelope '
            'xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
            'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
            f"<Cube>{body}</Cube></gesmes:Envelope>").encode()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "data"
        self.notes = []

    def run_at(self, when, newest=None, data=None, **kw):
        def fetch():
            if isinstance(data, Exception):
                raise data
            return data if data is not None else history(newest, **kw)
        return daily.run(self.dir, fetch=fetch, clock=lambda: when, notify=self.notes.append)

    def rows(self, kind="forecast", rule="online"):
        """The rows of one rule."""
        every = forward.read(self.dir / "forward_log.jsonl")
        mine = {r["id"] for r in every if r["kind"] == "forecast" and r["forecaster"] == rule}
        return [r for r in every if r["kind"] == kind
                and (r["id"] if kind == "forecast" else r["forecast"]) in mine]

    def lines(self, name):
        path = self.dir / name
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def missed(self, rule="online"):
        return [x["day"] for x in self.lines("missed.jsonl")
                if x.get("forecaster", "online") == rule]

    def log_bytes(self):
        return (self.dir / "forward_log.jsonl").read_bytes()

    def head(self):
        return json.loads((self.dir / "head.json").read_text())


class Calendar(unittest.TestCase):
    def test_closing_days_and_weekends_are_not_forecast_days(self):
        for day in ("2026-01-01", "2026-04-03", "2026-04-06", "2026-05-01", "2026-12-25",
                    "2025-12-26", "2026-12-26", "2026-12-27", "2027-03-26", "2027-03-29"):
            self.assertFalse(daily.is_ecb_day(date.fromisoformat(day)), day)
        for day in ("2026-04-02", "2026-04-07", "2026-12-24", "2026-12-31"):
            self.assertTrue(daily.is_ecb_day(date.fromisoformat(day)), day)


class NormalDay(Base):
    def test_one_forecast_row_for_today_about_the_next_two_ecb_days(self):
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 0)
        (r,) = self.rows()
        self.assertEqual((r["as_of"], r["reference_date"], r["resolves_on"]),
                         ("2026-12-22", "2026-12-23", "2026-12-24"))
        self.assertEqual(r["series"], daily.SERIES)
        last = forward.read(self.dir / "forward_log.jsonl")[-1]
        head = self.head()
        self.assertEqual((head["start"], head["rows"], head["last_hash"]),
                         ("2026-12-22", 3, last["hash"]))
        self.assertEqual(self.notes, [])

    def test_probability_comes_from_the_last_260_closes(self):
        with mock.patch.object(forward, "suggest", wraps=forward.suggest) as spy:
            self.run_at(utc("2026-12-22", 17), "2026-12-22")
        closes = spy.call_args.args[0]
        self.assertEqual(len(closes), 260)
        self.assertEqual(closes[-1], self.rows()[0]["prior_close"])

    def test_a_forecast_never_uses_a_rate_from_after_its_day(self):
        self.dir.mkdir()
        job = daily.Run(self.dir, lambda: utc("2026-12-22", 17), self.notes.append)
        rates = daily.parse(history("2026-12-31", change={"2026-12-22": 1.2}))
        with mock.patch.object(forward, "suggest", wraps=forward.suggest) as spy:
            job.forecast(rates)
        self.assertEqual(spy.call_args.args[0][-1], 1.2)
        self.assertEqual(self.rows()[0]["prior_close"], 1.2)

    def test_a_second_run_waits_while_one_is_working(self):
        self.dir.mkdir()
        other = threading.Thread(daemon=True,
                                 target=self.run_at, args=(utc("2026-12-22", 17), "2026-12-22"))
        with open(self.dir / "run.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            other.start()
            other.join(0.5)
            self.assertTrue(other.is_alive())
            self.assertFalse((self.dir / "forward_log.jsonl").exists())
        other.join(10)
        self.assertEqual(len(self.rows()), 1)

    def test_the_raw_file_is_kept_with_its_hash_in_the_name(self):
        data = history("2026-12-22")
        self.run_at(utc("2026-12-22", 17), data=data)
        (path,) = (self.dir / "raw").iterdir()
        self.assertIn(daily.sha(data), path.name)
        self.assertEqual(gzip.decompress(path.read_bytes()), data)

    def test_earlier_forecast_is_scored_from_the_rates_of_exactly_its_two_dates(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-22", 17), "2026-12-22", change={"2026-12-22": 1.11})
        self.assertEqual(self.rows("resolution"), [])
        self.run_at(utc("2026-12-23", 17), "2026-12-23",
                    change={"2026-12-22": 1.11, "2026-12-23": 1.25})
        (done,) = self.rows("resolution")
        self.assertEqual((done["forecast"], done["reference_close"], done["close"]), (1, 1.11, 1.25))
        self.assertEqual(forward.verify(self.dir / "forward_log.jsonl"), [])

    def test_no_score_is_shown_before_250_results(self):
        for day in ("2026-12-21", "2026-12-22", "2026-12-23"):
            self.run_at(utc(day, 17), day)
        text = next(self.dir.glob("status-*.md")).read_text()
        # The whole file is pinned: any added line could show a score under any label.
        each = "forecasts 3, scored 1 of 250, open 2, missed days 0\n"
        self.assertEqual(text, "# Paper Lab status, week 2026-W52\n\n"
                         "Source: ECB statistics.\nUpdated 2026-12-23T17:00:00Z.\n\n"
                         f"- online: {each}- reversal-v1: {each}- base-rate-v1: {each}"
                         "\nErrors this week: 0\n")


class RepeatRun(Base):
    def test_a_second_run_the_same_day_adds_nothing(self):
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        before = self.log_bytes()
        self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
        self.assertEqual(self.log_bytes(), before)
        self.assertEqual(self.notes, [])


class StrayRows(Base):
    """A row typed by hand must never quietly stand in for the recorder's own."""

    def typed(self, as_of, reference_date, resolves_on):
        forward.predict(self.dir / "forward_log.jsonl", daily.SERIES, 1.1, as_of, resolves_on,
                        0.9, "online", now=utc("2026-12-22", 16), reference_date=reference_date)

    def mine(self):
        return [r["as_of"] for r in self.rows() if r["note"] == daily.NOTE]

    def test_a_typed_row_for_today_does_not_stop_the_recorders_own_and_is_reported_once(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.typed("2026-12-22", "2026-12-22", "2026-12-28")
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertEqual(self.mine(), ["2026-12-21", "2026-12-22"])
        self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
        self.assertEqual(sum("did not write" in n for n in self.notes), 1)
        self.assertIn("Rows the recorder did not write: 1",
                      next(self.dir.glob("status-*.md")).read_text())

    def test_a_typed_row_for_the_same_move_is_loud_and_the_day_counts_as_missed(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.typed("2026-12-22", "2026-12-23", "2026-12-24")
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertTrue(any("no online forecast for 2026-12-22" in n for n in self.notes))
        self.run_at(utc("2026-12-23", 17), "2026-12-23")
        self.assertEqual(self.missed(), ["2026-12-22"])
        (why,) = [x["reason"] for x in self.lines("missed.jsonl") if x["forecaster"] == "online"]
        self.assertIn("a hand-typed one was logged", why)


class MissedDay(Base):
    def test_a_skipped_ecb_day_is_listed_once_and_never_forecast_later(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-23", 17), "2026-12-23")
        self.run_at(utc("2026-12-23", 19), "2026-12-23")
        self.assertEqual([r["as_of"] for r in self.rows()], ["2026-12-21", "2026-12-23"])
        self.assertEqual(self.missed(), ["2026-12-22"])
        self.assertEqual(sum("missed" in n for n in self.notes), 1)
        self.assertIn("2026-12-22", next(self.dir.glob("status-*.md")).read_text())

    def test_a_day_is_not_missed_while_it_can_still_be_logged(self):
        self.run_at(utc("2026-12-22", 17), data=OSError("down"))
        self.assertEqual(self.missed(), [])
        self.run_at(utc("2026-12-23", 9), "2026-12-22")
        self.assertEqual([r["as_of"] for r in self.rows()], ["2026-12-22"])
        self.assertEqual(self.missed(), [])


class ClosingDay(Base):
    def test_a_closing_day_is_neither_forecast_nor_missed(self):
        self.run_at(utc("2026-12-24", 17), "2026-12-24")
        self.assertEqual(self.run_at(utc("2026-12-25", 17), "2026-12-24"), 0)
        self.run_at(utc("2026-12-28", 17), "2026-12-28")
        self.assertEqual([(r["as_of"], r["reference_date"], r["resolves_on"]) for r in self.rows()],
                         [("2026-12-24", "2026-12-28", "2026-12-29"),
                          ("2026-12-28", "2026-12-29", "2026-12-30")])
        self.assertEqual(self.missed(), [])
        self.assertEqual(self.notes, [])

    def test_before_publication_the_newest_expected_day_is_the_previous_one(self):
        self.assertEqual(self.run_at(utc("2026-12-22", 9), "2026-12-21"), 0)
        self.assertEqual([r["as_of"] for r in self.rows()], ["2026-12-21"])


class RevisedRate(Base):
    def test_a_changed_past_rate_is_reported_and_the_first_value_is_kept(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-22", 17), "2026-12-22", change={"2026-12-22": 1.11})
        line = self.log_bytes().splitlines()[0]
        revised = {"2026-12-21": 1.9, "2026-12-22": 1.5, "2026-12-23": 1.25}
        self.assertEqual(self.run_at(utc("2026-12-23", 17), "2026-12-23", change=revised), 1)
        self.assertTrue(any("2026-12-22" in n and "changed" in n for n in self.notes))
        self.assertEqual(self.log_bytes().splitlines()[0], line)
        (done,) = self.rows("resolution")
        self.assertEqual(done["reference_close"], 1.11)
        self.assertEqual(len(self.rows()), 3)
        count = len(self.notes)
        self.assertEqual(self.run_at(utc("2026-12-23", 19), "2026-12-23", change=revised), 0)
        self.assertEqual(len(self.notes), count)

    def test_a_past_day_dropped_from_the_file_is_reported(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        keys = [k for k in daily.parse(history("2026-12-22")) if k != "2026-12-17"]
        self.run_at(utc("2026-12-22", 17), data=history("2026-12-22", order=keys))
        self.assertTrue(any("2026-12-17" in n for n in self.notes))


class LateRun(Base):
    def test_after_noon_utc_on_the_next_day_nothing_is_logged(self):
        self.assertEqual(self.run_at(utc("2026-12-23", 12, 0), "2026-12-22"), 1)
        self.assertFalse((self.dir / "forward_log.jsonl").exists())
        self.assertEqual(self.missed(), ["2026-12-22"])
        self.assertTrue(self.notes)

    def test_one_minute_before_noon_is_still_in_time(self):
        self.assertEqual(self.run_at(utc("2026-12-23", 11, 59), "2026-12-22"), 0)
        self.assertEqual(len(self.rows()), 1)

    def test_the_time_is_read_after_the_download(self):
        times = [utc("2026-12-23", 11, 59)]

        def fetch():
            times[0] = utc("2026-12-23", 12, 1)
            return history("2026-12-22")

        daily.run(self.dir, fetch=fetch, clock=lambda: times[0], notify=self.notes.append)
        self.assertFalse((self.dir / "forward_log.jsonl").exists())


class BrokenFiles(Base):
    def assert_refused(self, **kw):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        before = self.log_bytes()
        self.notes.clear()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), **kw), 1)
        self.assertEqual(self.log_bytes(), before)
        self.assertTrue(self.notes)

    def test_a_half_downloaded_file(self):
        self.assert_refused(data=history("2026-12-22")[:5000])

    def test_an_empty_file(self):
        self.assert_refused(data=b"")

    def test_a_stale_file(self):
        self.assert_refused(data=history("2026-12-21"))

    def test_a_file_newer_than_the_clock_allows(self):
        self.assert_refused(data=history("2026-12-23"))

    def test_bad_numbers(self):
        for bad in ("nan", "inf", -1.1, 0, "1,10", ""):
            with self.subTest(bad=bad):
                self.setUp()
                self.assert_refused(data=history("2026-12-22", change={"2026-12-15": bad}))

    def test_repeated_or_disordered_days(self):
        keys = sorted(daily.parse(history("2026-12-22")), reverse=True)
        for order in (keys + [keys[-1]], [keys[1], keys[0]] + keys[2:]):
            with self.subTest():
                self.setUp()
                self.assert_refused(data=history("2026-12-22", order=order))

    def test_a_document_type_declaration_is_refused(self):
        data = history("2026-12-22").replace(b"?>\n", b'?>\n<!DOCTYPE x [<!ENTITY a "b">]>', 1)
        self.assert_refused(data=data)

    def test_too_little_history(self):
        self.assert_refused(data=history("2026-12-22", n=100))

    def test_a_half_written_log_line(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        with open(self.dir / "forward_log.jsonl", "ab") as fh:
            fh.write(b'{"kind": "forec')
        before = self.log_bytes()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertEqual(self.log_bytes(), before)
        self.assertTrue(self.notes)

    def test_a_deleted_last_line_is_caught_by_the_second_file(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        kept = self.log_bytes().splitlines(True)[0]
        (self.dir / "forward_log.jsonl").write_bytes(kept)
        self.assertEqual(self.run_at(utc("2026-12-23", 17), "2026-12-23"), 1)
        self.assertEqual(self.log_bytes(), kept)
        self.assertEqual(self.head()["rows"], 6)
        self.assertTrue(self.notes)

    def test_an_edited_line_is_caught_even_on_a_run_with_nothing_to_append(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        path = self.dir / "forward_log.jsonl"
        path.write_text(path.read_text().replace('"demo": false', '"demo": true', 1))
        self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 1)
        self.assertTrue(any("verification" in n for n in self.notes))

    def test_a_lost_second_file_is_not_silently_rebuilt(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        (self.dir / "head.json").unlink()
        before = self.log_bytes()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertEqual(self.log_bytes(), before)

    def test_a_crash_after_the_append_heals_on_the_next_run(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        real = daily.write_atomic

        def crash(path, data):
            if path.name == "head.json":
                raise OSError("power cut")
            real(path, data)

        with mock.patch.object(daily, "write_atomic", crash):
            self.run_at(utc("2026-12-22", 17), "2026-12-22")
        self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
        self.assertEqual((len(self.rows()), self.head()["rows"]), (2, 6))


class NoNetwork(Base):
    def test_failure_is_notified_listed_and_writes_no_row(self):
        self.assertEqual(self.run_at(utc("2026-12-22", 17), data=OSError("no route to host")), 1)
        self.assertFalse((self.dir / "forward_log.jsonl").exists())
        self.assertIn("no route", self.notes[0])
        self.assertIn("no route", next(self.dir.glob("status-*.md")).read_text())

    def test_days_missed_while_offline_are_listed_by_the_next_good_run(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-23", 17), data=OSError("down"))
        self.run_at(utc("2026-12-28", 17), "2026-12-28")
        self.assertEqual(self.missed(), ["2026-12-22", "2026-12-23", "2026-12-24"])

    def test_a_failing_notifier_does_not_hide_the_failure(self):
        def broken(_):
            raise OSError("no notification centre")

        def fetch():
            raise OSError("down")

        self.assertEqual(daily.run(self.dir, fetch=fetch, notify=broken,
                                   clock=lambda: utc("2026-12-22", 17)), 1)
        self.assertIn("down", next(self.dir.glob("status-*.md")).read_text())


class BrokenSideFiles(Base):
    def test_a_damaged_missed_list_is_still_reported(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        (self.dir / "missed.jsonl").write_bytes(b'{"day": "2026')
        self.notes.clear()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertTrue(any("status file not written" in n for n in self.notes))


class FailingErrorFile(Base):
    """The error file is a record, not a gate: losing it must not lose the report."""

    REVISED = {"2026-12-21": 1.9}

    def seed(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.notes.clear()

    def revised_run(self, hour=17):
        return self.run_at(utc("2026-12-22", hour), "2026-12-22", change=self.REVISED)

    def status(self):
        return next(self.dir.glob("status-*.md")).read_text()

    def test_one_failed_append_still_notifies_and_the_change_is_reported_again(self):
        self.seed()
        real, calls = daily._append_error, []

        def once(path, value):
            calls.append(1)
            if len(calls) == 1:
                raise OSError(28, "No space left")
            real(path, value)

        with mock.patch.object(daily, "_append_error", once):
            self.assertEqual(self.revised_run(), 1)
        self.assertTrue(any("changed" in n for n in self.notes))
        self.assertEqual(len(self.rows()), 2)
        self.assertIn("online: forecasts 2,", self.status())
        self.assertEqual(self.revised_run(19), 1)
        self.assertIn("changed", self.status())
        self.assertEqual(self.revised_run(20), 0)

    def test_when_every_write_fails_the_notification_still_goes_out(self):
        self.seed()
        full = mock.Mock(side_effect=OSError(28, "No space left"))
        with mock.patch.object(daily, "write_atomic", full), \
                mock.patch.object(daily, "_append_error", full):
            self.assertEqual(self.revised_run(), 1)
        self.assertTrue(self.notes)
        self.notes.clear()
        self.assertEqual(self.revised_run(19), 1)
        self.assertTrue(any("changed" in n for n in self.notes))

    def test_one_damaged_line_stops_nothing(self):
        self.seed()
        (self.dir / "errors.jsonl").write_bytes(b'{"at": "2026-\xff')
        self.assertEqual(self.revised_run(), 1)
        self.assertTrue(any("changed" in n for n in self.notes))
        self.assertIn("Errors this week: 1", self.status())
        self.assertIn("Damaged lines in errors.jsonl: 1", self.status())
        self.assertEqual(self.revised_run(19), 0)

    def test_dying_between_report_and_memory_repeats_the_report(self):
        self.seed()

        class Died(BaseException):
            pass

        real = daily.write_atomic

        def die(path, data):
            if path.name == "rates.json":
                raise Died
            real(path, data)

        with mock.patch.object(daily, "write_atomic", die), self.assertRaises(Died):
            self.revised_run()
        self.assertTrue(any("changed" in n for n in self.notes))
        self.notes.clear()
        self.assertEqual(self.revised_run(19), 1)
        self.assertTrue(any("changed" in n for n in self.notes))


class Unusable(Base):
    """A fault the person cannot see in the log must reach the notification and status file."""

    def status(self):
        return next(self.dir.glob("status-*.md")).read_text()

    def test_an_error_file_that_is_a_folder_or_read_only_is_named(self):
        for kind in ("folder", "read only"):
            with self.subTest(kind=kind):
                self.setUp()
                self.run_at(utc("2026-12-21", 17), "2026-12-21")
                path = self.dir / "errors.jsonl"
                if kind == "folder":
                    path.mkdir()
                else:
                    path.touch()
                    path.chmod(0o444)
                self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
                self.assertEqual(len(self.rows()), 2)
                self.assertIn("errors.jsonl cannot be read or written", " ".join(self.notes))
                self.assertIn("errors.jsonl cannot be read or written", self.status())

    def test_a_first_failed_append_is_named(self):
        with mock.patch.object(daily, "_append_error", mock.Mock(side_effect=OSError("full"))):
            self.run_at(utc("2026-12-22", 17), data=OSError("down"))
        self.assertIn("errors.jsonl cannot", " ".join(self.notes))
        self.assertIn("errors.jsonl cannot", self.status())

    def test_a_folder_that_cannot_be_created_is_notified(self):
        self.dir.parent.joinpath("data").write_text("a file, not a folder")
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertIn("folder or lock file", " ".join(self.notes))

    def test_a_lock_file_that_cannot_be_opened_is_notified_and_listed(self):
        (self.dir / "run.lock").mkdir(parents=True)
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertIn("folder or lock file", " ".join(self.notes))
        self.assertIn("folder or lock file", self.status())
        self.assertFalse((self.dir / "forward_log.jsonl").exists())

    def test_odd_error_lines_never_stop_the_status_file(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        (self.dir / "errors.jsonl").write_bytes(
            b"[" * 100_000 + b"\n" + b'{"at": 1}\n'
            b'{"at": "2026-12-21T17:00:00Z", "error": "\\ud800"}\n'
            b'{"at": "2025-01-06T17:00:00Z", "error": "old week"}\n')
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 0)
        text = self.status()
        self.assertIn("Errors this week: 1", text)
        self.assertIn("Damaged lines in errors.jsonl: 2", text)
        self.assertNotIn("old week", text)

    def test_a_dead_stderr_does_not_stop_the_report(self):
        with mock.patch("sys.stderr") as err:
            err.write.side_effect = OSError("full")
            self.assertEqual(self.run_at(utc("2026-12-22", 17), data=OSError("down")), 1)
        self.assertIn("down", self.status())


class HeldNotification(Base):
    def test_a_notification_that_failed_is_tried_once_more_and_only_once(self):
        tries = []

        def broken(message):
            tries.append(message)
            raise OSError("no notification centre")

        def go(hour, notify):
            data = history("2026-12-22")
            return daily.run(self.dir, fetch=(lambda: data) if hour > 17 else
                             mock.Mock(side_effect=OSError("down")),
                             clock=lambda: utc("2026-12-22", hour), notify=notify)

        go(17, broken)
        go(19, broken)
        go(20, broken)
        self.assertEqual(len(tries), 2)
        self.assertIn("down", tries[1])
        self.assertTrue(tries[1].startswith("Earlier: "))

    def test_the_retry_reaches_the_person(self):
        self.run_at(utc("2026-12-22", 17), data=OSError("down"))
        self.notes.clear()
        daily.run(self.dir, fetch=mock.Mock(side_effect=OSError("down")),
                  clock=lambda: utc("2026-12-22", 18),
                  notify=mock.Mock(side_effect=OSError("off")))
        self.run_at(utc("2026-12-22", 19), "2026-12-22")
        self.assertEqual(len(self.notes), 1)
        self.assertTrue(self.notes[0].startswith("Earlier: run failed: down"))


class HeldAndFaultGuards(Base):
    def read_only_error_file(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        path = self.dir / "errors.jsonl"
        path.touch()
        path.chmod(0o444)
        self.notes.clear()

    def job(self):
        self.dir.mkdir(exist_ok=True)
        return daily.Run(self.dir, lambda: utc("2026-12-22", 17), self.notes.append)

    def test_a_broken_error_file_is_said_once_a_run(self):
        self.read_only_error_file()
        self.run_at(utc("2026-12-22", 17), data=OSError("down"))
        self.assertEqual(sum("cannot be read or written" in n for n in self.notes), 1)

    def test_the_broken_error_file_message_is_held_if_it_cannot_be_shown(self):
        self.read_only_error_file()
        daily.run(self.dir, fetch=mock.Mock(side_effect=OSError("down")),
                  clock=lambda: utc("2026-12-22", 17),
                  notify=mock.Mock(side_effect=OSError("off")))
        self.assertIn("cannot be read or written", " ".join(self.job().held()))

    def test_holding_a_message_keeps_the_earlier_ones(self):
        job = self.job()
        job.hold("first")
        job.hold("second")
        self.assertEqual(job.held(), ["first", "second"])

    def test_a_message_that_cannot_be_held_does_not_stop_the_run(self):
        with mock.patch.object(daily, "write_atomic", mock.Mock(side_effect=OSError("full"))):
            self.job().hold("lost")

    def test_a_damaged_held_file_is_ignored(self):
        job = self.job()
        for content, kept in (("{not json", []), ("5", []), ('[1, "x", null]', ["x"]),
                              ("[" * 100_000, [])):
            with self.subTest(content=content):
                job.pending.write_text(content)
                self.assertEqual(job.held(), kept)

    def test_a_missed_list_without_the_second_file_is_refused(self):
        self.dir.mkdir()
        (self.dir / "missed.jsonl").write_text('{"day": "2026-12-18"}\n')
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertFalse((self.dir / "forward_log.jsonl").exists())


class WrongClockAndBadFiles(Base):
    def test_a_clock_set_ahead_lists_no_day_as_missed(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.assertEqual(self.run_at(utc("2027-01-22", 17), "2026-12-22"), 1)
        self.assertEqual(self.missed(), [])
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        self.assertEqual([r["as_of"] for r in self.rows()], ["2026-12-21", "2026-12-22"])
        self.assertEqual(self.missed(), [])

    def test_a_first_run_with_the_clock_ahead_does_not_hide_later_missed_days(self):
        self.run_at(utc("2027-01-22", 17), "2026-12-21")
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-23", 17), "2026-12-23")
        self.assertEqual(self.missed(), ["2026-12-22"])

    def test_a_rate_outside_the_plausible_range_is_refused(self):
        for bad in (0.49, 2.01, 110.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                daily.parse(history("2026-12-22", change={"2026-12-15": bad}))
        daily.parse(history("2026-12-22", change={"2026-12-15": 0.83, "2026-12-16": 1.6}))

    def test_an_oversized_download_is_refused_without_reading_it_all(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.side_effect = lambda n: b"x" * n
        with mock.patch.object(daily, "MAX_BYTES", 10), \
                mock.patch("urllib.request.urlopen", return_value=response), \
                self.assertRaisesRegex(ValueError, "larger than"):
            daily.fetch_ecb()
        response.__enter__.return_value.read.assert_called_once_with(11)

    def test_a_changed_or_removed_rates_file_is_refused(self):
        for how in ("edited", "removed"):
            with self.subTest(how=how):
                self.setUp()
                self.run_at(utc("2026-12-21", 17), "2026-12-21")
                path = self.dir / "rates.json"
                if how == "edited":
                    path.write_text(path.read_text().replace("1.1", "1.2", 1))
                else:
                    path.unlink()
                before = self.log_bytes()
                self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
                self.assertEqual(self.log_bytes(), before)
                self.assertIn("rates.json", " ".join(self.notes))

    def test_a_crash_between_the_head_and_the_rates_file_heals(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        real = daily.write_atomic

        def crash(path, data):
            if path.name == "rates.json":
                raise OSError("power cut")
            real(path, data)

        with mock.patch.object(daily, "write_atomic", crash):
            self.run_at(utc("2026-12-22", 17), "2026-12-22")
        self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
        self.assertEqual(len(self.rows()), 2)

    def test_a_log_with_rows_is_refused_when_both_side_files_are_gone(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        (self.dir / "head.json").unlink()
        (self.dir / "rates.json").unlink()
        before = self.log_bytes()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertEqual(self.log_bytes(), before)

    def test_deleting_the_log_and_head_together_is_not_a_silent_restart(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        (self.dir / "forward_log.jsonl").unlink()
        (self.dir / "head.json").unlink()
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
        self.assertFalse((self.dir / "forward_log.jsonl").exists())

    def test_the_readme_repair_makes_a_half_written_log_usable(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        path = self.dir / "forward_log.jsonl"
        with open(path, "ab") as fh:
            fh.write(b'{"kind": "forec')
        readme = (HERE / "README.md").read_text()
        code = readme.split("python3 -B -c '")[1].split("'\n")[0]
        subprocess.run([sys.executable, "-B", "-c", code], cwd=self.dir, check=True)
        self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 0)
        self.assertEqual(len(self.rows()), 2)


def breaks(rule):
    """The recorder's probability function, failing for one rule."""
    real = daily.probability

    def fake(name, closes):
        if name == rule:
            raise ValueError("boom")
        return real(name, closes)
    return mock.patch.object(daily, "probability", fake)


class ThreeRules(Base):
    NAMES = ("online", "reversal-v1", "base-rate-v1")

    def test_one_row_for_each_rule_from_the_same_rates_and_the_same_moment(self):
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        rows = self.lines("forward_log.jsonl")
        self.assertEqual([r["forecaster"] for r in rows], list(self.NAMES))
        same = {(r["series"], r["as_of"], r["reference_date"], r["resolves_on"],
                 r["prior_close"], r["logged_at"]) for r in rows}
        self.assertEqual(len(same), 1)

    def test_each_rule_is_the_one_the_history_test_scored(self):
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        rates = daily.parse(history("2026-12-22"))
        closes = [rates[d] for d in sorted(rates)]
        # The base rate counts from the first rate in the file, not the last 260.
        self.assertNotEqual(history_test.base_rate(closes), history_test.base_rate(closes[-260:]))
        self.assertEqual({r["forecaster"]: r["p_up"] for r in self.lines("forward_log.jsonl")},
                         {"online": forward.suggest(closes[-260:]),
                          "reversal-v1": history_test.reversal(closes),
                          "base-rate-v1": history_test.base_rate(closes)})

    def test_one_failing_rule_loses_nothing_and_is_tried_again(self):
        for broken in self.NAMES:
            with self.subTest(broken=broken):
                self.setUp()
                with breaks(broken):
                    self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
                before = self.log_bytes()
                others = [x for x in self.NAMES if x != broken]
                self.assertEqual([r["forecaster"] for r in self.lines("forward_log.jsonl")], others)
                self.assertTrue(any(broken in n and "boom" in n for n in self.notes))
                self.assertEqual(self.head()["rows"], 2)
                self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
                self.assertTrue(self.log_bytes().startswith(before))
                self.assertEqual([r["forecaster"] for r in self.lines("forward_log.jsonl")],
                                 others + [broken])

    def test_a_rule_that_never_logged_its_day_is_marked_missed_and_no_other(self):
        with breaks("reversal-v1"):
            self.run_at(utc("2026-12-22", 17), "2026-12-22")
        self.run_at(utc("2026-12-23", 17), "2026-12-23")
        self.run_at(utc("2026-12-23", 19), "2026-12-23")
        self.assertEqual([self.missed(x) for x in self.NAMES], [[], ["2026-12-22"], []])
        text = next(self.dir.glob("status-*.md")).read_text()
        self.assertIn("reversal-v1: forecasts 1, scored 0 of 250, open 1, missed days 1: "
                      "2026-12-22", text)
        for name in ("online", "base-rate-v1"):
            self.assertIn(f"{name}: forecasts 2, scored 0 of 250, open 2, missed days 0\n", text)

    def test_a_day_nobody_logged_is_one_notification_and_one_line_per_rule(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-23", 17), "2026-12-23")
        self.assertEqual([self.missed(x) for x in self.NAMES], [["2026-12-22"]] * 3)
        (note,) = [n for n in self.notes if "missed" in n]
        for name in self.NAMES:
            self.assertIn(name, note)

    def test_a_score_that_cannot_be_taken_for_one_rule_does_not_stop_the_others(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        real = forward.resolve

        def fail_first(path, forecast_id, *a, **kw):
            if forecast_id == 1:
                raise OSError("disk")
            return real(path, forecast_id, *a, **kw)

        with mock.patch.object(forward, "resolve", fail_first):
            self.assertEqual(self.run_at(utc("2026-12-23", 17), "2026-12-23"), 1)
        self.assertEqual([len(self.rows("resolution", x)) for x in self.NAMES], [0, 1, 1])
        self.assertTrue(any("online" in n and "disk" in n for n in self.notes))

    def test_a_row_cut_by_a_full_disk_is_not_remembered_and_the_repair_works(self):
        for cut in self.NAMES:
            with self.subTest(cut=cut):
                self.setUp()
                self.run_at(utc("2026-12-21", 17), "2026-12-21")
                before = self.log_bytes()
                real = forward.predict

                def full(path, *a, **kw):
                    real(path, *a, **kw)
                    if a[5] == cut:  # the row lands without its newline
                        Path(path).write_bytes(Path(path).read_bytes()[:-1])
                        raise OSError(28, "No space left")

                with mock.patch.object(forward, "predict", full):
                    self.assertEqual(self.run_at(utc("2026-12-22", 17), "2026-12-22"), 1)
                log = self.log_bytes()
                self.assertFalse(log.endswith(b"\n"))
                # The repair the README documents: drop only the unfinished end.
                kept = log[:log.rfind(b"\n") + 1]
                (self.dir / "forward_log.jsonl").write_bytes(kept)
                self.assertEqual(self.run_at(utc("2026-12-22", 19), "2026-12-22"), 0)
                self.assertTrue(self.log_bytes().startswith(kept))
                self.assertTrue(kept.startswith(before))
                self.assertEqual([len(self.rows(rule=x)) for x in self.NAMES], [2, 2, 2])
                self.assertEqual(forward.verify(self.dir / "forward_log.jsonl"), [])

    def test_a_rate_that_never_appeared_is_reported_for_every_forecast_waiting_on_it(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        keys = [k for k in sorted(daily.parse(history("2026-12-23")), reverse=True)
                if k != "2026-12-22"]
        self.notes.clear()
        self.assertEqual(self.run_at(utc("2026-12-23", 17), data=history("2026-12-23", order=keys)), 1)
        self.assertIn("cannot score forecast 1 (online), 2 (reversal-v1), 3 (base-rate-v1): "
                      "a rate is absent", self.notes)
        self.assertEqual([self.rows("resolution", x) for x in self.NAMES], [[], [], []])

    def test_a_row_of_another_rule_in_the_log_is_left_alone(self):
        self.run_at(utc("2026-12-21", 17), "2026-12-21")
        forward.predict(self.dir / "forward_log.jsonl", daily.SERIES, 1.1, "2026-12-21",
                        "2026-12-23", 0.55, "momentum-v1", now=utc("2026-12-21", 18),
                        reference_date="2026-12-22")
        self.run_at(utc("2026-12-22", 17), "2026-12-22")
        self.assertEqual(self.run_at(utc("2026-12-23", 17), "2026-12-23"), 0)
        self.assertEqual(self.rows("resolution", "momentum-v1"), [])
        self.assertEqual(len(self.rows("resolution")), 1)

    def test_a_rate_published_late_does_not_change_a_result_already_read(self):
        def go(day, without=None):
            keys = [k for k in sorted(daily.parse(history(day)), reverse=True) if k != without]
            self.run_at(utc(day, 17), data=history(day, order=keys))

        go("2026-12-14")
        # The 15th is left out of the file, so the first forecast cannot be scored yet.
        for day in ("2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"):
            go(day, without="2026-12-15")
        def read():
            with mock.patch.object(forward, "MIN_RESOLVED", 3):
                z = forward.score(self.dir / "forward_log.jsonl", series=daily.SERIES,
                                  forecaster="online")
            return z["resolved"], (z["read_at"], z["brier"])

        scored, before = read()
        self.assertEqual((scored, before[0]), (3, 3))
        go("2026-12-23")  # the late rate arrives, and the oldest forecast is scored with it
        scored, after = read()
        self.assertEqual(scored, 5)
        self.assertIn(1, [r["forecast"] for r in self.rows("resolution")])
        self.assertEqual(after, before)

    def test_the_status_count_reads_sensibly_from_the_first_reading_on(self):
        for day in ("2026-12-21", "2026-12-22", "2026-12-23", "2026-12-28", "2026-12-29"):
            self.run_at(utc(day, 17), day)
        status = lambda: max(self.dir.glob("status-*.md")).read_text()
        self.assertIn("scored 3 of 250", self.run_status(250))
        self.assertIn("scored 3 of 4", self.run_status(4))
        for needed in (2, 3):
            text = self.run_status(needed)
            self.assertNotIn(f"of {needed}", text)
            self.assertIn(f"past the {needed} a first reading needs", text)

    def run_status(self, needed):
        with mock.patch.object(forward, "MIN_RESOLVED", needed):
            self.run_at(utc("2026-12-29", 18), "2026-12-29")
        return max(self.dir.glob("status-*.md")).read_text()

    def old_folder(self):
        """A folder as the one-rule recorder left it: online rows and unnamed missed days."""
        with mock.patch.object(daily, "RULES", ("online",)):
            self.run_at(utc("2026-12-18", 17), "2026-12-18")
            self.run_at(utc("2026-12-22", 17), "2026-12-22")
        head = self.head()
        head.pop("since", None)
        (self.dir / "head.json").write_text(json.dumps(head))
        (self.dir / "missed.jsonl").write_text('{"day": "2026-12-21", "reason": "old"}\n')

    def test_an_older_folder_keeps_its_rows_and_the_new_rules_start_when_added(self):
        self.old_folder()
        before = self.log_bytes()
        self.notes.clear()
        self.assertEqual(self.run_at(utc("2026-12-23", 17), "2026-12-23"), 0)
        self.assertTrue(self.log_bytes().startswith(before))
        self.assertEqual([self.missed(x) for x in self.NAMES], [["2026-12-21"], [], []])
        self.assertEqual([len(self.rows(rule=x)) for x in self.NAMES], [3, 1, 1])
        self.assertIn("online: forecasts 3, scored 1 of 250, open 2, missed days 1: 2026-12-21",
                      next(self.dir.glob("status-*.md")).read_text())
        self.run_at(utc("2026-12-28", 17), "2026-12-28")
        self.assertEqual(self.missed("base-rate-v1"), ["2026-12-24"])

    def test_adding_rules_with_the_clock_ahead_does_not_hide_their_missed_days(self):
        self.old_folder()
        self.run_at(utc("2027-01-22", 17), "2026-12-22")
        self.run_at(utc("2026-12-22", 19), "2026-12-22")
        self.run_at(utc("2026-12-28", 17), "2026-12-28")
        self.assertEqual(self.missed("reversal-v1"), ["2026-12-23", "2026-12-24"])


class LaunchAgent(unittest.TestCase):
    def test_weekdays_at_ten_and_noon_from_the_internal_disk_copy(self):
        raw = (HERE / "launchd" / "com.tylersp7.paperlab.daily.plist").read_bytes()
        plist = plistlib.loads(raw)
        times = {(x["Weekday"], x["Hour"], x["Minute"]) for x in plist["StartCalendarInterval"]}
        self.assertEqual(times, {(d, h, 0) for d in range(1, 6) for h in (10, 12)})
        command = " ".join(plist["ProgramArguments"])
        self.assertIn('"$HOME/paper-lab-record/app/daily.py"', command)
        self.assertNotIn(b"/Users/", raw)
        self.assertNotIn("RunAtLoad", plist)

    def test_a_missing_or_broken_copy_of_the_program_shows_a_notification(self):
        plist = plistlib.loads((HERE / "launchd" / "com.tylersp7.paperlab.daily.plist").read_bytes())
        script = plist["ProgramArguments"][2]
        with tempfile.TemporaryDirectory() as home:
            seen = Path(home) / "shown"
            fake = script.replace("/usr/bin/osascript", f'echo >> "{seen}"; true')
            app = Path(home) / "paper-lab-record" / "app"
            for source, shown, fails in (
                    (None, True, True), ("import nothing_here", True, True),
                    ("if __name__ == '__main__':\n    raise SystemExit(1)", False, True),
                    ("", False, False)):
                with self.subTest(source=source):
                    seen.unlink(missing_ok=True)
                    if source is not None:
                        app.mkdir(parents=True, exist_ok=True)
                        (app / "daily.py").write_text(source)
                    done = subprocess.run(["/bin/sh", "-c", fake], env={"HOME": home}, cwd="/")
                    self.assertEqual(seen.exists(), shown)
                    self.assertEqual(done.returncode != 0, fails)


if __name__ == "__main__":
    unittest.main()
