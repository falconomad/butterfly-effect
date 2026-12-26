# The page

`page.write_page(db, out)` writes one HTML file. It opens the database read-only, needs no build
step, and the file loads nothing from any other site. It has no map, score, advice or stock price.

## What is on it

| Part | Content |
|---|---|
| Since yesterday | events with a document published, or received by a daily run, since yesterday (New York day). If none: "Nothing new passed the checks." |
| Latest events | events with a document in the 60 days before the newest document |
| All events | one timeline per event, newest step first; exclusions and formalities are folded |
| Known gaps, source health | what is missing, and the last run of every source from `job_run` |

If a source failed, never ran, did not finish or is older than 36 hours, a quiet day also says that
it may be incomplete.

## Which documents

- `candidates.family` (China-directed actions), and for all countries: BIS rules and proposed rules,
  Section 301, 232 and 201 notices, tariff proclamations, orders and memoranda.
- White House posts that match a Federal Register print or a tariff title.
- OFAC list changes, one event per day and program. The 2022-09-22 baseline and pure label
  corrections are left out. Days older than one year are counted under "Known gaps", not listed.

Not included: Special 301, tariff-rate quotas, WTO disputes, form-renewal notices, orders that deny
one person export privileges, and yearly continuations of an emergency.

## Grouping (`timeline.py`)

Documents are one event if they share a docket number, an Executive Order or proclamation number in a
field or title, a correction or reprint field, or a named measure from the table `MEASURES`. Rules
other than tariffs also join if they have the same long title within two years; titles that many
rules share, such as "Additions to the Entity List", never join. Each event shows its reasons.
An order that begins "Ending" is added to every event whose order it names in the sentence "shall no
longer be in effect"; this needs the White House text.

A new measure needs a new line in `MEASURES`; without one its documents can stay apart.

## Stages

Proposed, announced or signed, in force, changed, paused, withdrawn or ended. Each is shown with the
field or words that prove it, else "stage not stated". It is the stage at the time of that document:
repeals by a court or by press release are not seen. "Changed" or "paused" can concern only a part of
a measure. Proclamations titled only "Adjusting Imports of Steel" are shown as signed even where they
change an earlier one, because the title does not say so.

## Times

"First public" is the earliest of the White House post, the public-inspection minute
(`first_official_at`) and the publication date. "Received" is the time of the first stored version;
"archive load" marks backfilled records, whose received time proves nothing.

## Safety

All text is escaped. Only https links to `.gov` hosts become links. A content security policy allows
only the page's own script. Addresses in stored errors are removed, because they can carry keys.

## Checks made on 2026-12-26

- First sample, 30 random events: one wrong (a Vietnam timber notice had been left out of its event).
- Reading the documents of the events with more than one document found two more errors: a safeguard
  on polyester fiber inside the quartz event, and two notices missing from the Huawei license event.
- All three are fixed. A second sample of 30 other events had no error. Most sampled events have one
  document, so this says little about large events: expect a few percent of mistakes there.
- Large events are broad on purpose: steel, aluminum and copper are one event, and so are the
  excess-capacity investigations of all economies.
