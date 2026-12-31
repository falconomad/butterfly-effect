# Record of changes to the method of the score

Every change of `VERSION` in `scorecard.py` is listed here with what it did to the scores.

## Version 9, 31 December 2026

**What was wrong.** The law on forced organ harvesting in China was read as a sanction on all trade with China. It
cut 89 scores, Monolithic Power by 10 points. The law is aimed at persons.

**What changed.** Sanctions over human rights, persecution or torture have the size of sanctions on persons and single
firms (a tenth). Bans over forced labour do not: they stop goods. The formula did not change.

**Before and after, same data and moment (31 December, 12:40 UTC).** 89 of 503 scores moved, by 10 points at most.

**What stays uncertain.** A tenth is a judgement. Other laws aimed at persons may use words that are not listed.

## Version 8, 31 December 2026

**What was wrong.** A replay of known events (`study/replay`) showed limits on exports that reached no company,
such as Indonesia's ban on palm oil in 2022 and India's on wheat. The word rules did not know "export curbs",
"prohibits" or "Centre bans". "Palm oil exports" also counted as crude oil. And one story about an attack on
"EU" ships could stop the whole step, so that no scores were made.

**What changed.** The formula did not.

1. A limit on exports of a named good by another country hurts those who use the good and helps those who
   make it, like any shortage, at the size of local news unless all exports are banned. What the US itself does not sell
   abroad is left out: it is not scarce at home.
2. For such limits a third of the headlines must name the good, not half.
3. Palm, edible and other cooking oils are no crude oil.
4. A place without a map entry is skipped.

**Before and after, same data and moment (31 December, 01:00 UTC).** No score moved, because no such limit is in
the news now. In the replay palm oil, wheat and rare earths now reach 9 or 10 companies each. Gallium still does not,
since the headlines call it "chipmaking metals" in too many ways.

**What stays uncertain.** The size: the general 2% for news. How much of a good a company needs is mostly not stated.

Not part of the score: the stage of a measure is now also given in technology and energy news, and "announces tariffs"
is read as announced. On events that were not used for the change: 13 of 22 right instead of 8.

## Version 7, 31 December 2026

**What was wrong.** Two things.

1. Technology was no subject of the engine. A headline was kept only if it spoke of war, trade, energy, money,
   politics or rules. In a sample of 192 files from 15 to 30 December 8,287 English headlines name a technology
   firm or thing, and 766 were kept. Of the 606 events on the site 17 were about technology.
2. The size of news about coups, embargoes and trade agreements was the general guess of 2%.

**What changed.** The formula did not.

1. A category `technology` (`event_rules.py`): a firm or a thing, together with a rule, a court case, a large sum, a
   factory, a shortage or a cyber attack. Share prices, products and advice stay out.
2. `named.py`: a fine or settlement of one company counts when several headlines state the same amount in dollars.
   It is a one-off cost, so a fifth of it counts per year. The five years are our choice. A hack, a ban, a lawsuit
   or an investigation shows only a direction and never counts.
3. A cyber attack counts at a place only if it hits a shared network such as a power grid, and then as local (0.1).
   Before, the hack of one firm in China counted against every company that sells there.
4. Coup and full embargo weigh as much as a war, a trade agreement half of the general size
   (`docs/event-sizes.md`).

**Before and after, same data and same moment (31 December, 01:00 UTC).**

| What | Before | Now |
| --- | --- | --- |
| Events on the site | 606 | 778 |
| Of these on technology | 17 | 233 |
| Scores moved by the new sizes (4) | | 9, by 2 at most |
| Scores moved by stated fines (2) | | none by a full point. Google's $1 billion is 0.05% of sales a year |
| Companies with a direction from company news | | 7 |

**Are they right?** Claude read 100 picked headlines that were not used to write the rules, once: about 84 are real
technology events. The rest is mostly comment and local news. An event also needs three independent sources, so
fewer of those reach the site. Company news was read in full on the same sample: about 9 of 10 are right.

**What stays uncertain.** Most technology news moves no score, because no free source gives the size of a hack, a
ban or a new law for one company. We say so instead of guessing. Laws on chips are counted as measures, with
figures, once they are in force.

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
