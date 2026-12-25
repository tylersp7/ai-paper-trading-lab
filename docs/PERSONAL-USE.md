# Could Tyler rely on Paper Lab personally?

Plain-English assessment, 2026-12-19. **This is not investment advice and makes no recommendation to trade, to hold, or to avoid any asset.** It lists what evidence would be needed before anyone could lean on this project, and what could go wrong. The lab itself stays paper-only: no broker, account, orders or real money.

## Where it stands today

**No. There is no evidence to rely on.** The lab replays 30 invented price bars. That replay comes from no real market, so it says nothing about how any rule would do with real money. A [history test](HISTORY-TEST.md) of four frozen rules on past euro/dollar rates passed none of them, and one scored worse than a coin. The daily recorder reads a real public rate, but it has no resolved result yet. The forward log has **0 resolved forecasts**. On the invented path the learning rule trailed a plain two-thirds allocation even with zero fees. That tells us the code works and the question is hard. It does not tell us anything about markets.

## What "rely on it" would have to mean

Say what you would actually do with the output, in writing, before looking at any result. "I would read it as one input" needs less evidence than "I would size a position from it". The gates below get stricter as the use gets bigger.

## Evidence needed, in order

| Gate | What must be true | Today |
| --- | --- | --- |
| 1 Honest tools | Probes show no peeking at the future, no label leakage, costs charged | Met on the fixture (`hygiene.py`) |
| 2 Forward forecasts | At least 250 resolved forecasts, logged before the outcome, on one series chosen in advance, that meet [the research plan](RESEARCH-PLAN.md)'s pass rule, which asks more than beating a coin flip | 0 of 250 |
| 3 Repeat | The same result in both halves of the log, and again on a second period | Not started |
| 4 Costs | Break-even cost at least twice the real all-in cost of trading, including spread, fees and taxes | Not measurable yet |
| 5 Trial count | Every rule and setting ever tried is in the ledger and the winner is quoted as "1 of N" | Ledger started; earlier tuning was not logged |
| 6 Sealed test | One final run on dates never used to build or choose the rule | Not started |
| 7 Drawdown | Paper drawdowns stay inside a limit you set beforehand, over a period that includes a bad stretch | 30 invented days cannot show this |
| 8 Independent look | Someone not involved in building it reviews the log and the code | Not started |

## How much data that really means

- **Forecasts.** 250 forecasts can only reveal a large edge. At the research plan's 99.5% mark, a rule that says 55% or 45% needs, for an even chance of showing, about 3,120 forecasts if it is truly right 55 times in 100, or about 770 if right 57.5 times; for an 80% chance, about 5,270 and 1,300 (computed from a formula). One forecast a day is about a year for 250, about 3 and 5 years for 770 and 1,300, and about 12 and 21 years for 3,120 and 5,270.
- *Previous wording, kept for the record (corrected 2026-12-24, wording only; no rule changes):* A small, real edge could need about 1,600 (my arithmetic, unverified). One forecast a day is about a year for 250 and about six years for 1,600.
- **Returns.** A common rule of thumb: the years needed to tell a strategy from luck are about (2 ÷ its yearly return-to-risk ratio) squared. A ratio of 1.0 needs about 4 years; 0.5 needs about 16. This is textbook arithmetic and assumes steady, independent returns, which markets are not.
- **Bad times.** A year with no large fall tells you little about the next one. You cannot schedule a crash, so the sample may take longer than the arithmetic says.

## Costs this lab does not model

Dividends, taxes, spread, slippage, borrowing, rejected or partial fills, account minimums, and interest on idle cash. Each can erase a thin edge. The break-even cost in `hygiene.py` tells you how much cost an edge could survive, not what your costs would be.

## Drawdown limits

Decide, before the first forward row, the largest loss you could sit through without changing the plan: a percentage and a length of time. Then compare it to the worst paper fall in the log. The lab's current figures come from 30 invented days and say nothing about this. Paper losses are also easier to sit through than real ones.

## Main risks

- **False discovery.** Try enough rules on one path and one will look good. The ledger exists to count the tries.
- **Overfitting and drift.** A rule that fits the past can fail as conditions change.
- **Small samples.** Short logs produce lucky streaks. Treat any result before 250 as noise.
- **Data.** Free data can be wrong, revised after the fact, or missing companies that failed. Terms of use also need reading before any fetch.
- **Entry.** Closes typed by hand can be mistyped, and the daily recorder depends on the published file being right. The log proves order, not accuracy.
- **Authority.** A neat report can feel like advice. It is a test of a method. Treat output from any AI agent about markets as a hypothesis to test, never a signal to act on.
- **Scope creep.** Connecting a broker or adding paid data would change the risk; neither is part of this project. A timer file for the daily recorder exists, and only the owner may switch it on.

## What would change this assessment

Passing gates 2 to 6 in the order above, with the numbers on the page. Even then this document would say "evidence exists that this rule beat a coin flip, and the usual share of rising days (`base-rate-v1`), on one series" (the benchmark itself is compared with the coin only), which is a research finding, not a reason to trade. Any decision about real money remains yours, ideally with a licensed adviser who knows your situation.
