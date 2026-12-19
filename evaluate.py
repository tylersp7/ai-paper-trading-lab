"""Fictional market lab. Standard library. No transport, files, secrets or orders."""

import math, statistics
from datetime import date, timedelta

NAMES = [
    "cash",
    "passive",
    "fixed",
    "trend",
    "volatility",
    "economic",
    "online",
    "combined",
]


def check(cond, reason):
    if not cond:
        raise ValueError(reason)


def valid(p):
    return type(p) in (int, float) and math.isfinite(p) and p > 0


def learner_labels(prices):
    """(j, went_up) for every earlier session j that matches today's 3-bar move.

    A label for j is known at close j + 2, so j runs to len(prices) - 3.
    """
    sign = prices[-1] > prices[-4]
    # As of index j, a decision fills at j+1 and first earns j+1 to j+2.
    return [
        (j, prices[j + 2] > prices[j + 1])
        for j in range(max(3, len(prices) - 254), len(prices) - 2)
        if (prices[j] > prices[j - 3]) == sign
    ]


def propose(prices, returns):
    base = 2 / 3
    trend = base if len(returns) < 5 or prices[-1] > prices[-6] else 1 / 3
    vol = base
    prob = None
    if len(returns) >= 10:
        vol = min(
            base, 0.12 / max(1e-8, statistics.pstdev(returns[-10:]) * math.sqrt(252))
        )
        labels = [y for _, y in learner_labels(prices)]
        prob = (5 + sum(labels)) / (10 + len(labels))
    online = (
        base if prob is None or 0.45 <= prob <= 0.55 else (1 if prob > 0.55 else 1 / 3)
    )
    targets = dict(
        zip(NAMES, [0, 1, base, trend, vol, 0, online, (trend + vol + online) / 3])
    )
    why = [
        "NO_RISK",
        "PASSIVE",
        "CONSTANT",
        "TREND" if len(returns) >= 5 else "WARMUP",
        "RISK_TARGET" if prob is not None else "WARMUP",
        "NO_VERIFIED_RELEASE",
        "DIRECTION" if prob is not None else "WARMUP",
        "MEAN" if prob is not None else "PARTIAL_WARMUP",
    ]
    return targets, dict(zip(NAMES, why)), prob


def simulate(bars, bp=10, overhead=0):
    check(bp in (0, 10, 25) and overhead in (0, 3), "stress case")
    fee = bp / 10000
    frames = []
    prices = []
    rets = []
    paid = 1000
    targets = propose([], [])[0]
    accounts = {
        n: dict(
            units=0, cash=1000, nav=1000, index=1, peak=1, maxdd=0, cost=0, turnover=0
        )
        for n in NAMES
    }
    for day, price, flow in bars:
        check(
            valid(price)
            and flow in (0, 100)
            and (not frames or day > frames[-1]["day"]),
            "bar order or value",
        )
        if prices:
            rets.append(price / prices[-1] - 1)
        prices.append(price)
        paid += flow
        next_w, why, prob = propose(prices, rets)
        old_prob = frames[-2]["prob"] if len(frames) >= 2 else None
        score = None if old_prob is None else (float(rets[-1] > 0) - old_prob) ** 2
        frame = dict(
            day=day,
            close=price,
            deposit=flow,
            paid=paid,
            prob=prob,
            label_score=score,
            baseline_score=None if score is None else 0.25,
            arms={},
        )
        for n, a in accounts.items():
            w = targets[n]
            check(0 <= w <= 1 and math.isfinite(w), "risk limit")
            fixed = overhead if flow else 0
            # A recurring charge is taken from that day's contribution after the close.
            before = a["cash"] + price * a["units"]
            delta = w * before - a["units"] * price
            traded = delta / (1 + math.copysign(fee * w, delta))
            cost = abs(traded) * fee
            cash = a["cash"] - traded - cost
            units = a["units"] + traded / price
            check(cash >= -1e-7 and units >= -1e-7, "unfunded")
            cash = max(cash, 0) + flow - fixed
            units = max(units, 0)
            nav = cash + price * units
            idx = a["index"] * (nav - flow) / a["nav"]
            peak = max(a["peak"], idx)
            dd = 1 - idx / peak
            frame["arms"][n] = dict(
                cash=cash,
                units=units,
                nav=nav,
                gain=nav - paid,
                index=idx,
                peak=peak,
                twr=idx - 1,
                drawdown=dd,
                maxdd=max(dd, a["maxdd"]),
                traded=traded,
                weight=w,
                fee=cost,
                overhead=fixed,
                cost=a["cost"] + cost + fixed,
                turnover=a["turnover"] + abs(traded),
                exposure=units * price / nav,
                next=next_w[n],
                reason=why[n],
            )
        accounts = frame["arms"]
        targets = next_w
        frames.append(frame)
    return frames


