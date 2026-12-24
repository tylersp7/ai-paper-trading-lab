"""Compare frozen stock forecasts on an explicit session calendar. No I/O except the CLI."""
import heapq
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from statistics import mean


def require(ok, message):
    if not ok:
        raise ValueError(message)


def label(value):
    return isinstance(value, str) and value and value.strip() == value


def number(value):
    return type(value) in (int, float, Decimal) and math.isfinite(value)


def probability(value):
    require(number(value) and 0 <= value <= 1, "invalid probability")
    # Decide bin and direction before rounding to a display float.
    decimal = Decimal(str(value))
    require(abs(decimal.as_tuple().exponent) <= 350, "unsupported probability precision")
    return Fraction(decimal)


def stamp(value):
    require(isinstance(value, str), "missing UTC timestamp")
    t = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    require(t.strftime("%Y-%m-%dT%H:%M:%SZ") == value, "noncanonical UTC timestamp")
    return t


def close(day):
    # Conservative cutoff for completed US sessions, including early closes.
    return datetime.combine(date.fromisoformat(day), datetime.min.time()) + timedelta(hours=21)


def parse_row(row, agents, dated):
    fields = {"day", "entry", "due", "answers", "change"}
    timing = {"published", "seen", "issued", "vintage", "resolved"}
    if dated:
        fields |= timing
    optional = {"status", "revision"} if dated else {"status"}
    require(fields <= row.keys() <= fields | optional, "missing or unexpected row fields")
    answers = row["answers"]
    require(type(answers) is dict and answers.keys() <= set(agents), "unknown agent")
    values = [probability(p) for p in answers.values() if p is not None]
    change = row["change"]
    status = row.get("status", "resolved")
    if status == "resolved":
        require(number(change) and change >= -1, "invalid fractional return")
    else:
        require(status in ("held", "pending", "missed") and change is None,
                "unavailable outcome must have explicit status and null change")
    issued = close(row["day"])
    resolved = close(row["due"]) if change is not None else None
    if dated:
        require(label(row["vintage"]), "missing evidence vintage")
        issued = stamp(row["issued"])
        require(close(row["day"]) <= stamp(row["published"]) <= stamp(row["seen"]) <= issued
                and issued.date().isoformat() == row["day"], "late or out-of-order evidence")
        if resolved is None:
            require(row["resolved"] is None, "resolution timestamp without an outcome")
        else:
            resolved = stamp(row["resolved"])
            require(resolved >= close(row["due"]), "outcome before close")
    if "revision" in row:
        rev = row["revision"]
        require(type(rev) is dict and set(rev) == {"at", "p", "evidence"}
                and label(rev["evidence"]) and rev["evidence"] != row["vintage"]
                and len(values) == len(agents), "revision needs all originals and new evidence")
        at = stamp(rev["at"])
        require(issued < at and at.date() == issued.date(), "revision outside issue window")
        probability(rev["p"])
    return issued, resolved, values


def metrics(pairs):
    """All benchmark deltas use exactly the rows scored for this forecaster."""
    def average(xs):
        return float(mean(xs)) if pairs else None

    loss = average((p-y)**2 for p, y, _ in pairs)
    bins = []
    for i in range(5):
        group = [(p, y) for p, y, _ in pairs if min(int(p*5), 4) == i]
        if group:
            bins.append(dict(lower=i/5, n=len(group), predicted=float(mean(p for p, _ in group)),
                             observed=mean(y for _, y in group)))
    return dict(scored=len(pairs), brier=loss, calibration=bins,
                vs_coin=loss-.25 if pairs else None,
                vs_prior=average((p-y)**2-(b-y)**2 for p, y, b in pairs),
                non_rises=sum(1-y for _, y, _ in pairs),
                neutral=sum(p == .5 for p, _, _ in pairs),
                hits=sum((p > .5) == bool(y) for p, y, _ in pairs if p != .5),
                misses=sum((p > .5) != bool(y) for p, y, _ in pairs if p != .5))


def compare(data):
    require(type(data) is dict and set(data) == {
        "mode", "series", "agents", "horizon", "sessions", "rows"
    }, "expected a single stock forecast snapshot")
    mode, symbol = data["mode"], data["series"]
    require(mode in ("dated", "replay") and label(symbol) and symbol.upper() != "DGS10",
            "only stock replays and dated stock diagnostics are supported")
    agents, h, days = data["agents"], data["horizon"], data["sessions"]
    require(type(agents) is list and len(agents) >= 2 and all(map(label, agents))
            and len(set(agents)) == len(agents), "need distinct versioned agent names")
    require(type(h) is int and h > 0 and type(days) is list and len(days) > h+1,
            "need a positive horizon and enough sessions")
    for d in days:
        require(label(d) and date.fromisoformat(d).isoformat() == d
                and date.fromisoformat(d).weekday() < 5, "invalid weekday")
    require(days == sorted(set(days)), "session order or duplicate")
    grid = dict(zip(days, zip(days[1:], days[h+1:])))
    require(type(data["rows"]) is list and data["rows"], "empty evaluation")
    rows = {}
    for r in data["rows"]:
        require(type(r) is dict and label(r.get("day")), "expected a dated row")
        d = r["day"]
        require(d not in rows and grid.get(d) == (r.get("entry"), r.get("due")),
                "duplicate or off-calendar question")
        rows[d] = r

    future = []
    rises = resolved_count = 0
    scored = {a: [] for a in agents}
    missing, abstained = Counter(), Counter()
    ensemble, revised, improvements, details = [], [], [], []
    for d, (entry, due) in grid.items():
        detail = dict(day=d, entry=entry, due=due, status="missing")
        details.append(detail)
        if d not in rows:
            missing.update(agents)
            continue
        r = rows[d]
        issued, resolved, values = parse_row(r, agents, mode == "dated")
        while future and future[0][0] <= issued:
            rises += heapq.heappop(future)[1]
            resolved_count += 1
        prior = Fraction(rises+1, resolved_count+2)
        detail.update(status=r.get("status", "resolved"), prior=float(prior), prior_n=resolved_count,
                      spread=float(max(values)-min(values)) if len(values) >= 2 else None)
        answers = r["answers"]
        for a in agents:
            if a not in answers:
                missing[a] += 1
            elif answers[a] is None:
                abstained[a] += 1
        if resolved is None:
            continue
        y = int(r["change"] > 0)
        heapq.heappush(future, (resolved, y))
        for a, p in answers.items():
            if p is not None:
                scored[a].append((probability(p), y, prior))
        if len(values) == len(agents):
            initial = mean(values)
            ensemble.append((initial, y, prior))
            if "revision" in r:
                p = probability(r["revision"]["p"])
                revised.append((p, y, prior))
                improvements.append((p-y)**2-(initial-y)**2)

    reports = {a: dict(metrics(scored[a]), missing=missing[a], abstained=abstained[a],
                       coverage=len(scored[a])/len(grid)) for a in agents}
    return dict(mode=mode, series=symbol, horizon=h, expected=len(grid), rows=details,
                status=dict(Counter(d["status"] for d in details)), agents=reports,
                independent_mean=metrics(ensemble),
                revision=dict(metrics(revised), vs_mean=float(mean(improvements)) if improvements else None))


def unique(items):
    require(len(items) == len(dict(items)), "duplicate JSON key")
    return dict(items)


if __name__ == "__main__":
    try:
        report = compare(json.load(sys.stdin, object_pairs_hook=unique, parse_float=Decimal))
        print(json.dumps(report, allow_nan=False, indent=2))
    except (ValueError, OverflowError, RecursionError) as exc:
        sys.exit(f"Invalid snapshot: {exc}")
