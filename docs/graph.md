# Company graph

Who supplies whom, where plants are, which raw materials a company needs, and where it sells.
Every link has an exact quote, a source and a date. Most quotes are from annual reports for 2025
and 2026. Look at `as_of` and `status` before you use a link.

```
uv run python -m globalintel.graph build --data DIR
uv run python -m globalintel.graph ask "Taiwan semiconductors" --data DIR
uv run python -m globalintel.graph ask "supplier outage TSMC" --data DIR --json
```

Other questions: `Middle East energy`, `US defence`, a commodity (`copper`), a country (`Vietnam`),
a company or supplier (`Boeing`). `build` needs `DIR/../impact` for members and accounts, and
uses `DIR/debt.csv` if it is there. It writes `site/companies.json`, `site/links.json` and
`graph/history.jsonl`. The history is only added to: a link is `new`, `changed`, `gone` or `back`.

## What a link means

`from` is the company whose document we read. `customer` means that `to` buys from it, also as a
distributor or tenant. `supplier` and `contract_manufacturer` mean that `to` delivers to it.

| Word | Meaning |
| --- | --- |
| `confirmed_direct` | A company document or a named source states it |
| `confirmed_indirect` | Stated, but through a contractor, joint venture or dealer |
| `industry_level` | Average of the industry (energy use only), not checked for the company |
| `inferred` | A path of two stated links, or a start that we chose. No document states the path |
| `unverified` | Reserved for names from one automatic source. No link has it today |

| `status` | Meaning |
| --- | --- |
| `current` | Named in the newest report that we hold, or in a newer source |
| `not named again` | An older report states it, the newest one (`newest_report`) does not. Weak sign of an end |
| `older report` | China sales from older work. We found no newer figure |

A link that is not `current` counts one step lower in confidence in every answer. Older versions of
a link, and 5 links that the newest report says have ended, are in `data/links_history.csv`.

`share` is the part of the company's sales. For rents it is the part of rent. For Bristol-Myers
Squibb it is the part of US gross revenue. Empty means not given.
`named_again` is the date of a newer filing where the Sampoq list has the same name. It comes from
an automatic reader and we did not check it. `checked_as_of` is a second source on the web.

## How links were made

1. Text of the newest annual report for 501 of 503 lines, up to 27 November 2026.
2. Rules proposed sentences. One reader (Claude) read each new or changed one and accepted or
   refused it. A verdict was carried over only when the sentence had not changed in meaning.
   Verdicts and sentences: `study/graph/round2/`. The first round (reports for 2023) is one folder up.
3. `python -m globalintel.graph_links` finds the words again in the filing. A quote that is not
   there letter for letter is refused. ` … ` joins parts of one table or list.
4. The two rounds are compared. The newer link replaces the older one.
5. Sales by country come from `data/country_sales.csv`: the filing's own table where we found it, or
   the figure the company tagged (MetricsHour). A quote with `tagged country:` is such a figure,
   put in words by our code. The text we hold does not print it.
6. 34 important links were looked up on the web (`data/link_checks.csv`). A tool that returns short
   quotes read those pages, so our code could not check the wording.

The text was cleaned by the dataset (Unicode NFKC), so a dash or space can differ from the original.
The scripts in `study/graph/round2/scripts` record the work. They hold fixed paths of our machine.

`python -m globalintel.graph_facts` writes segments, assets by country, spending on plant,
stocks of goods, energy use by industry, and sentences on floating-rate debt, regulation and
hedging. The floating-rate sentence was picked by a rule and not read. The other sentences were chosen by a reader
(`round2/quotes.tsv`). They name one main rule or regulator, not all of them.
Energy use is what the industry bought per dollar of
output in 2017 (BEA). Crude oil that a refinery processes is included.

## Sales in the US

`data/us_sales.csv` has the share of sales in the US, with the older value in `us_share_before`.
`measured_by` says what the company counts. This matters for import duty, where the place that goods
are shipped to is what counts.

- **Ship-to place** is the best measure. Micron (30%), Sandisk (18%) and KLA (13%, North America) give it.
- **Seat of the customer** can overstate the US. Texas Instruments (38%), Skyworks (76%) and Coherent
  (65%) give only this. Texas Instruments says that about half of its goods are shipped to China.
- **Nvidia** (44% to 69%) and **Qualcomm** (3.5% to 25%) have a range, because the older and the newer
  report use different measures. Neither gives a ship-to split now.
- **Seagate** (50%) counts the site of the seller that sends the bill. That is not the delivery place.
- **NXP** (10%) was worked back from two filings, since the newest one counts the place of sale.

380 companies have one figure and 5 have a range from filings or with a limit from a filing. 41 have
our estimate that nearly all sales are in the US. 77 are not known.

`data/fuel_costs.csv` has fuel cost and revenue for 12 airlines, cruise lines, railways and
carriers. Old Dominion gives no fuel line. Its fuel is inside "operating supplies and expenses".

## Coverage

2,799 links. 392 of 503 lines have at least one of their own. 273 have a named customer or supplier, on
either side of the link.

| Kind | Links | Companies |
| --- | --- | --- |
| Customer | 367 | 136 |
| Supplier | 234 | 94 |
| Contract manufacturer | 46 | 19 |
| Plant or manufacturing country | 908 | 168 |
| Uses a commodity | 787 | 218 |
| Makes a commodity | 41 | 24 |
| Sales in a country outside the US | 416 | 170 |

