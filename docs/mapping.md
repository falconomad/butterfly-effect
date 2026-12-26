# S&P 500 companies mapped to US input-output industries

Turns a shock per industry into a number per company. No stock prices were used.

## Files

In `data/` (ignored by git because of the `data/` line in `.gitignore`):

| File | Content |
|---|---|
| `mapping.csv` | 503 tickers, 1,119 rows: `ticker, bea_code, weight, role, basis, reason` |
| `us_sales.csv` | 503 tickers: `ticker, us_share, fiscal_year, basis, source, quote` |

`bea_code` is always a commodity code in the "2017" sheet of BEA's `ImpDet.xlsx`. Weights are shares of company sales in steps of 0.05 and sum to 1. A code can appear twice for one company with different roles.

## Roles

- `producer`: makes the goods in own plants. A producer can also have plants abroad.
- `importer`: mostly buys or makes the finished goods outside the US.
- `reseller`: the codes are the goods sold, not the retail industry.
- `service`: everything else, including contractors.

## What the basis means

| Basis | Companies | Meaning |
|---|---|---|
| filing segment | 361 | the segment or product table of the FY2023-24 10-K was read and guided the weights |
| company description | 115 | from general knowledge of the business; not looked up |
| sub-industry default | 27 | single-activity banks, REITs and brokers |

**Even for "filing segment", the step from a segment to a BEA code is a judgement.** The role is a judgement from general knowledge for every company. Where `reason` says "estimated", the split has no printed source.

## Known weak points

- Companies that changed since the filings were given their present shape by hand: HON, HONA, DD, Q, APTV, KMB, WAT, BDX, SKYD, VYLR, VMRK, FDX, GE, GEV, MMM, SOLV, WDC, SNDK. Their weights are estimates.
- Own plants abroad sit between producer and importer. Doubtful: MU, WDC, STX, SNDK, NXPI, FSLR, INTC, ADI, ON, MCHP, SWKS, APH, TEL, RMD, ALGN, PODD, SWK, GM, F, PM and the drug makers. Drug makers are `producer` except VTRS, although several import much of their medicine.
- PM sells cigarettes made abroad to foreign markets, so a US tariff barely touches its `importer` part. The role does not say where goods are sold; combine it with `us_share`.
- Retailer and distributor product splits (WMT, COST, TGT, AMZN, HD, LOW, GWW, WSM and others) are grouped from broad categories.
- No good code exists for LNG exports (LNG uses natural gas distribution), seed (VYLR uses crop farming), freight forwarding (EXPD) and Berkshire's factories and shops (one catch-all code).
- Casino hotels are in accommodation, 721000, as BEA does.

## US share of sales

288 companies have a value: 131 of 167 main producers, 33 of 43 importers, 23 of 34 resellers and 101 of 259 services. The rest are `not_known`, never zero.

- 283 come from the local 10-K texts. GE comes from a page showing FY2025 filing data (`0000040545-26-000008`).
- MRVL, P, XOM and WSM come from third-party pages, which say they show company data; those filings were not opened.
- Most are FY2023 or FY2024, so they are two to three years old.
- 11 companies whose business changed greatly are `not_known`; `quote` keeps the older figure.
- "Substantially all", "nearly all" or stores only in US states is recorded as 1.0.
- Definitions differ: customer location, selling location (PH, TSN), customer head office (TXN, MU), shipping address (chip makers), or one segment only (CPRT, CHD). RCL and NCLH cover passenger tickets only.
- NEM is 0.4% because its metal is sold to buyers abroad. It says nothing about where it mines.

## Checks

The checker was the same agent that built the file, not an independent person.

| Check | Result |
|---|---|
| Mapping, 40 random (seed 40) | 34 had a local filing; 6 of 34 had an error (18%): BRK.B (role and weights), MGM, SBUX, PSX, SRE, NWSA. The other 6 were not checked: TFC, WSM, BNY, HOOD, TWLO, CRH |
| After those fixes and a read-through of all segment tables (7 more changes: GD, CVS, OKE, SPGI, UHS, AMZN, NWS) | |
| Mapping, 40 new random (seed 41) | 35 had a local filing; no clear error. Not checked: FLEX, HOOD, MRVL, BLK, SNDK |
| US share, 25 random (seed 25) | 25 of 25 agreed with a printed US figure and total in the filing; 0 errors |

The checks compare weights with segment tables. They test the role only where the filing describes its manufacturing. With no errors in 35, the true error rate could still be about 8%.

`www.sec.gov` was not used because it asks for contact details.
