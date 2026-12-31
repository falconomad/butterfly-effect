# World news and events

    uv run python -m globalintel.events collect --data DATA     # network, 1 to 2 minutes a day
    uv run python -m globalintel.events build --data DATA       # about 2 minutes
    uv run python -m globalintel.events todo --data DATA        # optional: new events for a person
    uv run python -m globalintel.events edit FILE --name NAME --data DATA   # optional: edits of a person
    uv run python -m globalintel.events prune --data DATA       # counts old rows, deletes nothing

`collect` adds headlines and official posts to `DATA/engine.db`. `build` groups them into events and
writes `DATA/site/events.json` in the form of `docs/contracts.md`. No article text is stored. No
translation service, no paid data and no AI model is used. The file says `"method": "fixed rules"`.

| File | Job |
| --- | --- |
| `sources/gdelt.py` | Reads GDELT files and keeps headlines on our subjects |
| `sources/feeds.py` | Reads 16 official feeds |
| `events_collect.py` | Decides which files are missing and fetches them |
| `event_rules.py`, `places.py` | Word lists: subjects, languages, countries, publishers |
| `events_official.py` | US official documents that are already in the store |
| `events_group.py` | Puts documents into events and counts independent publishers |
| `events_auto.py` | What an editor did before: noise, repeats, category, title, summary, link to a measure |
| `../../data/event_measures.csv` | One row per measure: the words and countries that link an event to it |
| `events.py` | History, status, dimensions, choice, edits, the command |
| `storylines.py` | Which events are one matter, its name and its developments |

Nobody has to read or edit. A person may correct the list: `docs/daily-review.md`.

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
   **An attack that really happens** gets its own event. Before a first strike there are often days
   of news about a possible one, in the same words. So at least 10 publishers must say within a day
   that one country attacked the other, nobody may have said so in the 5 days before, and the first
   day must bring three times the stories of those days. Then all stories on it since, in every
   language, become one event. It is not applied to wars that go on. On 28 December 2026 it took the
   US strikes on Cuba out of older events about a feared attack. Its limits come from that one case.
6. **Long stories.** Two events are chapters of one story when they share the leading countries and a
   main topic, lie at most 4 days apart and are alike as a whole. For sanctions, tariffs, export
   controls, trade deals and diplomacy the second country must be the same too. A new event starts only
   if its own core differs. The older id stays.
7. A document moves only by a split, and each split is stored. So ids stay the same from day to day.
   `moved` in the output file gives the present id for an id that was shown earlier and was merged.
   `--restart` forgets all earlier grouping. Use it only after a change of the rules, because it can
   change ids.

## Storylines

An event is one thing, such as the closing of an airspace. A storyline is the matter that it belongs to,
such as "Cuba and US: military conflict". The page lists storylines, with their developments below them, so
that one matter is not shown many times. `storylines.py` makes them after the events, and writes
`site/storylines.json`. Every shown event is in exactly one storyline.

1. **Disputes.** Two countries that events of force (conflict, attacks, shipping) name together, with enough
   publishers, are a dispute. The pairs are found in the news of the window. There is no list of wars.
2. **Members.** An event joins a dispute if a quarter of its stories name both sides. One side is enough if
   that country is in the news mostly for this dispute, such as Cuba. That is how sanctions, talks, votes and
   oil prices come under the same storyline as the strikes.
3. **Trade.** Tariffs, trade deals and export controls between two countries are a storyline of their own.
4. **The rest** is joined only if the leading countries fit and the words agree. A flood and an epidemic in
   one country stay two.
5. **Name.** The two countries and what is between them. The order follows the reports and does not say who
   started. Other storylines carry the best headline of their largest event.
6. **Developments.** Up to 14 headlines, newest first, each unlike the others. In a trade storyline a headline
   must name both sides, so that a side remark of one of them is left out. The part ("Military",
   "Talks and diplomacy", "Politics at home" and so on) comes from the words of the headline. The speaker is
   set only if a headline opens with a country and a verb of saying or acting follows.