# Invented prices. No vendor data, actual securities or real accounts.
def examples():
    day = date(2026, 2, 5)
    prices = [
        100,
        104,
        105,
        103,
        96,
        99,
        100,
        103,
        100,
        97,
        95,
        99,
        104,
        101,
        107,
        110,
        103,
        103,
        99,
        91,
        89,
        95,
        98,
        100,
        100,
        101,
        106,
        113,
        105,
        102,
    ]
    bars = []
    for i, p in enumerate(prices):
        while day.weekday() > 4:
            day += timedelta(days=1)
        bars.append((day.isoformat(), p, 100 if i == len(prices) - 1 else 0))
        day += timedelta(days=1)
    return bars


BARS = examples()


def fixture():
    return simulate(BARS)


def week(day):
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


def score(rows):
    """Validate primary records, then calculate contribution-neutral comparisons."""
    bars = [(r["day"], r["close"], r["deposit"]) for r in rows]
    check(simulate(bars) == rows, "frames differ from primary replay")
    daily = []
    weekly = []
    pred = []
    bands = []
    decisions = []
    groups = {}
    for i, r in enumerate(rows):
        prev = rows[i - 1] if i else None
        market = r["close"] / prev["close"] - 1 if prev else 0
        day = r["day"]
        results = {}
        for n in NAMES:
            a = r["arms"][n]
            p = prev["arms"][n] if prev else {}
            opening = p.get("nav", 1000)
            gain = a["nav"] - opening - r["deposit"]
            net = gain / opening
            start = p.get("exposure", 0)
            fee = (a["fee"] + a["overhead"]) / opening
            check(abs(net - (start * market - fee)) < 1e-9, "return reconciliation")
            results[n] = dict(
                arm=n,
                day=day,
                opening=opening,
                deposit=r["deposit"],
                value=a["nav"],
                gain=gain,
                net=net,
                market=market,
                prior_exposure=start,
                exposure=a["exposure"],
                cost_rate=fee,
                fees=a["fee"] + a["overhead"],
                traded=a["traded"],
                trade=abs(a["traded"]) > 1e-7,
                drawdown=a["drawdown"],
                cumulative=a["twr"],
            )
            decisions.append(
                dict(
                    day=day,
                    arm=n,
                    earlier_decision=prev["day"] if prev else "initial",
                    executed_weight=a["weight"],
                    executed_basis=p.get("reason", "INITIAL"),
                    next_target=a["next"],
                    next_basis=a["reason"],
                    simulated_notional=a["traded"],
                    next_session=rows[i + 1]["day"] if i + 1 < len(rows) else None,
                )
            )
        for n, d in results.items():
            b = results["fixed"]
            gap = (d["prior_exposure"] - b["prior_exposure"]) * market
            fees = b["cost_rate"] - d["cost_rate"]
            d.update(
                vs_fixed=d["net"] - b["net"],
                vs_passive=d["net"] - results["passive"]["net"],
                vs_cash=d["net"] - results["cash"]["net"],
                allocation=gap,
                fee_gap=fees,
                missed_upside=max(0, -gap) if market > 0 else 0,
                avoided_downside=max(0, gap) if market < 0 else 0,
            )
            check(abs(gap + fees - d["vs_fixed"]) < 1e-9, "attribution")
            daily.append(d)
        groups.setdefault(week(day), []).append(results)
        prob = r["prob"]
        if prob is not None:
            j = i + 2
            resolved = j < len(rows)
            y = int(rows[j]["close"] > rows[j - 1]["close"]) if resolved else None
            correct = (int(prob > 0.5) == y) if resolved and prob != 0.5 else None
            pred.append(
                dict(
                    decision=day,
                    entry=rows[i + 1]["day"] if i + 1 < len(rows) else None,
                    resolution=rows[j]["day"] if resolved else None,
                    probability_up=prob,
                    outcome=y,
                    correct=correct,
                    confidence=max(prob, 1 - prob),
                    error=(prob - y) ** 2 if resolved else None,
                )
            )
    for label, lo, hi in [
        ("50 to under 55%", 0.5, 0.55),
        ("55 to under 65%", 0.55, 0.65),
        ("65% or more", 0.65, 1.01),
    ]:
        subset = [
            x for x in pred if x["outcome"] is not None and lo <= x["confidence"] < hi
        ]
        calls = [x for x in subset if x["correct"] is not None]
        bands.append(
            dict(
                band=label,
                n=len(subset),
                calls=len(calls),
                confidence=statistics.mean(x["confidence"] for x in calls)
                if calls
                else None,
                hit_rate=statistics.mean(int(x["correct"]) for x in calls)
                if calls
                else None,
            )
        )
    for monday, days in groups.items():
        group = []
        for n in NAMES:
            seq = [day[n] for day in days]
            idx = peak = 1.0
            worst = 0.0
            for d in seq:
                idx *= 1 + d["net"]
                peak = max(peak, idx)
                worst = max(worst, 1 - idx / peak)
            group.append(
                dict(
                    week=monday,
                    week_status="five weekdays" if len(seq) == 5 else "partial",
                    sessions=len(seq),
                    arm=n,
                    net=idx - 1,
                    worst=worst,
                    risk_score=idx - 1 - worst,
                    fees=sum(x["fees"] for x in seq),
                    gain=sum(x["gain"] for x in seq),
                    trade_days=sum(x["trade"] for x in seq),
                    turnover=sum(abs(x["traded"]) for x in seq),
                )
            )
        bench = {t["arm"]: t["net"] for t in group}
        for z in group:
            for b in ("cash", "fixed", "passive"):
                z["vs_" + b] = z["net"] - bench[b]
        for z in sorted(group, key=lambda t: (-t["risk_score"], t["arm"])):
            z["rank"] = 1 + sum(
                t["risk_score"] > z["risk_score"] + 1e-12 for t in group
            )
            weekly.append(z)
    return dict(
        daily=daily,
        weekly=weekly,
        forecasts=pred,
        calibration=bands,
        decisions=decisions,
    )


