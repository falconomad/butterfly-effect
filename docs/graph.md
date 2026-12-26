# Company graph

Who supplies whom, where plants are, which raw materials a company needs, and where it sells.
Every link has an exact quote, a source and a date. **Most quotes on suppliers, plants and
materials are from annual reports for 2023.** Look at `as_of` before you use a link.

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

`share` is the part of the company's sales. For rents it is the part of rent. For Bristol-Myers
Squibb it is the part of US gross revenue. Empty means not given.
`named_again` is the date of a newer filing where the Sampoq list has the same name. It comes from
an automatic reader and we did not check it. `checked_as_of` is a second source on the web.

## How links were made

1. Text of the latest annual report that free archives have, for 492 of 503 lines.
2. Rules proposed 1,926 sentences: 861 on partners, 473 on materials, 592 on plants.
3. One reader (Claude) read each one and accepted or refused it. Verdicts: `study/graph/*_accepts.txt`
   and `commodity_verdicts.txt`. Sentences: `candidates.csv.gz`. Rules: `study/graph/mining/`.
4. `python -m globalintel.graph_links` finds the words again in the filing. A quote that is not
   there letter for letter is refused. ` … ` joins parts of one table or list.
5. Sales by country come from a table of the companies' own tagged figures (MetricsHour).
   China is filled from `docs/exposures.md` where that table has none.
6. 34 important current links were looked up on the web (`data/link_checks.csv`). A tool that
   returns short quotes read those pages, so our code could not check the wording.

`python -m globalintel.graph_facts` writes segments, US share, assets by country, spending on
plant, stocks of goods, floating-rate sentences and energy use by industry. The floating-rate
sentence was picked by a rule and not read. Energy use is what the industry bought per dollar of
output in 2017 (BEA). Crude oil that a refinery processes is included.

## Coverage

2,405 links. 375 of 503 lines have at least one. Of the 128 without any, 54 are financial companies.

| Kind | Links | Companies |
| --- | --- | --- |
| Customer | 285 | 119 |
| Supplier | 184 | 79 |
| Contract manufacturer | 46 | 19 |
| Plant or manufacturing country | 756 | 152 |
| Uses a commodity | 715 | 208 |
| Makes a commodity | 38 | 24 |
| Sales in a country outside the US | 381 | 157 |

By date of the evidence: 1,557 links are for 2023, 208 for 2024, 460 for 2025 and 180 for 2026.
Companies with a figure: US share 341, segments 258, assets by country 196, floating-rate sentence
168, spending on plant 425, stocks of goods 298.

## Quality

- **Quotes**: 1,998 of 1,998 links from filings have their quote in the filing text.
- **Precision**: random sample of 80 of these, read again (`study/graph/precision_sample.csv`).
  All 80 state a link (95% range 95% to 100%). In 72 the kind is exact (90%, range 82% to 95%). The
  other 8 are loose, for example "plants and offices" counted as a plant. The same reader made and
  checked the links, so an outside reader could find more.
- **Sales by country**: of 331 figures where we hold the filing of the same year, 275 are printed
  next to the country name and 305 somewhere in the text. The other 26 were not looked into.
- **Completeness is low.** Sampoq lists 1,137 partner names for members, mostly from 2026 filings.
  142 of them (12%) are in our graph. That list has errors and small names, so it is only a rough guide.

## Limits

- No text for BLK, FDXF, GEV, HONA, Q, RDDT, SKYD, SN, SOLV, SW and VYLR.
- Companies must name a customer only above 10% of sales, and often write "Customer A". A missing
  link is not proof that there is none.
- Filings give no amounts for materials. We cannot rank companies by copper use.
- Government sales are for 2023 and include civil work. Health plans are kept apart from defence.
- Iran's effect on fuel cost, or Taiwan's on chips, is our inference. The path says so.
- A US share from the newer table can use another definition than before, such as the seat of the
  customer. `us_share_in_cost_model` is the older value that the cost model uses.
- McLane is counted as Berkshire Hathaway and Accredo as Cigna, as their annual reports say.

## Sources and licences

Annual report text: "Edgar 10-Ks" archives on Zenodo (2023: 13872783, 2024: 13872663) and Zenodo
23638441 (CC BY 4.0) for 32 newer reports. MetricsHour, Zenodo 25561454 (MIT). Sampoq, Zenodo
24731142 (CC BY 4.0). SEC figures from `data.sec.gov`. BEA use table 2017. Member list from
Wikipedia (CC BY-SA 4.0). `www.sec.gov` was not used. `source_url` is where we read the text, and
`accession` is the filing's number.
