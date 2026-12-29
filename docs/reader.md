# How the engine reads a headline

`src/globalintel/reader/` turns a headline into frames: what happened, who did it, to whom, where,
and whether it is real yet. No AI service is used and nothing writes text. Everything runs locally.

```python
from globalintel.reader.parse import Reader

reader = Reader()                       # loads once, under a second
frames = reader.read(["Iranian drones hit tanker in Strait of Hormuz"])[0]
frames[0]                               # the main event; others in the headline follow
```

The fields are described in `src/globalintel/reader/frame.py`. Install with `uv sync`, or
`--extra reader` without the development tools (about 120 MB more). The API image leaves it out.

## Steps

1. **Clean** (`sentence.py`). Takes off outlet names and labels such as "BREAKING:". Puts Title Case
   back into normal case, because a grammar model reads headlines in capitals badly.
2. **Names.** Finds countries, leaders, ministries, armed groups, cities, sea routes and companies.
3. **Grammar.** The small English model of spaCy marks each word as noun, verb and so on. Our own
   code repairs its usual headline mistakes ("US strikes" is a verb or a noun, depending on the rest).
4. **Clauses** (`parse.py`). Splits the headline into clauses with a subject, a verb, an object and
   phrases such as "on Iran" or "in Yemen".
5. **Senses.** A word is an event only with fitting partners. "Strike" with an army is an attack,
   with workers it is unrest, "strikes a deal" is neither.
6. **State.** Follows the words around the event: "will", "could", "threatens", "denies", "delays",
   "lifts". They work on each other, so "won't sign but will let it become law" is decided.
7. **Sides.** Who acts and who is hit, by rules for each kind. A country that only says something
   ("Kuwait says") is not taken as the actor.
8. **Confidence** (`second.py`). A small linear model that knows only words, plus signs from the
   reading, gives a number from 0 to 1. It never changes the reading: when we let it, the results
   on unseen headlines did not get better.

## Word tables (`data/reader/`)

| File | What | Source |
| --- | --- | --- |
| senses.csv, operators.csv, classes.csv, sites.csv, names.csv | event words, state words, word classes, sites, leaders and groups | written for this project |
| cities.csv | cities and their country | GeoNames, CC BY 4.0, through the `geonamescache` package |
| towns.csv | 73,000 smaller towns and provinces, taken only after "in", "near" and the like | GeoNames and Natural Earth, `study/reader/make_towns.py` |
| firms.csv | company names | our own company list |
| lower.txt | words seen in lower case | counted in our own news collection |
| effects.npz, effects_meaning.npz | weights of the second check, without and with the model of meaning | `study/reader/train_effects.py` |
| second.npz | weights of the confidence model | `study/reader/train.py` |

The idea of verb patterns with an actor and a target comes from PETRARCH2, PLOVER and NGEC. None of
their dictionaries was copied. spaCy and `en_core_web_sm` have the MIT licence.

## From headlines to a story (`effects.py`, `readings.py`)

9. **Second check.** The most common fault of the rules is a word that is only mentioned in passing:
   "Goldfish found in Hurricane pond" is no disaster. For each country in a headline and each effect that a
   word can carry (force, disaster, truce, trade made harder, trade made easier), a linear model gives a
   sureness from 0 to 1. It learned from 1,721 labelled headlines (`study/reader/train_effects.py`).
   One of its signs is an answer from `meaning.py`: does "There was an attack, fighting or violent unrest in
   Iran" follow from the headline? A small open model says how well (DeBERTa v3 base, zero-shot version of
   Moritz Laurer, MIT licence). It compares two sentences and does nothing else. Its answer never decides
   alone: alone it is much worse than the rules.
10. **Vote.** The mean sureness over all English headlines of the story decides, or that over its newest half
    if it is higher, because stories turn. The same text counts once. Up
    to 0.3 an effect does not count, from 0.6 it counts in full, and it grows in between. One more headline
    changes little.
11. **Judgement on top.** A deal that is only extended changes nothing. A peaceful march breaks nothing. A good
    counts as lost only if at least half of the headlines say that it is done.
