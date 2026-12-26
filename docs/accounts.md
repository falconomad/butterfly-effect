# Company accounts

`src/globalintel/accounts.py` writes one row for each S&P 500 line (503 lines, 500 companies) with
the latest full fiscal year filed by 26 December 2026.

```
uv run python -m globalintel.accounts --members members.csv --out accounts.csv --cache sec_cache
```

The cache keeps SEC downloads. Use a new, empty folder to refresh the figures. About 1,000 requests
at under 4 a second take about five minutes.

## Sources

- **Members**: `datasets/s-and-p-500-companies` on GitHub, `data/constituents.csv`, downloaded
  26 December 2026. It comes from Wikipedia's "List of S&P 500 companies". Licence: CC BY-SA 4.0,
  so credit Wikipedia and share derived tables under the same licence. The file has no date inside.
- **Accounts**: `data.sec.gov` company facts and submissions. Public, no key.

## Rules

- Only facts in 10-K, 20-F and 40-F reports, with a period of 350 to 380 days, are used. This keeps
  52/53-week years and drops quarters. All values in a row have the same year end. If two reports
  give the same year, the later one wins.
- A value is empty if the company did not tag it. Nothing is estimated. A few values are exact sums
  or differences of tagged values, and `tags` shows these with `+` or `-`.
- **Revenue**: a tag can cover only part of revenue (for example contracts but not leases). The tag
  that agrees with operating income plus costs, or gross profit plus cost, is used. Otherwise it is
  `Revenues`, unless another tag is over 5% larger. For banks it is revenue after interest expense.
- **Cost of sales**: the tag that agrees with gross profit is used when there is one. The note says
  when depreciation is left out. It is empty for banks, insurers and health insurers. It is also
  empty for utilities, oil producers and most REITs, whose tag covers only one part, such as fuel.
- **Operating income**: empty for banks and insurers, where the tag is a segment measure. It is
  also empty for the many companies that do not report this line.
- **Net income**: the parent company's share, before preferred dividends. The note says when
  minority interests may be included.

## Known gaps

- Company facts hold no company-specific tags and no segment values. A company that uses its own
  tag, or splits a line into products and services only, has an empty value.
- HONA and VYLR are new spin-offs with no annual report yet, so their rows are empty.
- XOM has a new parent company. Its accounts come from the predecessor's CIK, 34088.
- SKYD (Paramount Skydance) shows 2024: the 2025 merger split that year into two short periods.
- Accounts are as filed. Later sales, purchases and spin-offs are not adjusted.
- CLX shows the year to June 2025. The SEC's company facts lack its 2026 annual report. The note
  says `stale` whenever a filed annual report is missing this way.
- Revenue is empty for APA, LHX, VMRK and CPT: the total is not in the facts, or only a part is.

## Check of 26 December 2026

30 random companies were drawn; 25 could be checked before the free limits of the second sources ran
out. JPM, CTAS, FITB, TYL and WSM were not checked. Of 67 values, 64 agree within 1%.

- The second source was Alpha Vantage for 24 companies, and the press release for VLTO and APTV.
  Alpha Vantage also starts from SEC filings, so it tests tag choice, not the filings.
- APTV operating income differs from Alpha Vantage, but the press release confirms our value.
- GS and NTRS revenue differ by definition: ours is after interest expense, theirs is before.
- YUM operating income is 2,574 million here and 2,530 million there. This is not resolved.
- Operating income was empty here for 8 of the 25 companies, so it could not be compared.
