# Engine upgrade: report of 31 December 2026

The brief asked for 17 deliverables. This page answers each one and says where the detail is. All figures were
measured on our own data. Where a label or a judgement by eye is behind a figure, Claude made it alone, once.

## In short

- The engine now sees more of what matters: 62% of 73 important world events reach the scores, 45% before.
- It knows technology as a subject: 233 of 778 events, 17 of 606 before.
- In a replay of 68 known events from 2020 to 2025 it found 63 with the right subject and countries. How far a measure
  had come was right for 13 of 22 on the unseen list, 8 before.
- Every score can be opened: its parts, its evidence, when each effect starts, and what is not known.
- **What did not get better:** the scores are still mostly oil and import duties. News is under 1% of all counted effect.
  Named suppliers are still few. That the scores predict anything about companies is not shown.

## The deliverables

| | Asked for | Where | State |
| --- | --- | --- | --- |
| 1 | Audit of the architecture | `docs/operations.md`, `docs/hourly.md`, `BASELINE.md` | done |
| 2 | Research on other systems | `RESEARCH.md` | done |
| 3 | Coverage of sources | `docs/sources.md`, `study/recall` | done |
| 4 | Collecting data | below | done |
| 5 | Understanding events | below | done |
| 6 | Knowledge graph | below, `docs/graph.md` | in part: no subsidiaries, no single plants or ports |
| 7 | Exposure of companies | below | in part: suppliers are known for 159 of 503 |
| 8 | Ways of transmission | `docs/mechanisms.md` | in part: the table names what is missing |
| 9 | Impact | `docs/scorecard.md`, `METHOD_CHANGES.md` | done |
| 10 | Evidence and confidence | `docs/scorecard.md` | in part: no figure for the certainty of names |
| 11 | Validation on the past | `study/replay`, `docs/evaluation.md` | done for events, open for outcomes |
| 12 | Speed and size | below | done |
| 13 | API | `docs/api` | done, not hosted |
| 14 | Documents | `docs/` | done |
| 15 | Tests | below | done |
| 16 | Limits | below | done |
| 17 | What next | below | done |

## What was wrong, what changed, how we know

**Good events were thrown away.** A limit per subject cut 635 good events. Now every confirmed event is read. Of 73 events
that matter 45 reach the scores instead of 33. Uncertain: 73 are few, the true share is between about 50% and 73%.

**Few official sources.** 16 more feeds of central banks, trade and competition authorities. A register records licence and
state. A source that falls silent, or a subject that falls under a third of its usual reports, now raises an alarm.

**Technology was missing.** It was no subject, so 9 of 10 such headlines were dropped without an error. Of 100
unseen picks about 84 were right. Most technology news still moves no score, because its size is unknown.

**A proposal could look like a law.** Each measure now has a stage with its headline. Right for 26 of 40 in the first test and 13 of
22 in the replay. Of 8 mere proposals in the replay one was read as decided. So the stage is shown and never used in a score.

**A score could not be taken apart.** It is now split into its parts, with the way of working, the share that rests on documents, the time
the effect starts and lasts, and whether that is measured or judged.

**Sizes were guesses.** Wars, coups, full embargoes and trade agreements now have sizes from 30 years of US trade data.
Export limits, unrest and closed routes do not yet.

**Old scores were overwritten.** The first scores of each day and method are kept, with a fingerprint.

**The graph had no dates and no grades.** Each of 2,799 links now has a class of evidence, the day it was published and the day we
recorded it. The API gives the network of an earlier day. 32 links were added, each with the exact words of an annual
report. 100 candidates were read and 68 thrown away. Named partners exist for 273 companies, 264 before.

**Nobody knew what we do not know.** Each company has ten kinds of exposure with a grade. Half of the companies have at least
5 of 10 shown by documents. Unknown most often: plants (351), suppliers (344), customers (328).

**An attack on "EU" ships could stop all scores.** Found by the replay, fixed, with a test.

**Limits on exports reached no company.** Fixed in version 8. No score moves today, since no such limit is in the news.

Every change of the method with scores before and after: `METHOD_CHANGES.md`. The formula itself was never changed.

## Speed and size

| What | Before | Now |
| --- | --- | --- |
| Building events and storylines, 71,000 reports, one machine, same data | 201 s | 133 to 142 s |
| Finding country names in 60,000 headlines, same result | | 80 times faster |
| Scores for 503 companies | | under 2 s |
| Whole update on GitHub when nothing has to be caught up | | about 5 minutes, planned every 30 |
| Analysis with the network switched off | | works, 1.2 GB of memory for a small set |
| API, 95th percentile per address | | below 7 ms, measured on 26 December |

## Tests

1,029 tests of the engine, 334 of the Python client and 52 of the Kaibo adapter pass. Kaibo itself was not touched.

## Limits that remain

1. News hardly moves scores: 0.44% of all counted effect. Better reading improves the list of events and the evidence, not the
   scores. We do not know whether the effect of news is really that small or our general size of 2% is too low.
2. Our cost figures match what 30 companies said about the duties of 2025 (median ratio 1.00), but they did not predict margins in
   four tests. The first link to share prices was not significant either, and was left at that.
3. Suppliers: companies must name a customer only above 10% of sales. Free sources do not close this gap.
4. No own rule for bank failures, credit, strikes, migration, rules for a whole industry, or damage inside the US.
5. The labels behind the tests come from one reader. A second person should check at least the stage and the replay.

6. US jobs and prices from the Bureau of Labor Statistics have not come through since 28 December. The free limit of 25
   requests a day is shared by all users of an address. The page now names each failing source as an alarm.

## What next, in this order

1. From 30 January 2027: compare stored scores with what happened. Nothing else can show whether they are worth using.
2. A size for rules that hit a whole industry, from past cases, since these are the most frequent technology and policy news.
3. Damage inside the US by state, with plants from public registers, which also fills the largest gap of the graph.
4. A second reader for the test labels.
5. Only then connect Kaibo, for reading.
