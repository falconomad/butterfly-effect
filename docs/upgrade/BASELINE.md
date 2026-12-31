# Baseline of 30 December 2026

Measured on the data of that day, before any change of the upgrade.

## What comes in

| What | Number |
| --- | --- |
| Documents stored | 167,014 |
| From GDELT | 65,585 |
| Federal Register, White House | 7,203 and 681 |
| Other feeds | 16, with 15 to 58 documents each |
| Official documents in the 19 days that events are built from | 61, against 56,247 from the news |
| Languages | 53 |

## From documents to events

| What | Number |
| --- | --- |
| Events found | 13,230 |
| Only one source | 10,993 |
| Not important enough | 1,204 |
| Good, but over the limit of its subject | 635 |
| Much like another one | 90 |
| Noise or local | 78 |
| Read by the scores | 229 |

The limit was the largest loss of good events. It cut an attack on tankers off Iraq with 65 sources.

## Which world events we miss

Of 73 events that matter, 88% are in our documents and only 45% reach the scores (`study/recall/`).

## Scores

| What | Number |
| --- | --- |
| Companies | 503 |
| Median | 33 |
| Above 50 and below 50 | 26 and 468 |
| Confidence | 414 low, 89 medium, none high |
| Events that move at least one company | 15 |
| Suppliers known by name | 177 of 1,137 (16%), `docs/graph.md` |
| Effects read from headlines | 77% right, 55% found, `docs/reader.md` |

## Sources tried

- Usable today: Bank of England, Riksbank, Federal Reserve, WTO, European Commission trade, UK trade
  remedies, export control, competition and travel advice, US Defense, Justice, FTC, BEA, Census, EIA,
  Canada finance and foreign affairs, ReliefWeb, significant rules of the Federal Register.
- Usable after a repair of our reader: Bank of Japan, Bank of Canada, Reserve Banks of Australia and India,
  BIS, FDA, GDACS, bills sent to the US president.
- They refuse programs, so we leave them: IMF, OECD, IEA, OPEC, US State Department, Japan's METI.
- Broken or empty: US Treasury feed, MARAD, WHO (old), Eurostat, EIA press.
