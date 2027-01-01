# Paper Lab research plan

Status: draft v1, 2026-12-19, updated 2026-12-24. Paper only. No broker, account, order interface or paid data. No schedule is switched on. This plan gives no investment advice to anyone.

## Question

Can a simple, frozen rule forecast the next move of a public price series better than a coin flip, and then beat a plain fixed allocation **after realistic costs**, on data it has never seen?

Today the answer is unknown. There is no forward evidence yet. The lab's 30 invented bars are a method test bench, and their numbers are inputs to a simulation. The one result on real rates is [the history test](HISTORY-TEST.md), which is weaker evidence than a forward record.

## Hypotheses

- **H0 (null).** The online rule's up-probabilities score no better than a constant 50%.
- **H1.** On forward questions, its Brier score is lower than the constant 50%.
- **H2.** If H1 holds, a rule frozen at a commit beats the fixed two-thirds allocation and passive holding after 25 bp costs, on a sealed final interval.
- **H3 (cost).** The break-even cost of that rule is at least twice the cost assumed.

## Phases

| Phase | Work | Status |
| --- | --- | --- |
| 0 Hygiene | Trial ledger, look-ahead / leakage / cost probes, block-bootstrap interval, break-even cost, Brier split, first-period peak test (`hygiene.py`) | built |
| 1 Forward log | Hash-chained forecast log on one public series (`forward.py`), recorded daily by `daily.py` | built for three rules; log empty; not scheduled |
| 2 Historical replay | Freeze rules by commit, replay on free public data, score a sealed final interval once | not run for H2 and H3; the history test of four frozen rules was run once on 2026-12-24 |
| 3 Decision gate | Re-read `docs/PERSONAL-USE.md` against the evidence | after phase 1 reaches its minimum |

Nothing in phase 2 or 3 starts early because phase 1 looks good. Phase 1 is recorded by a script with no AI in it (`daily.py`). Its timer file is in the repository and is switched on only by the owner, after a dry week run by hand into a throwaway folder.

