# Paper Lab

**Can a forecast be right and still lose to a simple benchmark?** Run a small fictional market, compare eight rules and trace how a prediction becomes a simulated portfolio result. Everything runs offline on Python 3.9 or newer with the standard library. There is no account, data download or order interface.

## Run the example

From this directory run the checks and then the example.

```sh
python3 -B -m unittest discover -s .
python3 -B evaluate.py
```

The report is Markdown on standard output. For the underlying records, import evaluate and call `evaluate.score(evaluate.fixture())`. This returns daily results, weekly comparisons, forecast outcomes, confidence groups and a decision history. All values are simulated. This is an evaluation exercise. It provides no evidence of future returns.

## What to look for

* Each alternative gets the same starting balance and final deposit. The daily net return removes that deposit before dividing by yesterday’s value. The cumulative return chains daily returns.
* Cash, passive and a constant two-thirds allocation are the benchmarks. Trend and volatility rules vary market exposure. A small statistical learner estimates the probability of an up move given the direction over three past sessions. It uses smoothed counts of completed outcomes. The combined rule averages three targets. The economic rule demonstrates abstention when there is no validated input.
* A decision at a close sets the target for the following close. It first earns the return between the next two closes. A flat market counts as no increase. The final two probabilities are unresolved. Forecast error is the mean squared distance between the predicted probability and the outcome. Compare against 0.25 for a constant 50 percent forecast.
* The model’s confidence is the larger of the two class probabilities. An exact half is neutral. Do not infer statistical calibration from a handful of calls.
* Trading costs are 0.10 percent per dollar traded. Weekly ranking subtracts the worst within-week drawdown from net return. It is a display convention. Partial weeks are labeled. The attribution compares prior exposure times the market move with the fixed rule, then separates fee differences. A missed rise or avoided loss is a retrospective comparison, never a claim that a particular order could have executed.
* This fabricated path skips weekends but does not model an exchange calendar. Fractional positions, fills at a future close, cash yielding zero and simplified costs are deliberate limitations. There are no dividends, taxes, delays, spreads beyond the assumed charge or brokerage effects.

## Experiments

Use `simulate(BARS, bp=25)` to compare higher costs with the default and with zero. Keep scored primary records separate. Change a future close and verify that earlier decisions stay fixed. Check what happens when a contribution falls on a flat day. Never tune on a path and present the same path as a new test.

## Tests

The examples check accounting, forecast timing, shortened inputs, duplicate and rearranged dates, exposure and fee attribution, weekly aggregation and tampered records. The included input is entirely invented. No external license or API is needed to run the example.
