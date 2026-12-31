# What others do, and what we take from it

31 December 2026. "Read" means that I opened the page or the released source code. "Known" means general
knowledge that was not checked again for this report. Code was read from the packages on PyPI, not from GitHub. Nobody
measured these systems against ours on the same data, so the table says what a system does, not how well.

## Comparison

yes: it is a main part. part: limited. no: not there. "?" : not found out.

| | Kaibo Intel | GDELT | ACLED | NGEC / POLECAT | Event Registry | OpenBB | Graphiti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| News discovery | through GDELT and 32 feeds | yes | by people | yes | yes | part | no |
| Many languages | 53 in, headlines read in English | yes | yes, by people | English only as described | yes | no | ? |
| Event extraction | headline, rules and small models | automatic codes | people, 3 reviews | models, F1 0.73 to 0.91 for its parts | clusters of articles | no | by a language model |
| Same event, one record | yes | weak | yes | part | yes, across languages | no | part |
| Who is who | companies, countries | part | fixed lists | Wikipedia, 84% | yes | tickers | by a language model |
| Economic modelling | yes | no | no | no | no | data only | no |
| Company exposure | yes | no | no | no | no | data only | no |
| Supply chains | 16% have a name | no | no | no | no | ? | no |
| Evidence shown | yes | links | notes | ? | articles | source | episodes |
| Confidence shown | one word | part | precision codes | ? | ? | no | no |
| Checked on history | partly, news part unproven | ? | yes, by back-coding | yes, on labelled sets | yes, in papers | not its job | not its job |
| Free for us | yes | yes | left out by an earlier decision | code yes | no | yes | needs a language model, so no |

Sources read: [ACLED on coding and review](https://acleddata.com/methodology/how-does-acled-code-and-review-data-ensure-quality),
[NGEC paper](https://arxiv.org/pdf/2304.01331.pdf), [News across languages, the method behind Event
Registry](https://arxiv.org/abs/1512.07046v1). The GDELT column rests on our own checks (`docs/gdelt.md`).

## Open code that we opened

| Package | Version, date | Licence | Python lines | Test files in the package | Judgement |
| --- | --- | --- | --- | --- | --- |
| splink | 5.0.0, Sep 2026 | MIT | 26,689 | 1 | Links records by probability. Fits supplier names in filings |
| dedupe | 3.0.3, Aug 2024 | MIT | 7,260 | 14 | Same job, less active |
| graphiti-core | 1.0.1, Dec 2026 | Apache-2.0 | 83,846 | 132 | 87 files name a language model, so we cannot use it. Its idea of time is good, see below |
| edgartools | 6.8.0, Dec 2026 | MIT | 202,744 | 2 | Reads US filings. It fetches from www.sec.gov, which wants contact details. We use data.sec.gov |
| mordecai3 | 3.5.0, Oct 2026 | MIT | 7,595 | 14 | Finds places in text. Needs a search server. Our headlines name countries, so little to gain now |
| giveme5w1h | 1.0.18, Jun 2021 | Apache-2.0 | 3,777 | 0 | Who, what, where, when. Not kept up |
| openbb-core | 2.0.1, Sep 2026 | Apache-2.0 | 30,828 | 2 | A shell around data providers, no analysis of events |
| gdeltdoc | 2.0.0, Dec 2026 | MIT | 1,549 | 5 | For the GDELT search service, which our network blocks. We read the raw files |

We add none of them today. splink is the one to try when supplier names are matched.

## What we take

1. **Four dates for each link.** Graphiti keeps when a fact began and stopped being true, and when we learned it and
   dropped it. With that an old scorecard can be rebuilt without knowledge from later.
2. **Review by a second person.** ACLED has three rounds. Our labels have one. That limits every number in our tests.
3. **Size of a supplier shock.** After natural disasters in US counties the sales growth of the supplier hit fell by about 5
   points and that of its customers by about 2, and only when the supplier's goods were hard to replace
   ([Barrot and Sauvagnat](https://cepr.org/voxeu/columns/input-specificity-and-propagation-idiosyncratic-shocks-production-networks)).
   That is a ratio of 0.4. We pass on 0.3 and do not ask if the goods can be replaced. The two ratios are not the
   same thing, so this supports the order of size and no more.
4. **Duties.** About 90% of the US duties of 2025 reached the prices that importers pay, between 80% and 100%
   ([Fajgelbaum and Khandelwal](https://www.brookings.edu/wp-content/uploads/2026/03/1_Fajgelbaum-Khandelwal_unembargoed.pdf)).
   This is a check for our assumption that the importer carries the duty.
5. **War and investment.** Firms more exposed to geopolitical risk invest less
   ([Caldara and Iacoviello](https://federalreserve.gov/econres/ifdp/measuring-geopolitical-risk.htm)). Our score knows
   sales and costs, not investment. That channel is missing.

## Not done

IMF, OECD, Comtrade, the World Bank and SEC XBRL are data sources and not engines. What we use of them is in
`docs/exposures.md` and `docs/accounts.md`. No commercial system was tested, because only free data is allowed.
