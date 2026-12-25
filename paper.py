#!/usr/bin/env python3
"""The paper accounts, as docs/PAPER-ACCOUNT.md locks them. It only reads.

    python3 -B paper.py --log ~/paper-lab-record/data/forward_log.jsonl

One pretend account per recorded rule, worked out again on every run from the log and
the first-seen rates beside it. Nothing is saved. Before a rule's official reading only
counts are printed. Paper research only: no broker, no order, no money, never advice.
"""
import argparse
import json
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

import daily
import forward
import history_test
import reading

# Every number below is a setting on the locked page. Do not change one.
START = "2027-01-04"       # P1: the first forecast used
FIRST_DAY = "2027-01-05"   # the first rate day a position can be taken
ABOVE, BELOW = Fraction(52, 100), Fraction(48, 100)   # P4
SIZE = Fraction(9, 10)                                # P5: of money paid in
COST = Fraction(9, 100000)                            # P6: dollars for each euro traded
HOLD = {1: Fraction(3, 100), -1: Fraction(1, 100)}    # P7, P8: a year
FIRST_MONEY, MONTHLY = 1000, 100
STOP = Fraction(9, 10)                                # of money paid in


def _exact(number):
    return Fraction(str(number))  # the published decimals, not the binary float


def account(rates, probs, through=None):
    """One account over the rate days, oldest first. rates: {day: rate}; probs:
    {the day a position is taken: p_up}. With `through`, the account is valued and
    closed on that day, after step 3 and with no new order."""
    cash = paid = units = Fraction(FIRST_MONEY)
    euros = size = Fraction(0)
    gross_cash = cash  # the same orders and stop day with every cost at zero
    high, worst, value = Fraction(1), Fraction(0), cash
    side, stopped, orders, quiet, month, before = 0, False, 0, 0, FIRST_DAY[:7], None
    for day in sorted(d for d in rates if d >= FIRST_DAY and (through is None or d <= through)):
        rate, shown, traded = _exact(rates[day]), day == through, False
        if side:  # 1. holding cost, for each calendar night since the last rate day
            cash -= size * HOLD[side] * (date.fromisoformat(day) - before).days / 365
        before = date.fromisoformat(day)
        if day[:7] != month:  # 2. the monthly money, never after a stop
            month = day[:7]
            if not stopped:
                units += MONTHLY / ((cash + euros * rate) / units)
                cash, gross_cash, paid = cash + MONTHLY, gross_cash + MONTHLY, paid + MONTHLY
        value = cash + euros * rate
        if not stopped and value < paid * STOP:  # 3. the stop
            stopped, traded = True, euros != 0
            cash, gross_cash = value - abs(euros) * COST, gross_cash + euros * rate
            euros, side = Fraction(0), 0
        elif not stopped and not shown:  # 4. the side the forecast asks for
            p = probs.get(day)
            want = side if p is None else (_exact(p) > ABOVE) - (_exact(p) < BELOW)
            if want != side:
                size = paid * SIZE
                new = want * size / rate
                cash -= (new - euros) * rate + abs(new - euros) * COST
                gross_cash -= (new - euros) * rate
                euros, side, traded = new, want, True
        value = cash + euros * rate
        if shown:  # less the cost of closing, which is an order
            value -= abs(euros) * COST
            traded = traded or euros != 0
        orders, quiet = orders + traded, quiet + (not traded)
        unit = value / units
        high = max(high, unit)
        worst = max(worst, (high - unit) / high)
    last = max((d for d in rates if through is None or d <= through), default=None)
    gross = gross_cash + (euros * _exact(rates[last]) if euros else 0) - paid
    return dict(value=value, paid=paid, gross=gross, worst=worst,
                orders=orders, quiet=quiet, stopped=stopped)


def reading_day(rows, rule, size):
    """The day that gave the outcome of the last result the reading at `size` counts."""
    def reached(k):
        coin, paired = reading._values(rows[:k])
        return len(coin[rule]) >= size and (rule == reading.BASE or len(paired[rule]) >= size)

    low, high = 0, len(rows)  # the shortest run of rows that holds the reading
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if reached(middle) else (middle + 1, high)
    last = rows[low - 1]["forecast"]
    return next(r["resolves_on"] for r in rows if r["kind"] == "forecast" and r["id"] == last)


def _rates(log):
    """The first-seen rates, only if head.json still knows this exact file."""
    folder = Path(log).parent
    data = (folder / "rates.json").read_bytes()
    head = json.loads((folder / "head.json").read_text())
    if daily.sha(data) not in head.get("rates", []):
        raise ValueError("rates.json was changed or removed: it does not match head.json")
    return json.loads(data)["first"]


def _money(x):
    return f"{'-' if x < 0 else ''}${abs(float(x)):,.2f}"


def report(log, in_force, boots=history_test.BOOTS):
    """The lines to print. `in_force`: the owner says recording has not ended and the
    research plan has not lapsed before the reading; without it no figure is shown."""
    found = {f["rule"]: f for f in reading.read_rules(log, boots)}
    rows, rates, out = reading._rows(log), _rates(log), []
    first = forward.MIN_RESOLVED
    for rule in daily.RULES:
        probs = {r["reference_date"]: r["p_up"] for r in rows
                 if r["kind"] == "forecast" and not r["demo"] and r["series"] == daily.SERIES
                 and r["forecaster"] == rule and r["as_of"] >= START}
        read_at, outcome = found[rule]["read_at"], found[rule]["outcome"]
        sizes = [s for s in (first, 2 * first) if read_at and s <= read_at]
        days = {s: reading_day(rows, rule, s) for s in sizes}
        closed = days[read_at] if read_at and outcome != "extend to 500" else None
        counts = account(rates, probs, closed)
        out.append(f"{rule}: orders {counts['orders']}, "
                   f"days without an order {counts['quiet']}.")
        if sizes and not in_force:
            out.append("  Figures are due and hidden. The page hides them for good if "
                       "recording ended or the research plan lapsed before the reading; "
                       "pass --plan-in-force to say neither happened.")
            continue
        for size in sizes:
            a = account(rates, probs, days[size])
            fall = (f"worst fall {float(a['worst']) * 100:.2f}%" if size == first else
                    "worst fall not settled (does the closing cost shown at the first "
                    "reading stay in it? the owner decides)")
            out.append(f"  at {size} results, as of {days[size]}: account value "
                       f"{_money(a['value'])}, money paid in {_money(a['paid'])}, result "
                       f"{_money(a['value'] - a['paid'])}, result before costs "
                       f"{_money(a['gross'])}, {fall}")
    out.append("Paper research only, not advice. The settings are in docs/PAPER-ACCOUNT.md.")
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description="The paper accounts of the locked settings page.")
    p.add_argument("--log", required=True, help="the recorder's forward_log.jsonl")
    p.add_argument("--plan-in-force", action="store_true",
                   help="recording has not ended and the research plan has not lapsed")
    a = p.parse_args(argv)
    log = Path(a.log).expanduser()
    if not log.is_file():
        raise ValueError(f"no file at {a.log}")
    print("\n".join(report(log, a.plan_in_force)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError) as err:
        sys.exit(f"refused: {err}")
