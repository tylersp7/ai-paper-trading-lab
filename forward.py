"""Hand-run forward forecast log. Standard library only.

Append-only JSON lines. Each record carries the SHA-256 of the one before it, so
an edit or a deleted middle line is detectable. A forecast is stamped with the
clock when it is logged and is refused unless its outcome date is still ahead.
Nothing here fetches data, reads an account, places an order or runs on a timer.
It can be run by hand, one command at a time; daily.py is the script that downloads
the public ECB rate and calls it once a day.
Unix only: appends take an fcntl.flock lock, which Windows does not provide.
"""

import argparse
import fcntl
import hashlib
import json
import math
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import evaluate as e
import hygiene as h

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "forward_log.jsonl"
GENESIS = "0" * 64
MIN_RESOLVED = 250  # pre-registered in docs/RESEARCH-PLAN.md before any forward row
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _num(x):
    return type(x) in (int, float) and math.isfinite(x)


def _day(text, what):
    """Parse a date and accept only its canonical form, YYYY-MM-DD.

    Python 3.11+ also parses 20261223 and 2026-W52-3 as the same day, which would let
    one price move be logged under several spellings.
    """
    try:
        parsed = date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be an ISO date like 2026-12-21") from None
    if parsed.isoformat() != text:
        raise ValueError(f"{what} must be written as YYYY-MM-DD, not {text!r}")
    return parsed


def _canonical_day(text):
    try:
        _day(text, "date")
    except ValueError:
        return False
    return True


def _canonical_stamp(text):
    try:
        return datetime.strptime(text, STAMP).strftime(STAMP) == text
    except (TypeError, ValueError):
        return False


