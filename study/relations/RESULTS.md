# Check of the country-pair measure: result

Run on 26 December 2026 with 1,437 GDELT days from January 2021. Plan: `PLAN.md`. Every row: `hits.csv`.
Repeat with `python study/relations/validate.py --data DIR`.

## Answer

**The measure sees most sudden breaks, but it does not find them better than counting articles.**

| | Our strain | Article count |
| --- | --- | --- |
| Turns for the worse found (34) | 22 | 26 |
| Turns for the better found (3) | 0 | 2, without knowing the direction |
| Two-month windows flagged in all 100 pairs | 8% worse, 4% better | 15% |
| Found when both flag 5% of windows | 19 of 34 | 19 of 34 |
| Found when both flag 10% | 24 of 34 | 24 of 34 |
| Found when both flag 2% | 9 of 34 | 12 of 34 |

What strain adds is a direction, and about half as many flags at the threshold of 2.

## Found

Russia-Ukraine and Russia-US (February 2022), China-Taiwan (August 2022), Canada-India (2023 and 2024),
Israel-Lebanon (October 2023), Iran-Pakistan (January 2024), Israel-Iran (April 2024), Colombia-US and
Denmark-US (January 2025), Ukraine-US (February 2025), India-Pakistan (May 2025), Cambodia-Thailand (July
and December 2025), Israel-Qatar (September 2025), Afghanistan-Pakistan (October 2025), China-Japan
(November 2025), Denmark-US (January 2026), Iran-US and Israel-Iran (February 2026), Iran with the UAE and
Saudi Arabia (March 2026, Hormuz).

## Missed

- **US tariffs.** China in April 2025, Canada and Mexico in February 2025, India in August 2025. Brazil in
  July 2025 fell just short of 2. Tariffs are mostly reported as statements and talks, not as conflict.
- **US-China truce of May 2025**, and the two earlier US-China rows of August 2022 and February 2023. The
  pair always has so many stories that no single month stands out.
- **Israel-Iran and Iran-US in June 2025.** GDELT published no files from 14 June to 1 July 2025. June is
  dropped, and July and August are tested in its place. The article count misses them too.
- **Better relations.** Iran-Saudi Arabia and Japan-South Korea in March 2023.
- Germany-Russia (February 2022), Israel-Lebanon (September 2024: the months before were already bad),
  US-Venezuela (January 2026, 1.9).

## Second look, not a test

The share of all stories, without direction, finds 14, 23 and 28 of 34 at 2%, 5% and 10%. Asking for
positive strain as well gives 17, 23 and 28. This was tried after the first result.

## What is behind the current statuses

A reader opened the busiest day or two of each of the 12 pairs with a status other than stable. **Only 4 of
12 fit what the status says** (Singapore-US, China-Singapore, Iran-Saudi Arabia, China-Russia). The other
8 were bad news that names two friendly countries, such as attacks by a third party, an anniversary of
Pearl Harbor, or celebrity news. Only two of the 12 have confidence `medium`, and both fit. That rule was
written after reading them, so it still has to prove itself.

## Limits of this check

The turning points were picked because they are famous, which favours the article count. The windows
overlap, and the turning points are part of the 100 pairs used as background.
