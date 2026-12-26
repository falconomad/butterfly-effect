# Validation: do our numbers come true?

We test economic results first: stated costs, margins, trade. Stock prices come second. Two parts: a ledger for what we say from now on, and tests on past tariffs.

## The ledger

`DATA/ledger.jsonl` only grows. Each line holds the hash of the line before, so an edited, moved or removed line is found (`ledger verify`). Someone who rewrites the whole file can rebuild the chain, so publish the last hash somewhere else now and then.

| Entry | Content |
| --- | --- |
| `freeze` | Low, central and high per stock for one live event; engine commit and changed files; hashes of the event file, results and inputs |
| `plan` | A test plan and its hash, written before the test runs |
| `outcome` | A cost that a company stated, with day and source |
| `score` | Our last numbers from before that day against the outcome. Written once per outcome |
| `accounts` | Published change of gross margin next to the costs we had written down |

- Live means in force, proposed, passed or on hold. The same numbers are not written twice.
- An outcome that was public before our entry is kept, but it does not count as a forecast.
- Costs of several events are added when a company states one total.
- Fewer than 20 checked statements are too few to judge the range (`enough_to_judge`).
- A margin moves for many reasons. We only look at the rank link over many companies, never at one.

First entries: 26 December 2026, 12 events, from commit `25f69f7`. That commit gives the same result files again, byte for byte.

```
python -m globalintel.ledger freeze     # daily
python -m globalintel.ledger score      # daily
python -m globalintel.ledger due        # weekly, and daily in the reporting season; asks data.sec.gov
python -m globalintel.ledger outcome --ticker GM --events section-232-autos-parts,section-301-forced-labor-2026 \
  --low 3e9 --high 4e9 --period FY2027 --public-at 2027-01-28 --basis "gross before mitigation" \
  --publisher "General Motors" --url https://...
python -m globalintel.hypotheses page   # daily, cheap
```

A person must choose the events for `outcome`, because companies rarely say which duties they mean. The first quarter that can be checked is October to December 2026. `due` starts asking for it on 30 January 2027.

## Tests on past tariffs

Plans were written to the ledger before the runs (entries 12 to 17). The first run stopped with a program error after three result files. They were deleted unread and all tests were run again unchanged.

Rule for the slope tests. Supported: p below 0.05 after Holm's correction for 5 tests, p below 0.05 with exposures exchanged at random inside sectors, and an effect more negative than in every placebo. Rejected: the whole 90% range lies above -0.25. Else inconclusive. Errors are clustered by sub-industry or product heading.

A slope of -1 means that one percent of revenue in estimated cost takes one point off the margin: the company carried it all.

| Test | Sample | Slope (90% range) | Corrected p | Placebo | Status |
| --- | --- | --- | --- | --- | --- |
| Gross margin, fiscal 2017 to 2019 | 244 companies | -1.74 (-2.57 to -0.91) | 0.002 | -1.17 to -2.69: fails | inconclusive |
| Operating margin, 2017 to 2019 | 275 | -0.31 (-1.94 to +1.32) | 0.38 | +1.55 to -3.02: fails | inconclusive |
| Gross margin, 2024 to 2025 | 234 | -0.10 (-0.26 to +0.06) | 0.30 | +0.13 to -0.42: fails | inconclusive, nearly rejected |
| Operating margin, 2024 to 2025 | 256 | -0.30 (-0.63 to +0.03) | 0.20 | -0.10 to -1.03: fails | inconclusive |
| Imports from China, 2017 to 2019 | 2,873 products | -1.42 (-1.82 to -1.01) | below 0.001 | Germany -0.15, Japan +0.38, South Korea +0.97 | **supported** |

What this says:

- **We have not shown that our cost figure predicts margins.** For 2018 and 2019 the plain test looks strong, but the same companies lost margin just as fast in years without new tariffs. Without the placebo we would have claimed a false success.
- **Our gross cost is not what reaches the accounts.** In 2025 at most about a quarter of it is visible in gross margins.
- **Buyers switch.** A duty that is 25 points higher went with about 30% lower imports from China against the same goods from elsewhere. Our figures assume no switching.

### Stated costs of 2018 and 2019

| Company | Stated, $m | Ours, $m (low to high) | Ratio |
| --- | --- | --- | --- |
| Ford | 1,000 | 497 (304 to 864) | 0.50 |
| General Motors | over 1,000 | 483 (296 to 746) | 0.48 |
| Cummins | 250 | 94 (75 to 156) | 0.38 |
| Caterpillar | 250 to 350 | 179 (150 to 329) | 0.60 |
| 3M | 10 | 18 (10 to 38) | 1.79 |
| Lennox | 10 | 34 (27 to 42) | 3.36 |

Two of six are within double (Ford is just outside), one inside our range. The rule allowed no better than inconclusive with six companies. The figure for 2025 (22 of 30 within double, `docs/impact.md`) is better, but it was not a blind test.

## Weak points

- **The 2018 product lists are ours, not official.** The Federal Register's text pages ask for a human check and govinfo.gov is blocked here. Rates and dates of the China duties come from the Federal Register's records. The codes are our approximation by heading. On 2017 trade they cover $47bn, $10bn, $209bn and $101bn for lists 1, 2, 3 and 4A. The commonly quoted totals are $34bn, $16bn, $200bn and $112bn. The metal codes, rates and exempt countries are from general knowledge.
- Look-ahead: industries, US sales and import shares of companies are today's. Input shares are from 2017. Only today's S&P 500 is covered, so companies that failed or left are missing.
- For the 2018 tests we used 2017 trade and accounts filed by 30 June 2018. For 2025: accounts filed by 31 March 2025, but trade of 2024.
- Placebo periods of two years overlap, so they are not five separate checks.
- Stock returns from 2025 on are not used anywhere. `study/PLAN.md` keeps them for one final look, and the program refuses a plan that asks for them.

## Adding a question

Put a file in `hypotheses/` with the fields of the others. Without a `test` it is shown as proposed. With one: `hypotheses register`, then `hypotheses run`. A changed plan is refused until it is registered again, and both versions stay in the ledger. The exposure can be any CSV or JSON with a `ticker` column, such as a what-if result. Outcomes available now: gross margin, operating margin, import value.

## Running the past tests again

```
python study/hypotheses/build_2018.py shocks
python study/hypotheses/build_2018.py trade      # US rows of BACI HS17 2017, in kgi-data/backtest/io
python study/hypotheses/build_2018.py check
python -m globalintel.hypotheses accounts --cutoff 2018-06-30 --out ACCOUNTS2018
python -m globalintel.impact run --shocks study/hypotheses/shocks --tables TABLES2017 --accounts ACCOUNTS2018 --out RESULTS2018
python -m globalintel.hypotheses panel           # needs the SEC downloads of globalintel.accounts
python -m globalintel.hypotheses run
```

The engine used was commit `25f69f7`, kept in `kgi-data/backtest/engine-25f69f7`.
