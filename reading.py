#!/usr/bin/env python3
"""The official reading of the forward record, as docs/RESEARCH-PLAN.md sets it. It only reads.

    python3 -B reading.py --log ~/paper-lab-record/data/forward_log.jsonl

A rule is judged on its first 250 scored results and, if that extends it, on its first
500. Before a reading is due only counts are printed. Paper research only, never advice.
"""
import argparse
import sys
from pathlib import Path

import daily
import forward
import history_test

BASE = history_test.BASE  # the benchmark, compared with a coin only


def _values(rows):
    """Per rule, in the order scored: Brier score minus a coin's, and minus the benchmark's."""
    made = {r["id"]: r for r in rows if r["kind"] == "forecast" and not r["demo"]
            and r["series"] == daily.SERIES and r["forecaster"] in daily.RULES}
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


def _compare(values, boots):
    d = history_test.difference(values, boots)  # the history test's own pass mark
    d["state"] = ("above" if d["interval"][0] > 0 else
                  "passes" if history_test._below(d) else "undecided")
    return d


def _judge(sets, boots):
    """Read at the minimum and, only if that extends the rule, at twice the minimum."""
    first = forward.MIN_RESOLVED
    out = dict(outcome="not ready yet", label="", read_at=None, comparisons={})
    for size in (first, 2 * first):
        if any(len(values) < size for values in sets.values()):
            break
        found = {name: _compare(values[:size], boots) for name, values in sets.items()}
        states = {d["state"] for d in found.values()}
        out.update(read_at=size, comparisons=found)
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


def read_rules(path, boots=history_test.BOOTS):
    """One reading per recorded rule. Refuses a log that fails verification."""
    coin, paired = _values(forward._checked_rows(path))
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
    for name, d in found["comparisons"].items():
        yield (f"  against {'a coin' if name == 'coin' else BASE}: mean {d['mean']:.4f}, "
               f"99.5% interval {d['interval'][0]:.4f} to {d['interval'][1]:.4f}, "
               f"halves {d['first']:.4f} and {d['second']:.4f}: {d['state']}")


def main(argv=None):
    p = argparse.ArgumentParser(description="The official reading of the forward record.")
    p.add_argument("--log", required=True, help="the recorder's forward_log.jsonl")
    a = p.parse_args(argv)
    log = Path(a.log).expanduser()
    if not log.is_file():
        raise ValueError(f"no file at {a.log}")
    for found in read_rules(log):
        for line in _lines(found):
            print(line)
    print("Paper research only, not advice. The rules are in docs/RESEARCH-PLAN.md.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as err:
        sys.exit(f"refused: {err}")
