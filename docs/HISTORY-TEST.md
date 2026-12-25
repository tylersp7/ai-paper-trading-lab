# History test of four frozen rules

Source: ECB statistics, euro/dollar reference rate. Downloaded 2026-12-24. SHA-256 of the file: `8529191ac0fad7363d50ba70e041288c887bf4a292134500bc16f8efa3e254fc`. The file itself is not in this repository.

Code commit `9b9426146dc93e9dd4c839f674672180f0d0661a`; block bootstrap with blocks of 5, 10000 resamples, seed 1.

2 weekdays that today's closing list expects are not in the file; the walk counts rows, so such a date is bridged and not reported as unscorable.

Read by the rules in [RESEARCH-PLAN.md](RESEARCH-PLAN.md), written before any real rate was seen. A history result is weaker evidence than a live one and is not advice.

## Final part (scored once)

2043 forecasts, days 2019-01-02 to 2026-12-22.

| Rule | Brier score |
| --- | --- |
| online-v1 | 0.25108 |
| momentum-v1 | 0.25473 |
| reversal-v1 | 0.25027 |
| base-rate-v1 | 0.24996 |

Differences in Brier score (negative favors the first); interval at 99.5%.

| Comparison | Mean | Interval | First half | Second half |
| --- | --- | --- | --- | --- |
| online-v1 minus 0.25 | +0.00108 | -0.00145 to +0.00373 | +0.00193 | +0.00024 |
| momentum-v1 minus 0.25 | +0.00473 | +0.00159 to +0.00771 | +0.00539 | +0.00407 |
| reversal-v1 minus 0.25 | +0.00027 | -0.00271 to +0.00341 | -0.00039 | +0.00093 |
| base-rate-v1 minus 0.25 | -0.00004 | -0.00018 to +0.00009 | -0.00002 | -0.00007 |
| online-v1 minus momentum-v1 | -0.00364 | -0.00750 to +0.00048 | -0.00346 | -0.00382 |
| online-v1 minus reversal-v1 | +0.00081 | -0.00316 to +0.00492 | +0.00232 | -0.00069 |
| online-v1 minus base-rate-v1 | +0.00113 | -0.00135 to +0.00373 | +0.00195 | +0.00031 |
| momentum-v1 minus reversal-v1 | +0.00445 | -0.00181 to +0.01043 | +0.00578 | +0.00313 |
| momentum-v1 minus base-rate-v1 | +0.00477 | +0.00165 to +0.00776 | +0.00541 | +0.00413 |
| reversal-v1 minus base-rate-v1 | +0.00032 | -0.00271 to +0.00344 | -0.00037 | +0.00100 |

- online-v1: no result
- momentum-v1: worse
- reversal-v1: no result
- base-rate-v1: no result

Left out of the live record (not to be added): momentum-v1.

## Earlier part (description only, decides nothing)

4859 forecasts, days 2000-01-03 to 2018-12-27.

| Rule | Brier score |
| --- | --- |
| online-v1 | 0.25165 |
| momentum-v1 | 0.25300 |
| reversal-v1 | 0.25200 |
| base-rate-v1 | 0.25083 |

Differences in Brier score (negative favors the first); interval at 99.5%.

| Comparison | Mean | Interval | First half | Second half |
| --- | --- | --- | --- | --- |
| online-v1 minus 0.25 | +0.00165 | +0.00002 to +0.00331 | +0.00112 | +0.00217 |
| momentum-v1 minus 0.25 | +0.00300 | +0.00107 to +0.00494 | +0.00211 | +0.00390 |
| reversal-v1 minus 0.25 | +0.00200 | +0.00006 to +0.00393 | +0.00289 | +0.00110 |
| base-rate-v1 minus 0.25 | +0.00083 | -0.00025 to +0.00193 | +0.00160 | +0.00007 |
| online-v1 minus momentum-v1 | -0.00136 | -0.00391 to +0.00114 | -0.00098 | -0.00173 |
| online-v1 minus reversal-v1 | -0.00035 | -0.00300 to +0.00229 | -0.00177 | +0.00107 |
| online-v1 minus base-rate-v1 | +0.00081 | -0.00087 to +0.00247 | -0.00048 | +0.00210 |
| momentum-v1 minus reversal-v1 | +0.00101 | -0.00286 to +0.00488 | -0.00078 | +0.00280 |
| momentum-v1 minus base-rate-v1 | +0.00217 | -0.00017 to +0.00443 | +0.00051 | +0.00383 |
| reversal-v1 minus base-rate-v1 | +0.00116 | -0.00110 to +0.00334 | +0.00129 | +0.00104 |
