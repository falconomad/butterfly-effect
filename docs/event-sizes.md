# How large are wars, disasters and truces for trade?

The score needs a size for news without figures. Until 28 December 2026 it was one guess for all: 2% of the
business that is reached. `study/sizes/measure.py` measures three kinds on the past.

## Result

US trade in goods with the country (exports and imports together), against the middle one of all countries.
The brackets hold 95% of the middles when the countries are drawn again.

| Kind | Cases | In that year | In the next year |
| --- | --- | --- | --- |
| A war starts or grows, 1991 to 2024 | 47 | -14% (-21% to -2%) | -12% (-26% to -3%) |
| A war ends | 39 | -1% (-6% to +13%) | 0% (-7% to +19%) |
| Earthquake with red alert, 2013 to 2025, 12 months after | 14 | 0% (-4% to +5%) | not measured |

- War: at least 500 deaths in battle in the year, and before that less than a third of it.
- With other limits (200 to 3,000 deaths, 20 to 1,000 million dollars of trade) the loss in the first year is
  9% to 22%.
- The cases differ much. Israel in 2023 lost 5% of US exports, Ukraine in 2022 and Sudan in 2023 half and more.

## Sanctions, trade agreements and coups

Added on 31 December 2026 (`study/sizes/politics.py`), with the same trade figures and the same comparison.

| Kind | Cases | First year against the year before |
| --- | --- | --- |
| US sanctions on a whole economy or government, from executive orders | 15 | -15% (-77% to -12%) |
| US sanctions on listed persons only | not all with trade figures | -19% (-40% to +13%), unclear |
| Trade agreement of the US enters into force | 16 | +2% (0% to +11%) |
| Coup that succeeded | 35 | -15% (-27% to -1%) |

US exports were already 10% down in the year before broad sanctions. So part of that loss came earlier.

## What the score takes from it

A company that loses 14% of its sales in a country loses the gross margin on them. The middle margin of
our companies is 46%, so that is about 6% of the business there: three times the old guess.

| Kind of news | Before | Now |
| --- | --- | --- |
| Attack, clash | 2% | 6% |
| Disaster | 2% | 0.5% |
| Truce | 2%, as a gain | 0.5%, as a gain |
| Coup, full embargo (score version 7) | 2% | 6% |
| Trade agreement (score version 7) | 2%, as a gain | 1%, as a gain |
| Unrest, cyber attack, closed route, sanctions on persons or single goods, duties without figures | 2% | 2%, still a guess |

These are for news of full weight about a whole country. One attack by another state counts 0.3 of it, news
from one site 0.1 (`docs/scorecard.md`).

The 0.5% is our judgement. The measured middle is about zero, but the total of a country hides losses of
single firms and places.

## Limits

- Trade in goods between the US and the country stands for the business of the companies. Services and goods
  made and sold there are not in it.
- Some war years also brought US sanctions (Syria 2011, Russia). They are part of the measured loss.
- Earthquakes stand for all disasters. Floods, droughts and storms were not measured.
- It says what happened in the middle of past cases, not what the next war will do.

## Sources

US Census Bureau, trade by country; World Bank, battle-related deaths (from the Uppsala Conflict Data
Program); US Geological Survey, earthquake list; Federal Register, executive orders and proclamations; Powell and Thyne, list of coups.
