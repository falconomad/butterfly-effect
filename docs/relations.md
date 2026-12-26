# Relations between countries

`src/globalintel/geopolitics.py` writes `DATA/site/relations.json`: 71 countries, 100 pairs, blocs and
actors.

```
python -m globalintel.geopolitics collect --data DIR   # new GDELT days, minerals, oil table
python -m globalintel.geopolitics build --data DIR     # writes DIR/site/relations.json
```

Run both once a day, after 11:00 UTC, when GDELT has published the day before. `collect` resumes where it
stopped. The first run takes about 25 minutes and reads several GB; only totals per pair and day are kept
(`DIR/relations/gdelt_pairs.db`). `--base` names the folder with `io/`, `impact/` and `events.db` (default:
the parent of `--data`).

## Sources

| What | Source | Terms |
| --- | --- | --- |
| Reports about two countries | GDELT 1.0 daily event files | Free, name the GDELT Project |
| Goods trade 2024, all countries | CEPII BACI, version 202601 | Etalab Open Licence 2.0, name BACI and CEPII |
| US trade by good | Our split of BACI over US industries (`docs/impact.md`) | same |
| Sanctioned names and changes | US Treasury (OFAC) and the US Consolidated Screening List | Public domain |
| Minerals 2025 | USGS Mineral Commodity Summaries 2026, from a copy on GitHub. Copper was compared with the USGS page | Public domain |
| Oil 2025 and latest month | EIA Short-Term Energy Outlook, tables 3b and 3c | Public domain |
| Blocs, treaties, disputes, actors | Official pages, each with its address, in `data/relations_reference.json` | Links only |
| Leaders | Wikipedia list, copy of 21 December 2026, marked `reported` | Names only |

ACLED is not used because of its terms.

## What is in a pair

- `trade`: goods both ways in 2024 and their weight for each side. For the EU, trade inside it is left out.
- `series`: per month from January 2022. `months` gives the calendar.
  - `balance`: from -1 (all conflict) to 1 (all cooperation), mean over stories. A story is one address on
    one day, so many events from one article count once.
  - `load`: stories with material conflict per 10,000 cross-country stories.
  - `strain`: robust z against the 24 months before. Above 0 is worse than usual.
  - `attention`: robust z of the pair's share of all stories. It has no direction.
- `status`: worsening, stable, improving or null, by the rule in `status_rule`. Null: too few stories.
- `level`: tense (balance under 0.2), mixed, cooperative (0.5 or more), over the last three months.
  **Stable can mean stable at war**: Russia and Ukraine are stable and tense.
- `change_3m`: strain of the last three months minus that of the three before.
- `confidence`: medium if strain is 2 or more and a change point in the last four months agrees, else low.
- `reading`: what a person found behind the numbers. It disappears after 45 days unless renewed.
- `change_points`: where two flat lines fit much better than one. They use later months, flags do not.
- `known`: treaties, sanctions and disputes, newest first. Hand-kept and not complete.

GDELT now publishes fewer events per day than in 2024. That is why everything is a share of all stories, and
why the balance of all pairs together is subtracted before comparing.

Pairs: those with a known turning point, treaty or dispute in our file, the 20 largest US traders, then
the best mix of trade and stories. Pairs inside the EU are left out.

## How far to trust it

See `study/relations/RESULTS.md`. In short:

- It found 22 of 34 known breaks and none of 3 improvements. At an equal number of flags it does no better
  than counting articles.
- It mostly misses tariffs. Use the trade sources for those.
- Of the 12 statuses on 26 December 2026 that were not stable, 4 held up when the stories were read. Show
  low confidence as low, and show the reading next to it.
- GDELT reads news by machine. It confuses people with countries and past with present, and it counts two
  allies named in one attack as conflict between them. It is `reported`, never a probability.

## Other limits

- GDELT days: every third day from 2021 to 2023, every day from 2024. Missing: 14 June to 1 July 2025 (never
  published), 10 November 2022 and 22 March 2023 (broken files). June 2025 is left out.
- The current month is shown once 60% of its days are in.
- Sanctions: a name counts for a country if its address, nationality or flag is there, so one name can
  count for several. The screening list and OFAC changes must be refreshed by their own collector.
- Mineral shares are of the world total the USGS publishes, which leaves out withheld figures.
- BACI has no trade in services. Hong Kong is separate from China.
- Joining dates are null where no official page could be opened: some OPEC members, RCEP and Five Eyes.
- Leaders, blocs and `known` are updated by hand. `checked_at` says when.
