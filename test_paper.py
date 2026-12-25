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
import reading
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

    def make(self, columns, rate=1.25, rates=None, demo=None, real=False, made=None, note="",
             early=False):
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
                    demo=not real, note=note, question="q")

        def extras():
            for rule, (day, p) in (demo or {}).items():
                extra(rule, day, p)

        if early:  # typed before the recorder ran
            extras()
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
                        baseline_p=0.5, demo=False, note=daily.NOTE, question="q")
                placed.append((log.forecasts, every[i + 1]))
            for m in placed:
                log.resolve(m)
        if not early:
            extras()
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

    BAD_ROWS = (("2027-01-06", None, "another forecast for that day came first"),
                ("2027-01-12", "2027-01-05", "it was not made for the previous ECB day"))

    def test_a_left_out_row_is_named_while_figures_are_hidden_and_before_a_reading(self):
        for length in (self.N, self.N - 1):  # due and hidden, then not yet due
            self.make({rule: [0.6] * length for rule in daily.RULES},
                      demo={"online": ["2027-01-06", 0.01]}, real=True)
            self.assertIn("A hand-typed row for the position of 2027-01-06 is left out",
                          self.text(in_force=False), length)

    def test_a_bad_row_is_not_used_on_a_day_with_no_other_row(self):
        columns = {rule: [0.5] * self.N for rule in daily.RULES}
        columns["online"][5] = None  # no forecast for the sixth day
        day = days(8)[5]
        self.make(columns)
        clean = self.text(in_force=True)
        self.make(columns, demo={"online": [day, 0.99]}, real=True, made="2027-01-05",
                  note="typed by hand")  # any note but the recorder's marks it as typed
        said = self.text(in_force=True)
        self.assertIn(f"A hand-typed row for the position of {day} is left out", said)
        self.assertIn("online: orders 0,", said)
        self.assertEqual([x for x in said.splitlines() if "hand-typed" not in x],
                         clean.splitlines())

    def test_a_bad_hand_typed_row_is_named_and_changes_nothing(self):
        """One typing slip must not stop the accounts for good, nor move a figure."""
        rates, columns = self.walk()
        self.make(columns, rates=rates)
        clean = self.text(in_force=True).splitlines()
        for day, made, why in self.BAD_ROWS:
            self.make(columns, rates=rates, demo={"online": [day, 0.01]}, real=True, made=made)
            said = self.text(in_force=True).splitlines()
            named = f"  A hand-typed row for the position of {day} is left out of this account: {why}."
            self.assertIn(named, said)
            said.remove(named)
            self.assertEqual(said, clean)

    def test_a_row_carrying_the_recorders_note_is_never_left_out(self):
        for day, made, why in self.BAD_ROWS:
            self.make({"online": [0.6] * 8}, demo={"online": [day, 0.01]}, real=True,
                      made=made, note=daily.NOTE)
            with self.assertRaisesRegex(ValueError, why):
                self.text(in_force=False)

    def test_the_recorders_row_replaces_a_typed_row_that_came_first(self):
        """A slip in only the end date lets both rows in. It must not stop the accounts."""
        rates, columns = self.walk()
        columns["online"][5] = 0.99
        self.make(columns, rates=rates)
        clean = self.text(in_force=True).splitlines()
        day = list(rates)[5]
        self.make(columns, rates=rates, demo={"online": [day, 0.01]}, real=True, early=True)
        said = self.text(in_force=True).splitlines()
        named = (f"  A hand-typed row for the position of {day} is left out of this account: the recorder's "
                 "own row for that day is used.")
        self.assertIn(named, said)
        said.remove(named)
        self.assertEqual(said, clean)

    def test_a_typed_row_that_is_used_is_named_while_figures_are_hidden(self):
        columns = {rule: [0.99] * self.N for rule in daily.RULES}
        columns["online"][5] = None  # the recorder has no row for the sixth day
        day = days(8)[5]
        self.make(columns, demo={"online": [day, 0.99]}, real=True)
        said = self.text(in_force=False)
        self.assertIn(f"  A hand-typed row is the forecast for the position of {day}.", said)
        for hidden in ("$", "%"):
            self.assertNotIn(hidden, said.split("Figures are due")[0])

    def test_a_typed_row_for_a_day_after_the_account_closed_is_not_called_used(self):
        day = days(self.N + 4)[self.N + 2]
        self.make({rule: [0.99] * self.N for rule in daily.RULES},
                  demo={"base-rate-v1": [day, 0.99]}, real=True)
        self.assertNotIn("is the forecast for the position of", self.text(in_force=True))

    def test_a_second_typed_row_never_replaces_the_first(self):
        def row(p):
            return dict(kind="forecast", demo=False, series=daily.SERIES, forecaster="online",
                        as_of="2027-01-05", reference_date="2027-01-06", p_up=p, note="")
        probs, left, typed = paper._probs([row(0.9), row(0.1)], "online")
        self.assertEqual((probs, typed), ({"2027-01-06": 0.9}, {"2027-01-06"}))
        self.assertIn("another forecast for that day came first", left[0])

    def test_a_typed_row_on_the_closing_day_is_not_called_the_forecast(self):
        """No order is placed on the day an account closes."""
        day = days(self.N + 4)[self.N]
        self.make({rule: [0.99] * self.N for rule in daily.RULES},
                  demo={"base-rate-v1": [day, 0.99]}, real=True)
        said = self.text(in_force=True)
        self.assertIn(f"as of {day}", said)
        self.assertNotIn("is the forecast for the position of", said)

    def test_a_typed_row_for_a_day_with_no_rate_yet_is_not_named(self):
        every = days(self.N + 4)
        self.make({rule: [0.99] * (self.N - 1) for rule in daily.RULES},
                  demo={"online": [every[-2], 0.99]}, real=True)
        data = json.dumps(dict(first={d: 1.25 for d in every[:-2]}, reported={})).encode()
        (self.folder / "rates.json").write_bytes(data)
        head = json.loads((self.folder / "head.json").read_text())
        head["rates"] = [hashlib.sha256(data).hexdigest()]
        (self.folder / "head.json").write_text(json.dumps(head))
        self.assertNotIn("is the forecast for the position of", self.text(in_force=False))

    def falls_at_500(self, low):
        """Long from 1.25 throughout; the rate is lower on one day only: {day number: rate}."""
        rates = {d: 1.25 for d in days(2 * self.N + 4)}
        for i, rate in low.items():
            rates[list(rates)[i]] = rate
        self.make({rule: [0.6] * (2 * self.N) for rule in daily.RULES}, rates=rates)
        closed = [dict(rule=rule, read_at=2 * self.N, outcome="passes") for rule in daily.RULES]
        with mock.patch.object(reading, "read_rules", return_value=closed):
            return next(x for x in self.text(in_force=True).splitlines() if "at 24 results" in x)

    def test_the_two_worst_falls_differ_when_the_first_reading_day_was_the_low(self):
        said = self.falls_at_500({self.N: 1.172})
        self.assertIn("closing cost shown at 12 results 5.75%, worst fall not counting it "
                      "5.74%", said)

    def test_a_later_and_deeper_fall_is_the_same_both_ways(self):
        said = self.falls_at_500({self.N: 1.172, 20: 1.15})
        self.assertIn("closing cost shown at 12 results 6.76%, worst fall not counting it "
                      "6.76%", said)

    def test_a_shortened_option_name_is_not_accepted(self):
        """`--p` must never stand for the owner's statement that the plan is in force."""
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            paper.main(["--log", str(self.path), "--plan"])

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
