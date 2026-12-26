# World news and events

    uv run python -m globalintel.events collect --data DATA     # network, 1 to 2 minutes a day
    uv run python -m globalintel.events build --data DATA       # about 80 to 110 seconds
    uv run python -m globalintel.events todo --data DATA        # events that need a reader
    uv run python -m globalintel.events edit FILE --data DATA   # apply a list of edits
    uv run python -m globalintel.events prune --data DATA       # counts old rows, deletes nothing

`collect` adds headlines and official posts to `DATA/engine.db`. `build` groups them into events and
writes `DATA/site/events.json` in the form of `docs/contracts.md`. No article text is stored. No
translation service, no paid data and no AI model is used.

| File | Job |
| --- | --- |
| `sources/gdelt.py` | Reads GDELT files and keeps headlines on our subjects |
| `sources/feeds.py` | Reads 16 official feeds |
| `events_collect.py` | Decides which files are missing and fetches them |
| `event_rules.py`, `places.py` | Word lists: subjects, languages, countries, publishers |
| `events_official.py` | US official documents that are already in the store |
| `events_group.py` | Puts documents into events and counts independent publishers |
| `events.py` | History, status, dimensions, choice, edits, the command |

The daily reading and editing is described in `docs/daily-review.md`.

## What is collected

- **GDELT 2.0.** A file every 15 minutes for English pages and one for 65 other languages. We read
  the page title, link, time, language, places and names. About 4 pages in 100 are kept.
- A normal run reads every file since the last run, at least 30 hours and at most 7 days back.
- Files for other languages appear about 90 minutes late. The next run picks them up.
- **Backfill is a sample.** `collect --days 14 --every 60` reads one file per hour for older days.
  The first load did this for 12 to 25 December 2026. So older days hold about a third of the pages
  of a full day. `coverage` in the output file shows the files read per day.
- A day of full files adds about 6,000 pages and roughly 5 MB. Nothing deletes old rows: see Retention.

## Terms of the sources

"Read" means that we read the page on 26 December 2026. The others could not be opened from here and
are from general knowledge: check them before you sell or republish anything.

| Source | Terms | Checked |
| --- | --- | --- |
| GDELT | Free for any use, with credit and a link to gdeltproject.org. Each headline belongs to its publisher, so we link to it | no |
| UN News, six languages | Free feed. UN copyright: headline and link with credit, no long copies | no |
| UK government | Open Government Licence 3.0: free with credit | no |
| EU Council, European Commission | Reuse allowed with credit | no |
| Federal Reserve | Public domain, please cite the Board | read |
| ECB | Free use if accurate and with the ECB as source. Buyers of a paid product must be told that it is free at the ECB | read |
| US Treasury, Commerce, USTR, White House | US government work | see `docs/list_sources.md` |

## How documents become events

1. **Subject.** The headline must match a word rule for one of 17 categories. In other languages the
   rules look for 38 ideas, such as "sanction" or "tanker", in the main languages.
2. **One text.** The same headline, or a page with the same names at the same distances and a similar
   headline, is a copy of a text that we have.
3. **One event.** Headlines are compared by words, countries, ideas and surnames. Rare words count
   more. A document joins the most similar event at 0.40 or more, or 0.52 across languages. An event
   with no news for 4 days takes no new document.
4. **Merging.** Two events that become 0.38 alike are joined. The older id stays.
5. **Splitting.** A large event about dealings between countries is divided when at least 5 stories and
   a tenth of it name another partner. So the Indian deals with the EU and with Canada are two events.
6. **Long stories.** Two events are chapters of one story when they share the leading countries and a
   main topic, lie at most 4 days apart and are alike as a whole. For sanctions, tariffs, export
   controls, trade deals and diplomacy the second country must be the same too. A new event starts only
   if its own core differs. The older id stays.
7. A document moves only by a split, and each split is stored. So ids stay the same from day to day.
   `moved` in the output file gives the present id for an id that was shown earlier and was merged.
   `--restart` forgets all earlier grouping. Use it only after a change of the rules, because it can
   change ids.

