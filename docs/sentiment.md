# Market sentiment

How news headlines about each S&P 500 company are worded: negative, neutral or positive. It is a module of its
own. It is not part of the Kaibo Intel score, it is no price forecast, and nothing trades on it.

- What was reused and why it is apart: `docs/sentiment-architecture.md`
- The model, how right it is and how fast: `docs/sentiment-model.md`

## Run it

    scripts/sentiment.sh HOME SHARED

`HOME` is its folder, for example `/home/user/kgi-data/sentiment`. `SHARED` is where the database is saved. Leave
it out on a machine that keeps its disk. `scripts/daily.sh` starts this script before the engine's run.

Once, on a new machine:

    uv sync --extra reader --extra api
    uv run --with onnx python study/sentiment/prepare_model.py /home/user/kgi-data/models/tone
    uv run python -m globalintel.sentiment backfill --days 100     # older news, can be stopped and started again
    uv run python -m globalintel.sentiment tone
    uv run python -m globalintel.sentiment snapshots --days 100

Single parts: `python -m globalintel.sentiment --help`. `--home` comes before the name of the part.
Exit codes: 0 done, 1 something failed, 3 another run is going on.

## What a run does

| Part | What it does | If it fails |
| --- | --- | --- |
| collect | Reads the news files of the last 3 days that it does not have yet. GDELT often adds them late | A file that is missing is asked for again for a day. The other parts go on with what is there |
| model | Loads the model | New headlines wait. The old readings are used |
| tone | Reads each new text once, newest first, saved every 512 texts | What was read stays |
| snapshots | Counts the finished days, and the last 5 again | The page's files are still made |
| site | Writes `HOME/out/` as a whole, then puts it in place | The old files stay |
| health | Writes `HOME/health.json` | |

A stopped run goes on where it was. Two runs at once are refused.

## What the figures mean

| Figure | How |
| --- | --- |
| Tone of a text | The chance of positive less the chance of negative, from the model |
| Score | The mean over 7 days, or 28 if there are fewer than 5 texts in 7. A publisher has one voice per company and day. Copies of a text count once |
| Error | The standard error of the score. For few texts the spread is pulled to the usual one |
| Change | The score less the score 1, 7, 30 or 90 days before, over the same window |
| Speed | The change in 7 days, divided by its own error. From 2 it is called fast |
| Level | 5 texts: low, 20: medium, 60: high. It says how much was read, not how right it is |
| All companies | The mean of all scores over 7 days. Each company counts once |

No score is `null` in the files and the API and a dash on the page. It is never 0.

A headline that names a company and does not count is kept with the reason: `unsure` (several firms in one
statement), `voice` (a bank speaks about others), `rival`, `product`, `platform`, `offer`, `show`, `local`,
`notice`, `holding`, `howto`, `charity`.

## History

Rows are only added. The database refuses changes and deletions. Every reading names the model, its
revision and its size (`...@4a7732ae/fp32`). Every company record names the version of the rules (`names-1`), and
every snapshot the version of the arithmetic (`figures-1`). A late article adds a revision of that day.
Articles that were loaded later from the archive have `backfilled = 1`. Nothing is made up for days without files:
`coverage` says which part of the news files was read, and under half there is no score.

After a change of the name rules: raise `RULES` in `sentiment/__init__.py`, then `assign`, `tone`,
`snapshots --days N`. After a change of the arithmetic: raise `FIGURES`, then `snapshots --days N`. A new step for the
tables is a new file in `sentiment/migrations/`. It is applied when the database is opened.

## Mark a wrong reading

    uv run python -m globalintel.sentiment flag URL TICKER neutral --by NAME --note "only a rumour"

The last word can be `negative`, `neutral`, `positive` or `"not about it"`. A mark changes no figure and teaches
nothing by itself. It is there for the next check of the model.

## API

    uv run python -m globalintel.sentiment keys --service NAME
    uv run python -m globalintel.sentiment serve          # http://127.0.0.1:8322/docs

`/api/sentiment/v1`: `overview`, `companies`, `companies/{ticker}`, `companies/{ticker}/history`, `articles`,
`health`. Read-only, contract in `openapi/sentiment-v1.json`. It is not hosted anywhere. After a change:
`python -m globalintel.sentiment openapi --write`.

## Share prices

They have no licence for showing them to others (`docs/prices.md`). So they are never in `HOME/out/`, in this
repository or on the public page. For the owner only:

    uv run python -m globalintel.sentiment site --prices /home/user/kgi-data/prices_live/daily.parquet
    uv run python -m globalintel.sentiment private-page --page DATA/out/network --out FOLDER

This gives a private copy of the page with both lines, one above the other in time, and names where they went
different ways. That is an observation, not a signal. The API gives it only to a key made with `--prices`.

## Look after it

- `HOME/health.json` or `/api/sentiment/v1/health`: state, problems, age of the news, waiting texts, last run of
  each part with its error, number of marks.
- The page says by itself when its news is over 30 hours old or files are missing.
- The database grows by about 5 MB a day. Two saved versions are kept in `SHARED`.
- The page's files are about 10 MB, 3 MB when sent packed. A phone loads only the overview and the company or the
  days that are opened.
- A damaged database: move it away and run `load --shared SHARED`. Without a saved one, `backfill` makes it again
  from GDELT's archive.
- Free sources only: The GDELT Project, https://www.gdeltproject.org/.
