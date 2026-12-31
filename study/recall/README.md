# Which world events do we miss?

150 events drawn at random (seed 7) from the 293 that Wikipedia's page "Portal:Current events" lists for 12 to
30 December 2026, without 22 December. `events.jsonl` holds the text and these answers:

- `matters`: could it plausibly reach the economy, trade, energy or a market? 73 of 150.
- `found`: is it in our documents at all?
- `shown_v5`, `shown_v6`: is it among the events that the scores read, before and after score version 6?

| Events that matter | Number | Found | Read by the scores, version 5 | Version 6 |
| --- | --- | --- | --- | --- |
| All | 73 | 64 (88%) | 33 (45%) | 45 (62%) |
| Even `n` | 37 | 33 | 15 | 22 |
| Odd `n` | 36 | 31 | 18 | 23 |

Limits. Claude gave the labels alone, once, so nobody checked them a second time. `shown_v6` was only judged
for events that were not yet shown. 73 events are few: the true share for version 6 is likely between 50% and
73%. Wikipedia itself leans to conflicts and politics and has little on prices, companies or official rules,
so this says nothing about those. The cause of the loss was found by looking at all 73, so the odd half was
not held back for this change. It is held back from here on.

Text of the events: Wikipedia contributors, CC BY-SA 4.0,
https://en.wikipedia.org/wiki/Portal:Current_events. Shortened to single entries. `match.py DATA` proposes
candidates by likeness of words and links, a person or an AI helper then labels them. The engine never uses
this list.
