# Official sources

The list is `FEEDS` in `src/globalintel/sources/feeds.py`. Whether a source works is in `site/health.json`:
last run, last success, newest item, error. All are free and need no key. We store title, link, time and the
short description, never the page.

| Source | Body | Sort | Acts of | Language | Alarm after days without news | Site |
| --- | --- | --- | --- | --- | --- | --- |
| `feed_un_en` | United Nations News | government (reports on others) | many | en | 14 | news.un.org |
| `feed_un_fr` | United Nations News | government (reports on others) | many | fr | 14 | news.un.org |
| `feed_un_es` | United Nations News | government (reports on others) | many | es | 14 | news.un.org |
| `feed_un_ar` | United Nations News | government (reports on others) | many | ar | 14 | news.un.org |
| `feed_un_zh` | United Nations News | government (reports on others) | many | zh | 14 | news.un.org |
| `feed_un_ru` | United Nations News | government (reports on others) | many | ru | 14 | news.un.org |
| `feed_uk_fcdo` | UK Foreign, Commonwealth and Development Office | government | GB | en | 14 | www.gov.uk |
| `feed_uk_treasury` | UK Treasury | government | GB | en | 14 | www.gov.uk |
| `feed_uk_trade` | UK Department for Business and Trade | government | GB | en | 14 | www.gov.uk |
| `feed_uk_energy` | UK Department for Energy Security and Net Zero | government | GB | en | 14 | www.gov.uk |
| `feed_uk_sanctions` | UK Office of Financial Sanctions Implementation | government | GB | en | 14 | www.gov.uk |
| `feed_uk_defence` | UK Ministry of Defence | government | GB | en | 14 | www.gov.uk |
| `feed_eu_council` | Council of the EU | government | EU | en | 14 | www.consilium.europa.eu |
| `feed_eu_commission` | European Commission | government | EU | en | 14 | ec.europa.eu |
| `feed_fed` | US Federal Reserve | government | US | en | 14 | www.federalreserve.gov |
| `feed_ecb` | European Central Bank | government | EU | en | 14 | www.ecb.europa.eu |
| `feed_boe` | Bank of England | central bank | GB | en | 14 | www.bankofengland.co.uk |
| `feed_boj` | Bank of Japan | central bank | JP | en | 14 | www.boj.or.jp |
| `feed_boc` | Bank of Canada | central bank | CA | en | 45 | www.bankofcanada.ca |
| `feed_rba` | Reserve Bank of Australia | central bank | AU | en | 45 | www.rba.gov.au |
| `feed_riksbank` | Sveriges Riksbank | central bank | SE | en | 45 | www.riksbank.se |
| `feed_rbi` | Reserve Bank of India | central bank | IN | en | 14 | rbi.org.in |
| `feed_wto` | World Trade Organization | trade | many | en | 30 | www.wto.org |
| `feed_ustr` | US Trade Representative | trade | US | en | 30 | ustr.gov |
| `feed_eu_trade` | European Commission, trade | trade | EU | en | 14 | policy.trade.ec.europa.eu |
| `feed_uk_remedies` | UK Trade Remedies Authority | trade | GB | en | 45 | www.gov.uk |
| `feed_uk_exports` | UK Export Control Joint Unit | trade | GB | en | 45 | www.gov.uk |
| `feed_ca_affairs` | Global Affairs Canada | trade | CA | en | 14 | api.io.canada.ca |
| `feed_us_ftc` | US Federal Trade Commission | regulator | US | en | 14 | www.ftc.gov |
| `feed_us_bea` | US Bureau of Economic Analysis | statistics | US | en | 30 | apps.bea.gov |
| `feed_us_census` | US Census Bureau | statistics | US | en | 14 | www.census.gov |
| `feed_gdacs` | GDACS disaster alerts | disaster | many | en | 60 | www.gdacs.org |

Besides these: the Federal Register (four agencies), the White House, OFAC and the US screening list
(`docs/news.md`), and GDELT for the press (`docs/gdelt.md`).

## What the feeds from `feed_boe` on added

Measured on 31 December 2026 on the 14 days before 30 December, 12:30 UTC. Each feed was read once, so a feed
that holds only its last ten items could add less than it will over time.

| What | Before | After |
| --- | --- | --- |
| Events shown | 584 | 606 |
| Events with an official document | 35 | 64 |
| Of these, events that no other source had | | 20 |
| Of these, press reports now confirmed | | 10 |
| Scores that moved | | 0 |

So they add proof and a few decisions the press passed over. They do not change a score yet, mainly because
the reader looks for war, disasters and measures that involve the United States. After this count three
kinds of titles were also filtered out (research papers, data sets, reviews), so the numbers are now a little lower.

## Tried and left out

| Source | Why |
| --- | --- |
| US Justice, US Defense, FDA, UK merger cases, Finance Canada, EIA articles | Mostly single cases, staff news or background |
| ReliefWeb, UK travel advice | No clear event in the title |
| Bills sent to the US president | The feed gives no dates |
| BIS | Speeches and rules for banks, no decisions on trade or rates |
| Swiss National Bank | The feed we tried gave no entries |
| IMF, OECD, IEA, OPEC, US State Department, METI | They refuse programs, and we respect that |
| US Treasury feed, MARAD, WHO, Eurostat, EIA press, USGS week | Gone, old or empty |
