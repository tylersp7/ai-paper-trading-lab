"""Record and score one paper forecast a day for each rule on the ECB euro/dollar rate.

Source: ECB statistics. Standard library only, no AI, no broker, account, order or money.
One run downloads the ECB history file, checks it, adds at most one forecast per rule to the
hash-chained log, scores the forecasts whose outcome is published, and lists missed days.
It never rewrites a logged line and never fills a missed day in later. Unix only.
"""

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import forward

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"
NS = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}"
SERIES = "ECB EUR/USD reference rate"
# The rules of the history test, except momentum-v1, which its result leaves out.
RULES = ("online", "reversal-v1", "base-rate-v1")
NOTE = "Source: ECB statistics"
CLOSES = 260
PUBLISHED = time(15, 30, tzinfo=timezone.utc)  # ECB posts about 16:00 CET (15:00 UTC or earlier)
DEADLINE = time(12, 0, tzinfo=timezone.utc)  # on D+1, before that day's rate is public
MAX_BYTES = 50_000_000  # the real history file is a small fraction of this
RATE_RANGE = (0.5, 2.0)  # EUR/USD has stayed well inside this since 1999
DEFAULT_DIR = Path.home() / "paper-lab-record" / "data"


def recorders(row):
    """True for a forecast row carrying the recorder's note. A marker, not proof."""
    return row.get("note") == NOTE