**The series** is the European Central Bank's euro/dollar reference rate (source: ECB statistics), chosen on 2026-12-24 before the first forward row. It replaces the earlier FRED choice: [FRED's terms](https://fred.stlouisfed.org/legal/) bar storing its content.

## Free public data, if phase 2 is approved

Terms are as I understand them and are **not verified**. Read each provider's current terms before the first fetch.

| Source | What it gives | Licence (confidence) | Survivorship |
| --- | --- | --- | --- |
| Kenneth French Data Library | Daily and monthly factor and portfolio returns, back to 1926 | Free for research, cite the source (medium) | Low: built from all listed names, but these are portfolios, not tradable, and carry no costs |
| FRED / ALFRED (St. Louis Fed) | Rates, macro, some indexes; ALFRED keeps first-release values | Free with a free key; per-series terms (medium) | Not applicable to rates; ALFRED gives true point-in-time values |
| SEC EDGAR | Filings with filing timestamps | US government public records; needs a declared User-Agent and a request-rate limit (medium) | Includes companies that later vanished |
| Stooq daily CSV | Index and equity histories | No clear licence found (low) | Mostly current listings: biased |
| Yahoo Finance (unofficial) | Daily prices | Personal use only, no stable API (low) | Current tickers only; adjusted closes are revised later, so not point in time |

The first fetch was the ECB history file, for the history test below. For any further phase 2 work, a French series is the candidate. FRED's terms bar storing its content. Avoid any source that adjusts history retroactively.

## Pre-registered criteria (fixed before the first forward row)

- **One series.** The ECB euro/dollar reference rate, named before row 1; it is recorded in the log's first note. No later change.
- **Changed 2026-12-24, before the first real row and before any real rate was seen:** four frozen rules are registered, listed under "History test and four rules". Each starts its own count at the first row logged for it. **Added later on 2026-12-24, after the history test:** `daily.py` records `online`, `reversal-v1` and `base-rate-v1`; `momentum-v1` is left out.
- *Previous wording (2026-12-19), kept for the record:* **One forecaster per frozen rule.** The online rule as committed at the head that adds this plan. Any change to a threshold, lookback or rule is a new trial in `trials.jsonl` and a new forecaster name, and its forward count restarts at zero.
- **Minimum before any reading:** 250 resolved forward forecasts **for one series and one forecaster name**; counts never pool across series or rule versions. Below that `forward.py score` says "too few" and nobody quotes the number.
- **When a rule is judged** (changed by Tyler on 2026-12-25 at 02:10:47 UTC, 2026-12-24 local, before any live row): only twice, at 250 results and, if extended, at 500, never in between.
- **Success of H1** (changed by Tyler on 2026-12-25 at 02:10:47 UTC, 2026-12-24 local, before any live row): at a reading, every comparison of the rule passes: its 99.5% interval lies wholly below zero and both halves of the results read are below zero (the first and second 125 at 250, the first and second 250 at 500).
- **Counting** (changed by Tyler on 2026-12-25 at 02:10:47 UTC, 2026-12-24 local, before any live row): a comparison with `base-rate-v1` counts only days when both rules made a forecast.
- **How the count is taken** (the project's reading, not Tyler's words): a comparison with `base-rate-v1` is read when it has 250 (or 500) paired days, a rule's reading waits until both of its comparisons have enough, and each comparison reads its own first 250 (or 500). "First" means first scored: the order in which the outcome lines were written, so a rate published late cannot change an earlier reading. A pair counts from the later of its two lines. The reading tool must use the same order.
- **Which rows are read** (decided by Tyler on 2026-12-31, before any live row): a forecast without the recorder's note, "Source: ECB statistics", is left out of every count and comparison together with its result, and the reading prints how many results were left out. The note is a marker, not proof that the recorder wrote the row.
- **Extend once** (changed by Tyler on 2026-12-25 at 01:42:48 UTC, 2026-12-24 local, before any live row): at 250 resolved, if no comparison of the rule is wholly above zero and at least one is still undecided, continue to 500. At 500, anything short of a full pass stops with no result. A comparison is the rule against the coin and, except for `base-rate-v1`, against `base-rate-v1`; it is undecided when it neither passes (whole interval below zero, both halves below zero) nor lies wholly above zero.
- **Stop** (changed by Tyler on 2026-12-25 at 02:10:47 UTC, 2026-12-24 local, before any live row): at a reading, a comparison wholly above zero stops the rule. At 500 such a rule is labelled (the label is the project's, not Tyler's) "stops the rule"; the action is the same as stopping with no result.
- **The benchmark** (changed by Tyler on 2026-12-25 at 02:10:47 UTC, 2026-12-24 local, before any live row): `base-rate-v1` is recorded, as the benchmark, while any other rule is running, whatever its own result.
- **The reading tool** is `reading.py`; it takes these readings from the recorder's log and changes nothing. `forward.py score` is not the reading: it shows each rule against the coin alone, at 95%, on its first 250 or 500 scored results.
- *Previous wording of the success line, kept for the record:* **Success of H1:** at 250 or more, the 95% block-bootstrap interval for (model Brier − 0.25) lies wholly below zero, and both halves of the log (first and second 125) have the same sign. *(The 95% here was replaced on 2026-12-24, before the first row: see "Live counting".)*
- *Previous wording of the stop line (2026-12-25 01:42:48 UTC):* **Stop at once** if a comparison lies wholly above zero at any n ≥ 250.
- *Previous wording of the extension and stop lines (2026-12-19), kept for the record:* **Extend once:** if the interval includes zero at 250, continue to 500. If it still includes zero, stop the forecast line and record a negative result. **Stop at once** if the interval lies wholly above zero (worse than a coin) at any n ≥ 250.
- **H2 and H3** are judged only once, on one sealed final interval, with the trial count N printed beside any winner. The ECB rates from 2019 to 2026 have been seen by the history test and cannot be that interval. A result that needs a rule chosen after the fact fails.
- **Time box:** review at six months; the plan lapses unless re-approved.

## Costs and uncertainty

- **Money:** $0 planned. No paid data. No spend without a new approval.
- **Time:** none per forecast day; the script records it. 250 daily forecasts is about one trading year; 500 is about two. This is slow by design.
- **Sample size** (corrected 2026-12-24, before any live row; wording only, no rule changes): for a rule that says 55% or 45%, whose per-forecast difference from a coin has a spread of about 0.05, at the registered 99.5% mark. If it is truly right 55 times in 100 (a Brier gap of 0.0025), about 3,120 forecasts give an even chance of showing it and about 5,270 an 80% chance. If it is truly right 57.5 times in 100 (a gap of 0.005), about 770 and 1,300. The smallest gap that can pass at 250 is about 0.009, which means being right about 61% of the time, or 59% at 500. These are computed from a formula, against the coin only, treating days as independent. A pass at 250 is therefore weak, and a null at 250 does not prove the rule is useless.
- *Previous wording of the sample-size line, kept for the record (it used two standard errors, not 99.5%):* **Sample size (my computation, unverified):** a Brier gap of 0.005 against a per-forecast spread near 0.1 needs about 1,600 forecasts; 250 can only expose a large gap (about 0.013). A pass at 250 is therefore weak, and a null at 250 does not prove the rule is useless.
- **Known gaps in the simulator:** no dividends, taxes, slippage, bid-ask spread or interest on cash; fills at the next close; fractional units.
- **Other risks:** the market regime can change; the ECB can revise a past rate (the script reports it and keeps the first value it saw); deleting the last log line is not detectable by the chain alone, so `daily.py` keeps the row count and last hash in a second file (it catches accidents, not a deliberate edit of both); the existing 30-bar numbers must never be quoted as evidence.

## History test and four rules (written 2026-12-24, before any real rate was seen)

### The rules

All four give the probability that the close on D+2 is above the close on D+1, using closes up to day D. None is tuned.

| Name | Rule | Where it comes from |
| --- | --- | --- |
| `online-v1` | The online rule, unchanged, on the last 260 closes (the live forecaster `online`) | `evaluate.py`, `forward.suggest` |
| `momentum-v1` | 0.55 if close D is above the close five sessions earlier, else 0.45 (a tie is 0.45) | The `trend` rule in `evaluate.py`; it gives no probability, so the lab's own thresholds 0.55 and 0.45 are used. This is a choice made here |
| `reversal-v1` | The mirror: 0.45 where momentum says 0.55, else 0.55 | No earlier definition found; the simplest one |
| `base-rate-v1` | How often it has risen so far: (1 + rises) / (2 + known outcomes), from the first rate in the file | The running rise estimate in `docs/FORECAST-COMPARISON.md` |

### History test (`history_test.py`)

- **Data.** The ECB euro/dollar history file, one download, its date and SHA-256 written with the result. The file is not committed.
- **Walk.** Day by day, with the timing of the daily record. Each rule sees only closes up to day D. The first 260 closes are warm-up for all four, so they are scored on the same days.
- **Split.** By date. Forecast days from 2019-01-01 are the final part, scored once. Earlier forecasts whose outcome falls before 2019-01-01 are reported for description only and decide nothing.
- **Main score.** Mean Brier score (lower is better).
- **Comparisons.** Each rule's Brier score minus 0.25 (a coin), and all six pairs of rules on the same days, which includes each rule minus `base-rate-v1`: ten in all.
- **Pass mark.** Block bootstrap (blocks of 5, 10,000 resamples), at 99.5% for each comparison: 5% split across the ten (Bonferroni).
- **A rule beats** only if, on the final part, (rule − 0.25) has its whole interval below zero with both halves negative, and, for the three rules other than `base-rate-v1`, the same holds for (rule − base rate).
- **A rule is left out of the live record** only if it is `momentum-v1` or `reversal-v1` and the whole interval of (rule − 0.25) is above zero on the final part. `online-v1` (already registered) and `base-rate-v1` (the benchmark) stay. A rule with no result stays.
- **What "worse" means.** A rule with no skill that says 0.55 or 0.45 expects a Brier score of 0.2525, not 0.25, so it can read as "worse" than a coin by design. "Worse" means it scores worse, not that its direction is wrong; which of the mirror pair falls below can be chance.
- **The file.** It must start on 1999-01-04, the first euro rate, and end no more than 7 calendar days before the download date and not after it. Otherwise the run is refused before anything is written.
- **A stopped run.** If a run stops before both the trial rows and the report are written, remove `docs/HISTORY-TEST.md` and any `final_brier` rows it added, and run the same file again: the seed is fixed, so the numbers are the same.
- **Weaker than live.** These rules were chosen by someone who knows roughly how markets have behaved, and history can be tried again. A history win does not make a live count shorter or a live pass easier.
- The test is run once. It refuses a second run. Nobody changes a rule, the split or the pass mark after seeing the result.

### Live counting

- Three rules are recorded. Each has its own count. The minimum stays 250 resolved forecasts for one series and one name; counts never pool.
- The same corrected pass mark applies: ten comparisons at 99.5% each, with the pairs taken on days both rules forecast. Success, the extension to 500 and the stop rule all read the 99.5% interval. The 95% interval that `forward.py score` prints is not the pass mark.
- **Decided by Tyler on 2026-12-25 at 01:22:48 UTC (2026-12-24 local), before the history run** (this line was committed after the run, so the order rests on the project's private work record, not on this repository's history): a live rule must beat both the coin flip and `base-rate-v1`, the usual share of rising days, as a history pass must (`base-rate-v1` itself is compared with the coin only). Tyler also confirmed that success, the extension to 500 and the stop for doing worse than a coin all read the 99.5% interval.
- The 250 minimum, the extension and stop rules above and the time box apply to each rule.