def _hash(record):
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def read(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _question(r):
    """One price move, one forecaster: as_of is deliberately not part of the key."""
    return (r["series"], r["forecaster"], r["reference_date"], r["resolves_on"])


def _problems(rows):
    problems = []
    prev = GENESIS
    forecasts = {}
    resolved = set()
    questions = set()
    for n, r in enumerate(rows, 1):
        if r.get("prev_hash") != prev:
            problems.append(f"line {n}: chain broken (line removed or reordered)")
        if r.get("hash") != _hash(r):
            problems.append(f"line {n}: content changed after it was written")
        prev = r.get("hash")
        for key in ("as_of", "reference_date", "resolves_on"):
            if r.get("kind") == "forecast" and not _canonical_day(r.get(key)):
                problems.append(f"line {n}: {key} {r.get(key)!r} is not canonical YYYY-MM-DD")
        for key in ("logged_at", "resolved_at"):
            if key in r and not _canonical_stamp(r[key]):
                problems.append(f"line {n}: {key} {r[key]!r} is not canonical")
        if r.get("kind") == "forecast":
            if r["id"] in forecasts:
                problems.append(f"line {n}: duplicate id {r['id']}")
            elif r["id"] != len(forecasts) + 1:
                problems.append(f"line {n}: id {r['id']} out of sequence")
            forecasts.setdefault(r["id"], r)
            q = _question(r)
            if q in questions:
                problems.append(f"line {n}: same question already logged for this forecaster")
            questions.add(q)
            if r["logged_at"][:10] >= r["resolves_on"]:
                problems.append(f"line {n}: logged on or after its resolution date")
        elif r.get("kind") == "resolution":
            f = forecasts.get(r["forecast"])
            if f is None:
                problems.append(f"line {n}: resolves a forecast that is not above it")
            elif r["resolved_at"] < f["logged_at"] or r["resolved_at"][:10] < f["resolves_on"]:
                problems.append(f"line {n}: resolved before it was allowed")
            if r["forecast"] in resolved:
                problems.append(f"line {n}: forecast resolved twice")
            resolved.add(r["forecast"])
        else:
            problems.append(f"line {n}: unknown record kind")
    return problems


def _terminator_problems(path):
    """The file's last physical byte must be b"\\n". Read in binary: text mode would
    translate a bare carriage return into a newline and hide the problem."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, "rb") as raw:
        raw.seek(-1, os.SEEK_END)
        last = raw.read(1)
    return [] if last == b"\n" else ["file does not end with a newline byte"]


def verify(path):
    """List of problems. Empty means the chain and the clock order are intact."""
    return _terminator_problems(path) + _problems(read(path))


def _append(path, build):
    """Read, verify, build and write one record while holding an exclusive file lock.

    `build(rows)` returns the record (or raises ValueError). Holding the lock across
    the whole read-to-write span is what keeps ids unique when two runs overlap.
    """
    with open(path, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            bad = _terminator_problems(path)
            rows = read(path)
            bad += _problems(rows)
            if bad:
                raise ValueError("log fails verification, nothing written: " + "; ".join(bad))
            record = build(rows)
            record["prev_hash"] = rows[-1]["hash"] if rows else GENESIS
            record["hash"] = _hash(record)
            fh.seek(0, 2)
            fh.write(json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            return record
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _stamp(now):
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def predict(path, series, prior_close, as_of, resolves_on, p_up, forecaster,
            now=None, reference_date=None, demo=False, note=""):
    """Log one forecast: P(close on resolves_on > close on reference_date).

    `now` is for tests and replay. When it is None the clock is read inside the lock,
    together with every date rule, so logged_at is the moment the line is written.
    """
    for name, text in (("series", series), ("forecaster", forecaster)):
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{name} is required")
    if not _num(p_up) or not 0 < p_up < 1:
        raise ValueError("p_up must be a number strictly between 0 and 1")
    if not _num(prior_close) or prior_close <= 0:
        raise ValueError("prior_close must be a positive number")
    d_as, d_res = _day(as_of, "as_of"), _day(resolves_on, "resolves_on")
    d_ref = _day(reference_date or as_of, "reference_date")
    if not d_as <= d_ref < d_res:
        raise ValueError("need as_of <= reference_date < resolves_on")
    key = (series.strip(), forecaster.strip(), d_ref.isoformat(), resolves_on)

    def build(rows):
        stamped = _stamp(now)
        if d_as > stamped.date():
            raise ValueError("as_of is in the future")
        if d_res <= stamped.date():
            raise ValueError("resolves_on must be after today: the outcome may not be known yet")
        for r in rows:
            if r["kind"] == "forecast" and _question(r) == key:
                raise ValueError("first forecast for this question already logged "
                                 "(same series, forecaster, reference date and resolution "
                                 "date); revisions are refused")
        return dict(
            kind="forecast", id=1 + sum(r["kind"] == "forecast" for r in rows),
            logged_at=stamped.strftime(STAMP), series=series.strip(),
            forecaster=forecaster.strip(), as_of=as_of, prior_close=prior_close,
            reference_date=d_ref.isoformat(), resolves_on=resolves_on, p_up=p_up,
            baseline_p=0.5, demo=bool(demo), note=note,
            question=f"Will the close on {resolves_on} be above the close on "
                     f"{d_ref.isoformat()}?",
        )

    return _append(path, build)


def resolve(path, forecast_id, close, now=None, reference_close=None):
    """Append the outcome. The forecast row itself is never touched."""
    if not _num(close) or close <= 0:
        raise ValueError("close must be a positive number")

    def build(rows):
        f = next((r for r in rows if r["kind"] == "forecast" and r["id"] == forecast_id), None)
        if f is None:
            raise ValueError("no such forecast")
        if any(r["kind"] == "resolution" and r["forecast"] == forecast_id for r in rows):
            raise ValueError("already resolved")
        stamped = _stamp(now)
        if stamped.date().isoformat() < f["resolves_on"]:
            raise ValueError("too early: the resolution date has not arrived")
        ref = reference_close
        if f["reference_date"] == f["as_of"]:
            if ref is not None and ref != f["prior_close"]:
                raise ValueError("this forecast compares with its own as-of close; "
                                 "do not give a different reference_close")
            ref = f["prior_close"]
        if not _num(ref) or ref <= 0:
            raise ValueError("reference_close is required: the close on "
                             f"{f['reference_date']}")
        return dict(kind="resolution", forecast=forecast_id, close=close, reference_close=ref,
                    outcome=int(close > ref), resolved_at=stamped.strftime(STAMP))

    return _append(path, build)


def _checked_rows(path):
    bad = verify(path)
    if bad:
        raise ValueError("log fails verification, refusing to score: " + "; ".join(bad))
    return read(path)


def _score_rows(rows, series, forecaster, include_demo):
    done = {r["forecast"]: r for r in rows if r["kind"] == "resolution"}
    mine = [r for r in rows if r["kind"] == "forecast"
            and (include_demo or not r["demo"])
            and r["series"] == series and r["forecaster"] == forecaster]
    mine_by_id = {r["id"]: r for r in mine}
    # In the order the outcomes were written, so a late one cannot move an earlier reading.
    closed = [dict(probability_up=mine_by_id[i]["p_up"], outcome=r["outcome"],
                   confidence=max(mine_by_id[i]["p_up"], 1 - mine_by_id[i]["p_up"]))
              for i, r in done.items() if i in mine_by_id]
    used = closed
    if len(closed) >= MIN_RESOLVED:  # judged at 250 and at 500, never between
        used = closed[:MIN_RESOLVED * (2 if len(closed) >= 2 * MIN_RESOLVED else 1)]
    b = h.brier_report(used)
    diffs = [(x["probability_up"] - x["outcome"]) ** 2 - 0.25 for x in used]
    if len(closed) < MIN_RESOLVED:  # no caller reads a score before the minimum
        b, diffs = None, []
    out = dict(series=series, forecaster=forecaster, resolved=len(closed),
               unresolved=len(mine) - len(closed), brier=b and b["brier"],
               baseline_brier=b and 0.25, skill=b and b["skill"], report=b,
               needed=MIN_RESOLVED, enough=len(closed) >= MIN_RESOLVED,
               interval=h.block_bootstrap_ci(diffs, 5, seed=1) if len(diffs) >= 10 else None)
    if out["enough"]:
        out["read_at"] = len(used)
    if not closed:
        out["verdict"] = "no resolved forecasts: nothing to score"
    elif not out["enough"]:
        out["verdict"] = (f"too few resolved forecasts ({len(closed)} of {MIN_RESOLVED}) "
                          "to read anything into the score")
    else:
        out["verdict"] = ("scored against the coin only, at 95%: not the pass reading in "
                          "docs/RESEARCH-PLAN.md. Evidence about this series and forecaster "
                          "only, never advice")
    return out


def _groups(rows, include_demo):
    return sorted({(r["series"], r["forecaster"]) for r in rows if r["kind"] == "forecast"
                   and (include_demo or not r["demo"])})


def score_all(path, include_demo=False):
    """One result per (series, forecaster). The 250 gate is counted inside each."""
    rows = _checked_rows(path)
    return {k: _score_rows(rows, k[0], k[1], include_demo) for k in _groups(rows, include_demo)}


def score(path, include_demo=False, series=None, forecaster=None):
    """Score one series and forecaster. Pooling several into one count is refused."""
    rows = _checked_rows(path)
    keys = [k for k in _groups(rows, include_demo)
            if (series is None or k[0] == series) and (forecaster is None or k[1] == forecaster)]
    if len(keys) > 1:
        raise ValueError("several series/forecasters in this log; name one with series= and "
                         "forecaster= (or use score_all): " + "; ".join(map(str, keys)))
    if not keys:
        return _score_rows(rows, series, forecaster, include_demo)
    return _score_rows(rows, keys[0][0], keys[0][1], include_demo)


def suggest(closes):
    """The lab's online rule probability for the next forecast, or None in warmup."""
    if len(closes) < 11 or not all(e.valid(c) for c in closes):
        return None
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    return e.propose(list(closes), returns)[2]


def _cli(argv, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--log", default=str(LOG))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("predict")
    p.add_argument("--series", required=True)
    p.add_argument("--forecaster", required=True)
    p.add_argument("--as-of", required=True)
    p.add_argument("--prior-close", type=float, required=True)
    p.add_argument("--resolves-on", required=True)
    p.add_argument("--reference-date")
    p.add_argument("--p-up", type=float, required=True)
    p.add_argument("--note", default="")
    r = sub.add_parser("resolve")
    r.add_argument("--id", type=int, required=True)
    r.add_argument("--close", type=float, required=True)
    r.add_argument("--reference-close", type=float)
    sc = sub.add_parser("score")
    sc.add_argument("--series")
    sc.add_argument("--forecaster")
    sub.add_parser("verify")
    s = sub.add_parser("suggest")
    s.add_argument("--closes", required=True, help="comma-separated closes, oldest first")
    a = ap.parse_args(argv)
    if a.cmd == "predict":
        out = predict(a.log, a.series, a.prior_close, a.as_of, a.resolves_on, a.p_up,
                      a.forecaster, now=now, reference_date=a.reference_date, note=a.note)
    elif a.cmd == "resolve":
        out = resolve(a.log, a.id, a.close, now=now, reference_close=a.reference_close)
    elif a.cmd == "score":
        if a.series or a.forecaster:
            out = [score(a.log, series=a.series, forecaster=a.forecaster)]
        else:
            out = list(score_all(a.log).values()) or [score(a.log)]
        for z in out:
            z.pop("report")
            if not z["enough"]:  # nobody reads a score before the minimum
                for key in ("brier", "baseline_brier", "skill", "interval"):
                    z.pop(key)
    elif a.cmd == "verify":
        out = verify(a.log) or "ok: chain and clock order intact"
    else:
        out = suggest([float(x) for x in a.closes.split(",")])
        out = "warmup: need at least 11 closes" if out is None else round(out, 5)
    print(json.dumps(out, indent=2) if isinstance(out, (dict, list)) else out)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_cli(sys.argv[1:]))
    except ValueError as err:
        sys.exit(f"refused: {err}")
