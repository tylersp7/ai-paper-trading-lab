#!/usr/bin/env python3
"""The official reading of the forward record, as docs/RESEARCH-PLAN.md sets it. It only reads.

    python3 -B reading.py --log ~/paper-lab-record/data/forward_log.jsonl

A rule is judged on its first 250 scored results and, if that extends it, on its first
500. Before a reading is due only counts are printed. Paper research only, never advice.
"""
import argparse
import json
import sys
from pathlib import Path

import daily
import forward
import history_test

BASE = history_test.BASE  # the benchmark, compared with a coin only


def _values(rows):
    """Per rule, in the order scored: Brier score minus a coin's, and minus the benchmark's."""
    # Only the recorder's rows are read: a typed row is left out, and its result with it.
    made = {r["id"]: r for r in rows if r["kind"] == "forecast" and not r["demo"]
            and r["series"] == daily.SERIES and r["forecaster"] in daily.RULES
            and daily.recorders(r)}
    coin = {name: [] for name in daily.RULES}
    paired = {name: [] for name in daily.RULES if name != BASE}
    moves = {}  # one price move -> rule -> (Brier score, outcome)
    for r in rows:
        if r["kind"] != "resolution" or r["forecast"] not in made:
            continue
        f = made[r["forecast"]]
        rule, loss = f["forecaster"], (f["p_up"] - r["outcome"]) ** 2
        coin[rule].append(loss - 0.25)
        move = moves.setdefault((f["reference_date"], f["resolves_on"]), {})
        if any(outcome != r["outcome"] for _, outcome in move.values()):
            raise ValueError("two rules hold different outcomes for the move ending "
                             f"{f['resolves_on']}; the log needs a reviewed look")
        move[rule] = (loss, r["outcome"])
        # A pair is complete, and takes its place, at the later of its two lines.
        for name in (paired if rule == BASE else [rule]):
            if name in move and BASE in move:
                paired[name].append(move[name][0] - move[BASE][0])
    return coin, paired


def unnoted(rows):
    """How many scored results are left out because their rows lack the recorder's note.
    A count only."""
    typed = {r["id"] for r in rows if r["kind"] == "forecast" and not r["demo"]
             and r["series"] == daily.SERIES and r["forecaster"] in daily.RULES
             and not daily.recorders(r)}
    return sum(r["kind"] == "resolution" and r["forecast"] in typed for r in rows)


def _compare(values, boots):
    d = history_test.difference(values, boots)  # the history test's own pass mark
    # An end or a half that is exactly zero must not be settled by rounding dust.
    d["interval"] = tuple(round(x, 12) for x in d["interval"])
    d["first"], d["second"] = round(d["first"], 12), round(d["second"], 12)
    d["state"] = ("above" if d["interval"][0] > 0 else
                  "passes" if history_test._below(d) else "undecided")
    return d


def _judge(sets, boots):
    """Read at the minimum and, only if that extends the rule, at twice the minimum."""
    first = forward.MIN_RESOLVED
    out = dict(outcome="not ready yet", label="", read_at=None, comparisons={}, earlier={})
    for size in (first, 2 * first):
        if any(len(values) < size for values in sets.values()):
            break
        found = {name: _compare(values[:size], boots) for name, values in sets.items()}
        states = {d["state"] for d in found.values()}
        # The first reading's numbers stay beside the second's: they come from the same rows.
        out.update(read_at=size, earlier=out["comparisons"], comparisons=found)
        if "above" in states:
            out.update(outcome="stops", label="" if size == first else "stops the rule")
        elif states == {"passes"}:
            out.update(outcome="passes", label="")
        elif size == first:
            out.update(outcome="extend to 500", label="")
            continue
        else:
            out.update(outcome="stops", label="no result")
        break
    return out


def _rows(path):
    """The verified rows, checked against the recorder's head.json when it sits beside them."""
    second = Path(path).parent / "head.json"
    # Read it first: a run writing right now then only makes the log longer than it says.
    head = json.loads(second.read_text()) if second.is_file() else None
    rows = forward._checked_rows(path)
    if head is not None:
        n = head["rows"]
        if len(rows) < n or (n and rows[n - 1]["hash"] != head["last_hash"]):
            raise ValueError("lines were removed or replaced: head.json beside the log "
                             f"remembers {n} rows and the log no longer matches")
    return rows


def read_rules(path, boots=history_test.BOOTS, seen=None):
    """One reading per recorded rule. Refuses a log that fails verification."""
    try:
        rows = _rows(path)
        if seen is not None:
            seen.extend(rows)  # so a caller counts the very rows that were read
        coin, paired = _values(rows)
    except (AttributeError, IndexError, KeyError, RecursionError, TypeError) as err:
        raise ValueError(f"{path} or the head.json beside it is not the recorder's file "
                         f"({type(err).__name__})") from None
    out = []
    for name in daily.RULES:
        sets = {"coin": coin[name]}
        if name != BASE:
            sets["base"] = paired[name]
        found = _judge(sets, boots)
        found.update(rule=name, results=len(coin[name]),
                     paired=len(paired[name]) if name != BASE else None)
        out.append(found)
    return out


def _lines(found):
    head = f"{found['rule']}: {found['outcome']}"
    if found["read_at"]:
        label = f": {found['label']}" if found["label"] else ""
        head += f" (read at {found['read_at']}{label})"
    of = ""  # a finished rule has no number left to reach
    if found["outcome"] == "not ready yet":
        of = f" of {forward.MIN_RESOLVED}"
    elif found["outcome"] == "extend to 500":
        of = f" of {2 * forward.MIN_RESOLVED}"
    counts = f"Results: {found['results']}{of}"
    if found["paired"] is not None:
        counts += f"; paired with {BASE}: {found['paired']}{of}"
    yield f"{head}. {counts}."
    first = forward.MIN_RESOLVED
    readings = [("", found["comparisons"])]
    if found["earlier"]:
        readings = [(f"at {first}, ", found["earlier"]),
                    (f"at {2 * first}, ", found["comparisons"])]
    for when, comparisons in readings:
        for name, d in comparisons.items():
            yield (f"  {when}against {'a coin' if name == 'coin' else BASE}: "
                   f"mean {d['mean']:.6f}, "
                   f"99.5% interval {d['interval'][0]:.6f} to {d['interval'][1]:.6f}, "
                   f"halves {d['first']:.6f} and {d['second']:.6f}: {d['state']}")
    if found["rule"] == BASE and found["outcome"] == "stops":
        yield "  still recorded, as the benchmark, while any other rule is running"


def main(argv=None):
    p = argparse.ArgumentParser(description="The official reading of the forward record.")
    p.add_argument("--log", required=True, help="the recorder's forward_log.jsonl")
    a = p.parse_args(argv)
    log = Path(a.log).expanduser()
    if not log.is_file():
        raise ValueError(f"no file at {a.log}")
    rows = []
    for found in read_rules(log, seen=rows):
        for line in _lines(found):
            print(line)
    typed = unnoted(rows)
    if typed:
        print(f"Scored results left out, from rows the recorder did not write: {typed}.")
    print("Paper research only, not advice. The rules are in docs/RESEARCH-PLAN.md.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as err:
        sys.exit(f"refused: {err}")