def pct(x):
    return "unknown" if x is None else f"{x:.2%}"


def markdown(rows, label):
    z = score(rows)
    top = [
        "# " + label,
        "",
        "Simulation only. No real orders or investment recommendations.",
    ]
    if not rows:
        return "\n".join(top + ["", "No observations. No return or accuracy estimate."])
    r = rows[-1]
    top += [
        "",
        f"Through {r['day']} · {len(rows)} observations · ${r['paid']:,.2f} contributed per alternative.",
        "",
        "Rule | Value | Gain | Day | Cumulative | Max fall | Costs | Traded days | Invested | vs passive | vs fixed",
        "---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:",
    ]
    for n in NAMES:
        a = r["arms"][n]
        d = [x for x in z["daily"] if x["arm"] == n]
        top.append(
            f"{n} | ${a['nav']:,.2f} | ${a['gain']:,.2f} | {d[-1]['net']:.2%} | {a['twr']:.2%} | {a['maxdd']:.2%} | ${a['cost']:.2f} | {sum(x['trade'] for x in d)} | {a['exposure']:.1%} | ${a['nav'] - r['arms']['passive']['nav']:+.2f} | ${a['nav'] - r['arms']['fixed']['nav']:+.2f}"
        )
    closed = [x for x in z["forecasts"] if x["outcome"] is not None]
    calls = [x for x in closed if x["correct"] is not None]
    hits = sum(x["correct"] for x in calls)
    top += [
        "",
        "## Forecast reliability",
        "",
        f"{hits} correct and {len(calls) - hits} wrong. {len(closed) - len(calls)} neutral. {len(z['forecasts']) - len(closed)} unresolved. {len(rows) - len(z['forecasts'])} warmup sessions.",
        f"Economic rule abstained on {sum(t['next_basis'] == 'NO_VERIFIED_RELEASE' for t in z['decisions'])} dates.",
    ]
    if closed:
        top.append(
            f"Mean squared probability error {statistics.mean(x['error'] for x in closed):.5f} versus 0.25000 for a neutral forecast. Lower is better."
        )
    top += [
        "",
        "Confidence band | Resolved calls | Mean confidence | Correct fraction",
        "---|---:|---:|---:",
    ]
    for x in z["calibration"]:
        top.append(
            f"{x['band']} | {x['calls']} | {pct(x['confidence'])} | {pct(x['hit_rate'])}"
        )
    top += [
        "",
        "Small groups are descriptive only. Exact ties are excluded from directional accuracy.",
        "",
        "## Online rule versus fixed allocation",
        "",
        "Exposure effects before costs. Selected after the fact.",
    ]
    for k, title in [
        ("missed_upside", "Largest missed upside"),
        ("avoided_downside", "Largest avoided loss"),
    ]:
        x = max((d for d in z["daily"] if d["arm"] == "online"), key=lambda d: d[k])
        top.append(
            f"- {title} was {x[k]:.2%} on {x['day']}."
            if x[k] > 0
            else f"- {title} was zero."
        )
    top += [
        "",
        "## Weekly comparison",
        "",
        "Rank uses net return minus maximum within-week drawdown. Ties share a rank. Partial includes holiday weeks.",
        "",
        "Week of | Coverage | Rank | Rule | Net | Max fall | vs passive | vs fixed | Costs",
        "---|---|---:|---|---:|---:|---:|---:|---:",
    ]
    for w in z["weekly"]:
        top.append(
            f"{w['week']} | {w['week_status']} | {w['rank']} | {w['arm']} | {w['net']:.2%} | {w['worst']:.2%} | {w['vs_passive']:+.2%} | {w['vs_fixed']:+.2%} | ${w['fees']:.2f}"
        )
    return "\n".join(top) + "\n"


if __name__ == "__main__":
    print(markdown(fixture(), "Fictional market replay"))
