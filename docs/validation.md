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

**Second version of the 2018 to 2019 tests.** The first version used our own product lists. On 26 December 2026 we rebuilt the lists from the official annexes, wrote four new plans to the ledger (entries 18 to 21) and ran them. We had already seen the results of the first version, so these are not blind tests. Only the product lists and rates changed. The questions, companies, periods and rules are the same. The first plans and their results stay in place.

Rule for the slope tests. Supported: p below 0.05 after Holm's correction for all tests with a p-value (5 in the first run, 7 to 8 since), p below 0.05 with exposures exchanged at random inside sectors, and an effect more negative than in every placebo. Rejected: the whole 90% range lies above -0.25. Else inconclusive. Errors are clustered by sub-industry or product heading.

A slope of -1 means that one percent of revenue in estimated cost takes one point off the margin: the company carried it all.

| Test | Sample | Slope (90% range) | Corrected p | Placebo | Status |
| --- | --- | --- | --- | --- | --- |
| Gross margin, fiscal 2017 to 2019, official lists | 244 companies | -2.00 (-2.91 to -1.09) | 0.001 | -1.26 to -3.01: fails | inconclusive |
| the same, our first lists | 244 | -1.74 (-2.57 to -0.91) | 0.002 | -1.17 to -2.69: fails | inconclusive |
| Operating margin, 2017 to 2019, official lists | 275 | -0.36 (-2.13 to +1.42) | 0.74 | +1.70 to -3.36: fails | inconclusive |
| the same, our first lists | 275 | -0.31 (-1.94 to +1.32) | 0.38 | +1.55 to -3.02: fails | inconclusive |
| Gross margin, 2024 to 2025 | 234 | -0.10 (-0.26 to +0.06) | 0.30 | +0.13 to -0.42: fails | inconclusive, nearly rejected |
| Operating margin, 2024 to 2025 | 256 | -0.30 (-0.63 to +0.03) | 0.20 | -0.10 to -1.03: fails | inconclusive |
| Imports from China, 2017 to 2019, official lists | 2,873 products | -2.07 (-2.36 to -1.78) | below 0.001 | Germany +0.03, Japan +0.12, South Korea +0.67 | **supported** |
| the same, our first lists | 2,873 | -1.42 (-1.82 to -1.01) | below 0.001 | Germany -0.15, Japan +0.38, South Korea +0.97 | **supported** |

The rows with our first lists and the 2025 rows show the p-values of the first run. With the four new tests in the family the corrected values are 0.002, 0.74, 0.45 and 0.26. No status changed.

What this says:

- **We have not shown that our cost figure predicts margins.** For 2018 and 2019 the plain test looks strong, but the same companies lost margin just as fast in years without new tariffs. Without the placebo we would have claimed a false success.
- **Our gross cost is not what reaches the accounts.** In 2025 at most about a quarter of it is visible in gross margins.
- **Buyers switch.** A duty that is 25 points higher went with about 40% lower imports from China against the same goods from elsewhere (30% with our first lists). Better lists made the link clearer, which is what we would expect if it is real. Our figures assume no switching.

### Stated costs of 2018 and 2019

| Company | Stated, $m | Ours with official lists, $m (low to high) | Ratio | Ratio with our first lists |
| --- | --- | --- | --- | --- |
| Ford | 1,000 | 465 (279 to 814) | 0.46 | 0.50 |
| General Motors | over 1,000 | 454 (274 to 706) | 0.45 | 0.48 |
| Cummins | 250 | 85 (68 to 142) | 0.34 | 0.38 |
| Caterpillar | 250 to 350 | 164 (137 to 302) | 0.55 | 0.60 |
| 3M | 10 | 14 (8 to 30) | 1.40 | 1.79 |
| Lennox | 10 | 32 (26 to 40) | 3.16 | 3.36 |

Two of six are within double and two inside our range (3M and Caterpillar). The official lists did not close the gap for Ford, General Motors and Cummins. The rule allowed no better than inconclusive with six companies. The figure for 2025 (22 of 30 within double, `docs/impact.md`) is better, but it was not a blind test.

## Weak points

- **The official 2018 lists have eight digits and our trade data has six.** Each six-digit product gets the share of its lines that is on a list. On 2017 trade this gives $41bn, $11bn, $172bn and $110bn for lists 1, 2, 3 and 4A. The notices say $34bn, $16bn, $200bn and $112bn. Our first lists gave $47bn, $10bn, $209bn and $101bn. 70% of the value is in groups where all lines are on one list or none is.
- The scans have a machine-read text layer. List 1 has 818 lines and list 2 has 279, as the notices say. List 3 has 5,744 of 5,745. One line of list 1 was read by eye.
- Exclusions that were granted later to single products are not taken out, so the 2019 duty is somewhat too high.
- The added duty in the 2019 file fell from $66.5bn to $58.6bn with the official lists.
- Look-ahead: industries, US sales and import shares of companies are today's. Input shares are from 2017. Only today's S&P 500 is covered, so companies that failed or left are missing.
- For the 2018 tests we used 2017 trade and accounts filed by 30 June 2018. For 2025: accounts filed by 31 March 2025, but trade of 2024.
- Placebo periods of two years overlap, so they are not five separate checks.
- Stock returns from 2025 on are not used anywhere. `study/PLAN.md` keeps them for one final look, and the program refuses a plan that asks for them.

## Adding a question

Put a file in `hypotheses/` with the fields of the others. Without a `test` it is shown as proposed. With one: `hypotheses register`, then `hypotheses run`. A changed plan is refused until it is registered again, and both versions stay in the ledger. The exposure can be any CSV or JSON with a `ticker` column, such as a what-if result. Outcomes available now: gross margin, operating margin, import value.

## Running the past tests again

```
python study/hypotheses/official_2018.py lists   # lists_2018.csv from the annexes in kgi-data/backtest/official
python study/hypotheses/official_2018.py shocks
python study/hypotheses/official_2018.py check
python study/hypotheses/build_2018.py shocks     # the first version
python study/hypotheses/build_2018.py trade      # US rows of BACI HS17 2017, in kgi-data/backtest/io
python study/hypotheses/build_2018.py check
python -m globalintel.hypotheses accounts --cutoff 2018-06-30 --out ACCOUNTS2018
python -m globalintel.impact run --shocks study/hypotheses/shocks --tables TABLES2017 --accounts ACCOUNTS2018 --out RESULTS2018
python -m globalintel.hypotheses panel           # needs the SEC downloads of globalintel.accounts
python -m globalintel.hypotheses run
```

The engine used was commit `25f69f7`, kept in `kgi-data/backtest/engine-25f69f7`.
