# Record of changes to the method of the score

Every change of `VERSION` in `scorecard.py` is listed here with what it did to the scores.

## Version 6, 31 December 2026

**What was wrong.** Each subject, such as conflict, had a fixed number of places. On 30 December 635 good events
got none, 272 of them with an English headline. The extra events then showed four misreadings, two of which
also hit old events.

**What changed.** The formula did not.

1. No limit for events with an English headline. The limit stays for events that only have a title of ours.
2. A swap of prisoners is not the end of a war. A foiled attack is not an attack. A vote or a call for something
   is not the thing itself.
3. "Indian seafarer killed" is not an attack on India.
4. A change of duties on American goods reaches those who sell in that country, not those with plants there.
5. A measure on one kind of product, such as cars, counts as local (0.1) and not for the whole country.
   Which products count is our judgement.

**Before and after, same data and same moment.**

| What | Version 5 | Version 6 |
| --- | --- | --- |
| Events read | 229 | 584 |
| Important events that reach the scores (`study/recall/`) | 33 of 73 (45%) | 45 of 73 (62%) |
| Events that move a company | 15 | 32 |
| Scores that moved, by 3 or more | | 54, 9 |
| Largest move | | +6 (Lululemon, 21 to 27) |
| Median score | 33 | 33 |

**Are the new effects right?** Claude read the headlines of the 20 new events that move a company. 17 are right.
Doubtful are one LNG tanker hit off Qatar counted as less gas, an old deal with Vietnam told again, and an EU
statement on the ceasefire of Cambodia and Thailand. Rule 2 was also run over four
sets of labelled headlines. It removed four effects that the labels count: three are swaps of prisoners or
hostages, and one is a real loss ("Simultaneous Houthi Attacks Thwarted" in Yemen). Rules 3 to 5 were not run
over those sets.

**What stays uncertain.** Nobody has shown yet that effects read from news predict profits. The first check is
possible on 30 January 2027. More events also mean more chances to count one matter twice. Storylines limit that.
