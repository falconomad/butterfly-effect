# How the engine reads a headline

`src/globalintel/reader/` turns a headline into frames: what happened, who did it, to whom, where,
and whether it is real yet. No AI service and no language model is used. Everything runs locally.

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
| firms.csv | company names | our own company list |
| lower.txt | words seen in lower case | counted in our own news collection |
| second.npz | weights of the confidence model | `study/reader/train.py` |

The idea of verb patterns with an actor and a target comes from PETRARCH2, PLOVER and NGEC. None of
their dictionaries was copied. spaCy and `en_core_web_sm` have the MIT licence.

## Results

"Act" means that the kind, real or not real, and the place or target are all right.

| | Unseen: 140 own headlines, first run | The same 140, after fixes | 381 development headlines |
| --- | --- | --- | --- |
| kind | 0.74 | 0.80 | 0.84 |
| state | 0.69 | 0.74 | 0.74 |
| real or not | 0.78 | 0.83 | 0.85 |
| actor | 0.83 | 0.84 | 0.84 |
| target | 0.81 | 0.84 | 0.86 |
| place | 0.88 | 0.91 | 0.87 |
| **act** | **0.59** | 0.71 | 0.73 |
| news that matters: found | 0.77 | 0.94 | 0.87 |
| news that matters: right when flagged | 0.77 | 0.95 | 0.90 |

**Only the first column is a fair test.** The rules were improved by looking at the mistakes in the
other two, so those are too good. Expect a new headline to land between 0.59 and 0.7 on "act". The
140 were labelled before the reader saw them, by the same author as the rules.

The confidence number, cross-validated on all 521 with the same story kept on one side. The rules
themselves had been tuned on these headlines, so these shares are somewhat high too:

| Confidence | below 0.5 | 0.5-0.7 | 0.7-0.8 | 0.8-0.9 | above 0.9 |
| --- | --- | --- | --- | --- | --- |
| Headlines | 82 | 114 | 78 | 122 | 125 |
| Act is right | 0.45 | 0.59 | 0.72 | 0.83 | 0.93 |

Speed: 700 to 900 headlines a second on a shared machine, about 0.2 GB of memory. The same headline
always gives the same result.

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

`study/reader/own_titles.jsonl` and `own_labels.jsonl` hold the 140 headlines.
`study/reader/build_tables.py` builds the city, company and lower-case tables.
