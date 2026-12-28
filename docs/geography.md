# Geography

What lies near what, which seas and straits an event touches, and which place a headline names.
Code: `src/globalintel/geo.py`. Tables: `data/geo` (1.1 MB). No service is called.

```python
from globalintel import geo
geo.near("CU", "attack", size=1.0)  # list of (what, kind, strength, why), strongest first
geo.locate("Drones hit Jazan")      # places in a text, with country, position and `sure`
geo.region_members("Caribbean")     # also "LATAM", "the Gulf states", "EMEA" ...
geo.regions_of("CU")
geo.routes_near("IR")               # straits, canals and ports, with what passes there
geo.flows("Strait of Hormuz")       # amount, share, period, publisher, url
geo.neighbours("CU")                # {"US": "sea", ...}
geo.ports_near("CU", km=300)        # ports of other countries
geo.distance("CU", "US"), geo.capital_distance("CU", "US")  # km
```

A code is ISO 3166 with two letters, and `XK` for Kosovo. An unknown code, region or kind of event
raises `ValueError`.

## How strong is an effect nearby

    strength = size x weight of the kind of event x the part that lies in its reach

- **size** is 0 to 1 and comes from the caller.
- **weight** and **reach** (200 or 500 km) are in `data/geo/reach.csv`, one line for each kind of
  event of the reader, and for war, flood, storm, quake, volcano, drought and wildfire.
- **the part in reach** is measured on the map:

| `kind` | The part |
| --- | --- |
| `country`, `airspace` | People of its cities who live within reach of the country of the event. A direct neighbour counts at least 0.1 |
| `sea` | Area of the sea within reach. Only seas on which the country has a coast |
| `route` | 1 if it lies on the shore. Less with distance if it is only near. If it is a way out of a sea: the part of that sea, divided by the number of ways out |
| `region` | GDP of the country, plus GDP of touched members times their strength, divided by GDP of the region |

A direct neighbour has a common land border, or a coast on the same sea at most 400 km away.
Effects under 0.02 are left out. The country itself is not in the list, but its airspace is.
Strength says how much of a thing is touched. It is not a price move and has no plus or minus:
a truce reaches as far as an attack.

Example: a strike on Cuba gives Straits of Florida 0.8, Jamaica 0.5, the region Caribbean 0.4,
Caribbean Sea 0.25, US Gulf ports 0.2 and the US 0.05, because few of its people live in reach.

### Judgement, not measured

- All weights and both reaches. War closes the air and the sea around it, a flood does not. One case
  supports the 500 km for airspace: in June 2025 the European agency
  [EASA](https://www.easa.europa.eu/en/domains/air-operations/czibs/2025-02-r2) told airlines to stay
  out of Iran, Iraq, Israel, Jordan and Lebanon. We did not fit the numbers to prices.
- The lower limit of 0.1, the 400 km for sea neighbours and the equal split between ways out.
- Business regions. Companies draw them differently: some count Turkey or Egypt in the Middle East
  and some do not. The column `basis` of `regions.csv` says where a list comes from.

Kinds without a reach (tariff, sanction, politics ...) touch only the regions that hold the country.

## Names in a text

The longest name wins. If a name has more than one meaning, a state or country in the text decides,
then the size of the place. `sure` is false if nothing decides.

- **Common words** (Nice, Reading, Mobile) count only after "in", "near", "off" and the like.
- **People**: a first name before or a family name after it rules a city out (Paris Hilton).
- **Georgia** is the US state, unless the text names Tbilisi, Russia, the EU or a neighbour.
- **Jordan** is the country, unless it is part of a person's name. **Turkey** is the country, unless
  the text is about the bird.
- Heads of state, ministries and armed groups are not places. `places.in_title` gives their country.

Check on 28 December 2026: 196 headlines of the reader's label sets have a labelled place. `locate`
finds all their countries in 153 (78%). Most of the others name none: "Sensex tumbles". We looked at
these headlines while we wrote the rules, so new ones can do worse. The held-back test set was not used.

## Sources

| Data | Source | Licence |
| --- | --- | --- |
| Borders, coasts, seas, cities, provinces, ports, GDP (mostly 2019), UN regions | [Natural Earth](https://github.com/nvkelso/natural-earth-vector) 1:10m | Public domain |
| Nuclear plants | [Global Power Plant Database](https://github.com/wri/global-power-plant-database) 1.3, World Resources Institute. Names shortened | CC BY 4.0 |
| First names, family names | [US baby names](https://github.com/hadley/data-baby-names) (Social Security), [US Census](https://github.com/fivethirtyeight/data/tree/master/most-common-name) | US government data; the copy of FiveThirtyEight is CC BY 4.0 |
| Which names are also common words | [LibreOffice dictionary](https://github.com/LibreOffice/dictionaries/tree/master/en). Only a mark is stored | Free licence, see its folder |
| Oil and LNG through straits | [EIA](https://www.eia.gov/international/content/analysis/special_topics/World_Oil_Transit_Chokepoints), 3 March 2026 | Public domain |
| Other flows | UNCTAD, CSIS, Chatham House, USDA, FMC, CLIA: `url` in `flows.csv` | Single figures, cited |
| Regions, straits, energy sites, mines, chip plants | Written by us from general knowledge | Ours |

The pages of `flows.csv` were read through a tool that sums up pages, not word for word. `basis` says
if a share is stated there or worked out by us.

To make the tables again: `scripts/build_geo.py` (9 minutes). It tests that each site lies in or near
its country. Land borders agree with
`mledoze/countries` for every country. Two very short ones (Italy and the Vatican, Botswana and
Zambia) were added by hand after that comparison.

## Limits

- An event counts for a whole country. A strike in the far east of Russia reaches Ukraine here.
- Distances are from coast to coast or border to border, as the crow flies, to a few km.
- The positions of our own sites are rough (about 10 km, more for regions and fields).
- Straits of Florida and Yucatan Channel: we found no public figure for their traffic.
- The figures for grain are from a report of 2017. Suez and Bab el-Mandeb are far below 2023, because
  ships go round Africa. A return would change them.
- "US Gulf ports" is a group of ports. Its oil and grain figures are for US exports only.
- Crimea counts as Ukraine (UN resolution 68/262), Golan as Syria, Somaliland as Somalia, Northern
  Cyprus as Cyprus, and Western Sahara stands alone. This is for lookup and takes no side.
- Names are matched in English. Other languages work only where the name is the same.
- "Washington" or "Beijing" can mean the government. `locate` gives the city.
