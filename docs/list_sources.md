# List sources: OFAC, Consolidated Screening List, White House

Measured on 2026-12-26. All three are free, need no key and are published by the US government.

## What is stored

| Source name | One document is | published_at | History |
|---|---|---|---|
| `ofac_change_text` | one entity added, removed or changed, from the yearly text | action date | 2016-01-07 to 2022-09-22, SDN list only |
| `ofac_change` | one entity in one publication of the structured archive | action date | full state on 2022-09-22, then every change until today, all OFAC lists |
| `ofac_sdn`, `ofac_consolidated` | one entity on today's list | empty | from the first run on |
| `screening_list` | one entry on today's list | empty | from the first run on |
| `white_house` | one post | the feed's `pubDate`, UTC | from 2025-01-20 19:30 UTC |

An empty `published_at` means that the source states no publication date. It is not a guess that
was left out: use `received_at` of a version that is not backfilled.

## OFAC history

Read both `ofac_change_text` and `ofac_change`. They meet at 2022-09-22 without overlap.

- `action` is `add`, `remove` or `change`. `ofac_change` also has `baseline`: the state of all
  lists on 2022-09-22, 10,958 entities. **A baseline is not an addition.** Each baseline entry does
  state its listing date in `lists[].date_published`, back to 1981, for entities still listed then.
- `programs_added` and `programs_removed` are filled in the same way in both sources. Count these
  for a history by program.
- An entity that moves from another OFAC list to the SDN list is `add` in the text, and `change`
  with an added entry in `lists` in the archive (80 such list additions so far). Count both.
- About a third of the archive's changes (3,711 of 11,302) only correct a label or a value; see
  `updates`. Renaming "Executive Order 14024" alone made more than 2,500 of them on 2023-06-21.
- A program can be renamed: MIDDLE-EAST-EO became WEST-BANK-EO14115. That is in `updates`, not in
  `programs_added`.
- A `change` in the archive often has no name. Join on `entity_id`, which is `ent_num` in the lists.
- The text files repeat an entity under each of its names. We store it once, with all `names`, and
  do not know which is the main one. For an entity with one name, the name is cut from the text by
  rules (capitals, commas); `text` keeps the full entry.
- `archived_at` is when OFAC put the file online. Files for 2022-09-22 to 2023-09-29 went online only
  in late 2023, so it is not a publication time. No source here gives an hour of the day.

Gaps: changes to the non-SDN lists (sectoral, CMIC, menu-based) between 2016 and 2022-09-22 are not
available; their text files answer 404. Entries still listed on 2022-09-22 have their listing date in
the baseline, removed ones are lost. The text files stop with 2023, the archive is empty before.

`SDN.CSV` cuts long remarks at about 1,000 characters and has no aliases or addresses. The archive
and the screening list have them.

The export and archive addresses redirect to a signed address at an Amazon S3 host
(`wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com`). That host must be reachable. The
signed address is never stored.

## Current lists: how removals work

The lists show only today's state. Each entry is a document; a changed entry adds a version. When
an entry is gone, the next run adds a version with the payload `{"removed": true}`. If it comes
back, that is one more version. So a day without changes stores nothing, and the 17 MB screening
list takes about 20 MB once.

- Entries on a list now: newest version without `removed`.
- Additions and removals of a day: versions with that `received_at`, not backfilled.

The first run must be a backfill: its 26,391 entries are not additions of that day. A run fails and
stores nothing if the file is cut, or if more than 10% of the known entries are missing
(`max_removed`), because a false removal cannot be deleted. After a real mass removal, run once by
hand with a higher `max_removed`.

Screening list notes: `_id` is unique only within a list, so the key is `LIST:_id`. 96 entities are
on two lists. For the lists that are not from Treasury, `_id` is an opaque code; if it is computed
from the entry's text, a corrected entry will show as a removal and an addition on the same day.
Compare names before counting those. `start_date` is when a measure took effect, and it exists for
the Entity List (3,273 of 3,474), Denied Persons, Military End User and State nonproliferation lists.

## White House

The feed has 30 posts on a page and ended at page 23 on that day (681 posts, page 24 is a 404). The
whole current administration is there, and nothing from before 2025-01-20. The address has no
archive of earlier administrations. The text is stored without the site's menus, whose ids change
between downloads.

`pubDate` is set by the site and can be changed by it. Compared with 495 Federal Register documents
of the same title it is never later than the Register, and is 3 to 6 days earlier for four in five. It
is the signing date in 382 cases, one day later in 109 and up to four days later in 4.

## Checks made

- Replaying all 546 archive files gives exactly today's lists: 19,635 SDN and 486 other entities,
  none missing, none extra, and every SDN entity has the same programs.
- In the overlap 2022-09-23 to 2023-12-28 the text and the archive were parsed independently. All
  337 removals and all 3,584 additions have the same entity, date and programs in both. Seven more
  additions in the text are moves between lists.
- The listing date inside each of 10,882 archive additions equals the date of its publication.
- Federal Register search for 20 random additions of 2016 to 2022: 16 names found in an OFAC notice
  after the action, 7 of them with the same action date in the notice's `dates` field; the others
  say "see supplementary information". For 20 random additions after 2022-09-22: 5 found, 3 with the
  date. The full text could not be read: `raw_text_url` redirects to `unblock.federalregister.gov`,
  which our network refuses. So the Register confirms the older sample better than the newer one.
- Entry counts equal plain line counts: SDN 19,635, consolidated 486, screening list 26,391.
