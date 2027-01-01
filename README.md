# Paper Lab

**Did a learning rule beat a simple allocation after trading costs?** On this invented 30-session path, the learner finished **$66.51 behind** a rule that kept two-thirds invested. Removing every trading fee still left a $64.73 gap. The useful question is why the learner changed its exposure when it did.

![Simulated return from February 5 to March 18. The learner lost 4.82% while the fixed rule gained 1.83%.](comparison.svg)

This is a Python exercise in evaluating a model. The comparison below runs offline: its prices, dates and balances are fictional inputs to a simulation. The only download anywhere in the project is one public euro/dollar rate file, by the [daily recorder](#daily-recorder). There is no brokerage connection or order interface. This single example cannot establish future performance.

## Reproduce the comparison

Python 3.9 or later, standard library only. Run these commands from the repository root.

```sh
python3 -B -m unittest discover -s .
python3 -B evaluate.py
python3 -B showcase.py > replay.svg
python3 -B hygiene.py
```

The second command prints a Markdown report for all eight rules. The third renders the chart to a new file. The fourth prints the research hygiene report. The tests check the published figure and cost table against the code.

## Where the gap came from

Each alternative started with $1,000 and received another $100 after the last close. The final deposit raises account value without creating investment gains. The chart chains daily returns after removing deposits. A basis point (bp) is 0.01% of the amount traded.

| Cost per dollar traded | Learner value | Learner fees | Fixed value | Fixed fees | Learner minus fixed |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 bp | $1,054.45 | $0.00 | $1,119.17 | $0.00 | −$64.73 |
| 10 bp | $1,051.75 | $2.77 | $1,118.26 | $0.90 | −$66.51 |
| 25 bp | $1,047.73 | $6.90 | $1,116.89 | $2.25 | −$69.16 |

The difference uses unrounded values. Each row replays the same prices and deposits from the beginning. At 10 bp, the learner traded $2,766.06 in total versus $901.08 for the fixed rule. A lower trading frequency is worth testing, but fees alone cannot explain this result.

### Trace one wrong call

1. **February 20, decision.** The learner estimated an 8/14 chance of an increase and chose full exposure. It could use only outcomes resolved by that close.
2. **February 23, simulated fill.** The next close was 104. The fixed rule kept two-thirds invested. Neither rule gets to apply this decision to the move into the fill.
3. **February 24, outcome.** The price fell to 101. The extra one-third exposure cost the learner 0.962 percentage points relative to fixed. Fee differences cost another 0.032 points. The daily shortfall was 0.993 points before rounding the components.

This date was selected retrospectively. The probability forecast incurred a squared error of 0.32653. A constant 50% forecast scores 0.25 on either outcome. The fixed allocation answers a different question about portfolio value.

Across the path, the learner got **5 of 14 directional calls** right. Four more resolved forecasts were neutral. The first ten sessions were warmup. The final two forecasts remained unresolved. Mean squared probability error was **0.26962** across all 18 resolved forecasts. The sample is too small to judge calibration.

## How it works

```mermaid
flowchart LR
    A[Invented closes] --> B[Signals at close]
    B --> C[Next close fill]
    C --> D[Cash, holdings and fees]
    D --> E[Replay and reconcile]
    E --> F[Daily and weekly returns]
    B --> G[Resolve two closes later]
    G --> H[Forecast error and confidence]
```

- **Benchmarks** include cash, passive investment and a fixed two-thirds allocation.
- **Adaptive rules** follow trend, volatility or an online learner. The learner groups past observations by the direction of the preceding three-session move. It starts with five positive and five negative pseudo-observations and counts matching completed outcomes. A forecast above 55% sets full exposure, below 45% sets one-third and otherwise holds the two-thirds target. The combined rule averages all three targets.
- **Abstention** is explicit. The economic rule remains in cash because these inputs contain no verified economic releases.

For individual records, import `evaluate` and call `evaluate.score(evaluate.fixture())`. This validates the default replay before returning daily results, weekly comparisons, forecast outcomes, confidence bands and decisions. Use `simulate` directly for alternative fees. Weekly ranking subtracts maximum within-week drawdown from net return and marks partial weeks. Results are grouped by rule name even when record keys arrive in a different order.

## What to test next

Freeze a lower-turnover rule before generating a fresh price path. Compare it to both the learner and the fixed rule at equal contributions. Track turnover, exposure, net return and drawdown together. Keep losing paths in the report.

This example skips weekends and does not represent an exchange calendar. It allows fractional positions, assumes fills at the next close and pays no interest on cash. It omits dividends, taxes, slippage and broker constraints. A flat session counts as no increase. The final two predictions have no completed outcome in this window.

## Research program

Paper Lab is now a paper-only research program. It still has no brokerage connection, account, order interface or paid data, and it gives no investment advice. No timer is switched on. The invented 30-bar path remains a method test bench: it holds no evidence about any real market.

- [docs/RESEARCH-PLAN.md](docs/RESEARCH-PLAN.md): the question, hypotheses, phases, free data options and the success and stop criteria, fixed before any forward row.
- [docs/PERSONAL-USE.md](docs/PERSONAL-USE.md): what evidence would be needed before anyone could rely on the lab, and the risks. It makes no recommendation to trade.
- `hygiene.py` and `trials.jsonl`: a trial ledger that counts every rule and setting tried, three probes that must catch a broken copy (look-ahead, label leakage, omitted costs), a block-bootstrap interval, break-even cost, a Brier score split by confidence and a first-period-loss peak check. `python3 -B hygiene.py` prints them for the fixture.
- `forward.py` and `forward_log.jsonl`: a forward forecast log you run by hand. Each forecast is stamped when logged, refused if its outcome date has arrived, and chained by hash so edits are detectable. Outcomes are appended later, never edited in.

A forecast is made at the close of day D. The lab fills at the next close (D+1) and judges the move from D+1 to D+2, so the question is "will D+2 close above D+1 close?". That is why `--reference-date` is the next trading day and `resolve` needs the D+1 close as `--reference-close`. Leaving them out would compare D+2 with the decision-day close, which is a different question.

```sh
python3 -B forward.py suggest --closes 100,104,105,103,96,99,100,103,100,97,95,99
python3 -B forward.py predict --series "name of the series" --forecaster online \
  --as-of 2026-12-21 --prior-close 99.0 --reference-date 2026-12-22 --resolves-on 2026-12-23 --p-up 0.57
python3 -B forward.py resolve --id 1 --close 101.0 --reference-close 103.0
python3 -B forward.py score
python3 -B forward.py verify
```

The commands are an example with made-up closes; the test suite runs them as written. Run `resolve` on or after the resolution date. Writes take a file lock (`fcntl`, so Unix only), and the clock is read inside it, so two overlapping runs get distinct ids and honest timestamps. A log whose last line has lost its newline is refused.

`score` refuses a log that fails `verify`, prints no score for a name until 250 of its forecasts have resolved, then shows the score of the first 250 scored until 500 have resolved and of the first 500 from then on, scores each series and forecaster name separately (a rule change is a new forecaster name; one price move can be logged once per forecaster, however the as-of date is chosen), and says "too few" until 250 forecasts have resolved within one of them. For hand-run entries, commit `forward_log.jsonl` after each one: deleting the last line is not detectable from the file alone, but git history is.

The settings for paper accounts that would follow the three recorded rules are in [docs/PAPER-ACCOUNT.md](docs/PAPER-ACCOUNT.md). `paper.py` keeps them; see the daily recorder below.

## Daily recorder

`daily.py` records one paper forecast a day for each of three frozen rules on the European Central Bank's euro/dollar reference rate, with no AI in the run. The rules are `online`, `reversal-v1` and `base-rate-v1`, described in [the research plan](docs/RESEARCH-PLAN.md); `momentum-v1` is left out after [the history test](docs/HISTORY-TEST.md). Each has its own count. Source: ECB statistics. The rates are published for information only; nothing here is for transactions or advice.

One run downloads the [ECB history file](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml), keeps a compressed copy, checks it, logs at most one forecast per rule, scores the forecasts whose outcome is out and writes `status-<year>-W<week>.md` (rows and missed days per rule, errors; no score). Running it twice is safe. It shows a Mac notification when a check fails, a forecast is refused, a day is missed or a past rate changed.

- A forecast for day D is refused after 12:00 UTC on the next ECB day. A rule's day with no forecast goes in `missed.jsonl` and is never filled in later; a second run the same day retries only the rules that have none. A Mac that was off reports it at its next run. Days are listed only after a downloaded file confirms today's date, so a clock set ahead lists no future day. A clock wrong by hours, or ahead over a weekend, can still list a day early. On a first run with the clock set back, a later good run can list days from before the recorder began.
- ECB days are weekdays except 1 January, Good Friday, Easter Monday, 1 May, 25 and 26 December. An extra closing day would show up as a failed check.
- `head.json` holds the log's row count and last hash, and the hash of `rates.json`. Do not edit the folder by hand; a run refuses files that no longer match. Never run `forward.py resolve` or `predict` by hand on the recorder's log: the pass reading counts forecasts in the order they were scored, and a hand-run command can change that order or add a row the rules did not make.
- A notification that could not be shown is tried once more at the next run.
- The status file cannot show a folder that cannot be created or a program that cannot start (the notification says so; `run.log` holds the error of a program that cannot start), and days missed while the Mac was offline appear only at the next good run.

**Repair a half-written line.** A power cut during a write can leave the log ending in part of a line, and every run then refuses it. In the data folder, keep a copy, then drop only the unfinished end:

```bash
cp forward_log.jsonl forward_log.broken
python3 -B -c 'import pathlib; p = pathlib.Path("forward_log.jsonl"); b = p.read_bytes(); p.write_bytes(b[:b.rfind(bytes([10])) + 1])'
```

The next run logs that day again if it is still in time, or lists it as missed. If a run still refuses the log, stop and keep both files.

**If `rates.json` does not match.** A run refuses when `rates.json` was changed or removed. First copy the current file aside, if there is one. Then put back a copy from a backup (Time Machine, for example) made after the last run that changed it, which is normally the last good run of an ECB day; the run accepts it only if its hash is the one `head.json` holds, which `shasum -a 256 rates.json` shows. Without such a copy, stop the timer, keep the whole folder and get a reviewed fix. Do not edit `head.json`, and do not start a new log to get past it.

**Dry week.** Run it by hand into a throwaway folder, on five ECB days, after 10:00 Denver (the rate is out by then):

```bash
python3 -B daily.py --dir ~/paper-lab-dry-week
```

**Start.** The real log lives in `~/paper-lab-record/data`, the code in `~/paper-lab-record/app` (a clone checked out at a reviewed commit). The timer runs on weekdays at 10:00 and 12:00 in the Mac's local time.

First make the pinned copy, with `REVIEWED_COMMIT` replaced by the merge commit you reviewed:

```bash
git clone https://github.com/tylersp7/ai-paper-trading-lab ~/paper-lab-record/app
git -C ~/paper-lab-record/app checkout --detach REVIEWED_COMMIT
```

On the first day, write down the full installed commit and the version of the Python the timer runs, and keep both with the data:

```bash
{ git -C ~/paper-lab-record/app rev-parse HEAD; /usr/bin/python3 --version; } | tee ~/paper-lab-record/installed.txt
```

Then switch the timer on. Only you do this:

```bash
cp ~/paper-lab-record/app/launchd/com.tylersp7.paperlab.daily.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.tylersp7.paperlab.daily.plist
```

**Stop.**

```bash
launchctl bootout gui/$(id -u)/com.tylersp7.paperlab.daily
```

That stops it now, but the copied timer file stays and macOS loads it again at your next login. To remove the timer fully, stop it as above and then take the copied file out. Only you run these:

```bash
launchctl bootout gui/$(id -u)/com.tylersp7.paperlab.daily
rm ~/Library/LaunchAgents/com.tylersp7.paperlab.daily.plist
```

Your data in `~/paper-lab-record` is left as it is.

**Read.** Open the newest `status-*.md`; errors also go to `errors.jsonl` and `run.log`. `python3 -B forward.py --log ~/paper-lab-record/data/forward_log.jsonl score` says "too few" and prints no score until a rule has 250 resolved forecasts, then shows only the first 250 scored, or from 500 the first 500. It is not the pass reading in the research plan. `forward.py score` and the weekly status still count every row, hand-typed ones included.

**The pass reading.** `python3 -B reading.py --log ~/paper-lab-record/data/forward_log.jsonl` applies [the research plan](docs/RESEARCH-PLAN.md): each rule is judged on its first 250 scored results and, if extended, its first 500. Before that it prints only counts. It reads the log and changes nothing. A forecast without the recorder's source note is left out, with its result, and it prints how many results were left out. Run it from a folder that has this change: the pinned app folder from the install steps holds the older `reading.py`.

**The paper accounts.** `python3 -B paper.py --log ~/paper-lab-record/data/forward_log.jsonl` keeps one pretend account per rule as [the locked settings](docs/PAPER-ACCOUNT.md) say. It saves nothing and places no order. A row is taken as the recorder's when it carries the recorder's source note: a marker, not proof that the recorder wrote it. Days are counted from 2027-01-05, the first day a position can be taken. Before a rule's reading it prints only counts of orders and days without one. When figures are due it shows them only with `--plan-in-force`, your statement that recording had not ended and the research plan had not lapsed.
