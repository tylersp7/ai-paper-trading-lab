# Plan: how far will the next move stay?

Draft, 2026-12-24. A plan only: nothing is built, run on real rates or recorded. Paper only, and nothing here is advice. It changes nothing in the [research plan](RESEARCH-PLAN.md) or the live test that starts 2027-01-04.

## The question

The series is the ECB euro/dollar reference rate (source: ECB statistics); D, D+1 and D+2 are consecutive expected ECB publication days, and the first published value of each rate is kept.

On day D, using rates published up to D: give a bound `b` so that the move from D+1 to D+2 stays within it 80 times in 100.

- **Move:** `y = |rate(D+2) / rate(D+1) − 1|` in percent, from the exact published decimals. **Inside** means `y ≤ b`.
- **Score (lower is better):** `S = 2b + 10 × max(0, y − b)`. A wide bound pays for its width; a miss pays five times the gap. This is the interval score for −b to +b at 80% (name and source from memory, not checked).

## Benchmark and rule

Both use the 259 moves among the last 260 rates up to D.

| Name | Bound |
| --- | --- |
| `range-year-v1` (benchmark) | The 208th smallest of the 259 moves (80%, rounded up) |
| `range-recent-v1` (rule) | The benchmark's bound × recent size ÷ year size |

- **Recent size:** square root of the weighted mean of the squared moves, weight `0.94^i`, `i` = 0 for the newest (weights divided by their sum).
- **Year size:** square root of the plain mean of the squared moves. If zero, use the benchmark's bound.
- **Nothing is fitted.** 0.94 is a common textbook value, recalled, not checked at a source. There is one rule: a second would split the error allowance.
- **The benchmark is a weak opponent** when big moves bunch. A short-window 80% range is a fairer opponent. Whether to use it (in place of the benchmark or beside it), and the start date, must be settled before any build.

## Count and pass mark

- **Own record:** own names, log and count, never pooled with the direction rules. A row is written before the D+1 rate is published; a missed day is never filled in. A row whose D+1 or D+2 rate is never published is not scored, and is counted as such.
- **Read twice only:** the first 250 rows in the order they were scored and, if needed, the first 500. Before then only counts are shown.
- **Interval** for the mean of `S(rule) − S(benchmark)`: circular block bootstrap with the percentile rule of `hygiene.py`, blocks of 20, 10,000 resamples, seed 1, at 99.5%.
- **Pass:** the whole interval below zero, the mean below zero in both halves, and the rule's bound holds 75% to 85% of outcomes.
- **Otherwise:** a non-pass at 250 goes on to 500. At 500 anything short of a pass is "no result", an interval above zero included. There is no stop for doing worse: on made-up data, a rule exactly as good as the benchmark had an interval wholly above zero, with bunching, at 250, about 15 to 25 times in 100 (under 1 without).
- **A pass leads to nothing** without a new approval.
- **Review** at six months, before any reading and on counts only; the plan lapses unless re-approved.
- **A changed setting is a new name and a count from zero.** If built, this comparison joins the count of attempts in `trials.jsonl`; no earlier verdict changes.

**Linked days.** Big moves come in runs, so daily differences are linked and 250 days carry less than 250 separate ones. At 250 there are only about 12 blocks, so the interval can be too narrow. Misses bunch too, so the 75% to 85% band is easier to leave by chance.

## Chance of a pass (made-up data)

Invented series only. Each day's variance is `s²(1 − a − b) + a × (last move before the cap)² + b × (last variance)`, with `s` = 0.4%; moves follow a Student t with 6 degrees of freedom scaled to variance 1, capped at 8%; rates start at 1.10, rounded to 4 decimals, after 500 discarded days. `a/b` sets how strongly big moves bunch; the values were chosen from memory, not fitted to any real series. 1,000 runs a row, 2,000 resamples. Which row resembles the euro is not known. Figures are times in 100.

| Bunching (`a/b`) | Pass at 250 | Pass by 500 | False win at 250, interval alone |
| --- | --- | --- | --- |
| None (0/0) | 0 | 0 | 0.6 |
| Weak (0.03/0.965) | 5 | 10 | 2.4 |
| Middle (0.05/0.93) | 4 | 9 | 2.3 |
| Strong (0.08/0.90) | 7 | 18 | 3.6 |

**The likely end is "no result":** even with bunching, a pass by 500 (about two years) comes 9 to 18 times in 100.

**The interval is looser than its label.** At 99.5% it should claim a false win 0.25 times in 100; with bunching it did so 2 to 4 times. That was measured by shifting the made-up differences so the true difference is zero. The halves and the band would lower it somewhat (not measured).

## What a result would mean

- **Pass:** over those days, a bound that moved with recent weeks scored better than one from the past year, and held about 80%.
- **It would not show** that this is a good rule among many, that it holds for another series or period, or anything new: big moves following big moves is a textbook pattern.
- **Nothing about which way to trade.** A rise and a fall of one size score the same, so the rule holds no view on direction. No price, cost or product that pays for a range is in the test.
- **"No result"** does not show sizes are unpredictable, or that the rule is worse.

## No choosing after seeing

The lab has looked at this series once, for direction. So, apart from the choices left open above and under the decisions below, the settings are fixed here before any real rate is used for this question, and there is **no history run**: the only evidence is rows logged before the outcome. The writer computed and read no move size; from general background, 2020 and 2022 were rougher for the euro than 2019 (unchecked).

## Decisions for the owner

1. **Pass level.** Recommendation: **99.5%**, because its measured false-win rate with bunching (2 to 4 in 100) is about what a 95% label promises (2.5 in 100). At an actual 95% label, a pass by 500 roughly doubles (19 to 38) and so does a false win (5 to 6).
2. **Build it?** Recommendation: **not now.** Nothing needs it before January 4, and with bunching 8 or 9 runs in 10 ended in "no result" (all of them without). Build it later only as a method exercise.

**Are we overcomplicating this?** One rule, one benchmark, one score, two readings, nothing fitted. Building it needs one new script and log, leaves the recorder alone and needs its own approval. Not building it is also reasonable.
