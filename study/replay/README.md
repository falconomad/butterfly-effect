# Result of the replay

Plan, fixed before each run: `PLAN.md`. Every event with its result: `results_v7.csv` and `results.csv` (first list),
`results_b_v7.csv` and `results_b.csv` (second list). `v7` is before the changes, the other after them.

| | First list, 40 events | Second list, 28 events, unseen |
| --- | --- | --- |
| Can be tested: a fitting headline is in the archive | 39 | 28 |
| Shown with the right subject and all countries, before | 37 | 25 |
| The same, after | 38 | 25 |
| Stage right, before | 5 of 15 | 8 of 22 |
| Stage right, after | 11 of 15 | 13 of 22 |
| No stage given, before and after | 9, then 2 | 11, then 7 |
| A mere proposal read as decided, before and after | 0 of 2, then 0 of 2 | 1 of 6, then 1 of 6 |
| Reaches a company through news alone, after | 16 of 38 | 9 of 25 |

**What it says.** Big events are found: 63 of 67. What was weak is the stage, and the way from a good to its users.

**Not found.** Silicon Valley Bank (bank failures are no subject), the US strikes on Iran in June 2025 (GDELT has no files
for those days), the US infrastructure act, the EU carbon levy (found, wrong subject) and Turkey's trade stop with
Israel.

**Limits.** The patterns are loose: read by eye, two or three hits of the second list belong to a neighbouring event
(the cap on gas prices was matched by the cap on oil). So the true rate there is nearer to 22 or 23 of 28. The rules for the stage
were changed twice after the first result. The second change only took stages away, was not made because of the second
list, and that list was then judged again: 14 right after the first change, 13 after the second. Famous events are the
easy ones. `study/recall` shows 62% for ordinary events that matter. Labels and patterns are by Claude, once.

    python study/replay/replay.py read WORK --part 0/4      # loads about 1,000 files of GDELT, about 6 minutes in 4 parts
    python study/replay/replay.py judge WORK
