# Paper-account settings

**Status: draft, not locked. The numbered settings, the two sections after them and what is left out need the owner's yes.**

Written 2026-12-24, before the first forward row. Paper only: no broker, no account, no order and no money. Nothing here is advice. No script for these accounts exists yet.

Once locked, **nobody changes anything on this page.** A mistake found later is reported beside the result. If it is locked after 2027-01-04, the accounts start at the first forecast day after that, with nothing filled in for earlier days.

This changes nothing in the [research plan](RESEARCH-PLAN.md). A paper account makes no pass or fail claim.

**Expect "no clear result".** In a made-up simulation run during review (not in this repository), a rule that states 55% or 45% and is truly right 53 times in 100 passed in about 1 run in 120, counting both readings.

## Set by the owner earlier

| Setting | Value |
| --- | --- |
| Accounts | One paper account per recorded rule (`online`, `reversal-v1`, `base-rate-v1`) |
| Money | $1,000 at the start and $100 a month |
| Costs | Realistic trading costs; no fixed fees |
| Loss stop | An account 10% below the money paid in stops trading for good. The rule's forecasts and its count go on unchanged, `base-rate-v1` included |
| Hidden | Profit, until that rule's official reading |

**The `base-rate-v1` account will probably never trade:** its forecast should stay close to 50%, inside the band in P4.

## Numbered settings

| # | Setting | Value | How it was chosen |
| --- | --- | --- | --- |
| P1 | Start | The first forecast used is the one made for 2027-01-04 | The live test's date |
| P2 | Also hidden | Account value, gross result, worst fall and any comparison with cash, until the reading, and again between 250 and 500 | Each would show profit |
| P3 | Shown before a reading | Counts only: orders and days without an order. No dollar amounts. A script prints and saves no value or side | Cost amounts differ for held and short, so they would give away each side |
| P4 | Position band | Hold euros if the forecast is above 52%, sold short if below 48%, nothing in between | Under 5 points, so that `reversal-v1` (45% or 55%) trades. No data favours 2 points over 1 or 3 |
| P5 | Position size | 90% of the money paid in, in dollars, turned into euros at the order's rate. Set only when the side changes | A payment alone causes no trade. A short can still grow past the account's value before the stop (for a new account, once the euro rises about 5.6%) |
| P6 | Trading cost | 0.9 pip on each euro bought or sold. A pip is 0.0001 dollars per euro | Spread 0.7 (half of the 1.4 on one US dealer's pricing page, read 2026-12-24, no unit or date given; taken as pips) plus 0.2 slippage (**invented**) |
| P7 | Holding cost, euros held | 3.0% a year | The example on the same dealer's financing page, not a current quote |
| P8 | Holding cost, sold short | 1.0% a year | **Deliberately harsh.** A short would more likely receive interest, but that rests on one example, so no income is assumed |
| P9 | Unused money | Earns nothing, so cash is compared as the money paid in | No invented interest rate |
| P10 | Monthly $100 | On the first ECB day of each month from February 2027; none after the account stops or closes | A fixed public date |
| P11 | "Worst fall" and "gross result" | Worst fall is the largest drop, as a percentage of an earlier high, in the value of one unit at that day's rate, after that night's holding cost; closing costs count, including the one taken off when the account is shown. The account starts with 1,000 units at $1, the start counts as a high, and each $100 buys units at the value just before it is added. Gross result is value less money paid in, for the same orders with every cost set to zero | So that a payment cannot look like a recovery. Worst fall can exceed 10% without a stop, which is measured against money paid in |

## How an account trades

- **Price.** The recorder's first-seen rate for every ECB day (`rates.json`), never a fresh download. A forecast made for day D is about the move from D+1 to D+2, so its position is taken at the D+1 rate: the first at the 2027-01-05 rate. A position is therefore already taken at the start of the move the forecast is about, so no later-fill line is kept: it would measure a different question.

On each rate day, in this order:

1. Charge holding cost for each calendar night since the last rate day: the yearly rate ÷ 365 × the dollar size last ordered.
2. Add the $100 if it is due.
3. Value = cash + euros × rate, where euros are below zero for a short. If value is below 90% of the money paid in, close the position at this rate with its cost. The account stops for good and gets no more $100.
4. Otherwise take the forecast made for the previous ECB day. If the side it asks for (held, short or nothing) differs from the side held, trade to that side at the size in P5, paying the cost in P6.

- **A missed day** (no forecast was made for the previous ECB day): no order. The position is held.
- **A payment can keep an account open:** $895 on a payment day, plus $100, trades on.
- **Nothing is rounded.**
- **Counts.** An order is a rate day with a trade, including a closing one. Every other rate day is a day without an order.
- **Higher costs** can be worked out later, on the same orders and the same stop day: at k times the cost, the result is gross result − k × (gross result − result), where result is value less money paid in.

## Reading and end

- At its rule's last reading (pass, stop or no result, at 250 or 500) the account is shown and closes for good; a stopped account is shown then too, and has had no $100 since its stop. The 10% limit holds as long as it is open.
- If the rule goes on to 500, the account is shown at 250 and hidden again.
- "Shown" means as of the rate day that gives the outcome of the last result the reading counts: the value after step 3, less the cost of closing. At a last reading no new order is placed that day.
- If recording ends before a rule's last reading (the research plan's six-month lapse included), the account closes then and its dollars stay hidden.

## What this leaks, and what it leaves out

- A stop shows in the counts. It tells the date, a value near 90% of the money paid in less the closing cost, a place below accounts still trading, and no $100 after the stop.
- Left out on purpose: a stock-fund comparison, tax, random refusals and thin-market days.
- The reference rate is not a price anyone can trade at. A year or two of paper money cannot prove an edge.
