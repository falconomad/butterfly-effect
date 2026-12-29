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

```
uv run python -m globalintel.webapi --state STATE keys create --service me
uv run python -m globalintel.webapi --state STATE serve --data DATA      # http://127.0.0.1:8321/api/v1
```

Start with `docs/api/README.md`. It is a preview, not validated, and not hosted anywhere.

- `STATE` holds the keys and the webhook secrets. Keep it out of `DATA` and out of `SHARED`: `pack` saves all of `DATA`. If you leave `--state` out, it is the folder `api` next to `DATA`.
- The server only reads `DATA`. It loads new files by itself after a run. No restart is needed.
- Look at `/api/v1/health`: `ok`, `degraded` (a part is old or missing) or `unavailable`. `/api/v1/health/live` only says that the server is up. Both need no key.
- `/api/v1/metrics` counts requests and answer times since the start. It needs the permission `ops:read`.
- One process only. The limit per key lives in its memory.

### In a container

```
docker build -t kaibo-intel-api .
docker run -d --name kaibo-intel-api --read-only --tmpfs /tmp \
  -v DATA:/data:ro -v kaibo-intel-state:/state -p 127.0.0.1:8321:8321 kaibo-intel-api
docker exec kaibo-intel-api python -m globalintel.webapi keys create --service kaibo
```

- It runs as user 10001, not as root. `DATA` must be readable for that user. If `STATE` is a folder of the host, that user must own it.
- It starts in production mode with `--behind-tls-proxy`. So a proxy that ends TLS must stand in front of it, and nobody else may reach the port. The example opens the port only on the machine itself.
- Set `-e FORWARDED_ALLOW_IPS=ADDRESS_OF_THE_PROXY`. Without it, failed logins of all callers count together.
- The health check asks `/api/v1/health/live`. It does not notice old data. Watch `/api/v1/health` for that.
- Checked on 26 December 2026: the image was built and run on one test machine, with a key, a scorecard and the health check. The base image had an extra certificate there, because the network of that machine needs it. No proxy with TLS was tested in front of it.

### After a change of the API

```
uv run python -m globalintel.webapi openapi --write     # the description
uv run python scripts/api_reference.py                  # docs/api/reference.md
uv run python -m globalintel.webapi openapi --publish   # the promise; refuses a break
```
