# World news and events

    uv run python -m globalintel.events collect --data DATA     # network, 1 to 2 minutes a day
    uv run python -m globalintel.events build --data DATA       # about 80 to 110 seconds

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

## What is collected

- **GDELT 2.0.** A file every 15 minutes for English pages and one for 65 other languages. We read
  the page title, link, time, language, places and names. About 4 pages in 100 are kept.
- A normal run reads every file since the last run, at least 30 hours and at most 7 days back.
- Files for other languages appear about 90 minutes late. The next run picks them up.
- **Backfill is a sample.** `collect --days 14 --every 60` reads one file per hour for older days.
  The first load did this for 12 to 25 December 2026. So older days hold about a third of the pages
  of a full day. `coverage` in the output file shows the files read per day.
- A day of full files adds about 6,000 pages and roughly 5 MB. Nothing deletes old rows.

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
5. A document never moves once it is placed, so ids stay the same from day to day. `--restart` forgets
   all earlier grouping. Use it only after a change of the rules, because it can change ids.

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

**Choice.** The page has a fixed number of places per category, 225 or so in all. An event needs three
independent publishers, or two with an established newsroom, or an official source. Of two events
that are much alike, one is shown and the other is named under `also`. The order for places uses
significance, severity, credibility and novelty together, only inside a category.

## Better titles by a person or an AI

    from globalintel.events import attach_edit
    attach_edit(DATA, "ev-20261222-d95a194160", "name of the editor", title="...", summary="...")

Edits are kept in `DATA/event_edits.json`, all of them, with author and time. The next `build` shows
the newest one and keeps the automatic text under `original`.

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

**Shown events.**

| | First sample, before | Second sample, after | Unseen events, after |
| --- | --- | --- | --- |
| Events | 120 | 110 | 36 |
| On a subject that matters here | 0.78 | 0.90 | 0.86 |
| Right category | 0.82 | 0.95 | 0.83 |
| Same matter as another shown event | 0.26 | 0.26 | 0.31 |
| Title readable, in English and to the point | 0.93 | 0.81 | 0.78 |

- **Trust the last column most.** The reader saw earlier versions of the list behind the second sample
  while improving the rules. The last column holds all 36 events that the next run added. It is small.
- **Duplicates did not improve.** Long stories, such as a truce or a run of tanker attacks, still
  show up as two to five events.
- **Titles got worse.** About one event in ten has no English headline. Some others are vague or old.

## Limits

- Headlines only. A wrong or misleading headline gives a wrong event.
- Large stories can take in nearby ones. One event holds most of the Indian trade deals of December.
- Word rules miss new expressions and rarer languages. They still let through some gold prices,
  opinion pieces and local matters.
- `history` depends on wording. A real change told in old words is missed, and a new phrase for an old
  fact counts as a development.
- Countries in other languages come from GDELT's place names in the text, not from the headline.
- GDELT does not cover all sites, and leaves out many behind a paywall.
- The place names in `location` come from GDELT and are sometimes wrong.