12. A measure is called reversed only if the reader agrees that the headline tells of a lift or a refusal.

## Results

The question that matters for a score: does the news have this effect on this country? "Right" is the part of
the stated effects that are true, "finds" the part of the true effects that are stated. No headline of the two
test sets was used to write rules or to fit weights.

| | 400 headlines of December 2026: right | finds | 400 headlines of 2021 to 2026: right | finds |
| --- | --- | --- | --- | --- |
| Word rules, until 28 December 2026 | 0.31 | 0.23 | 0.50 | 0.25 |
| Reader, rules only | 0.73 | 0.66 | 0.50 | 0.42 |
| Reader and second check, sureness over 0.4 | 0.74 | 0.63 | 0.75 | 0.42 |
| The same, vote of the story, level 0.45 (369 stories) | 0.77 | 0.56 | | |

Later on 28 December the reader learned towns, provinces and several misread words (an earthquake that
"strikes" was an attack, sanctions that "hit" were too). On the two test sets nothing changed beyond
chance: 0.72 right and 0.65 found for 2026, 0.76 and 0.45 for the older ones. They hold only 102
effects, too few to see it. On 9,000 other headlines 80 effects of about 900 changed. By our own look
at them, about two thirds of the 46 new ones are right, and most of the 34 that went away were wrong.

With the model of meaning, measured the same day on the same two sets, 102 effects together:

| Sureness over | Without: right | finds | With: right | finds |
| --- | --- | --- | --- | --- |
| 0.3 | 0.68 | 0.58 | 0.72 | 0.64 |
| 0.5 | 0.71 | 0.50 | 0.77 | 0.55 |

The gain in average precision is 0.05, with 95% of the redrawn samples between 0.02 and 0.09. It was
chosen among five models on the training headlines only. A smaller one (DeBERTa v3 small) gained half as
much, and teaching that one with our own headlines gave nothing more. The model is made once with
`study/reader/export_meaning.py` and lies in the folder `KAIBO_INTEL_MEANING`. Without it the engine takes the
weights `effects.npz` and works as before. It answers about 33 questions a second on four processors, some
two minutes for each run. The texts of articles are read without it, because they are too many.

Tried and left out: teaching with whole stories of unlabelled headlines (no gain), and decision trees
in place of the linear model (a gain within chance, none on older news).

There are 62 true effects in the first set and 40 in the second, so each number can be off by about 0.1. The
form of the vote was looked at on both the development and the first test set, the check itself was not.

Sureness means what it says. In a cross-validation, effects told with 0.8 or more were true in 85% of the
cases, with 0.4 to 0.6 in 51%, with less than 0.2 in 7%.

Reading everything in a headline right (kind, real or not, and the place or target) is much harder: 0.48 and
0.45 on the two test sets. Two careful readers agree in 0.89. On the 381 headlines that we developed with it
was 0.73. So the rules were fitted to those, and that number must not be quoted as the quality.

The labels were made with the help of an AI, once, to teach and to test. The engine itself calls none. Speed:
about 800 headlines a second on one processor.

## Limits

- **Comment or news.** "Why tariffs hurt everyone" can still be read as a tariff.
- **New or old.** A headline that looks back on an attack often reads like a new one.
- **Planned or decided.** One chamber's vote, a draft and a law are hard to tell apart.
- **Two events in one headline.** Both are given, but the wrong one can come first.
- **Close kinds.** Politics, diplomacy, policy and central bank run into each other.
- **Figures of speech** and local names that are not in the tables.

Several outlets write about an event that matters. Joining their frames is safer than trusting one.

## Measure and train again

```
uv run python study/reader/evaluate.py --titles T.jsonl --labels L.jsonl --wrong
uv run python study/reader/train.py --titles T.jsonl --labels L.jsonl --db DATA/live/engine.db --save
```

`train_effects.py` fits the second check, and measures it with `--test`. The larger label files are not in this
repository. `study/reader/own_titles.jsonl` and `own_labels.jsonl` hold the 140 headlines.
`study/reader/build_tables.py` builds the city, company and lower-case tables.
