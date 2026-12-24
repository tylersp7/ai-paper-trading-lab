# Paper Lab research plan

Status: draft v1, 2026-12-19. Paper only. No broker, account, order interface, paid data or schedule. This plan gives no investment advice to anyone.

## Question

Can a simple, frozen rule forecast the next move of a public price series better than a coin flip, and then beat a plain fixed allocation **after realistic costs**, on data it has never seen?

Today the answer is unknown. The lab holds 30 invented bars, so it has no forward evidence at all. It is a method test bench, and every number in it is an input to a simulation.

## Hypotheses

- **H0 (null).** The online rule's up-probabilities score no better than a constant 50%.
- **H1.** On forward questions, its Brier score is lower than the constant 50%.
- **H2.** If H1 holds, a rule frozen at a commit beats the fixed two-thirds allocation and passive holding after 25 bp costs, on a sealed final interval.
- **H3 (cost).** The break-even cost of that rule is at least twice the cost assumed.

## Phases

| Phase | Work | Status |
| --- | --- | --- |
| 0 Hygiene | Trial ledger, look-ahead / leakage / cost probes, block-bootstrap interval, break-even cost, Brier split, first-period peak test (`hygiene.py`) | built |
| 1 Forward log | Hand-run, hash-chained forecast log on one public series (`forward.py`) | built; log empty |
| 2 Historical replay | Freeze rules by commit, replay on free public data, score a sealed final interval once | needs hub review before any fetch |
| 3 Decision gate | Re-read `docs/PERSONAL-USE.md` against the evidence | after phase 1 reaches its minimum |

Nothing in phase 2 or 3 starts early because phase 1 looks good. Phase 1 has no schedule: a person types each close and runs each command.

## Free public data, if phase 2 is approved

Terms are as I understand them and are **not verified**. Read each provider's current terms before the first fetch.

| Source | What it gives | Licence (confidence) | Survivorship |
| --- | --- | --- | --- |
| Kenneth French Data Library | Daily and monthly factor and portfolio returns, back to 1926 | Free for research, cite the source (medium) | Low: built from all listed names, but these are portfolios, not tradable, and carry no costs |
| FRED / ALFRED (St. Louis Fed) | Rates, macro, some indexes; ALFRED keeps first-release values | Free with a free key; per-series terms (medium) | Not applicable to rates; ALFRED gives true point-in-time values |
| SEC EDGAR | Filings with filing timestamps | US government public records; needs a declared User-Agent and a request-rate limit (medium) | Includes companies that later vanished |
| Stooq daily CSV | Index and equity histories | No clear licence found (low) | Mostly current listings: biased |
| Yahoo Finance (unofficial) | Daily prices | Personal use only, no stable API (low) | Current tickers only; adjusted closes are revised later, so not point in time |

Recommended first fetch, if any: an index series from FRED or French. Avoid any source that adjusts history retroactively.

## Pre-registered criteria (fixed before the first forward row)

- **One series.** Tyler names one public series before row 1; it is recorded in the log's first note. No later change.
- **One forecaster per frozen rule.** The online rule as committed at the head that adds this plan. Any change to a threshold, lookback or rule is a new trial in `trials.jsonl` and a new forecaster name, and its forward count restarts at zero.
- **Minimum before any reading:** 250 resolved forward forecasts **for one series and one forecaster name**; counts never pool across series or rule versions. Below that `forward.py score` says "too few" and nobody quotes the number.
- **Success of H1:** at 250 or more, the 95% block-bootstrap interval for (model Brier − 0.25) lies wholly below zero, and both halves of the log (first and second 125) have the same sign.
- **Extend once:** if the interval includes zero at 250, continue to 500. If it still includes zero, stop the forecast line and record a negative result.
- **Stop at once** if the interval lies wholly above zero (worse than a coin) at any n ≥ 250.
- **H2 and H3** are judged only once, on one sealed final interval, with the trial count N printed beside any winner. A result that needs a rule chosen after the fact fails.
- **Time box:** review at six months; the plan lapses unless re-approved.

## Costs and uncertainty

- **Money:** $0 planned. No paid data. No spend without a new approval.
- **Time:** about 5 minutes per forecast day. 250 daily forecasts is about one trading year; 500 is about two. This is slow by design.
- **Sample size (my computation, unverified):** a Brier gap of 0.005 against a per-forecast spread near 0.1 needs about 1,600 forecasts; 250 can only expose a large gap (about 0.013). A pass at 250 is therefore weak, and a null at 250 does not prove the rule is useless.
- **Known gaps in the simulator:** no dividends, taxes, slippage, bid-ask spread or interest on cash; fills at the next close; fractional units.
- **Other risks:** the market regime can change; hand-typed closes can contain errors (`verify` checks order, not truth); deleting the last log line is not detectable by the chain alone, so commit the log often; the existing 30-bar numbers must never be quoted as evidence.
