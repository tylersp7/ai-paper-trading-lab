"""Test four frozen rules once on a saved ECB history file. Offline, standard library only.

Source: ECB statistics. The reading rules are in docs/RESEARCH-PLAN.md and were written
before any real rate was seen. This file never downloads anything and gives no advice.
"""

import argparse
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import daily
import forward
import hygiene as h

ROOT = Path(__file__).resolve().parent
RESULT = ROOT / "docs" / "HISTORY-TEST.md"
LEDGER = ROOT / "trials.jsonl"

WINDOW = 260  # closes the online rule sees, as in daily.py; also the warm-up for every rule
TREND_LOOKBACK = 5  # the trend rule in evaluate.py
UP, DOWN = 0.55, 0.45  # the lab's own direction thresholds in evaluate.py
FINAL_FROM = "2019-01-01"  # forecast days from here on are the sealed final part
BLOCK, BOOTS, SEED = 5, 10000, 1
FIRST_DAY = "1999-01-04"  # the first euro reference rate
MAX_AGE = 7  # calendar days the newest rate may be older than the download


def online(closes):
    return forward.suggest(closes[-WINDOW:])


def momentum(closes):
    """Up if today's close is above the close five sessions ago; a tie counts as not up."""
    return UP if closes[-1] > closes[-1 - TREND_LOOKBACK] else DOWN


def reversal(closes):
    """The mirror of momentum."""
    return DOWN if closes[-1] > closes[-1 - TREND_LOOKBACK] else UP


def base_rate(closes):
    """How often it has risen so far, over every outcome already known: (1 + rises) / (2 + n)."""
    known = [closes[j + 2] > closes[j + 1] for j in range(len(closes) - 2)]
    return (1 + sum(known)) / (2 + len(known))


RULES = {"online-v1": online, "momentum-v1": momentum, "reversal-v1": reversal,
         "base-rate-v1": base_rate}
BASE = "base-rate-v1"
KEPT_ALWAYS = ("online-v1", BASE)  # the registered rule and the benchmark are never dropped
PAIRS = [(a, b) for i, a in enumerate(RULES) for b in list(RULES)[i + 1:]]
ALPHA = 0.05 / (len(RULES) + len(PAIRS))  # Bonferroni over every comparison: 0.005


def visible_at(closes, i):
    """What a rule may see on day i: that day's close and earlier ones."""
    return closes[:i + 1]


def walk(days, closes, visible=visible_at):
    """One row per forecast day D: each rule's probability that close D+2 is above D+1."""
    rows = []
    for i in range(WINDOW - 1, len(closes) - 2):
        seen = visible(closes, i)
        rows.append(dict(day=days[i], outcome_day=days[i + 2],
                         outcome=int(closes[i + 2] > closes[i + 1]),
                         p={name: rule(seen) for name, rule in RULES.items()}))
    return rows


def looks_ahead(walker, days, closes, cut):
    """True if changing the rates after day `cut` changes any forecast made on or before it."""
    other = closes[:cut + 1] + [c * (1.3 if i % 2 else 0.7)
                                for i, c in enumerate(closes[cut + 1:])]
    before = [r["p"] for r in walker(days, closes) if r["day"] <= days[cut]]
    after = [r["p"] for r in walker(days, other) if r["day"] <= days[cut]]
    return before != after


def split(rows):
    """(earlier, final). No earlier forecast has an outcome inside the final part."""
    return ([r for r in rows if r["outcome_day"] < FINAL_FROM],
            [r for r in rows if r["day"] >= FINAL_FROM])


def _mean(xs):
    return sum(xs) / len(xs)


def difference(values, boots=BOOTS):
    half = len(values) // 2
    return dict(mean=_mean(values), first=_mean(values[:half]), second=_mean(values[half:]),
                interval=h.block_bootstrap_ci(values, BLOCK, n_boot=boots, seed=SEED,
                                              alpha=ALPHA))


def compare(rows, boots=BOOTS):
    """Brier score per rule, each rule against 0.25, and every pair on the same days."""
    if len(rows) < 2 * BLOCK:
        raise ValueError(f"too few forecasts to compare: {len(rows)}")
    loss = {n: [(r["p"][n] - r["outcome"]) ** 2 for r in rows] for n in RULES}
    return dict(
        n=len(rows), brier={n: _mean(v) for n, v in loss.items()},
        coin={n: difference([x - 0.25 for x in v], boots) for n, v in loss.items()},
        pairs={(a, b): difference([x - y for x, y in zip(loss[a], loss[b])], boots)
               for a, b in PAIRS})


def _below(d):
    return d["interval"][1] < 0 and d["first"] < 0 and d["second"] < 0


def verdict(result, name):
    """"beats", "worse" or "no result", by the rule written in the research plan."""
    coin = result["coin"][name]
    if coin["interval"][0] > 0:
        return "worse"
    if not _below(coin):
        return "no result"
    if name != BASE and not _below(result["pairs"][(name, BASE)]):
        return "no result"
    return "beats"


def dropped(result):
    return [n for n in RULES if n not in KEPT_ALWAYS and verdict(result, n) == "worse"]