## What each field means

- **Independent publishers.** Stories that two or more of the same sites print count as one supplier.
  Each remaining story then needs a publisher of its own. State media of one government count as one.
  Copies with a rewritten headline can escape this, so read a large number as an upper limit.
- **Verification.** `official`: an official document is in the event. `disputed`: a headline denies it.
  `corroborated`: two or more independent publishers. `single_source`: one. Those are not shown.
- **History kinds.** `new_event`, `official_confirmation`, `contradiction` and `reversal` by words of
  the headline, `material_change` when the number of dead rises by a fifth, `new_evidence` for a
  second publisher or another official document, `new_development` when 45% of the words are new.
  Everything else is counted in `repeats`. At most 10 entries are kept.
- **Status.** `dormant` after 4 quiet days. `new` in the first 24 hours. `escalating` and
  `de-escalating` compare words of tension in the last 24 hours with those before. `reversed` and
  `resolved` need words that say so. Otherwise `developing`.

| Dimension | Rule |
| --- | --- |
| severity | Starts at a value per category. Rises with deaths, quake size, list size or grave words |
| novelty | Share of new words in the latest news, halved each day |
| escalation | Share of recent headlines that raise tension. Empty with fewer than 3 signals |
| credibility | 0.95 if official. Else by independent publishers, and higher with an established newsroom |
| uncertainty | Higher with one source, hedging words, denials or very different numbers |
| economic_significance | Value per category, plus supply goods, large sums and large economies |

The starting values are our judgement. The six numbers are not added up for readers. The number of
articles is in none of them. Independent publishers count only as confirmation, up to five.

**Choice.** The page has a fixed number of places per category, 225 or so in all. Events that an
editor has read can take up to half as many again in a category. An event needs three
independent publishers, or two with an established newsroom, or an official source. Of two events
that are much alike, one is shown and the other is named under `also`. The order for places uses
significance, severity, credibility and novelty together, only inside a category.

## Edits by a person or an AI

    from globalintel.events import attach_edit
    attach_edit(DATA, "ev-20261222-d95a194160", "name of the editor", title="...", summary="...")

| Field | Effect at the next build |
| --- | --- |
| `title`, `summary`, `category` | Replace the automatic ones |
| `impact_id` | Links the event to the file with that name in `shocks/` |
| `merge_into` | The event becomes a part of the event with this id |
| `hide` | The event is not shown. The text is the reason |

- All edits are kept in `DATA/event_edits.json`, with author and time. The newest one counts. An empty
  `merge_into` or `hide` takes it back.
- The automatic title and category stay under `original`, in the edit and in the event.
- Merges by an editor are applied at each build and are not written into the grouping itself.
- An edit with a link, an angle bracket, an em-dash, an unknown category or an unknown file is refused.
- `todo` lists an edited event again when its history has a new entry, or when at least 5 documents and
  30% of its documents came after the edit.

## Retention

- The store of documents is append-only by design: the database itself refuses to delete a row. Other
  parts of the project rely on that, so `prune` does not go around it. It only counts the GDELT rows
  that are older than 60 days and belong to no shown or edited event.
- On 26 December 2026 the count is 0, because the oldest row is of 12 December. `engine.db` has 188 MB.
  At about 5 MB a day it grows by some 1.8 GB a year.
- **Proposal, not built:** write GDELT rows into one file per month, `news-2027-01.db`, with the same
  rules. After 60 days copy the rows of kept events into `news-kept.db` and move the whole month file to
  an archive. No row is ever deleted from a file, and the main store stays small. This needs a change in
  `store.py` and in `load`, and a decision by the owner. There is no hurry before March 2027.

## Measured quality

One reader, an AI (Claude), labelled everything from the headlines alone. Files, labels and script are
in `study/news/`.

**Grouping**, 190 pairs of documents. The rules were improved once, on the development half.

