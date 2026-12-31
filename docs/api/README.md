# The Kaibo Intel API

A read-only API. Send a ticker, get back one score with the events behind it.

**Preview. Not validated. Not hosted anywhere.** You run it yourself. We have not shown that the score or the figures predict profits or share prices (`docs/evaluation.md`). Use them as context, never to trade.

No AI model and no paid service is used to make or serve an answer.

## Quick start

You need this repository, `uv`, and a data folder that the daily run has made (`docs/daily-job.md`). `DATA` is that folder, for example `/home/user/kgi-data/live`.

1. Install.

   ```
   uv sync
   ```

2. Make a key. It is shown once.

   ```
   uv run python -m globalintel.webapi --state ~/kaibo-intel-state keys create --service me
   ```

   `--state` is the folder for keys. Keep it out of the repository and out of `DATA`. Without `--state` it is the folder `api` next to `DATA`.

3. Start the server.

   ```
   uv run python -m globalintel.webapi --state ~/kaibo-intel-state serve --data DATA
   ```

4. Ask for a scorecard, in another terminal.

   ```
   export KAIBO_INTEL_API_KEY=...
   curl -H "Authorization: Bearer $KAIBO_INTEL_API_KEY" http://127.0.0.1:8321/api/v1/companies/DAL/scorecard
   ```

The answer, shortened:

```json
{"data": {"ticker": "DAL", "score": 18, "score_low": 14, "score_high": 40,
          "confidence": "medium", "score_without_news": 18, "drivers_total": 13,
          "drivers": ["..."], "could_come_next": ["..."]},
 "meta": {"release_stage": "preview", "freshness": {"state": "fresh"}, "complete": true, "gaps": []}}
```

## How to read a scorecard

| Field | Meaning |
| --- | --- |
| `score` | 0 is heavy pressure from current events, 50 is neutral, 100 is strong support |
| `score: null` | We know of nothing that reaches the company. It is **not** 50 |
| `score_low`, `score_high` | The score in the bad case and in the good case |
| `confidence` | `medium`: most of it rests on the company's own filing. `low`: industry averages or rough rules. `insufficient`: no score |
| `score_without_news` | Only measures with figures. If it is far from `score`, news rules move the score |
| `drivers` | The events, largest first, each with its path to the company, the reason and evidence ids |
| `could_come_next` | Not in the score: decided or proposed measures, and possible next steps |

The score is a size, not a probability. `docs/scorecard.md` shows how it is made.

If `score` is null, `positive` and `negative` show 0. Ignore them then: it means that nothing was counted.

Look at three things in every answer before you use it: `meta.freshness`, `meta.gaps` and `confidence`.

## More questions

| Question | Address |
| --- | --- |
| Which companies are under the most pressure? | `/scorecards?sort=lowest` |
| Which events reach one company, as a network? | `/companies/{ticker}/network` |
| What does one event do to one company, gains and losses apart? | `/companies/{ticker}/impact/{event_id}` |
| Which companies does an event touch? | `/events/{event_id}/companies` |
| What is going on? | `/events` |
| What was the score of a company before? | `/companies/{ticker}/scorecard/history` |
| Which events belong together, and how did it go on? | `/storylines` |
| What proves an event? | `/events/{event_id}/evidence` |
| Is the data fresh, and did far too little arrive? | `/freshness` |
| Where does a statement come from? | `/evidence/{evidence_id}` |

All of them start with `/api/v1`. A running server also shows them at `/docs`. That page loads its script from a public server. `/docs`, `/api/v1/openapi.json` and `/api/v1/health` need no key.

## Pages

| Page | Content |
| --- | --- |
| [authentication.md](authentication.md) | Keys, permissions, rotation, TLS |
| [reference.md](reference.md) | Every address and field |
| [examples.md](examples.md) | Real requests and answers |
| [errors.md](errors.md) | Error words and what to do |
| [rate-limits.md](rate-limits.md) | Limits, pages, caching |
| [versioning.md](versioning.md) | What may change in version 1 |
| [changelog.md](changelog.md) | Changes of the contract |
| [webhooks.md](webhooks.md) | Notes when something changed |
| [kaibo.md](kaibo.md) | Guide for kaibo |

A Python client is in `sdk/python`.