2,575 links are `current`, 217 are `not named again` and 7 are from an `older report`. By date of the
evidence: 184 links are for 2023, 44 for 2024, 1,978 for 2025 and 593 for 2026.
Companies with a figure or sentence: segments 258, assets by country 196, floating-rate sentence 175,
regulation 361, hedging 41, spending on plant 425, stocks of goods 298.

**Third round, 31 December 2026** (`study/graph/round3/add.py`). A rule listed every sentence of the 501
annual reports with the name of another S&P 500 company and a word of supply or sale: 147 pairs that we had
and 100 that we had not. One reader (Claude) kept 32 of the 100. The rest were competitors, app stores or
words that only look like a name ("packaging", "flex"). Named partners went from 264 to 273 companies.
One score changed: Quanta Services, by one point. Run the script again after `graph_links`, which writes
the table without these rows. The quotes are copied from the filing by the script, which stops if one is
not there.

## What is known

`src/globalintel/known.py`, written into `companies.json` with every build. Each relation has a class:

| Class | Meaning | Links |
| --- | --- | --- |
| 1 | Directly disclosed: the company says it in an own report | 2,410 |
| 2 | Independently corroborated: the other side says the same in its own report, or an official paper does | 19 |
| 3 | Strongly supported indirect: the report shows it in other words | 153 |
| 4 | Industry-level inference | 0 |
| 5 | Hypothesis | 0 |
| 6 | Unknown | |

A blog that repeats a company, or a second report of the same company, is not a second witness. So class 2
is small. Industry averages and estimates are used in the scores, but never stored as a link.

For ten kinds of exposure we record the best class per company. An unknown stays unknown:

| Exposure | Shown by a document | Average or estimate | Unknown |
| --- | --- | --- | --- |
| Materials and energy | 211 | 292 | 0 |
| Debt | 450 | 0 | 53 |
| Sales by place | 386 | 41 | 76 |
| Regulation | 361 | 0 | 142 |
| Costs of sales | 299 | 0 | 204 |
| Sales by segment | 258 | 0 | 245 |
| Assets by country | 196 | 0 | 307 |
| Customers | 175 | 0 | 328 |
| Suppliers | 159 | 0 | 344 |
| Plants | 152 | 0 | 351 |

Half of the companies have 5 or more of the 10 shown by documents. Suppliers, plants and customers are the
widest gaps. "Shown" means at least one, not all of them.

## Dates

Each relation has the period it is stated for (`as_of`), the day the paper was published (`known_from`), when
we first held it (`recorded_at`) and, if so, the newest report that no longer names it (`not_named_since`). The
API gives the network of an earlier day with `at`. It uses only papers published by that day. Before 2026 it is
thin (185 to 217 links in 2024 and 2025 against 2,571 now), because we read mostly the newest reports. A test
on the past must take that into account. When a relation began is mostly not stated, so we do not say it.
`DATA/graph/history.jsonl` keeps every change and is only added to.

## Quality

- **Quotes**: every quote from a filing is in the text we hold, except the `tagged country:` rows.
- **Precision**: random sample of 60 new links, read again (`study/graph/precision_sample_2.csv`).
  59 state a link (98%, range 91% to 100%). In 51 the kind is exact (85%, range 74% to 92%). 8 are
  loose, for example "manufacturing and research sites" counted as a plant. The wrong one was a prize
  that railways gave to Wabtec. It was removed with two others from the same sentence. The same reader
  made and checked the links, so an outside reader could find more.
- **`not named again`**: we searched the new reports for the names of all 73 partners with this status.
  4 links were still stated in other words and are now `current`. Some others may still be missed.
- **Sales by country**: of 379 figures where we hold the report of the same year, 339 are printed next
  to the country name and 370 somewhere in the text. The other 9 are listed in `check.json`.
- **Completeness is low.** Sampoq lists 1,137 partner names for members, mostly from 2026 filings.
  177 of them (16%) are in our graph. That list has errors and small names, so it is only a rough guide.

## Limits

- No text for HONA and VYLR. For FERG we hold only a report on August to December 2025.
- Reports filed after 27 November 2026 are not in the open data. For A, AMAT, AVGO, CIEN, COO, DE,
  HPE, HPQ, HRL, KEYS, NDSN and SNPS we read the report before.
- Companies must name a customer only above 10% of sales, and often write "Customer A". A missing
  link is not proof that there is none.
- Filings give no amounts for materials. We cannot rank companies by copper use.
- Government sales include civil work. Health plans are kept apart from defence.
- Iran's effect on fuel cost, or Taiwan's on chips, is our inference. The path says so.
- McLane is counted as Berkshire Hathaway and Accredo as Cigna, as their annual reports say.

## Sources and licences

Newest annual reports, both on Hugging Face:

- `alea-institute/kl3m-data-edgar-10-k`, CC BY 4.0. Used for nearly all companies.
- `jrmiller/sec-10k`, for 32 reports. Its licence field says "other": filings are
  public records, rights in the text stay with the companies, and the labels are CC0. We keep only
  short quotes.

Older annual report text: "Edgar 10-Ks" archives on Zenodo (2023: 13872783, 2024: 13872663) and Zenodo
23638441 (CC BY 4.0) for 32 newer reports. MetricsHour, Zenodo 25561454 (MIT). Sampoq, Zenodo
24731142 (CC BY 4.0). SEC figures from `data.sec.gov`. BEA use table 2017. Member list from
Wikipedia (CC BY-SA 4.0). `www.sec.gov` was not used. `source_url` is where we read the text, and
`accession` is the filing's number.
