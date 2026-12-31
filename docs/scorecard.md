# The scorecard

One score from 0 to 100 for each S&P 500 company, from everything current that we know. `src/globalintel/scorecard.py` makes it with fixed rules. No AI model is used.

```
uv run python -m globalintel.scorecard build --data DATA    # writes DATA/site/scorecards.json
```

0 is heavy pressure, 50 is neutral, 100 is strong support. No score means that we know of nothing.

**Preview, not validated.** We have not shown that the score predicts profits or share prices.

## How the score is made

1. **One unit.** Each event that reaches the company becomes a percent of its yearly sales, for good or for bad.
2. **Two sums.** All good parts are added, and all bad parts.
3. **A scale.** Each sum becomes a magnitude from 0 to 100: `25 x log10(1 + p / 0.01)`. So 0.1% of sales is 26, 1% is 50, 10% is 75.
4. **The score.** `50 + (good magnitude - bad magnitude) / 2`, rounded.

Three kinds of events go in:

| Kind | Where the percent comes from |
| --- | --- |
| Measure in force | The figures of the engine (`docs/impact.md`). A gain and a cost of the same event are netted. Lost sales count with the gross margin of the company |
| News | A rough rule, because news has no figures: part of the business that is reached x severity x credibility x freshness x 2%. Three tenths of that for an attack by another state, a tenth for an event at one site or town |
| News, by region | For industries that live from a region, such as cruise lines: share of the region in a filing x how strongly the event reaches the region (`docs/geography.md`). Only if a source says that this industry is touched (`docs/exposure-regions.md`) |
| Chain | News that costs a direct supplier or customer at least 0.1% of sales. A part of it is passed on, one step and no further. Gains are not passed on |

Rules that keep it honest:

- A measure that is only proposed, passed, signed or suspended is not in the score. It is in `could_come_next`, with the score that it would give.
- News that belongs to a measure is not counted again.
- News of the same kind at the same place counts 1, then 1/2, 1/4 and so on. A loud story cannot grow without end.
- Events of one storyline (docs/news.md) are parts of one matter. Of those with the same rule at the same place only the largest counts (since version 5).
- The reader decides what a story tells, from all its English headlines together (`docs/reader.md`). It must have happened. Plans, threats, talk and history do not count.
- A story without an English headline gets a title from us. That title lists countries and does not say in which of them something happened, so it is not counted.
- If a source tells only the direction for an industry, or the company does not report its share of the region, it is in `direction_only`. That never changes the score.
- News about one named company (`named.py`): a fine or settlement counts when several headlines state the same
  amount in dollars. A hack, a ban, a lawsuit or an investigation only gives a direction, in `direction_only`.
- The rules of `docs/chains.md` are named as possible next steps. They never change the score.

The range: `score_low` takes the small end of all good parts and the large end of all bad parts, `score_high` the other way round. For news the ends are a third and three times the central value.

`change` compares with the last earlier day in `DATA/score_history.json`.

## Worked example: Delta Air Lines, 26 December 2026

| Event | Percent of sales | How |
| --- | --- | --- |
| Oil price rise after the Strait of Hormuz closed | -3.365 | Figures of the engine. Its own fuel bill, less what it earns more |
| Russian crude output falls after strikes on refineries | -0.0698 | News. Fuel is 9.69% of the output of its industry x severity 0.5 x credibility 0.9 x 0.8 for "developing" x 2 |
| Eight duties, and the sea freight and fertiliser price rises | -0.083 | Figures of the engine, mostly industry averages |
| Attack on energy sites in the United Kingdom | -0.0081 | News, local. Rolls-Royce supplies Delta from there |
| **Sum of bad parts** | **-3.526** | 13 events |
| **Sum of good parts** | **0** | |

- Bad magnitude: 25 x log10(1 + 3.526 / 0.01) = 63.7. Good magnitude: 0.
- Score: 50 + (0 - 63.7) / 2 = 18.1, so **18**. The range is 14 to 40. It is wide because in the low case of the engine oil is back at its old price.
- 98% of the total comes from figures, so the confidence is `medium`. Without news the score is also 18.
- Not in the score: two duties that are on hold or proposed. Each alone would leave it at 18.

## What it is not

**Not a probability.** A probability needs a clear event, such as "profit falls by 5% within a year", and many past cases to count. We have neither. A score of 18 does not mean 18%, and it says nothing about how likely an event is.

It is also not a price forecast, not a rating of the company and not advice. A good company can have a low score. The score knows nothing about the price of the share, its earnings trend or its management.

## Assumptions

These values are judgement. They are at the top of `scorecard.py` and `readings.py`.

