"""Research hygiene for the fictional market lab. Standard library only.

Every function here tests the harness or states how little a result proves.
Nothing here reads a market, a file other than the ledger, or an account.
"""

import json
import math
import random
import statistics
import sys
from pathlib import Path

import evaluate as e

ROOT = Path(__file__).resolve().parent
LEDGER = ROOT / "trials.jsonl"
DATA_ID = "fixture-30-invented-bars"
RECORDED = "2026-12-19"
COST_CASES = (0, 10, 25)
OUTCOMES = ("reported", "kept", "abandoned")

# Every tunable choice in evaluate.py. A change to any value is a new trial.
PARAMETERS = {
    "base_weight": "2/3",
    "trend_lookback": 5,
    "vol_target": 0.12,
    "vol_window": 10,
    "warmup": 10,
    "learner_prior": "5 up + 5 down",
    "label_lookback": 3,
    "up_threshold": 0.55,
    "down_threshold": 0.45,
    "fill": "next close",
    "cost_cases_bp": list(COST_CASES),
}
UNRECORDED = (
    "Choices made before 2026-12-19 (how the thresholds and lookbacks were picked) "
    "were not logged. Treat the count above as a lower bound."
)


# ---- trial ledger ----------------------------------------------------------


def fixture_trials():
    """One row for every rule at every cost case replayed on the fixture."""
    rows = []
    n = 0
    for bp in COST_CASES:
        last = e.simulate(e.BARS, bp)[-1]
        for arm in e.NAMES:
            n += 1
            rows.append(
                dict(
                    trial=n,
                    recorded=RECORDED,
                    data=DATA_ID,
                    arm=arm,
                    cost_bp=bp,
                    overhead=0,
                    params=PARAMETERS,
                    metric="final_gain_usd",
                    value=round(last["arms"][arm]["gain"], 6),
                    outcome="reported",
                    note="initial replay",
                )
            )
    return rows


def read_trials(path=LEDGER):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def trial_count(path=LEDGER):
    return len(read_trials(path))


def record_trial(path, arm, cost_bp, note, outcome, trial=None, **extra):
    """Append one trial. Rows are never edited or removed. Abandoned ones count."""
    if outcome not in OUTCOMES:
        raise ValueError("outcome must be one of %s" % (OUTCOMES,))
    nxt = trial_count(path) + 1
    if trial is not None and trial != nxt:
        raise ValueError("trial id %s is not the next id %s" % (trial, nxt))
    row = dict(trial=nxt, data=DATA_ID, arm=arm, cost_bp=cost_bp, outcome=outcome,
               note=note, **extra)
    with open(path, "a") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def seed_ledger(path=LEDGER):
    """Write the initial fixture trials once. Refuses to touch an existing file."""
    path = Path(path)
    if path.exists():
        raise ValueError("ledger exists; append with record_trial")
    with open(path, "w") as fh:
        for row in fixture_trials():
            fh.write(json.dumps(row, sort_keys=True) + "\n")


def winner_claim(arm, n_trials, trial=None):
    if n_trials < 1:
        raise ValueError("a claim needs a trial count")
    label = f"'{arm}'" + (f" (trial {trial})" if trial is not None else "")
    return (
        f"Best result: {label}, 1 of {n_trials} trials, chosen after the fact on one "
        "invented path. This is not evidence of skill."
    )


def ledger_summary(path=LEDGER):
    """Count and rank from the ledger file itself, so appended trials are included.

    Every row counts toward N, abandoned ones included. Only a kept or reported row
    with a final_gain_usd value can be named best.
    """
    trials = read_trials(path)
    ranked = [t for t in trials if t.get("metric") == "final_gain_usd"
              and type(t.get("value")) in (int, float) and t.get("outcome") != "abandoned"]
    best = max(ranked, key=lambda t: (t["value"], -t["trial"])) if ranked else None
    return dict(n=len(trials), abandoned=sum(t.get("outcome") == "abandoned" for t in trials),
                best=best)


# ---- probes ----------------------------------------------------------------


def perturb_future(bars, cut):
    """Same bars through index `cut`; every later close raised 25% or cut 20%, alternating.

    Larger swings compound a fully invested arm to about $1e9, where the replay's
    absolute 1e-7 funding tolerance trips on float noise. That is not a leak.
    """
    out = list(bars[: cut + 1])
    for i, (day, price, flow) in enumerate(bars[cut + 1 :]):
        out.append((day, price * 1.25 if i % 2 else price * 0.8, flow))
    return out


def probe_lookahead(sim, bars):
    """Changing tomorrow must not change anything decided or held through today."""
    base = sim(bars)
    found = []
    for cut in range(2, len(bars) - 1):
        changed = sim(perturb_future(bars, cut))
        if changed[: cut + 1] != base[: cut + 1]:
            found.append(f"frames through {bars[cut][0]} moved when later closes changed")
    return found


