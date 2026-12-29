# The model of tone

`permissive-models/multilingual-financial-sentiment-small`, revision `4a7732ae`. Licence Apache-2.0, checked on its
page and in its files. It is mmBERT-small with 140 million parameters and three answers: negative, neutral, positive.
It runs on our own machine with ONNX Runtime. No AI service is called and no token is paid.

It only hears a tone. Which company is meant is decided by fixed rules (`names.py`, `mentions.py`). It does not know
what happened, whether it is true, or what a share will do.

## How right it is

Checked on 302 of our own headlines of December 2026, with tickers from all sectors. One reader, an AI, labelled them
once by hand, before the model was asked. A second reader would disagree on some. 44 were not about the
company, so 258 count. `study/sentiment/labels.csv` has the addresses and labels, `study/sentiment/evaluation.json` all results.

| | Right | Macro F1 |
| --- | --- | --- |
| All 258 | 64% | 0.63 |
| The half that was kept for the end (132) | 67% | 0.67 |

| Tone | Of those it named, right | Of the real ones, found |
| --- | --- | --- |
| Negative | 75% | 59% |
| Neutral | 59% | 75% |
| Positive | 62% | 54% |

It took good for bad or bad for good in 16 of 258. Most errors are news that it calls neutral.

- By language, few examples each: Dutch 90% of 10, French 72% of 18, Japanese 69% of 13, Italian 68% of 19, English 64%
  of 136, German 64% of 25, Spanish 50% of 18, Portuguese 47% of 19.
- By matter: share prices 72%, earnings 71%, rules and courts 57%, world politics 52%. Good and bad news in one
  headline: 7 of 14.
- **Irony was not measured.** There were no clear examples among the 302.
- **It is far too sure of itself.** Where it says 98%, 68% are right. A limit of 90% would drop a quarter of the
  headlines and lift the share that is right only from 67% to 71%. So there is no limit, sureness is no weight, and
  the page says that it is too sure.

What this means: one reading is a hint. The mean of many is steadier, but an error that always goes the same way does
not average out. The model leans to neutral, so real scores are probably somewhat stronger than shown.

## Does the headline belong to the company?

Every headline that counts for a company was checked again on fresh samples, drawn after the rules were written.

| Sample | Drawn from | One of all headlines | One company, then one of its headlines | Together |
| --- | --- | --- | --- | --- |
| First, 140 | November 2026 | 81% of 70 | 80% of 70 | 81% |
| Second, 140, after better rules | September and October 2026 | 77% of 70 | 89% of 70 | 83% |

So about one in six headlines that count should not. Most of these are offers, how-tos and platforms (Instagram,
YouTube) and firms that only speak about others. A few rules were added after the second sample, so 83% is from just
before them. Headlines that were wrongly left out were not counted.

## Which size of the model

Measured on the cloud machine of the project: 4 processors, no graphics card, 1,000 real headlines.
`study/sentiment/speed.json` has all figures.

| | FP32 | FP16 | INT8 |
| --- | --- | --- | --- |
| Right (of 258) | 64% | 64% | 59% |
| One headline | 12 ms | 12 ms | 6 ms |
| 100 headlines | 0.6 s | 0.6 s | 0.3 s |
| 1,000 headlines | 4.6 s | 4.9 s | 2.6 s |
| Headlines a second | 216 | 205 | 382 |
| File | 563 MB | 282 MB | 142 MB |
| Most memory of the whole program | 1.1 GB | 0.8 GB | 0.6 GB |
| Start | 2 s | 2 s | 1 s |

FP16 gives the same answers as FP32 and is no faster here, because this processor calculates in 32 bits. It saves memory. INT8 is
fastest, but gives another answer for 19% of the headlines and is right less often (59%). So **FP32** is used. One
copy is in memory, only during the run.

| Work | Time |
| --- | --- |
| A normal day: 192 files, about 4,400 articles, 2,000 texts to read | about 1 minute in all |
| The busiest day so far, 12,088 articles: storing them | 2.5 s |
| Making the page's files | 10 s |
| Everything since 14 September: 20,322 files, 749,000 headlines looked at, 469,000 articles kept | 42 minutes to fetch, 4 to store |
| Reading the tone of its 212,000 different texts | about 16 minutes at full speed |
| Counting 105 days again for all companies | 10 s |

**On a Mac this was not measured.** The program runs there without a change. To try Apple's own chip parts:

    KAIBO_INTEL_TONE_PROVIDER=CoreMLExecutionProvider uv run python study/sentiment/speed.py --home HOME --only-model

ONNX Runtime falls back to the processor for parts that CoreML does not know. FP16 may win there, so
measure it before you choose. The version in the database names the size, so readings of two sizes never mix.

## Other models that were tried

| Model | Right | Remark |
| --- | --- | --- |
| This one | 64% | |
| `Kenpache/finbert-multilingual-v2`, Apache-2.0, 307 million parameters | 66% | The gap is within chance on 258 headlines, and it needs about 6 times the work |
| Mean of both | 67% | Within chance too |
| The engine's own model of meaning, asked for tone | worse | |

## Check it again

    uv run python study/sentiment/evaluate.py HEADLINES.jsonl --files model.onnx model_int8.onnx --out study/sentiment/evaluation.json

Titles belong to their publishers, so the file with titles is not in this repository. Nothing is taught from labels or
marks. If the model is ever taught more, these 302 must stay out of the teaching.
