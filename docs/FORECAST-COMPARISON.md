# Did revising a forecast help?

Compare a frozen set of stock forecasts with the same outcomes. This standalone diagnostic reads one JSON document from standard input and writes a report to standard output. It cannot update a portfolio, fetch prices or change a forecast log. Requires Python 3.9 or newer. Use it alongside the existing simulator. The command below uses fictional data.

```sh
python3 -IB forecast_compare.py <<'JSON'
{
  "mode": "dated", "series": "DEMO", "agents": ["trend-v1", "value-v1"],
  "sessions": ["2026-12-17", "2026-12-18", "2026-12-21"],
  "horizon": 1,
  "rows": [{
    "day": "2026-12-17", "entry": "2026-12-18", "due": "2026-12-21",
    "answers": {"trend-v1": 0.75, "value-v1": 0.25}, "change": 0.10,
    "vintage": "closing-file-v1", "published": "2026-12-17T21:01:00Z",
    "seen": "2026-12-17T21:02:00Z", "issued": "2026-12-17T22:00:00Z",
    "revision": {"p": 0.8, "at": "2026-12-17T23:00:00Z", "evidence": "new filing"},
    "resolved": "2026-12-21T21:05:00Z"
  }]
}
JSON
```

The original mean was 0.5. The outcome was a rise. The revision reduced squared error from 0.25 to 0.04, so its paired difference is −0.21 for one question. This says little about future results.

## Input contract

- One instrument, one holding horizon in trading sessions and one set of frozen agent versions. Supply the complete, sorted exchange calendar from the first decision through the last due date, excluding holidays. Each possible decision date expects one row. Entry is the next close. Change is the fractional return from entry to the close exactly `horizon` sessions later. The caller must verify calendar completeness, units, corporate actions and price provenance. Never concatenate instruments or apply this diagnostic to a yield research log.
- Record all original answers together before discussion. An absent agent key means missing, null means an explicit abstention and 0.5 is a probability with no directional call. Use a distinct evidence reference and later timestamp for a revision. Only one revision on the issue date is permitted, with every original present. Keep the original snapshot and its digest outside the tool. JSON cannot prove forecasts were independent, first issued at the recorded time, or based on truthful inputs.
- In dated mode, use UTC timestamps to whole seconds. The evidence vintage is a reference to the bundle available to the agents. Publication must be at or after 21:00 UTC on the decision date, then receipt, then common issuance that UTC day. This conservative US close convention can reject earlier valid summer or holiday observations. Resolution is when the verified outcome became available, at or after 21:00 UTC on the due date. Set both change and resolved to null for held, pending or missed outcomes, with explicit `status`. Omitted rows remain missing. Reject incomplete timing proof. Keep later corrections in separate analyses.
- In replay mode omit timing fields, vintage and revision. The diagnostic assumes outcomes available at the due close. This is retrospective arithmetic. It cannot reconstruct publication history. Keep held observations visible and never invent timestamps to convert a replay into a forward result.

## Interpretation

The CLI preserves decimal probabilities through averaging, bin selection and direction classification. Decimal exponents beyond ±350 are rejected. The Python function interprets floats via their shortest round-trip decimal representation. Output statistics use floating-point display precision. The Brier score averages squared probability error. A tie in price is a non-rise. Lower is better. Each agent's deltas subtract a constant 50% forecast and a running rise estimate on exactly that agent's scored questions. The latter starts at one rise in two pseudo-observations and admits each available outcome once, even if several agents answered it. Missing questions supply no outcome. Check denominators before comparing agents. The mean requires every agent. The revision delta uses only cases with both a revision and a complete original mean. Negative deltas favor the named forecast.

Coverage is scored questions divided by expected questions. Status counts cover the calendar. Missing and abstained cover all questions, while hits, misses and neutral predictions cover scored questions. Calibration bins are 0.2 wide, lower inclusive, with 1 in the final bin. An empty score is null. A shrinking spread alone does not demonstrate improvement. Correlated forecasters, overlapping horizons and selective revisions limit interpretation. Keep trial counts and validation periods separate. This diagnostic makes no decisions about adoption, portfolio returns or live trading.