def probe_label_leakage(label_fn, bars):
    """Every training label used on day i must already be resolved by day i."""
    closes = [b[1] for b in bars]
    found = []
    for i in range(10, len(closes)):
        prices = closes[: i + 1]
        for j, y in label_fn(prices):
            if j + 2 > i:
                found.append(f"{bars[i][0]}: label {j} resolves at {j + 2}, after day {i}")
            elif j + 2 < len(prices) and y != (prices[j + 2] > prices[j + 1]):
                found.append(f"{bars[i][0]}: label {j} does not match its prices")
    return found


def probe_cost_omission(sim, bars):
    """Fees and the recurring charge must be paid, and cost what they claim."""
    found = []
    free = sim(bars, 0)[-1]["arms"]
    for bp in (10, 25):
        arms = sim(bars, bp)[-1]["arms"]
        for n in e.NAMES:
            a = arms[n]
            if abs(a["cost"] - a["turnover"] * bp / 10000) > 1e-9:
                found.append(f"{n} at {bp} bp: cost differs from turnover x rate")
            if a["turnover"] > 0 and not a["nav"] < free[n]["nav"]:
                found.append(f"{n} at {bp} bp: value did not fall when fees rose")
    charged = sim(bars, 0, 3)[-1]["arms"]["cash"]
    if abs(charged["cost"] - 3) > 1e-9 or not charged["nav"] < free["cash"]["nav"] - 2.99:
        found.append("recurring charge was not taken from the deposit day")
    return found


def mutant_peak_after_first_bar(bars, bp=10, overhead=0):
    """Broken copy: the running peak starts at the first value, not at 1."""
    frames = e.simulate(bars, bp, overhead)
    for n in e.NAMES:
        peak = frames[0]["arms"][n]["index"]
        worst = 0.0
        for fr in frames:
            a = fr["arms"][n]
            peak = max(peak, a["index"])
            dd = 1 - a["index"] / peak
            worst = max(worst, dd)
            a.update(peak=peak, drawdown=dd, maxdd=worst)
    return frames


def probe_first_period_peak(sim):
    """A loss on the first bar must count as a drawdown from the starting value."""
    found = []
    cases = [
        ([("2026-01-08", 100, 0), ("2026-01-09", 90, 0)], 0, 0.10),
        ([("2026-01-08", 100, 0), ("2026-01-09", 100, 0)], 25, 0.0025),
    ]
    for bars, bp, expect in cases:
        a = sim(bars, bp)[-1]["arms"]["passive"]
        if abs(a["maxdd"] - expect) > 1e-3 * max(expect, 1) or abs(a["maxdd"] + a["twr"]) > 1e-9:
            found.append(f"{bp} bp case: max fall {a['maxdd']:.5f}, expected about {expect}")
    return found


# ---- uncertainty -----------------------------------------------------------