def _easter(year):
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (8 * b + 13) // 25 + 15) % 30
    el = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    n = h + el - 7 * ((a + 11 * h + 22 * el) // 451) + 114
    return date(year, n // 31, n % 31 + 1)


def is_ecb_day(d):
    """A weekday that is not a TARGET closing day, per the ECB's T2 page."""
    easter = _easter(d.year)
    return (d.weekday() < 5
            and (d.month, d.day) not in ((1, 1), (5, 1), (12, 25), (12, 26))
            and d not in (easter - timedelta(2), easter + timedelta(1)))


def _step(d, by):
    d += timedelta(by)
    while not is_ecb_day(d):
        d += timedelta(by)
    return d


def expected_day(now):
    """The newest ECB day whose rate should be public at `now`."""
    today = now.date()
    if is_ecb_day(today) and now.timetz() >= PUBLISHED:
        return today
    return _step(today, -1)


def deadline(d):
    return datetime.combine(_step(d, 1), DEADLINE)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch_ecb():
    request = urllib.request.Request(URL, headers={"User-Agent": "paper-lab-recorder"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return _bounded(response.read(MAX_BYTES + 1))


def _bounded(data):
    if len(data) > MAX_BYTES:
        raise ValueError(f"rate file is larger than {MAX_BYTES} bytes")
    return data


def notify_mac(message):
    subprocess.run(["/usr/bin/osascript", "-e", "on run argv",
                    "-e", 'display notification (item 1 of argv) with title "Paper Lab"',
                    "-e", "end run", message[:200]], check=True, timeout=30)


def write_atomic(path, data):
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(temp, path)


def _write_json(path, value):
    write_atomic(path, (json.dumps(value, sort_keys=True) + "\n").encode())


def _read_lines(path):
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _add_line(path, value):
    lines = _read_lines(path) + [value]
    write_atomic(path, "".join(json.dumps(x, sort_keys=True) + "\n" for x in lines).encode())


def _say(message):
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):  # a full disk must not stop the run
        pass


def _append_error(path, value):
    """Append without reading the old lines, so one damaged line cannot block new ones."""
    with open(path, "a+b") as fh:
        start = b""
        if fh.tell():
            fh.seek(-1, os.SEEK_END)
            start = b"" if fh.read(1) == b"\n" else b"\n"
        fh.write(start + (json.dumps(value, sort_keys=True) + "\n").encode())
        fh.flush()
        os.fsync(fh.fileno())


def _read_errors(path):
    """(entries, count of damaged lines). Never raises for bad content."""
    entries, damaged = [], 0
    try:
        lines = path.read_bytes().splitlines() if path.exists() else []
    except OSError:
        return [], 0  # the status file says separately that the file cannot be used
    for line in lines:
        try:
            x = json.loads(line)
            when = datetime.strptime(x["at"], forward.STAMP)
            text = str(x["error"]).encode("utf-8", "replace").decode()
            entries.append((when, x["at"], text))
        except (ValueError, KeyError, TypeError, RecursionError):
            damaged += 1
    return entries, damaged


def parse(data):
    """{day: USD rate} from the ECB history file, or ValueError. Newest day comes first."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("rate file declares a document type")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as err:
        raise ValueError(f"rate file is incomplete or not XML: {err}") from None
    rates, previous = {}, None
    for node in root.iter(NS + "Cube"):
        day = node.get("time")
        if day is None:
            continue
        parsed = date.fromisoformat(day)
        if parsed.isoformat() != day or (previous and parsed >= previous):
            raise ValueError(f"rate file dates are repeated or out of order at {day}")
        previous = parsed
        usd = [c.get("rate") for c in node if c.get("currency") == "USD"]
        try:
            (value,) = [float(x) for x in usd]
        except (TypeError, ValueError):
            raise ValueError(f"rate file has no single USD number on {day}") from None
        if not RATE_RANGE[0] <= value <= RATE_RANGE[1]:
            raise ValueError(f"rate file has a bad USD number on {day}")
        rates[day] = value
    if not rates:
        raise ValueError("rate file holds no rates")
    return rates


def probability(name, closes):
    """One rule's probability, from every close up to day D, oldest first."""
    if name == "online":
        return forward.suggest(closes[-CLOSES:])
    import history_test  # it imports this module, so only when it is needed
    return history_test.RULES[name](closes)


class Run:
    def __init__(self, folder, clock, notify):
        self.dir, self.clock, self.notify = Path(folder), clock, notify
        self.log = self.dir / "forward_log.jsonl"
        self.head = self.dir / "head.json"
        self.failed = False
        self.pending = self.dir / "pending_notifications.json"
        self.error_file_fault = None

    def problem(self, message):
        """Notify, record and print, each on its own. True when the report reached the file."""
        self.failed = True
        try:
            self.notify(message)
        except Exception as err:
            _say(f"notification failed: {err}")
            self.hold(message)
        recorded = False
        try:
            now = self.clock().astimezone(timezone.utc)
            _append_error(self.dir / "errors.jsonl",
                          dict(at=now.strftime(forward.STAMP), error=message))
            recorded = True
        except Exception as err:
            _say(f"errors.jsonl not written: {err}")
            self.error_file_broken(err)
        _say(message)
        return recorded

    def error_file_broken(self, err):
        """Said once a run, by notification and in the status file."""
        if self.error_file_fault:
            return
        self.error_file_fault = f"errors.jsonl cannot be read or written: {err}"
        self.failed = True
        try:
            self.notify(self.error_file_fault)
        except Exception as fail:
            _say(f"notification failed: {fail}")
            self.hold(self.error_file_fault)

    def check_error_file(self):
        path = self.dir / "errors.jsonl"
        if os.path.lexists(path):
            try:
                with open(path, "a+b") as fh:
                    fh.seek(0)
                    fh.read(1)
            except OSError as err:
                self.error_file_broken(err)

    def hold(self, message):
        """Keep a notification that could not be shown, for one more try next run."""
        try:
            write_atomic(self.pending, json.dumps(self.held() + [message]).encode())
        except Exception as err:
            _say(f"could not keep the notification: {err}")

    def held(self):
        try:
            found = json.loads(self.pending.read_text())
            return [x for x in found if isinstance(x, str)]
        except (OSError, ValueError, TypeError, RecursionError):
            return []

    def retry_held(self):
        """Once only: the list is dropped before trying, and a second failure is not kept."""
        messages = self.held()
        try:
            self.pending.unlink()
        except FileNotFoundError:
            return
        except OSError as err:
            _say(f"could not clear held notifications: {err}")
            return
        for message in messages:
            try:
                self.notify(f"Earlier: {message}")
            except Exception as err:
                _say(f"notification failed again: {err}")

    def check_log(self):
        """The log must verify and still begin with what the second file remembers."""
        bad = forward.verify(self.log)
        if bad:
            raise ValueError("log fails verification: " + "; ".join(bad))
        rows = forward.read(self.log)
        if not self.head.exists():
            if rows or any((self.dir / x).exists() for x in ("rates.json", "missed.jsonl")):
                raise ValueError("head.json is missing but the log or its files are not empty")
            start = expected_day(self.clock()).isoformat()
            _write_json(self.head, dict(start=start, since={}, rows=0, last_hash=forward.GENESIS))
        head = json.loads(self.head.read_text())
        n = head["rows"]
        if len(rows) < n or (n and rows[n - 1]["hash"] != head["last_hash"]):
            raise ValueError("log lines were removed or replaced: head.json remembers "
                             f"{n} rows and the log no longer matches")
        if "since" not in head:  # a folder from when only the online rule was recorded
            today = expected_day(self.clock()).isoformat()
            head["since"] = {x: today for x in RULES if x != "online"}
            _write_json(self.head, head)
        self.report_strays()

    def report_strays(self):
        """Name, once each, a row the recorder did not write. The status file keeps count."""
        known = {text for _, _, text in _read_errors(self.dir / "errors.jsonl")[0]}
        for r in self.forecasts():
            message = (f"a row the recorder did not write is in the log: forecast {r['id']} "
                       f"({r['forecaster']}, for {r['as_of']})")
            if not recorders(r) and message not in known:
                self.problem(message)

    def save_head(self):
        """Never remember a log that does not verify: the documented repair trims its end."""
        bad = forward.verify(self.log)
        if bad:
            raise ValueError("log fails verification, head.json not updated: " + "; ".join(bad))
        head, rows = json.loads(self.head.read_text()), forward.read(self.log)
        head.update(rows=len(rows), last_hash=rows[-1]["hash"] if rows else forward.GENESIS)
        _write_json(self.head, head)

    def forecasts(self):
        return [r for r in forward.read(self.log) if r["kind"] == "forecast"
                and r["series"] == SERIES and r["forecaster"] in RULES and not r["demo"]]

    def list_missed(self):
        """A rule's day is missed once it is too late. Call only after the file confirmed
        the date."""
        now = self.clock()
        head = json.loads(self.head.read_text())
        starts = {x: head["since"].get(x, head["start"]) for x in RULES}
        rows = self.forecasts()
        have = {(r["forecaster"], r["as_of"]) for r in rows if recorders(r)}
        typed = {(r["forecaster"], r["as_of"]) for r in rows if not recorders(r)}
        have |= {(x.get("forecaster", "online"), x["day"])
                 for x in _read_lines(self.dir / "missed.jsonl")}
        d = date.fromisoformat(min(starts.values()))
        while now >= deadline(d):
            day = d.isoformat()
            names = [x for x in RULES if starts[x] <= day and (x, day) not in have]
            if names:
                late = "before 12:00 UTC on the next ECB day"
                reasons = {}
                for name in names:
                    reason = (f"the recorder logged no forecast {late}; a hand-typed one was "
                              "logged" if (name, day) in typed else
                              f"no forecast was logged {late}")
                    _add_line(self.dir / "missed.jsonl",
                              dict(day=day, forecaster=name, reason=reason))
                    reasons.setdefault(reason, []).append(name)
                for reason, who in reasons.items():
                    self.problem(f"missed day {d} for {', '.join(who)}: {reason}")
            d = _step(d, 1)

    def keep_rates(self, data):
        """Keep the raw copy, then return rates as first seen. Later changes are reported."""
        raw = self.dir / "raw"
        raw.mkdir(exist_ok=True)
        digest = sha(data)
        if not list(raw.glob(f"*{digest}.xml.gz")):
            stamp = self.clock().astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            write_atomic(raw / f"{stamp}-{digest}.xml.gz", gzip.compress(data))
        rates = parse(data)
        newest, want = next(iter(rates)), expected_day(self.clock()).isoformat()
        if newest != want:
            raise ValueError(f"rate file ends {newest}, expected {want}")
        if len(rates) < CLOSES:
            raise ValueError(f"rate file has {len(rates)} days, need {CLOSES}")
        path = self.dir / "rates.json"
        head = json.loads(self.head.read_text())
        current = sha(path.read_bytes()) if path.exists() else None
        if "rates" in head and current not in head["rates"]:
            raise ValueError("rates.json was changed or removed: it does not match head.json")
        seen = json.loads(path.read_text()) if path.exists() else dict(first={}, reported={})
        first, reported = seen["first"], seen["reported"]
        changed = [d for d, v in first.items() if rates.get(d) != v and reported.get(d, v) != rates.get(d)]
        before = dict(reported)
        for d in changed:
            reported[d] = rates.get(d)
        for d, v in rates.items():
            first.setdefault(d, v)
        if changed:
            listed = ", ".join(sorted(changed, reverse=True)[:5])
            # Report first, remember second: a failure repeats the report, never loses it.
            if not self.problem(f"ECB changed or dropped {len(changed)} past rate(s), kept "
                                f"the first values: {listed}"):
                seen["reported"] = before
        # head.json first, naming both the old and the new file, so a crash between heals.
        new = (json.dumps(seen, sort_keys=True) + "\n").encode()
        head = json.loads(self.head.read_text())
        head["rates"] = [current, sha(new)]
        head["start"] = min(head["start"], want)  # never later than a date the file confirms
        head["since"] = {k: min(v, want) for k, v in head["since"].items()}
        _write_json(self.head, head)
        write_atomic(path, new)
        head["rates"] = [head["rates"][1]]  # the old file is no longer acceptable
        _write_json(self.head, head)
        return first

    def forecast(self, rates):
        """Every rule that has no row yet for today, from the same rates and the same moment.
        A rule that fails is reported and costs no other rule its row."""
        now = self.clock()
        d = expected_day(now)
        have = {r["forecaster"] for r in self.forecasts()
                if r["as_of"] == d.isoformat() and recorders(r)}
        todo = [x for x in RULES if x not in have]
        if not todo:
            return
        if now >= deadline(d):
            self.problem(f"refused: too late to forecast {d}")
            return
        closes = [rates[x] for x in sorted(rates) if x <= d.isoformat()]
        ref = _step(d, 1)
        for name in todo:
            try:
                forward.predict(self.log, SERIES, closes[-1], d.isoformat(),
                                _step(ref, 1).isoformat(), probability(name, closes), name,
                                now=now, reference_date=ref.isoformat(), note=NOTE)
            except Exception as err:
                self.problem(f"no {name} forecast for {d}: {err}")

    def resolve(self, rates):
        done = {r["forecast"] for r in forward.read(self.log) if r["kind"] == "resolution"}
        newest = expected_day(self.clock()).isoformat()
        absent = []
        for r in self.forecasts():
            if r["id"] in done or r["resolves_on"] > newest:
                continue
            ref, end = rates.get(r["reference_date"]), rates.get(r["resolves_on"])
            if ref is None or end is None:
                absent.append(f"{r['id']} ({r['forecaster']})")
                continue
            try:
                forward.resolve(self.log, r["id"], end, now=self.clock(), reference_close=ref)
            except Exception as err:
                self.problem(f"cannot score forecast {r['id']} ({r['forecaster']}): {err}")
        if absent:
            self.problem(f"cannot score forecast {', '.join(absent)}: a rate is absent")

    def status(self):
        """Counts and errors only. No score is shown here before the 250 minimum."""
        now = self.clock().astimezone(timezone.utc)
        year, week, _ = now.isocalendar()
        lines = [f"# Paper Lab status, week {year}-W{week:02d}", "", NOTE + ".",
                 f"Updated {now.strftime(forward.STAMP)}.", ""]
        missed = _read_lines(self.dir / "missed.jsonl")
        for name in RULES:
            try:
                z = forward.score(self.log, series=SERIES, forecaster=name)
                done, needed = z["resolved"], z["needed"]
                of = (f"{done} of {needed}" if done < needed else
                      f"{done}, past the {needed} a first reading needs")
                counts = (f"forecasts {done + z['unresolved']}, scored {of}, "
                          f"open {z['unresolved']}")
            except (ValueError, KeyError) as err:
                counts = f"log cannot be counted: {err}"
            gaps = [x["day"] for x in missed if x.get("forecaster", "online") == name]
            lines.append(f"- {name}: {counts}, missed days {len(gaps)}"
                         + (": " + ", ".join(gaps) if gaps else ""))
        try:
            strays = sum(not recorders(r) for r in self.forecasts())
        except (OSError, ValueError, KeyError):
            strays = 0  # the lines above already say the log cannot be counted
        if strays:
            lines.append(f"Rows the recorder did not write: {strays}")
        entries, damaged = _read_errors(self.dir / "errors.jsonl")
        errors = [(at, text) for when, at, text in entries
                  if when.isocalendar()[:2] == (year, week)]
        lines += ["", f"Errors this week: {len(errors)}"]
        if self.error_file_fault:
            lines.append(self.error_file_fault + ". This count may be incomplete.")
        lines += [f"- {at} {text}" for at, text in errors]
        if damaged:
            lines.append(f"Damaged lines in errors.jsonl: {damaged}")
        write_atomic(self.dir / f"status-{year}-W{week:02d}.md", ("\n".join(lines) + "\n").encode())


def run(folder, fetch=fetch_ecb, clock=None, notify=notify_mac):
    """One run. Returns 0, or 1 when anything was refused, missed, changed or broken."""
    clock = clock or (lambda: datetime.now(timezone.utc))
    job = Run(folder, clock, notify)
    try:
        job.dir.mkdir(parents=True, exist_ok=True)
        lock = open(job.dir / "run.lock", "a")
    except OSError as err:
        job.problem(f"run not started, the folder or lock file cannot be used: {err}")
        try:
            job.status()
        except Exception as fail:
            _say(f"status file not written: {fail}")
        return 1
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job.retry_held()
        job.check_error_file()
        try:
            job.check_log()
            rates = job.keep_rates(fetch())
            job.list_missed()  # only once the file confirms the clock is not wrong
            job.forecast(rates)
            job.resolve(rates)
            job.save_head()
        except Exception as err:  # anything unexpected must reach the person, not vanish
            job.problem(f"run failed: {err}")
        try:
            job.status()
        except Exception as err:
            job.problem(f"status file not written: {err}")
    return 1 if job.failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", default=str(DEFAULT_DIR),
                    help="where the log and its files live (use a throwaway folder for a dry run)")
    return run(ap.parse_args(argv).dir)


if __name__ == "__main__":
    sys.exit(main())