def check_complete(days, downloaded):
    """Refuse a stale or cut file before it can use up the one run."""
    got = date.fromisoformat(downloaded)
    if days[0] != FIRST_DAY:
        raise ValueError(f"the file starts {days[0]}, not {FIRST_DAY}")
    if not got - timedelta(MAX_AGE) <= date.fromisoformat(days[-1]) <= got:
        raise ValueError(f"the file ends {days[-1]}, not within {MAX_AGE} days of {downloaded}")


def absent_days(days):
    """Weekdays outside today's closing list that lie inside the file's range but not in it."""
    have, d, missing = set(days), date.fromisoformat(days[0]), 0
    while d.isoformat() < days[-1]:
        d += timedelta(1)
        missing += daily.is_ecb_day(d) and d.isoformat() not in have
    return missing


def code_commit():
    """The commit this code is at, marked if any Python file differs from it."""
    def git(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                              text=True, check=True).stdout.strip()
    try:
        head, changed = git("rev-parse", "HEAD"), git("status", "--porcelain", "--", "*.py")
    except (OSError, subprocess.CalledProcessError):
        raise ValueError("cannot read the code commit") from None
    return head + (" with uncommitted code changes" if changed else "")


def _line(label, d):
    low, high = d["interval"]
    return (f"| {label} | {d['mean']:+.5f} | {low:+.5f} to {high:+.5f} | "
            f"{d['first']:+.5f} | {d['second']:+.5f} |")


def _section(title, rows, result):
    out = [f"## {title}", "",
           f"{result['n']} forecasts, days {rows[0]['day']} to {rows[-1]['day']}.", "",
           "| Rule | Brier score |", "| --- | --- |"]
    out += [f"| {n} | {result['brier'][n]:.5f} |" for n in RULES]
    out += ["", f"Differences in Brier score (negative favors the first); interval at "
            f"{100 * (1 - ALPHA):.1f}%.", "",
            "| Comparison | Mean | Interval | First half | Second half |",
            "| --- | --- | --- | --- | --- |"]
    out += [_line(f"{n} minus 0.25", result["coin"][n]) for n in RULES]
    out += [_line(f"{a} minus {b}", result["pairs"][(a, b)]) for a, b in PAIRS]
    return out + [""]


def run(source, downloaded, result_path=RESULT, ledger=LEDGER, boots=BOOTS):
    """Score the saved file once. Refuses if a result already exists."""
    result_path, ledger = Path(result_path), Path(ledger)
    date.fromisoformat(downloaded)
    if result_path.exists() or any(t.get("metric") == "final_brier"
                                   for t in h.read_trials(ledger)):
        raise ValueError("the history test has already been run; it is scored once")
    data = Path(source).read_bytes()
    rates = daily.parse(data)
    days = sorted(rates)
    check_complete(days, downloaded)
    commit = code_commit()
    rows = walk(days, [rates[d] for d in days])
    earlier, final = split(rows)
    early, last = compare(earlier, boots), compare(final, boots)
    digest = daily.sha(data)
    out = ["# History test of four frozen rules", "",
           "Source: ECB statistics, euro/dollar reference rate. "
           f"Downloaded {downloaded}. SHA-256 of the file: `{digest}`. "
           "The file itself is not in this repository.", "",
           f"Code commit `{commit}`; block bootstrap with blocks of {BLOCK}, {boots} resamples, "
           f"seed {SEED}.", "",
           f"{absent_days(days)} weekdays that today's closing list expects are not in the file; "
           "the walk counts rows, so such a date is bridged and not reported as unscorable.", "",
           "Read by the rules in [RESEARCH-PLAN.md](RESEARCH-PLAN.md), written before any "
           "real rate was seen. A history result is weaker evidence than a live one and is "
           "not advice.", ""]
    out += _section("Final part (scored once)", final, last)
    out += [f"- {n}: {verdict(last, n)}" for n in RULES]
    out += ["", "Left out of the live record (not to be added): " + (", ".join(dropped(last)) or "none") + ".", ""]
    out += _section("Earlier part (description only, decides nothing)", earlier, early)
    # Own rows: hygiene.record_trial fixes the data name.
    rows_text = ledger.read_bytes() if ledger.exists() else b""
    number = h.trial_count(ledger)
    for i, name in enumerate(RULES, 1):
        row = dict(trial=number + i, arm=name, cost_bp=0, outcome="reported",
                   note="history test, final part", data=f"ecb-eurusd-{digest[:12]}",
                   metric="final_brier", value=round(last["brier"][name], 6),
                   recorded=downloaded, verdict=verdict(last, name), forecasts=last["n"],
                   commit=commit, block=BLOCK, resamples=boots, seed=SEED)
        rows_text += (json.dumps(row, sort_keys=True) + "\n").encode()
    # Both are replaced whole, so neither is ever left half-written.
    daily.write_atomic(ledger, rows_text)
    daily.write_atomic(result_path, "\n".join(out).encode())
    return last


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", required=True, help="the saved ECB history XML file")
    ap.add_argument("--downloaded", required=True, help="download date, YYYY-MM-DD")
    a = ap.parse_args(argv)
    if not Path(a.file).is_file():
        raise ValueError(f"no file at {a.file}")
    run(a.file, a.downloaded)
    print(f"written: {RESULT}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as err:
        sys.exit(f"refused: {err}")