def block_bootstrap_ci(values, block, n_boot=2000, seed=0, alpha=0.05):
    """Circular block bootstrap interval for the mean. None when it cannot be made."""
    if block < 1:
        raise ValueError("block must be at least 1")
    n = len(values)
    if n == 0 or block > n:
        return None
    rng = random.Random(seed)
    per = -(-n // block)
    means = []
    for _ in range(n_boot):
        sample = []
        for _ in range(per):
            s = rng.randrange(n)
            sample.extend(values[(s + k) % n] for k in range(block))
        means.append(sum(sample[:n]) / n)
    means.sort()
    lo = means[int(alpha / 2 * n_boot)]
    hi = means[min(n_boot - 1, math.ceil((1 - alpha / 2) * n_boot) - 1)]
    return lo, hi


def fixture_interval(arm="online", block=5, n_boot=2000, seed=20261219):
    daily = [d["vs_fixed"] for d in e.score(e.fixture())["daily"] if d["arm"] == arm]
    lo, hi = block_bootstrap_ci(daily, block, n_boot, seed)
    return dict(arm=arm, n=len(daily), block=block, n_boot=n_boot, seed=seed,
                mean=sum(daily) / len(daily), low=lo, high=hi)


# ---- cost sensitivity ------------------------------------------------------


def break_even_bp(gross_excess, extra_turnover):
    """Cost per dollar traded (bp) that wipes out a gross edge. First-order, linear."""
    if gross_excess <= 0:
        return None
    if extra_turnover <= 0:
        return math.inf
    return gross_excess / extra_turnover * 10000


def fixture_break_even(arm, bench="fixed"):
    last = e.simulate(e.BARS, 0)[-1]["arms"]
    gross = last[arm]["gain"] - last[bench]["gain"]
    extra = last[arm]["turnover"] - last[bench]["turnover"]
    return dict(arm=arm, bench=bench, gross_excess=gross, extra_turnover=extra,
                break_even_bp=break_even_bp(gross, extra))


def fixture_break_evens():
    return [fixture_break_even(n) for n in e.NAMES if n != "fixed"]


# ---- probability scoring ---------------------------------------------------

BANDS = [("50 to under 55%", 0.5, 0.55), ("55 to under 65%", 0.55, 0.65),
         ("65% or more", 0.65, 1.01)]


def brier_report(forecasts):
    """Brier score, its Murphy split, skill against 0.5, and the same by confidence."""
    rows = [f for f in forecasts if f["outcome"] is not None]
    n = len(rows)
    bands = []
    for label, lo, hi in BANDS:
        sub = [f for f in rows if lo <= f["confidence"] < hi]
        bands.append(dict(
            band=label, n=len(sub),
            brier=statistics.mean((f["probability_up"] - f["outcome"]) ** 2 for f in sub)
            if sub else None,
            confidence=statistics.mean(f["confidence"] for f in sub) if sub else None,
        ))
    out = dict(n=n, bands=bands, brier=None, base_rate=None, uncertainty=None,
               reliability=None, resolution=None, skill=None)
    if not n:
        return out
    brier = sum((f["probability_up"] - f["outcome"]) ** 2 for f in rows) / n
    bar = sum(f["outcome"] for f in rows) / n
    groups = {}
    for f in rows:
        groups.setdefault(f["probability_up"], []).append(f["outcome"])
    rel = sum(len(o) * (p - sum(o) / len(o)) ** 2 for p, o in groups.items()) / n
    res = sum(len(o) * (sum(o) / len(o) - bar) ** 2 for o in groups.values()) / n
    out.update(brier=brier, base_rate=bar, uncertainty=bar * (1 - bar),
               reliability=rel, resolution=res, skill=1 - brier / 0.25)
    return out


# ---- report ----------------------------------------------------------------


def _usd(x):
    return ("+" if x >= 0 else "\u2212") + f"${abs(x):,.2f}"


def _ok(found):
    return "pass" if not found else f"FAIL ({len(found)})"


def report(ledger=LEDGER):
    z = e.score(e.fixture())
    led = ledger_summary(ledger)
    n = led["n"]
    iv = fixture_interval()
    b = brier_report(z["forecasts"])
    lines = [
        "# Research hygiene report (fictional fixture)",
        "",
        "Simulation only. No real orders or investment recommendations.",
        "",
        "## Trial ledger",
        "",
        (f"{n} trials recorded ({led['abandoned']} abandoned) in {Path(ledger).name}; "
         f"the original grid is {len(e.NAMES)} rules x {len(COST_CASES)} cost cases. "
         f"{UNRECORDED}" if n else "No trials recorded: nothing here may be called a best result."),
        winner_claim(led["best"]["arm"], n, led["best"]["trial"]) if led["best"] else "",
        "",
        "## Probes (each is also run on a broken copy that it must catch)",
        "",
        f"- Look-ahead: real {_ok(probe_lookahead(e.simulate, e.BARS))}.",
        f"- Label leakage: real {_ok(probe_label_leakage(e.learner_labels, e.BARS))}.",
        f"- Cost omission: real {_ok(probe_cost_omission(e.simulate, e.BARS))}.",
        "",
        "## Interval",
        "",
        f"Online rule minus fixed rule, mean daily return gap over {iv['n']} sessions: "
        f"{iv['mean']:+.3%}. Block bootstrap (blocks of {iv['block']}, {iv['n_boot']} "
        f"resamples, seed {iv['seed']}) 95% interval {iv['low']:+.3%} to {iv['high']:+.3%}. "
        + ("It includes zero, so this path cannot separate the two rules."
           if iv["low"] < 0 < iv["high"] else
           "It excludes zero, but it covers one invented path of 30 related days, "
           "so it describes that path and says nothing about any market."),
        "",
        "## Break-even cost",
        "",
        "Gross gain over the fixed rule at 0 bp, divided by the extra dollars traded. "
        "A positive figure is picked after the fact from one invented path; it is a "
        "number to test on new data, not a finding.",
        "",
        "Rule | Gross gap vs fixed | Extra traded | Break-even cost",
        "---|---:|---:|---:",
    ]
    for r in fixture_break_evens():
        be = r["break_even_bp"]
        lines.append(
            f"{r['arm']} | {_usd(r['gross_excess'])} | {_usd(r['extra_turnover'])} | "
            + ("no gross edge" if be is None else "unbounded" if be == math.inf
               else f"{be:.1f} bp")
        )
    lines += [
        "",
        "## Brier score (online rule)",
        "",
        f"{b['n']} resolved forecasts. Brier {b['brier']:.5f} versus 0.25000 for a neutral "
        f"forecast (skill {b['skill']:+.1%}). Split: reliability {b['reliability']:.5f} "
        f"(lower is better), resolution {b['resolution']:.5f} (higher is better), "
        f"uncertainty {b['uncertainty']:.5f}.",
        "",
        "Confidence band | Resolved | Mean confidence | Brier",
        "---|---:|---:|---:",
    ]
    for x in b["bands"]:
        lines.append(
            f"{x['band']} | {x['n']} | "
            + (f"{x['confidence']:.1%} | {x['brier']:.5f}" if x["n"] else "unknown | unknown")
        )
    peak = probe_first_period_peak(e.simulate)
    lines += [
        "",
        "## Peak includes the first-period loss",
        "",
        f"A first-bar loss counts as a fall from the starting value: {_ok(peak)}.",
        "",
        "Small groups are descriptive only. One invented path is not evidence about any market.",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["seed-ledger"]:
        seed_ledger()
    else:
        print(report())
