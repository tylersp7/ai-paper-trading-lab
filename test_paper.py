import contextlib
import hashlib
import io
import json
import random
import tempfile
import unittest
from datetime import date, timedelta
from fractions import Fraction as F
from pathlib import Path
from unittest import mock

import daily
import forward
import paper
import test_reading

COST = F(9, 100000)  # dollars for each euro bought or sold


def days(n, start=date(2027, 1, 5)):
    """Made-up rate days: weekdays from the first day a position can be taken."""
    out, d = [], start
    while len(out) < n:
        if daily.is_ecb_day(d):
            out.append(str(d))
        d += timedelta(days=1)
    return out


def flat(n, rate=1.25):
    return {d: rate for d in days(n)}


class Account(unittest.TestCase):
    def test_a_position_is_nine_tenths_of_money_paid_in_and_pays_the_trading_cost(self):
        rates = flat(1)
        got = paper.account(rates, {"2027-01-05": 0.6})
        euros = F(900) / F("1.25")
        self.assertEqual(got["value"], 1000 - euros * COST)
        self.assertEqual((got["orders"], got["quiet"]), (1, 0))

    def test_holding_cost_runs_for_every_calendar_night_and_differs_by_side(self):
        rates = {"2027-01-08": 1.25, "2027-01-11": 1.25}  # Friday to Monday, three nights
        for p, yearly, side in ((0.6, F(3, 100), 1), (0.4, F(1, 100), -1)):
            got = paper.account(rates, {"2027-01-08": p, "2027-01-11": p})
            self.assertEqual(got["value"], 1000 - 720 * COST - 3 * 900 * yearly / 365)

    def test_only_a_probability_outside_the_band_takes_a_side(self):
        for p, orders in ((0.52, 0), (0.48, 0), (0.5200001, 1), (0.4799999, 1)):
            self.assertEqual(paper.account(flat(1), {"2027-01-05": p})["orders"], orders, p)

    def test_days_without_a_forecast_hold_the_position_and_are_still_counted(self):
        got = paper.account(flat(5), {"2027-01-05": 0.6})
        self.assertEqual((got["orders"], got["quiet"]), (1, 4))

    def test_the_first_days_cost_counts_in_the_worst_fall(self):
        got = paper.account(flat(1), {"2027-01-05": 0.6}, through="2027-01-05")
        self.assertEqual(got["worst"], 0)  # no order is placed on the day it is shown
        got = paper.account(flat(2), {"2027-01-05": 0.6}, through="2027-01-06")
        lost = 2 * 720 * COST + F(900 * 3, 100 * 365)  # open, one night, close
        self.assertEqual(got["value"], 1000 - lost)
        self.assertEqual(got["worst"], lost / 1000)
        self.assertEqual(got["orders"], 2)  # the closing trade is an order

    def test_one_hundred_arrives_on_the_first_rate_day_of_each_month_from_february(self):
        rates = {"2027-01-29": 1.25, "2027-02-01": 1.25, "2027-02-02": 1.25}
        got = paper.account(rates, {})
        self.assertEqual((got["paid"], got["value"], got["orders"]), (1100, 1100, 0))

    def test_a_payment_alone_places_no_order_and_is_not_a_recovery(self):
        rates = {"2027-01-28": 1.25, "2027-01-29": 1.20, "2027-02-01": 1.20}
        got = paper.account(rates, {"2027-01-28": 0.6, "2027-02-01": 0.6})
        self.assertEqual(got["orders"], 1)
        before = paper.account({d: rates[d] for d in list(rates)[:2]}, {"2027-01-28": 0.6})
        self.assertGreater(got["worst"], before["worst"])

    def test_ten_percent_below_money_paid_in_stops_the_account_for_good(self):
        rates = {"2027-01-05": 1.25, "2027-01-06": 1.06, "2027-02-01": 2.0}
        got = paper.account(rates, {d: 0.6 for d in rates})
        lost = 720 * F("0.19") + F(900 * 3, 100 * 365) + 2 * 720 * COST
        self.assertEqual(got["value"], 1000 - lost)  # no later $100 and no later order
        self.assertEqual((got["paid"], got["orders"], got["quiet"]), (1000, 2, 1))

    def test_the_stop_is_measured_from_money_paid_in_after_the_days_payment(self):
        """Judged from the first $1,000, or before the $100 arrives, it stops at the wrong time."""
        def on_payment_day(value_before):  # long 720 euros from 1.25, three nights
            hold = F(900 * 3 * 3, 100 * 365)
            rate = F("1.25") - (1000 - 720 * COST - hold - value_before) / 720
            rates = {"2027-01-29": "1.25", "2027-02-01": rate}
            return paper.account(rates, {"2027-01-29": 0.6})["stopped"]
        self.assertFalse(on_payment_day(895))  # 995 after the payment, above 990
        self.assertTrue(on_payment_day(880))   # 980 is below 90% of 1,100, though above 900

    def test_a_value_of_exactly_ninety_percent_does_not_stop(self):
        hold = F(900 * 3, 100 * 365)
        rate = F("1.25") - (100 - 720 * COST - hold) / 720
        got = paper.account({"2027-01-05": "1.25", "2027-01-06": rate}, {"2027-01-05": 0.6})
        self.assertEqual((got["value"], got["stopped"]), (900, False))

    def test_a_new_side_is_sized_on_money_paid_in_not_on_the_accounts_value(self):
        rates = {"2027-01-05": "1.25", "2027-01-06": "1.30", "2027-01-07": "1.20"}
        got = paper.account(rates, {"2027-01-05": 0.6, "2027-01-06": 0.4})
        long, short = F(900) / F("1.25"), F(900) / F("1.30")
        expected = (1000 - long * COST + long * F("0.05") - F(900 * 3, 100 * 365)
                    - (long + short) * COST + short * F("0.10") - F(900, 100 * 365))
        self.assertEqual(got["value"], expected)

    def test_gross_result_uses_the_same_orders_and_stop_with_every_cost_at_zero(self):
        rates = {"2027-01-05": 1.25, "2027-01-06": 1.06, "2027-02-01": 2.0}
        got = paper.account(rates, {d: 0.6 for d in rates})
        self.assertEqual(got["gross"], -720 * F("0.19"))

    def test_scrambled_forecasts_earn_nothing_after_costs(self):
        """The control: forecasts moved to random days cannot know the move."""
        walk = random.Random(1)
        rates, r = {}, 1.10
        for d in days(120):
            rates[d] = r
            r = round(r * (1 + walk.gauss(0, 0.004)), 5)
        order = list(rates)
        knows = {a: 0.6 if rates[b] > rates[a] else 0.4 for a, b in zip(order, order[1:])}
        self.assertGreater(paper.account(rates, knows)["gross"], 100)  # the control can fail
        net = gross = 0
        for seed in range(100):
            sides = list(knows.values())
            random.Random(seed).shuffle(sides)
            got = paper.account(rates, dict(zip(knows, sides)))
            net += got["value"] - got["paid"]
            gross += got["gross"]
        self.assertLess(net / 100, 0)
        self.assertLess(abs(gross / 100), 10)  # before costs, about nothing