| | Before, test half | After, test half | After, development half |
| --- | --- | --- | --- |
| Pairs scored | 75 | 72 | 82 |
| Precision: joined pairs that belong together | 0.85 | 0.91 | 0.78 |
| Recall: pairs that belong together and are joined | 0.59 | 0.71 | 0.83 |
| F1 | 0.69 | 0.80 | 0.80 |

- Half of the pairs are the nearest story of another event, so they are hard. Recall over all pairs
  would be higher.
- The same reader labelled both halves before the improvement and had seen the test scores of the first
  version. The test half was not used to choose limits.
- Of 30 pairs that the first version called copies of one text, 18 were. The rule is now stricter, but
  the new copies were not labelled.

The table above is from before the story layer. With it, on the same labels: test half precision 0.88,
recall 0.88, F1 0.88. Development half precision 0.73, recall 0.83, F1 0.78. So more pairs are joined
that belong together, and a few more that do not. The story layer was built on the same days as these
pairs, so this is not a clean test.

**Shown events, clean test.** Documents of 9 to 22 November 2026 were loaded only for this. The page was
built from them with the old and with the new rules, after the new rules were frozen. All events of both
pages were labelled.

| | Old rules | New rules |
| --- | --- | --- |
| Events | 214 | 218 |
| Same matter as another shown event | 0.35 | 0.30 |
| Could go without loss, one per matter kept | 0.24 | 0.20 |
| On a subject that matters here | 0.91 | 0.91 |
| Right category | 0.87 | 0.87 |
| Title readable, in English and to the point | 0.83 | 0.80 |

- **The rules alone help only a little.** Merged events free places, and the next events in line are
  often repeats too. Titles got slightly worse: 24 events had no English headline, before 12.
- An earlier test period, 25 November to 8 December, gave 0.36 before and 0.34 after for repeats. The
  choice rule was then changed with its labels, so it is no clean test of the final rules.
- One AI reader did all of it and knew which page was which. A strict count of "same matter": six
  separate attacks on tankers in the Gulf count as repeats.

**The live list after the editing pass**, 26 December 2026. The editor judged its own work, so read
this as what the pass aims at, not as proof.

| | Before, two samples | After rules and editing |
| --- | --- | --- |
| Events | 120 and 110 | 240 |
| Same matter as another shown event | 0.26 and 0.26 | 0.10 |
| Could go without loss, one per matter kept | not counted | 0.07 |
| On a subject that matters here | 0.78 and 0.90 | 0.98 |
| Right category | 0.82 and 0.95 | 0.99 |
| Title readable, in English and to the point | 0.93 and 0.81 | 0.99 |

- The pass wrote edits for 355 events: 62 merges, 47 hidden, the others with a new title
  and summary. It took several rounds, because freed places fill again.
- Every number in the new titles and summaries was searched by a script in the headlines of its event.
  All were found, apart from one that is a change of unit. Names and claims were not checked this way.
- Without the daily review the list falls back to the values of the rules alone.

Older samples are kept in `study/news/`, also a check of 36 unseen events (repeats 0.31, titles 0.78).

## Limits

- Headlines only. A wrong or misleading headline gives a wrong event.
- Large stories can take in nearby ones, and some events are a theme more than an event, such as
  "US inflation in December".
- Separate attacks in one war or one sea are hard to tell from one long story, for rules and readers.
- An edited title does not change by itself. If nobody follows `docs/daily-review.md`, numbers in it
  get old.
- A word can have two senses in another language. The Turkish word for strait also means throat, and let
  a crime story in.
- Word rules miss new expressions and rarer languages. They still let through some gold prices,
  opinion pieces and local matters.
- `history` depends on wording. A real change told in old words is missed, and a new phrase for an old
  fact counts as a development.
- Countries in other languages come from GDELT's place names in the text, not from the headline.
- GDELT does not cover all sites, and leaves out many behind a paywall.
- The place names in `location` come from GDELT and are sometimes wrong.
