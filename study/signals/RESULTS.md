# Buy and sell signals: result of 1 January 2027

**We can not tell which companies will do better next month. We can tell which will move more.**

Plan and rules were written first (`PLAN.md`). 118 months from 2015 to 2024, about 500 members each month, companies
that failed or left included, accounts only from the day after they were filed. After costs of 0.1% for each side.

| Way | Rank correlation | t (needed) | "Buy" that beat the average (all) | Buy less sell per month, after costs |
|---|---|---|---|---|
| A: seven known groups of signs, equal weight | 0.014 | 1.1 (2.4) | 50.1% (49.6%) | -0.07% |
| B: ridge regression | 0.001 | 0.1 (2.4) | 49.3% (49.6%) | -0.28% |
| C: boosted trees | -0.006 | -0.5 (2.4) | 48.6% (49.6%) | -0.38% |
| D: as A, against the own sector, market set aside | 0.010 | 1.0 (2.6) | 50.8% (50.0%) | -0.09% |
| E: B and C together, as D | 0.009 | 0.7 (2.6) | 50.3% (50.0%) | -0.15% |
| Price part of our world events score | -0.025 | -2.1 (2.0) | 47.4% (49.2%) | -0.53% |

- Over three months the picture is the same: no way has t above 1.
- No group of signs passes alone. The best, calm companies against their sector, has t 1.9. It was one of seven.
- The world events part points the wrong way. A likely reason, not tested: prices hold this news long before.
  It stays out of any signal. Duties and news could not be tested, because nobody stored our view of back then.
- The test itself works: a planted signal with rank correlation 0.03 is found with t 8.7 (`control.json`).
- **How much a company moves can be told**: rank correlation 0.22, above 0 in every month. The calmest fifth
  moves 3.4% in a typical month beyond the market's part, the wildest fifth 6.2%. This check came after the
  two rounds and had no rule written before.

2025 and 2026 were **not** opened, because nothing passed the first rule. They stay closed for a later idea.
The labels of way A for 24 December 2026 are written down privately (`trial.py`), to be judged by what happens.

## Is that a surprise?

No. Known signs earned about half as much after the years they were found in (Chen, Lopez-Lira and Zimmermann,
https://arxiv.org/abs/2212.10317). The best model of Gu, Kelly and Xiu explains 0.7% of the monthly differences of
large companies, with 94 signs and data since 1957 (https://www.nber.org/papers/w25398). Libraries such as LightGBM
or Qlib do not change this: trees did worse here than equal weights. What is missing is information that prices do
not hold yet.

## Limits

- Cash flow is known for only 60% of companies in 2014 to 2017, gross profit for 40% to 60%.
- From 2010 to 2012, 2% to 5% of members have no free price. That touches only what B and C learned from.
- Sectors are those of today; for companies that left they are guessed from the SIC code.
- Not tried: short interest and analyst estimates. We hold no free history of them long enough.

    python study/signals/fetch.py FOLDER          # accounts, about 25 minutes
    python study/signals/panel.py FOLDER          # needs FOLDER/snap, the two files of docs/prices.md
    python study/signals/run.py FOLDER [--round2]