**Measured** with labels made by hand (`study/storylines`). On the week in December on which the rules were
written, 89% of the pairs put together belong together, and 87% of the pairs that belong together were found.
On a week of September that was grouped once, after the rules were fixed: 93% and 92%. The labels were made by
one reader, an AI helper, and 27 of 176 events in September were left out as unclear. Pairs
of the two largest wars weigh most in these figures.

**Limits.** Small storylines are missed more often than large ones: two reports on one sabotage in Germany
stayed apart. A third country can pull an event into the wrong matter. A state visit of the Sultan of Oman
came under the conflict of the US and Iran.

**Where the idea comes from.** News services do the same in two steps, first the event and then the story.
Google News says that it organises news "into storylines" by the people, places and things in them
(https://blog.google/products-and-platforms/products/news/new-google-news-ai-meets-human-intelligence/).
Story Forest puts documents into events and events into story trees, by shared key words and title words
(https://sites.ualberta.ca/~dniu/Homepage/Publications_files/bliu-TKDD20.pdf). We use countries first, because
our news is about dealings between states.

## What the fixed rules do instead of an editor

All of it is in `events_auto.py`: word lists, counts and dates. Nothing is learned and no model runs.

- **Noise.** Eight lists of words, such as feast days, market prices of the day, routine meetings or
  local matters. An event is hidden if half of its English headlines match one list, or its title and
  a quarter of them. Official events are only hidden if their title says nothing, such as "Remarks by".
- **Repeats.** Two events are joined if they are one matter by a plain rule, at most 4 days apart: rates
  or the head of one central bank, oil prices, the closed strait, chips for China, a tariff on one kind
  of goods, trade between two countries, a truce in one country, force between two countries. The last
  one is off for a pair with 6 or more large events, because a long war is not one event. The older id
  stays. The joins are made anew at each build, so a better rule can take them back.
- **Category.** Each headline is read by finer rules first, then all headlines of the event vote.
- **Title.** The clearest English headline: like the others, a fact, of the right subject and country.
  Opinion, questions, forecasts and quotes lose points. Site names and words like "Breaking" are cut.
- **No English headline?** Then the title is put together from the data, such as "Attack on ships
  reported: Yemen, Iran, Saudi Arabia". `title_from` is then `data`, else `headline` or `editor`.
- **Summary.** A fixed form: kind of news, countries, first and latest report, number of independent
  publishers and languages, official source or not, latest headline in quotes. Nothing else is said.
- **`impact_id`.** A row of `data/event_measures.csv` must fit half of the headlines, or the title and a
  fifth of them. The rows are narrow on purpose: a missing link is better than a wrong one. Measures
  that have ended have no row. Add a row when you add a file to `shocks/`.

## What each field means

- **Independent publishers.** Stories that two or more of the same sites print count as one supplier.
  Each remaining story then needs a publisher of its own. State media of one government count as one.
  Copies with a rewritten headline can escape this, so read a large number as an upper limit.
- **Verification.** `official`: an official document is in the event. `disputed`: a headline denies it.
  `corroborated`: two or more independent publishers. `single_source`: one. Those are not shown.
- **What a story tells** (`reading` in each event) comes from the reader, see `docs/reader.md`.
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

**Choice.** Every event with an English headline that is worth showing is kept, near 580 on 30 December 2026.
Technology became a category on 31 December 2026. After a new category, `python -m globalintel.events reread
--days 14 --only technology` reads the files of the last days again.

Only events with a title of ours have a fixed number of places per category. An event needs three independent
publishers, or two if established newsrooms carry it more than once, or an official source. Of two
events that are much alike, one is shown and the other is named under `also`. The order for places
uses significance, severity, credibility and novelty together, only inside a category.

## How far a measure has come

News on trade, sanctions, rules and economic policy carries `stage`: proposed, announced, refused, passed,
enacted, in force, paused or ended, with the headline that shows it. Fixed wording of the English headlines
votes, and a tie goes to the weaker claim, so that a proposal does not look like a law. Without such wording
there is no stage. `study/stage/` has the test: 73 of 100 right, and none of 17 open proposals read as decided.
No score uses it.

## Edits by a person

    from globalintel.events import attach_edit
    attach_edit(DATA, "ev-20261222-d95a194160", "name of the editor", title="...", summary="...")

| Field | Effect at the next build |
| --- | --- |
| `title`, `summary`, `category` | Replace the automatic ones |
| `impact_id` | Links the event to the file with that name in `shocks/` |
| `merge_into` | The event becomes a part of the event with this id |
| `hide` | The event is not shown. The text is the reason |

- **Edits of an AI are not used.** An edit counts as made by an AI if the author's name says so, such as
  "Claude" or "AI". They stay in the file, and `coverage.ai_edits_not_used` counts them. `build
  --with-ai-edits` uses them, for a comparison.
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

**Rules alone against the list that an AI had edited.** Until 26 December 2026 an AI (Claude) edited the
list. Its edits served to write the present rules. A hash split them in two halves: the rules
were written on one half and measured on the other. The table holds the events of that other half
that the page showed. One AI reader labelled both lists. The edited list was judged by its own editor.

| Share of the shown events | Rules alone, now | Edited by an AI |
| --- | --- | --- |
| Events read | 116 | 111 |
| Same matter as another shown event | 0.17 | 0.08 |
| On a subject that matters here | 0.87 | 0.97 |
| Right category | 0.84 | 0.99 |
| Title readable, in English and true to the event | 0.91 | 0.98 |

**So the list gets worse without the AI.** About one event in eight is noise, one in six is a repeat and one
in six has a wrong category. With an editor it was at most one in twelve.

How the rules compare with each decision of the editor, on the half that was not used for the rules:

| | Rules before | Rules now | Half used for the rules |
| --- | --- | --- | --- |
| Events that the editor hid, not shown | 15 of 28 | 11 of 25 | 15 of 17 |
| Events that the editor merged, joined too | 0 of 26 | 8 of 26 | 18 of 36 |
| Merged by the editor, but both shown | 11 of 26 | 6 of 26 | 4 of 36 |
| Same category as the editor | 0.83 | 0.84 | 0.93 |
| Words of the editor's title that are in ours | not kept | 0.66 | 0.66 |

- **Repeats** became fewer. This is the clearest gain. Attacks on ships in the Gulf stay apart, about eight
  events: the rules can not tell one long story from many attacks, and leave them.
- **Noise is not solved.** The word lists hide what they were written on and little else. On the other
  half more noise is shown than before, because joined events free places and noise fills some of them.
- **Category**: the gain on the first half did not carry over to the other half.
- **Titles** are all in English now. About one in eleven is put together from the data. Those are dull, and
  a few name a country that is only mentioned.
- **Wrong joins**: 6 of 247 events that the editor kept apart are now joined.
- **Links to a measure**: all 6 links on the page of 26 December are right. That is a small number.
- After the last count three small rules were changed: a second sense of the Turkish word for strait,
  space rockets, and the link by title. They took three odd events off the list. The labels are from the
  list before that.

Files: `rules_only.py`, `rules_only.json` and `event_labels_rules_only.csv` in `study/news/`.

Older samples are kept in `study/news/`, also a check of 36 unseen events (repeats 0.31, titles 0.78).

## Limits

- Headlines only. A wrong or misleading headline gives a wrong event.
- Large stories can take in nearby ones, and some events are a theme more than an event, such as
  "US inflation in December".
- Separate attacks in one war or one sea are hard to tell from one long story, for rules and readers.
- A title that a person wrote does not change by itself, so numbers in it get old.
- A word can have two senses in another language. The Turkish word for strait also means throat. That one
  is fixed, others are not.
- Word rules miss new expressions and rarer languages. They still let through some gold prices,
  opinion pieces and local matters.
- `history` depends on wording. A real change told in old words is missed, and a new phrase for an old
  fact counts as a development.
- Countries in other languages come from GDELT's place names in the text, not from the headline.
- GDELT does not cover all sites, and leaves out many behind a paywall.
- The place names in `location` come from GDELT and are sometimes wrong.
