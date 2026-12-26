# China exposure of S&P 500 companies, from their 10-K filings

Share of revenue that each company itself attributes to China, one row per company and 10-K accepted from 2015-01-01 to 2024-12-31. No stock returns were used or looked at.

## Read this before using it

- Only about 9% to 15% of members have a figure in any year. They are mostly large technology, industrial, health and consumer companies.
- `not_disclosed` does not mean no exposure. It means the 10-K gives no China revenue figure.
- To stay point-in-time, use a row only after its `accepted_at`.
- Some companies change how they attribute sales (shipping address or customer head office), so a jump may be a change of method. Known cases: SWKS FY2018, MU FY2019, TXN FY2023, AMD, NVDA.

## Files

In `/home/user/kgi-data/exposures/` (outside the repository):

| File | Content |
|---|---|
| `exposures.parquet` | 6,113 original filings |
| `exposures_amendments.parquet` | 334 amendments with their own dates, never mixed in |
| `coverage.csv` | the table below |
| `universe.csv`, `universe_gaps.csv` | members and SEC company numbers; the gaps file is empty |
| `docs/` | the filings that were read |

### `class`

| Value | Rows | Meaning |
|---|---|---|
| `measured` | 683 | `china_share` is filled (108 filers) |
| `not_disclosed` | 5,007 | the filing was read and has no China revenue figure |
| `not_extracted` | 182 | the filing seems to give one, but it could not be converted safely; see `quote` |
| `not_checked` | 241 | the filing or its financial statements were not available; see `reason` |

Only `measured` rows have a share. The rest are empty, never zero.

### Other columns

- `scope`: `china`, `greater_china`, `china_incl_hk`, `asia_pacific_only`, `not_disclosed`; empty for `not_checked` and for some `not_extracted` rows. `asia_pacific_only` never has a share.
- `china_label`: the company's own wording.
- `china_revenue`, `total_revenue`: US dollars. Both are empty when the company gives only a percentage, which is usually rounded to a whole number.
- `agreement`: `confirmed` (tag and printed table agree), `single` (one source), `conflict`.
- `method`, `quote`, `reason`: how the row was decided.
- `in_index`: whether the company was a member when the filing was accepted.

## Method

1. Members at any time in 2016-2024, including those that left, matched to SEC company numbers. Reused tickers and successor companies (Fox, Exxon, L3 and others) are fixed by hand in `CIKS` and `REPLACED` in the code.
2. Filing list and acceptance times (UTC) from `data.sec.gov`.
3. Filing text from the "Edgar 10-Ks" yearly archives on Zenodo, checksums verified. `www.sec.gov` refused automated access unless contact details were given, so that route was stopped and none were given.
4. The China figure comes from data tags in the filing, then from printed tables whose total equals the company's reported revenue, then from percentage tables or sentences that state the year and the base. Anything less certain becomes `not_extracted`.

## Coverage

Members on 1 July of each year, using the latest original 10-K accepted by then and no more than 460 days old. Percent of members.

| Year | Measured | Not disclosed | Not extracted | Not checked | No filing |
|---|---|---|---|---|---|
| 2016 | 8.6 | 82.3 | 3.2 | 5.8 | 0.0 |
| 2017 | 9.8 | 80.8 | 3.2 | 6.0 | 0.2 |
| 2018 | 11.0 | 81.4 | 3.4 | 4.0 | 0.2 |
| 2019 | 12.2 | 79.4 | 3.6 | 4.0 | 0.8 |
| 2020 | 13.6 | 79.2 | 4.2 | 2.4 | 0.6 |
| 2021 | 14.6 | 79.4 | 3.2 | 2.2 | 0.6 |
| 2022 | 13.8 | 80.6 | 2.6 | 2.6 | 0.4 |
| 2023 | 13.6 | 80.6 | 3.2 | 2.6 | 0.0 |
| 2024 | 14.6 | 80.0 | 2.8 | 2.2 | 0.4 |

## Verification

Each sample is 40 random rows with a share and 20 `not_disclosed` rows, compared with the filing text.

| Sample | Result |
|---|---|
| First (seed 101) | 58 of 60. All numbers were right; two scope labels (OGN 2021 and 2022) were wrong. The cause was fixed. |
| Second (seed 202), the final figure | 60 of 60: 40 of 40 shares, 20 of 20 `not_disclosed` |

The second sample is in `exposure_sample.csv`, with the passage from each filing.

- With 60 rows and no errors, the true match rate could still be as low as about 95%.
- After the second sample was first read, a rule for spotting missing financial statements was relaxed and the data rebuilt. The 40 share rows did not change. The 20 `not_disclosed` rows were drawn again and read again.
- The reader was the same agent that wrote the extractor, not an independent person.
- The text read was the archive copy. The `evidence_url` links to `www.sec.gov` were not opened.
- The sample does not test `not_extracted` or `not_checked` rows.

## Known defects

- **China figures not converted.** `not_extracted` includes F, GM, GT, WMT, PPG, YUM, TIF, ECL, NFX, PG from 2019, SBUX before FY2019 and EL from FY2022. This is the largest gap for a study of China exposure.
- **69 filings are missing from the archive.** 46 were accepted in October to December 2024, because the archive ends in September 2024. The others include BA FY2018, MAR FY2019, NCLH FY2019 and ALB FY2016.
- **172 filings keep their financial statements in a separate exhibit** that the archive lacks (IBM, IP, CLX, USB, WFC, BK, UTX, PFE and others).
- **First Republic and Signature Bank** file with the FDIC, not the SEC, so they have no rows.
- **Macau is not counted as China.** LVS, WYNN and MGM therefore show no share although they are heavily exposed.
- **LULU FY2022** uses "People's Republic of China", which includes Hong Kong, Taiwan and Macau, but the filing does not say so there. Its scope is too narrow.
- **HWM** tagged its UK figure as China in some filings. The printed table is used instead.
- **Tyco (TYC)** is missing from the membership list for January to September 2016.
- **CRM FY2020** has an SEC acceptance time of 2022-02-24 although it was filed on 2021-03-17. The SEC time is kept.
- Joint filers share 26 filings, so a filing can appear under two company numbers.

## Import dependence: left out

A yes/no measure from the text was tried. About 34 of 40 "yes" quotes were right (85%), and "no" was not reliable because many companies simply do not mention imports. It is not in the data.

## Rebuild

```
uv run python -m globalintel.exposures all
uv run python -m globalintel.exposures sample --seed 202
uv run pytest -q tests/test_exposures.py
```

The membership lists are read from `/home/user/falconomad/kaibot/src/kaibot/ingest/sp500`; use `--lists` if they move. The first command downloads several gigabytes and removes the archives after use. Requests to the SEC stay under 5 per second.
