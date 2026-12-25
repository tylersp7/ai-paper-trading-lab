# Plan: how far will the next move stay?

Draft, 2026-12-24. A plan only: nothing is built, run on real rates or recorded. Paper only, and nothing here is advice. It changes nothing in the [research plan](RESEARCH-PLAN.md) or the live test that starts 2027-01-04.

It replaces an earlier "bigger than usual?" plan. **Carried over:** the D+1 to D+2 timing, the 260-close window, and stating the chance of passing the whole pass mark first. Its yes-or-no question, three comparisons and history run are dropped.

## The question

On day D, using closes published up to D: give a bound `b` so that the move from the close on D+1 to the close on D+2 stays within it 80 times in 100.

- **Move:** `y = |close(D+2) / close(D+1) − 1|` in percent, from the exact published decimals. **Inside** means `y ≤ b`.
- **Score (lower is better):** `S = 2b + 10 × max(0, y − b)`. A wide bound pays for its width; a miss pays five times the gap.

This is the interval score for −b to +b at 80% (name and source from memory: **open**). By algebra it is ten times the 0.8 pinball loss plus `2y`, the same for every rule, so both rank rules alike.

## Benchmark and rule

Both use the 259 moves among the last 260 closes up to D.

| Name | Bound |
| --- | --- |
| `range-year-v1` (benchmark) | The 208th smallest of the 259 moves (80%, rounded up) |
| `range-recent-v1` (rule) | The benchmark's bound × recent size ÷ year size |

- **Recent size:** square root of the weighted mean of the squared moves, weight `0.94^i`, `i` = 0 for the newest (weights divided by their sum).
- **Year size:** square root of the plain mean of the squared moves. If zero, use the benchmark's bound.
- **Nothing is fitted.** 0.94 is a common textbook value, recalled, not checked at a source. There is one rule: a second would split the error allowance.

## Count, pass mark and stop

- **Own record:** own names, log and count, never pooled with the direction rules. A row is written before the D+1 rate is published; a missed day is never filled in. The count starts at the first row.
- **Read twice only,** at 250 scored forecasts and, if needed, 500. Before then only counts are shown.
- **Interval** for the mean of `S(rule) − S(benchmark)`: circular block bootstrap, blocks of 20, 10,000 resamples, seed 1, at 99.5%.
- **Pass:** the whole interval below zero, the mean below zero in both halves, and the rule's bound holds 75% to 85% of outcomes.
- **Stop:** an interval wholly above zero stops the rule. Otherwise a non-pass at 250 goes on to 500, and at 500 it is "no result".
- **Review** at six months, before any reading; the plan lapses unless re-approved.
- **A changed setting is a new name and a count from zero.**

**Linked days.** Big moves come in runs, so daily differences are linked and 250 days carry less than 250 separate ones. At 250 there are only about 12 blocks, so the interval can be too narrow. Misses bunch too, so the 75% to 85% band is easier to leave by chance.

## Chance of a clear result (made-up data)

Invented series only, 1,000 runs a row, fat-tailed daily moves, clustering strengths (GARCH `alpha/beta`) chosen from memory, 2,000 resamples. Which row resembles the euro is not known. Figures are times in 100.

| Clustering | Pass at 250 | Pass by 500 | Stopped as worse by 500 | False win at 250, interval alone |
| --- | --- | --- | --- | --- |
| None | 0 | 0 | 31 | 0.6 |
| Weak (0.03/0.965) | 5 | 10 | 3 | 2.4 |
| Middle (0.05/0.93) | 4 | 9 | 1 | 2.3 |
| Strong (0.08/0.90) | 7 | 18 | 0 | 3.6 |

**The likely end is "no result":** even with clustering, a pass by 500 (about two years) comes 9 to 18 times in 100.

**The interval is looser than its label.** At 99.5% it should claim a false win 0.25 times in 100; with clustering it did so 2 to 4 times. That was measured by shifting the made-up differences so the true difference is zero. The halves and the band would lower it somewhat (not measured).

## What a result would mean

- **Pass:** over those days, a bound that moved with recent weeks scored better than one from the past year, and held about 80%.
- **It would not show** that this is a good rule among many, that it holds for another series or period, or anything new: big moves following big moves is a textbook pattern.
- **Nothing about which way to trade.** A rise and a fall of one size score the same, so the rule holds no view on direction. No price, cost or product that pays for a range is in the test.
- **"No result"** does not show sizes are unpredictable.

## No choosing after seeing

The lab has looked at this series once, for direction. So every setting is fixed here before any real rate is used for this question, and there is **no history run**: the only evidence is rows logged before the outcome. The writer computed and read no move size; from general background, 2020 and 2022 were rougher for the euro than 2019 (unchecked). The made-up settings were not fitted to any real series.

**Open,** to check at the source if the books become available: the score's published form; how to choose a block length; how far a range's hit rate drifts when days are linked; a simpler fixed size rule (day, week and month averages).

## Decisions for Tyler

1. **Pass level.** Recommendation: **99.5%**, the direction rules' mark. At 95% a pass by 500 roughly doubles (19 to 38) and so does a false win (5 to 6).
2. **Build it?** Recommendation: **not now.** Nothing needs it before January 4, and 8 or 9 runs in 10 ended in "no result". Build it later only as a method exercise.

**Are we overcomplicating this?** One rule, one benchmark, one score, two readings, nothing fitted. Building it needs one new script and log, leaves the recorder alone and needs its own approval. Not building it is also reasonable.
