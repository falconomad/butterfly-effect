# Is the stage of a measure right?

`events.jsonl` holds 100 of the 125 events on trade, sanctions, rules and economic policy that were shown on
30 December 2026, drawn at random (seed 11). Claude labelled them alone, before the rules were written.
Labels: `open` (proposed or announced), `decided` (passed, signed or in force), `paused`, `ended`, `none`.

| Part | Right | Open, but read as decided | No measure, but read as decided |
| --- | --- | --- | --- |
| Tuning, 60 events | 47 (78%) | 0 of 8 | 1 of 18 |
| Test, 40 events, looked at once | 26 (65%) | 0 of 9 | 4 of 16 |

The error that matters is a proposal that looks like a law: none in 17. 17 are few, so the true rate can still
be as high as about one in six. Most other errors go the cautious way: a decided measure is shown as open, or
an event without a measure gets a stage. The difference between passed, signed and in force was not measured.
Because of this the stage is shown with its headline and no score uses it.

`python study/stage/evaluate.py tune`, then `test`. The figures above use all headlines of an event. The file holds the
ones that the site shows, with which the test part gives 3 of 16 in the last column.