class Report(unittest.TestCase):
    N = 12  # stands for 250; the second reading is then 24

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "forward_log.jsonl"
        patch = mock.patch.object(forward, "MIN_RESOLVED", self.N)
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, columns, rate=1.25, rates=None, demo=None, real=False, made=None):
        """columns: {rule: [p, ...]}, one forecast a rate day, every move up."""
        length = max(map(len, columns.values()))
        every = list(rates) if rates else days(max(length + 2, self.N + 4))
        log = test_reading.Log(self.path)

        def extra(rule, day, p):  # one more row, taken on `day`
            log.forecasts += 1
            as_of = made or str(daily._step(date.fromisoformat(day), -1))
            log.add(kind="forecast", id=log.forecasts, logged_at=f"{as_of}T18:00:00Z",
                    series=daily.SERIES, forecaster=rule, as_of=as_of, prior_close=1.0,
                    reference_date=day, resolves_on=every[-1], p_up=p, baseline_p=0.5,
                    demo=not real, note="", question="q")

        for i in range(length):
            placed = []
            for rule, ps in columns.items():
                if i >= len(ps) or ps[i] is None:
                    continue
                log.forecasts += 1
                as_of = "2027-01-04" if i == 0 else every[i - 1]
                log.add(kind="forecast", id=log.forecasts, logged_at=f"{as_of}T17:00:00Z",
                        series=daily.SERIES, forecaster=rule, as_of=as_of, prior_close=1.0,
                        reference_date=every[i], resolves_on=every[i + 1], p_up=ps[i],
                        baseline_p=0.5, demo=False, note="", question="q")
                placed.append((log.forecasts, every[i + 1]))
            for m in placed:
                log.resolve(m)
        for rule, (day, p) in (demo or {}).items():
            extra(rule, day, p)
        log.save()
        data = json.dumps(dict(first=rates or {d: rate for d in every}, reported={})).encode()
        (self.folder / "rates.json").write_bytes(data)
        (self.folder / "head.json").write_text(json.dumps(dict(
            rows=len(log.rows), last_hash=log.rows[-1]["hash"],
            rates=[hashlib.sha256(data).hexdigest()])))

    def text(self, **kw):
        return "\n".join(paper.report(self.path, boots=500, **kw))

    def test_before_a_reading_only_counts_are_printed_and_nothing_is_saved(self):
        self.make({rule: [0.6] * (self.N - 1) for rule in daily.RULES})
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        for confirmed in (False, True):
            said = self.text(in_force=confirmed)
            self.assertIn("online: orders 1, days without an order ", said)
            for hidden in ("$", "%", "value", "result", "fall", "long", "short"):
                self.assertNotIn(hidden, said.lower())
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.iterdir()}, before)

    def walk(self):
        """Moving made-up rates and a different forecast for every rule and day."""
        chance, rate, rates = random.Random(7), 1.25, {}
        for d in days(self.N + 4):
            rates[d] = rate
            rate = round(rate * (1 + chance.gauss(0, 0.004)), 5)
        columns = {rule: [chance.choice([0.99, 0.01, 0.5]) for _ in range(self.N)]
                   for rule in daily.RULES}
        return rates, columns

    def test_each_account_uses_its_own_rules_forecast_on_the_day_after_it_was_made(self):
        rates, columns = self.walk()
        self.make(columns, rates=rates)
        said = self.text(in_force=True)
        for rule, ps in columns.items():
            probs = dict(zip(rates, ps))  # the first is taken on 01-05, one a day after
            shown = paper.account(rates, probs, through=list(rates)[self.N])
            line = said.split(f"\n{rule}: " if rule != "online" else f"{rule}: ")[1]
            self.assertIn(f"account value {paper._money(shown['value'])}, money paid in "
                          f"$1,000.00, result {paper._money(shown['value'] - 1000)}, result "
                          f"before costs {paper._money(shown['gross'])}, worst fall "
                          f"{paper._percent(shown['worst'])}", line.split("\n")[1], rule)

    def test_the_counts_are_the_whole_output_and_skip_a_demo_row(self):
        self.make({rule: [0.6] * (self.N - 1) for rule in daily.RULES},
                  demo={"online": ["2027-01-25", 0.01]})
        counted = f"orders 1, days without an order {self.N + 3}."
        self.assertEqual(paper.report(self.path, False, boots=500), [
            f"online: {counted}", f"reversal-v1: {counted}", f"base-rate-v1: {counted}",
            "Days are counted from 2027-01-05, the first day a position can be taken.",
            "Paper research only, not advice. The settings are in docs/PAPER-ACCOUNT.md."])

    def test_a_reading_waits_for_the_pair_with_the_benchmark(self):
        columns = {"online": [0.6] * 13, "base-rate-v1": [None] + [0.5] * 12}
        self.make(columns)
        rows, every = forward.read(self.path), days(15)
        self.assertEqual(paper.reading_day(rows, "online", self.N), every[13])
        self.assertEqual(paper.reading_day(rows, "base-rate-v1", self.N), every[13])

    def test_a_second_or_backdated_row_for_a_position_day_is_refused(self):
        self.make({"online": [0.6] * 3}, demo={"online": ["2027-01-06", 0.01]}, real=True)
        with self.assertRaisesRegex(ValueError, "two forecasts for 2027-01-06"):
            self.text(in_force=False)
        self.make({"online": [0.6] * 3}, demo={"online": ["2027-01-12", 0.01]}, real=True,
                  made="2027-01-05")
        with self.assertRaisesRegex(ValueError, "previous ECB day"):
            self.text(in_force=False)

    def test_due_figures_stay_hidden_until_the_plan_is_confirmed_in_force(self):
        self.make({rule: [0.99] * self.N for rule in daily.RULES})
        said = self.text(in_force=False)
        self.assertNotIn("$", said)
        self.assertIn("--plan-in-force", said)
        self.assertIn("account value $", self.text(in_force=True))

    def test_a_final_reading_closes_the_account_and_later_days_are_not_counted(self):
        self.make({rule: [0.99] * (self.N + 6) for rule in daily.RULES})
        said = self.text(in_force=True)
        # The benchmark is judged against a coin alone and passes, so it closes there.
        self.assertIn(f"base-rate-v1: orders 2, days without an order {self.N - 1}.", said)
        # A rule equal to it cannot beat it: it goes on, and its account stays open.
        self.assertIn("online: orders 1, days without an order 19.", said)
        self.assertNotIn("at 24 results", said)

    def test_the_500_worst_fall_is_printed_both_ways(self):
        """Neither is chosen for the owner: each is named."""
        even = ([0.7] * 3 + [0.3] * 3) * 4  # neither passes nor stops at the first reading
        self.make({"online": [0.7, 0.7, 0.3] * 8, "reversal-v1": even,
                   "base-rate-v1": [0.5] * 24})
        said = self.text(in_force=True)
        later = [x for x in said.splitlines() if "at 24 results" in x]
        first = [x for x in said.splitlines() if "at 12 results" in x]
        self.assertTrue(later and first, said)
        for line in later:
            self.assertIn("counting the closing cost shown at 12 results 0.", line)
            self.assertIn("not counting it 0.", line)
        self.assertIn("%", first[0])

    def test_a_changed_rates_file_is_refused(self):
        self.make({rule: [0.6] * 3 for rule in daily.RULES})
        (self.folder / "rates.json").write_text(json.dumps(dict(first={}, reported={})))
        with self.assertRaisesRegex(ValueError, "head.json"):
            self.text(in_force=False)


if __name__ == "__main__":
    unittest.main()
