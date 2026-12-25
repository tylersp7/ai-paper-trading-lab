# Paper-account settings

Written 2026-12-24, before the first forward row. Paper only: no broker, no account, no order and no money. Nothing here is advice. No script for these accounts exists yet.

**Not locked yet.** The owner approved the items under "Approved"; everything else needs their yes. Once confirmed and merged, **nobody changes anything on this page.** A mistake found later is reported beside the result. If it is merged after 2027-01-04, the accounts start at the first forecast day after the merge, with nothing filled in for earlier days.

This changes nothing in the [research plan](RESEARCH-PLAN.md). A paper account makes no pass or fail claim.

**Expect "no clear result".** In a made-up review simulation, a rule that states 55% or 45% and is truly right 53 times in 100 passed in about 1 run in 120, counting both readings.

## Approved by the owner

| Setting | Value |
| --- | --- |
| Live test | Starts 2027-01-04 |
| Accounts | One paper account per recorded rule (`online`, `reversal-v1`, `base-rate-v1`) |
| Money | $1,000 at the start and $100 a month |
| Costs | Realistic trading costs; no fixed fees |
| Loss stop | An account 10% below the money paid in stops trading for good. The rule's forecasts and its count go on unchanged, `base-rate-v1` included |
| Hidden | Profit, account value, gross result, worst fall and any comparison with cash, until that rule's official reading, and again between 250 and 500 |

**The `base-rate-v1` account will probably never trade:** its forecast should stay close to 50%, inside the band in P1.

## Proposed: each needs the owner's yes

| # | Setting | Proposed | How it was chosen |
| --- | --- | --- | --- |
| P1 | Position band | Hold euros if the forecast is above 52%, sold short if below 48%, nothing in between | Under 5 points, so that `reversal-v1` (45% or 55%) trades. No data favours 2 points over 1 or 3 |
| P2 | Position size | 90% of the money paid in, in dollars, turned into euros at the order's rate | Set by money paid in, not account value. A short can still grow past the account's value (euro up about 5.6%) before the stop |
| P3 | Spread | 0.7 pip on each euro bought or sold. A pip is 0.0001 dollars per euro | Half of the 1.4 on one US dealer's public pricing page, read 2026-12-24. No unit or date was given |
| P4 | Slippage | 0.2 pip on each euro bought or sold | **Invented** |
| P5 | Holding cost, euros held | 3.0% a year | The example on the same dealer's financing page, not a current quote |
| P6 | Holding cost, sold short | 1.0% a year | **Deliberately harsh.** A short would more likely receive interest than pay it, but that rests on one example, so no income is assumed |
| P7 | Cost lines | Base = P3 to P6. 2x and 3x multiply all four, on the same orders | The lines differ only in cost |
| P8 | Unused money | Earns nothing | Harsh and simple |
| P9 | Cash comparison | The same money paid in, earning 4.0% a year | **Invented** round number |
| P10 | Monthly $100 | On the first ECB day of each month from February 2027; none to a stopped account | A fixed public date |
| P11 | Loss stop | Checked at each rate day on the base line. The 2x and 3x lines do not stop on their own, so they can fall further | One set of orders |
| P13 | Shown before a reading | Counts only: orders, refused orders, days without an order. No dollar amounts. A script prints and saves no value or side | Cost amounts differ for held and short, so they would give away each side |
| P14 | Daily order | "How an account trades", below | So that two people get the same account |
| P15 | Reading and end | "Reading and end", below | Same |
| P16 | "Worst fall" and "gross result" | Worst fall is the largest drop from an earlier high in the value of one unit: the account starts with 1,000 units at $1, the start counts as a high, and each $100 buys units at the value just before it is added. Gross result is value less money paid in, for the same orders with every cost set to zero | So that a payment cannot look like a recovery. Worst fall can exceed 10% without a stop, which is measured against money paid in |
| P17 | How long the loss limit holds | No time limit: it holds until the account stops, has its last reading or closes under P15 | The [personal-use page](PERSONAL-USE.md) asks for a percentage and a length of time |

## How an account trades (P14)

- **First days.** The first forecast used is the one for 2027-01-04. Its position is taken at the 2027-01-05 rate.
- **Price.** The recorder's first-seen rate for every ECB day (`rates.json`), never a fresh download. A forecast made on day D is about the move from D+1 to D+2, so its position is taken at the D+1 rate. A position is therefore already taken at the start of the move the forecast is about, so no later-fill line is kept: it would measure a different question.

On each rate day, in this order:

1. Charge holding cost for each calendar night since the last rate day: the yearly rate ÷ 365 × the dollar size last ordered.
2. Add the $100 if it is due.
3. Value = cash + euros × rate, where euros are below zero for a short. If value is below 90% of the money paid in, close at this rate with its cost and stop for good.
4. Otherwise place the order for this day's forecast: the difference between the euros wanted and the euros held, costing that many euros × (spread + slippage). An unchanged side with unchanged money paid in is no order.

- **A missed day** (no forecast for this rate day): no order, not even a resize. The $100 is still added, the position is held, and the size changes at the next order.
- **Nothing is rounded.**
- **Counts.** An order is a day with a trade, including the closing one. A refused order is a day after the stop whose forecast is outside the band. Every other rate day is a day without an order.

## Reading and end (P15)

- A rule's account is shown as of the last rate day that scored a result its reading counts, with the cost of closing included. If the rule is extended, it is hidden again until 500.
- When a rule stops, or its recording ends, its account closes at the next rate day and gets no more $100.
- If the plan lapses before a rule's reading, the account closes and its dollars stay hidden.

**Example at a made-up rate of 1.10:** $900 is about 818 euros. Buying or selling them costs about $0.07, switching sides about $0.15, one night held about $0.07 and one night short about $0.02.

## What this leaks, and what it leaves out

- A stop shows in the counts. It tells the date, a value near 90% of the money paid in less the closing cost, a place below accounts still trading, and no further $100.
- How often: in a made-up review run (no skill, side changes 1 day in 5, daily swing 0.4%) the stop was met about 6 times in 100 within 250 days and 24 within 500. At a 0.3% swing: 1 and 11. At 0.5%: 14 and 37.
- The review runs are not in this repository, so a public reader cannot check them.
- Left out on purpose: a stock-fund comparison, tax, random refusals and thin-market days.
- The reference rate is not a price anyone can trade at. A year or two of paper money cannot prove an edge.