| Name | Value | Meaning |
| --- | --- | --- |
| `STAKE` | 2% | What news of full weight costs or brings, as a part of the business that it reaches. **Our guess. Nothing measures it**, except for the next row |
| `MEASURED` | 3 for war, coup and embargo, 1/2 for a trade agreement, 1/4 for a disaster or a truce | Times `STAKE`. From US trade after past events (`docs/event-sizes.md`) |
| `SPREAD` | 5 years | A fine or settlement with a stated amount is a one-off cost. It counts one fifth of the amount against a year's sales, because every other size is per year. Range: a tenth to the whole. **Our choice** |
| `LOCAL` | 0.1 | Part of that for an event at one site, or for limits on a few firms |
| `FADE` | 0.5 | How fast repeated news loses weight |
| `STATE` | 0.3 | Part of that for an attack by another state |
| `LEAST`, `FULL` | 0.3, 0.6 | Mean sureness of the reader from which an effect begins to count, and counts in full |
| `AGREE`, `TURN` | 1/3, 2 | Votes for goods, and for all news where the reader is not installed |
| `STATED` | 5% | Share of a material that a filing names without a number |
| `MAKER` | 50% | Share of sales of a material that a company makes, if no number is known |
| `PARTNER` | 30% | Share for the country of a named supplier |
| `SECOND` | 30% | What a direct supplier or customer passes on, if no share is known |
| `SECOND_FROM` | 0.1% of sales | Smaller blows are not followed to partners |
| `MARGIN` | 40% | Lost profit on lost sales, if the accounts do not say |
| `FLOOR` | 0.0005% of sales | Smaller effects are not listed |
| Status | new and escalating 1, developing 0.8, de-escalating 0.5, dormant 0.3 | How much of a news event counts |

A plant country without a share counts as 1 / (number of plant countries + 2). Two tables hold words and places: `data/goods_words.csv` and `data/supplier_homes.csv`.

## How much depends on the guess of 2%

Measured on the data of 26 December 2026 with `scripts/score_sensitivity.py`: 502 companies with a score.

| Setting | Rank correlation with the usual score | 95% of scores move by at most | Largest move | Same companies in the lowest 50 | In the highest 50 |
| --- | --- | --- | --- | --- | --- |
| `STAKE` 1% | 0.997 | 2 | 3 | 49 | 49 |
| `STAKE` 2%, usual | 1 | 0 | 0 | 50 | 50 |
| `STAKE` 5% | 0.989 | 3 | 5 | 48 | 44 |
| No news at all, 498 companies | 0.985 | 3 | 8 | 42 | 43 |

- The size of the guess matters little. At least half of the companies do not move at all.
- Whether news counts at all matters more. It changes the order clearly.
- 9 companies get more than half of their total from news rules. Their scores are the least certain. Compare `score` with `score_without_news`.

This says how steady the score is. It does not say that the score is right.

## How steady the score is from day to day

Until 28 December 2026 only the title of a story was read. On 27 December the title of one story was "US, China agree to extend trade truce" and it lifted many companies. A day later the title said "extended" and they fell back. Nothing had happened in between. Both rules on the same three days:

| Rule | 26 to 27 December: moved by 5 or more | Largest move | 27 to 28 December: moved by 5 or more | Largest move |
| --- | --- | --- | --- | --- |
| 1, the title only | 123 companies | 17 | 128 companies | 17 |
| 2, all headlines vote | 3 companies | 7 | 0 companies | 2 |

Three days are few. The scores of rule 1 and rule 2 should not be compared with each other. The figures in the sections above and below were measured with rule 1.

## State on 26 December 2026

| What | Number |
| --- | --- |
| Companies with a score | 502 of 503 |
| Confidence | 12 `medium`, 490 `low`, 1 without a score |
| Median score | 31 |
| Scores above 50 | 12 |
| Measures in force | 16 |
| News events read | 224 |
| News events that reach a company | 20 |
| News events that the rules cannot read | 185 |

## What a score is made of

`made_of` splits the two totals by the way they work, such as import duty or input price, and into direct and
indirect. The rows add up to the totals. `rests_on` holds two parts of the total, from 0 to 1:
`event_documented` (official papers or market data show the event) and `size_from_own_figures` (the size uses the
company's own filings). On 30 December 2026 the middle company had 1.00 and 0.13: we are sure that the things
happened, and much less sure how much they cost. Neither is a probability. Neither changes the score.

## Known weak spots

What each version changed, with scores before and after: `docs/upgrade/METHOD_CHANGES.md`.

- **Most scores are below 50.** Duties and dear oil cost nearly everyone something, and we know few gains. Compare companies with each other (`better_than_pct`), not only with 50.
- **Small effects look large.** The scale is steep near zero: 0.1% of sales already moves the score by 13 points. Read `pct_sales` as well.
- **Most news is not used.** About 550 of 584 events reach no company (version 6, 30 December 2026). Something important can be among them.
- **Headlines are misread.** About one stated effect in four is wrong, and about four in ten are missed (`docs/reader.md`).
- **The reach into a region is a rule of thumb.** Nobody measured how much a strike on Cuba takes from the Caribbean business of a cruise line.
- **The same cause can count twice.** The oil price measure already holds the world price. A headline about less Russian oil adds to it.
- **News on a measure that is not in force is left out**, also when the news itself is real.
- **Averages hide the company.** Most figures come from the average of an industry, with tables from 2017.
- **Suppliers are mostly unknown.** Only what a filing names is in the graph (`docs/graph.md`), so chains are rare: one on this day.
- **Nothing is counted for what a company does about it**, such as price rises, other suppliers or hedges.
- **The history began on 26 December 2026.** Until there is a second day, `change` is null.

## Checks

`tests/test_scorecard.py` checks the formula and each rule above on invented data. One test looks through all code and fails if a library or address of an AI provider is used.

## When an effect starts and how long it lasts

Every size in the score is for one year. Each row of `made_of` also has `timing`: when that kind of effect starts,
how long it lasts, and what we know that from. War, disasters, truces, trade agreements and currencies come from
past cases (`docs/event-sizes.md`, `docs/swings.md`). Duties and limits last as long as the measure, by definition.
For dearer goods and freight it is our judgement, and for the rest it says "not known". It never changes the score.
