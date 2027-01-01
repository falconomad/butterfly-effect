# How we know whether it works

Current values, 26 December 2026. "Not measured" means that nobody has checked it. It does not mean that it is fine. `health.json` lists the study result files and the daily figures; this page is updated by hand after a check.

## Events

| Measure | How it is measured | Now |
| --- | --- | --- |
| Precision: is it a real event, correctly described | 200 events drawn at random after a fixed date, two readers apart from each other, one of them a person | Partly measured, by one AI reader from headlines only. Rules alone, 218 events of a clean test period: 91% on a subject that matters, 80% with a good title. Present rules, no AI edits, 116 events of the half not used to write them: 87% and 91%. No person has checked it (`docs/news.md`) |
| Recall: did we miss something | A list of at least 100 official actions made without our tool, compared with `events.json` | not measured |
| Same event twice | Same 200 events: share that repeats another one | Rules alone, clean test period: 30% of shown events share their matter with another one, before 35%. 20% could go, before 24%. Live list after editing: 10% and 7%, judged by its editor |
| Grouping of reports into events | 100 pairs of reports, half from the same event by our rule; share judged right | 154 pairs of reports, one AI reader. Half not used for limits: 88% of joined pairs are right, 88% of pairs that belong together are joined. Other half: 73% and 83%. Same days as the ones the story rules were built on |
| Names of countries, companies, people | Same 200 events, each name checked against the source | not measured |
| Category | Same 200 events. For the study list only: two AI readers agreed on direction in 145 of 153 documents (`study/PLAN.md`). That is agreement, not accuracy | Rules alone, clean test period: 87% right, before 87%. Present rules, no AI edits, 116 events: 84% |
| `verification` label | Same 200 events, sources opened | not measured |
| Delay | `first_seen` minus `first_public`, median, official documents that were not loaded from an archive | not measured. One run a day makes about a day the limit |

## Companies and links

| Measure | How it is measured | Now |
| --- | --- | --- |
| Company accounts | Random companies against a second source | 64 of 67 values within 1%, 25 companies (`docs/accounts.md`) |
| China sales share | Random rows against the filing | 40 of 40 shares right, 20 of 20 "not disclosed" right (`docs/exposures.md`) |
| Coverage of China sales | Companies with a figure, per year | 9% to 15% |
| Industry of a company | Random companies against the filing | first sample 6 of 34 wrong, then corrected; new sample 0 clear errors in 35 (`docs/mapping.md`) |
| US share of sales | Random rows against the filing | 25 of 25 in the first check; 380 companies have a value from a filing, 5 a range (`docs/graph.md`) |
| Links with a source and a quote | Share of `links.json` with both | all 2,799, by construction |
| `confirmed_direct` links that are right | Random links against the quoted sentence, one AI reader that also made them | 59 of 60 state a link, 51 of 60 the exact kind (`docs/graph.md`) |
| Wrong exposure | Same 60 links | 1 of 60, removed |
| Completeness | Partner names of an outside list that are in the graph | 177 of 1,137 (16%): low |

## Numbers and prices

| Measure | How it is measured | Now |
| --- | --- | --- |
| Estimated cost against the cost companies stated | August 2025 duties, 30 companies, `impact_check.py` | median ratio 1.00; 23 of 30 between half and double; 20 of 30 inside our range. Not a blind test (`docs/impact.md`) |
| Against a plain baseline | Same companies, rank correlation in dollars | ours 0.71, company size alone 0.67. The gain is small |
| Estimated cost against the cost stated in 2018 and 2019 | Test fixed beforehand, 6 companies (`docs/validation.md`) | 2 of 6 between half and double, 1 inside our range: inconclusive |
| Estimated cost against the later change in margins | 4 tests fixed beforehand, 234 to 275 companies, with placebo periods | none passed: **we have not shown that our cost figure predicts margins** (`docs/validation.md`) |
| Currency effect against real sales | Sales growth since 2012, 494 companies, 60 quarters, rule fixed beforehand (`docs/swings.md`) | supported: 0.83 of a currency's move shows in sales (0.54 to 1.12), we assume 0.8 |
| Currency and material effects against reported profit | Operating income since 2011, 415 companies, 64 quarters, rule fixed beforehand, next year's prices as check (`docs/swings.md`) | direction shown for makers and currencies, and for the sum (0.32, 0.22 to 0.46, where 1 is a perfect size). **Not shown for users of materials** |
| Duties against imports from China | Test fixed beforehand, 2,873 products, 2017 to 2019 | supported: imports fell. Our figures assume that buyers do not switch, so they are too high |
| China exposure and price reaction, sessions 0 to 1 | Test fixed beforehand, 38 events, 2016 to 2024 | slope -0.13, p 0.051: **not shown** (`study/RESULTS.md`) |
| Against the sector | Same, with a technology fund | slope -0.06, p 0.117: not shown |
| Stable over time | "After" slope, 2018 to 2021 against 2022 to 2024 | about -0.63 against +0.39: not stable |
| Out of sample | Forecasts in `ledger.jsonl`, stored before the outcome | not measured, no outcome yet |
| Calibration | Share of outcomes inside our low to high range, at least 20 outcomes | not measured. We publish no probabilities |
| Score per company against later profits or prices | Needs scores of many days and their outcomes | not measured. History began on 26 December 2026 |
| Score: weight of our 2% guess for news | Same data with 1% and 5% | rank correlation 0.98 and 0.97 with the usual score; without news 0.80 (`docs/scorecard.md`) |
| Buy and sell labels for the next month | Plan written first, 2015 to 2024, five ways (`study/signals/RESULTS.md`) | **no edge**: "buy" beat the average member in 49% to 51% of cases, all lose after costs |
| How much a company moves in the next month | Same data, checked after the plan's rounds | rank correlation 0.22, above 0 in every month |
| Adds to kaibo's own signal | Abnormal return after sector, size and 90-session momentum are taken out | not measured |

## Running it

| Measure | How it is measured | Now |
| --- | --- | --- |
| Reliability of collection | Runs without a failed source, last 30 days, `runs.jsonl` | not measured: no daily history yet |
| Time per step | `seconds` in `runs.jsonl` | first full run on 26 December 2026: about 4 minutes, of which grouping events 100 s |
| API answer time | 200 requests per address, 8 addresses, 95th percentile | below 7 ms, client and server on one machine. First answer after new data about 0.5 s |
| Known events of 2020 to 2025 found again | 68 events in two lists, the second unseen (`study/replay`) | 63 of 67 that can be tested, by a loose pattern; stage right for 13 of 22 unseen, 8 before |
| Important world events that reach the scores | 73 events, labels by Claude (`study/recall`) | 62%, before 45% |
| Work without a network | events and scores of one past day, network switched off | works, 7 s and 1.2 GB of memory |
| Memory and disk | Peak memory of the API; size of the saved state | API about 115 MB in a container after 1,600 requests; saved state 111 MB, unpacked 391 MB |
| Freshness | `age_hours` per file in `health.json`, limits in `health.py` | checked at every run; the API says `stale`, and refuses with `require_fresh=true` |
| Cost per event | Paid services divided by new events | $0 for data: all sources are free. Time of AI readers is not measured |
| Cost per analysis | Same, per event file with numbers | not measured |

## Order of work

1. A person labels a sample of 200 from `events.json`: names, `verification` and a check of the AI reader on the other rows.
2. 200 links against their documents.
3. Let the ledger run. It needs months, and nothing can replace the wait.
