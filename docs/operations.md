# Running it every day

The machine is new every day. The state is kept in a shared folder. `DATA` is `/home/user/kgi-data/live`. Keep that path: several modules expect the folders next to it.

```
uv sync
uv run python -m globalintel.pipeline unpack --data DATA --shared SHARED
uv run python -m globalintel.pipeline daily  --data DATA
uv run python -m globalintel.pipeline pack   --data DATA --shared SHARED
uv run python -m globalintel.pipeline site   --data DATA --out OUT
```

| Exit code of `daily` | Meaning | Next |
| --- | --- | --- |
| 0 | Done. Sources that failed are named | `pack`, `site` |
| 1 | A building step failed, or no source worked | Read the step's note and its log. `pack` anyway: what was collected is worth keeping. The page keeps the older file |
| 3 | Another run holds the lock | Wait |
| 75 | Stopped by `--stop-after MINUTES` | Start the same command again |

- `daily` started again within 12 hours goes on where an unfinished run stopped. Steps that failed are tried again. `--fresh` starts over, `--only "impact run" health` runs single steps. `pipeline steps` lists them.
- Each step is its own process with a time limit. If it runs too long, it is ended with everything it started.
- A step that ends well but did not write its file counts as failed.

## Where things are

| Place | Content | Saved |
| --- | --- | --- |
| `DATA/engine.db` | Documents and source runs | yes |
| `DATA/ledger.jsonl` | What we said and how it turned out | yes |
| `DATA/site/` | Files for the page and the API | yes |
| `DATA/state/` | Last run, last saved version | yes |
| `DATA/runs.jsonl` | One line per step and per run | yes |
| `DATA/logs/` | Full output, last 14 runs | no |
| `../impact`, `../exposures`, `../prices`, `../prices_live`, `../graph` | Inputs beside `DATA`; only the files named in `BESIDE` in `pipeline.py` | yes |
| `../io` | Large raw trade files, needed only to build the tables again | no |

The saved archive holds price data whose source states no licence (`docs/prices.md`). The shared folder must stay private.

## Saved versions

- `state-TIME.tar.gz` and `state-TIME.json` with its SHA-256. The description is written last, so a version without it is not complete. The last 3 stay.
- `unpack` takes the newest version whose checksum fits, else the one before. It never overwrites a different local state: with `--force` it is put aside.
- `pack` refuses if another machine has saved in between, or if there are fewer documents than before. Read the message before using `--force`.

## API

`python -m globalintel.api --data DATA` answers on `http://127.0.0.1:8321/v1`. It has no login, so do not open it to a network as it is. Files too old, damaged or not fitting `schemas/v1` get a 503 with the reason. Limits are in `health.py`.

It uses the standard library. There are a dozen read-only addresses over files that change once a day. FastAPI would add a server, a framework and a second description of the data.
