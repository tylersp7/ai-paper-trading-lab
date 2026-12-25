# Paper-account settings

Written 2026-12-24, before the first forward row. Paper only: no broker, no account, no order and no money. Nothing here is advice. No script for these accounts exists yet.

**Not locked yet.** The owner approved the items under "Approved". The numbers under "Proposed" need their yes or a different value. Once confirmed and merged, before 2027-01-04, **nobody changes any of them.** A mistake found later is reported beside the result; the number stays.

This adds nothing to, and changes nothing in, the [research plan](RESEARCH-PLAN.md): its rules, counts, readings and pass mark stand alone. A paper account makes no pass or fail claim.

**Expect "no clear result".** The live record can confirm only a very large edge. In a made-up simulation during review, a rule truly right 53 times in 100 passed in about 1 run in 120, counting both readings.

## Approved by the owner

| Setting | Value |
| --- | --- |
| Live test | Starts 2027-01-04 |
| Accounts | One paper account per recorded rule (`online`, `reversal-v1`, `base-rate-v1`) |
| Money | $1,000 at the start and $100 a month |
| Costs | Realistic trading costs; no fixed fees |
| Loss stop | An account 10% below the money paid in stops trading for good. The rule's forecasts and its count go on unchanged, `base-rate-v1` included |
| Hidden | Profit, account value, gross result, worst fall and any comparison with cash, until that rule's official reading, and again between 250 and 500 |
| Shown before a reading | Counts only: trades, costs, refused orders, days without an order |

## Proposed: each needs the owner's yes

| # | Setting | Proposed | How it was chosen |
| --- | --- | --- | --- |
| P1 | Position band | Hold euros if the forecast is above 52%, the opposite (sold short) if below 48%, nothing in between | It must be under 5 points or `reversal-v1` (45% or 55%) never trades. 2 points skips forecasts close to a coin. No data favours 2 over 1 or 3 |
| P2 | Position size | 90% of the money paid in | No more than the account is worth while it is trading (bar the day the stop is met), so no borrowing. Sized on money paid in, not on account value, so the costs shown early do not reveal the hidden value |
| P3 | Spread | 0.7 pip each time euros are bought or sold (half of 1.4). A pip is 0.0001 dollars per euro | 1.4 is listed on one US dealer's public pricing page, read 2026-12-24; the page gave no unit or date, so pips is our reading |
| P4 | Slippage (price movement before the fill) | 0.2 pip each time | **Invented.** It can only be measured with real quotes |
| P5 | Holding cost, euros held | 3.0% a year on the position size (P2), for each calendar night | The example on the same dealer's financing page. Not a current quote |
| P6 | Holding cost, euros sold short | 1.0% a year on the position size (P2), for each calendar night | **Invented:** the dealer's stated average mark-up, with no interest credit |
| P7 | Cost lines | Base = P3 to P6. 2x and 3x multiply all four by 2 and by 3 | So that the three lines differ only in cost |
| P8 | Unused money | Earns nothing | Keeps the account to trading and costs |
| P9 | Cash comparison | The same money paid in, earning 4.0% a year | **Invented** round number; no current rate was looked up |
| P10 | Monthly $100 | On the first ECB day of each month from February 2027. A stopped account gets no more | A fixed public date; money added to a stopped account would only hide its loss |
| P11 | Loss stop check | At each rate, after costs, on the base line. The 2x and 3x lines re-price the same trades and do not stop separately | One set of trades and counts |

## How an account trades

- **Price.** The ECB rates stored in the recorder's log, never a fresh download. A forecast made on day D predicts the move from D+1 to D+2, so its position is taken at the D+1 rate and held to the next order.
- **Only the change costs.** An order is the difference between the position wanted and the one held. An unchanged side with unchanged money paid in is no order. Going from held to sold short trades both amounts.
- **A day without an order.** No forecast (a missed day), or a position already as wanted. After a missed day the position is held and the holding cost runs.
- **Refused orders.** Orders a stopped account would have placed, and orders under 1 euro. No random refusals.
- **The stop.** The position is closed at the rate that showed the fall, with its cost, and the account never trades again.
- **Showing the result.** At a rule's reading, its account may be shown only as of the last result that reading counts. If extended, it is hidden again until 500.

**An example with a made-up rate of 1.10.** With $1,000 paid in, the position is $900, about 818 euros. Opening it costs about $0.07; going straight from held to sold short costs about $0.15; one night held costs about $0.07.

## What this leaks, and what it leaves out

- A stopped account shows up in the counts, so the owner learns that it fell 10%, and nothing more. In a made-up review run with a no-skill rule and a full-size position, this happened about 15 times in 100 within 250 days and 35 in 100 within 500.
- Left out on purpose: a stock-fund comparison, tax, random refusals and thin-market days.
- The reference rate is not a price anyone can trade at. Using it as the middle price is an assumption.
- A year or two of paper money cannot prove an edge. It can show what trading a rule would have cost.
