# Replay: would the engine have understood known events on the day?

Written on 31 December 2026, before any of these days was read. The list is not changed after the first run.
If an entry turns out to be wrong, it stays in the table with a note.

**Question.** With only the reports of the first 36 hours, does the engine show the event, with the right
subject, the right countries and the right stage?

**Events.** `events.csv`: 40 well-known events from January 2020 to July 2025, chosen by Claude from general
knowledge before the run: duties, sanctions, export controls, oil supply, shipping, interest rates, wars,
disasters, attacks on infrastructure, trade agreements, laws and proposals. Older ones are not possible: GDELT's
files have no headlines before the end of 2019.

**Data.** GDELT's own archive, English and translated, one file every 3 hours from `start` for 36 hours. So the
engine sees about a twelfth of what it reads in normal use, and none of the official feeds.
The clock is set to the end of the window. Each event is built alone in an empty folder.

**Measures**, all by the fixed rules in `replay.py`:

1. `in_news`: a headline in the documents fits the pattern of the event.
2. `shown`: an event in the output has a headline that fits the pattern.
3. `subject`: one of those has an accepted category. `countries`: it also names all listed countries.
4. `stage`: only for the entries with a stage. A proposal shown as law counts as an error of its own kind.
5. `rank`: place of the best fitting event among all shown, by size times trust, as the score uses it.

**What it does not show.** The rules and word lists were written in 2026 with these famous events in mind, at least
in general. So this is a test on old data, not a clean test on unknown data. The patterns are ours. It says
nothing about whether effects on companies were right. Those tests are in `docs/evaluation.md`.

## Second list

`events_b.csv`, 28 other events, written on 31 December 2026 after the first result and before any rule was
changed because of it. Only the first list may be looked at to improve rules. The second is judged with the old
and with the new rules, once each. It has more proposals and more stages, since stages were the weak point.
