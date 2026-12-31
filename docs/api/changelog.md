# Changelog of the contract

## Additions of 31 December 2026

Nothing was changed or removed.

- `/storylines` and `/storylines/{storyline_id}`: events that belong together, with their developments.
- `/events/{event_id}/evidence`: every document behind an event.
- `/companies/{ticker}/scorecard/history`: past scores as they were made, with the version of the method.
- Scorecards: `timing` in each row of `made_of`.
- `/freshness`: when each step last ran, and an alarm when far fewer reports than usual arrived.
- Events: `measure_stage`. Scorecards: `made_of` and `rests_on`. News category `technology`.

## 1.0.0-preview.1, 26 December 2026

First version. Preview: not validated, not hosted anywhere.

- 23 addresses, all read-only: scorecards, events, impact, companies, graph, cross-event views, health.
- One score per company, `/companies/{ticker}/scorecard`, and all scores, `/scorecards`.
- Keys with permissions, limits per key, an audit log.
- `ETag`, pages with a cursor that is tied to the data, `require_fresh`.
- Webhooks as an option.

It replaces the older local interface at `/v1` (`globalintel/api.py`), which had no keys. That one was removed.

| Old | New |
| --- | --- |
| `/v1/events` | `/api/v1/events` |
| `/v1/events/{id}/intelligence` | `/api/v1/events/{id}`, `/impact`, `/companies` and `/graph` |
| `/v1/impacts/{id}` | `/api/v1/events/{id}/impact` and `/companies` |
| `/v1/companies/{ticker}` | `/api/v1/companies/{ticker}` and `/scorecard` |
| `offset` | `cursor` |
| 503 for old data unless `allow_stale=1` | 200 with `meta.freshness`, or 503 with `require_fresh=true` |
| `/v1/links` | `/api/v1/companies/{ticker}/exposures` |
| `/v1/scenarios`, `/v1/reactions`, `/v1/schemas` | Not in the API. The data is in `DATA/site`, the schemas in `schemas/v1` |
