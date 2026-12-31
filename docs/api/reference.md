# Reference

Made by `scripts/api_reference.py` from `openapi/v1.json`. Do not edit it by hand.

Contract version 1.0.0-preview.1. **Preview: not validated, not hosted anywhere.**

Every address can only be read. A parameter that is not listed here is refused with 400. Every answer has the headers `X-Request-Id` and `traceparent`.

| Permission | Opens |
| --- | --- |
| `companies:read` | Company profiles and dependencies |
| `events:read` | Events, their timeline and evidence |
| `graph:read` | The paths from an event to companies |
| `impacts:read` | Figures per event and company, sector view, matrix |
| `ops:read` | Request counts and answer times |

## All addresses

| Address | What |
| --- | --- |
| `/api/v1/companies/{ticker}/scorecard` | [One score for a company](#one-score-for-a-company) |
| `/api/v1/companies/{ticker}/network` | [All events that reach a company, as a network](#all-events-that-reach-a-company-as-a-network) |
| `/api/v1/companies/{ticker}/scorecard/history` | [Past scores of a company](#past-scores-of-a-company) |
| `/api/v1/scorecards` | [Scores of all companies](#scores-of-all-companies) |
| `/api/v1/events` | [List events](#list-events) |
| `/api/v1/events/{event_id}` | [One event](#one-event) |
| `/api/v1/events/{event_id}/evidence` | [The evidence for an event](#the-evidence-for-an-event) |
| `/api/v1/events/{event_id}/timeline` | [How an event developed](#how-an-event-developed) |
| `/api/v1/evidence/{evidence_id}` | [One piece of evidence](#one-piece-of-evidence) |
| `/api/v1/storylines` | [Events that belong together](#events-that-belong-together) |
| `/api/v1/storylines/{storyline_id}` | [One storyline](#one-storyline) |
| `/api/v1/companies/{ticker}/impact` | [All impact assessments of a company](#all-impact-assessments-of-a-company) |
| `/api/v1/companies/{ticker}/impact/{event_id}` | [One company and one event](#one-company-and-one-event) |
| `/api/v1/companies/{ticker}/impact/{event_id}/history` | [How an assessment changed](#how-an-assessment-changed) |
| `/api/v1/events/{event_id}/companies` | [Companies touched by an event](#companies-touched-by-an-event) |
| `/api/v1/events/{event_id}/impact` | [Economic impact of an event](#economic-impact-of-an-event) |
| `/api/v1/companies` | [Search companies](#search-companies) |
| `/api/v1/companies/{ticker}` | [One company](#one-company) |
| `/api/v1/companies/{ticker}/events` | [Events that touch a company](#events-that-touch-a-company) |
| `/api/v1/companies/{ticker}/exposures` | [What a company depends on](#what-a-company-depends-on) |
| `/api/v1/network` | [The whole network of companies](#the-whole-network-of-companies) |
| `/api/v1/events/{event_id}/graph` | [Paths from an event to companies](#paths-from-an-event-to-companies) |
| `/api/v1/companies/{ticker}/event-exposure` | [A company across active events](#a-company-across-active-events) |
| `/api/v1/impact-matrix` | [Events against companies](#events-against-companies) |
| `/api/v1/sectors/{sector}/event-exposure` | [A sector across active events](#a-sector-across-active-events) |
| `/api/v1/freshness` | [How fresh each step is](#how-fresh-each-step-is) |
| `/api/v1/health` | [Is the data complete and fresh?](#is-the-data-complete-and-fresh) |
| `/api/v1/health/live` | [Is the server up?](#is-the-server-up) |
| `/api/v1/metrics` | [Requests and answer times since the start](#requests-and-answer-times-since-the-start) |

## Scorecard

### One score for a company

`GET /api/v1/companies/{ticker}/scorecard`

Everything current that reaches the company, combined into one score from 0 to 100: 0 is heavy pressure, 50 neutral, 100 strong support. It is a size, not a probability. `drivers` shows how the score is made, `could_come_next` what is not in it yet.

Name: `get_scorecard`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_Scorecard_](#one_scorecard_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### All events that reach a company, as a network

`GET /api/v1/companies/{ticker}/network`

The listed drivers of the scorecard, ready to draw. Shared steps are joined.

Name: `get_company_network`. Permission: `graph:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_CompanyNetwork_](#one_companynetwork_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Past scores of a company

`GET /api/v1/companies/{ticker}/scorecard/history`

Newest first, each as it was made that day. Later runs never change them. Compare only scores of the same `method_version`.

Name: `list_past_scores`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_PastScore_](#many_pastscore_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Scores of all companies

`GET /api/v1/scorecards`

Companies without a score come last and are left out by a filter on the score.

Name: `list_scorecards`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `sector` | query | string or null | at most 60 characters |
| `min_score` | query | integer or null | at least 0, at most 100 |
| `max_score` | query | integer or null | at least 0, at most 100 |
| `min_confidence` | query | [Confidence](#confidence) or null |  |
| `sort` | query | one of `lowest`, `highest`, `largest_change`, `ticker` | default `lowest` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_ScoreRow_](#many_scorerow_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Events

### List events

`GET /api/v1/events`

World events from reports, and assessed measures with figures per company. A measure has no severity or significance score: filters on them leave it out.

Name: `list_events`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `type` | query | [EventType](#eventtype) or null |  |
| `category` | query | string or null | at most 40 characters |
| `country` | query | string or null | form `^[A-Za-z]{2}$` |
| `region` | query | [Region](#region) or null |  |
| `status` | query | [EventStatus](#eventstatus) or null |  |
| `min_severity` | query | number or null | at least 0, at most 1 |
| `min_economic_significance` | query | number or null | at least 0, at most 1 |
| `since` | query | string or null | Last development at or after this time. |
| `until` | query | string or null | Last development at or before this time. |
| `min_confidence` | query | [Confidence](#confidence) or null |  |
| `industry` | query | string or null | Part of the name of an industry on the event's path, or a whole sector name. (at most 80 characters) |
| `company` | query | string or null | Ticker that is named in the event or has a figure above the floor. (form `^[A-Za-z][A-Za-z0-9.-]{0,9}$`) |
| `has_figures` | query | boolean or null |  |
| `sort` | query | one of `latest`, `severity`, `economic_significance`, `reach` | default `latest` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_EventSummary_](#many_eventsummary_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### One event

`GET /api/v1/events/{event_id}`

Everything known about one event, with sources. An id that was merged into another event gives that event.

Name: `get_event`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_EventDetail_](#one_eventdetail_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### The evidence for an event

`GET /api/v1/events/{event_id}/evidence`

Every document behind an event and its development, official ones first, then newest first.

Name: `list_event_evidence`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_Evidence_](#many_evidence_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### How an event developed

`GET /api/v1/events/{event_id}/timeline`

Oldest first.

Name: `get_event_timeline`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `100` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_Development_](#many_development_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### One piece of evidence

`GET /api/v1/evidence/{evidence_id}`

The document, or the sentence in a filing, behind an `evidence_id`.

Name: `get_evidence`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `evidence_id` | path | string | **Required.** form `^(src\|lnk)_[0-9a-f]{16}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_Evidence_](#one_evidence_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Events that belong together

`GET /api/v1/storylines`

The latest development first. `country` is a code of two letters.

Name: `list_storylines`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `country` | query | string or null | form `^[A-Z]{2}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `20` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_Storyline_](#many_storyline_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### One storyline

`GET /api/v1/storylines/{storyline_id}`

The events of one storyline and its developments.

Name: `get_storyline`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `storyline_id` | path | string | **Required.** form `^[a-zA-Z0-9_-]{3,80}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_Storyline_](#one_storyline_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Impact

### All impact assessments of a company

`GET /api/v1/companies/{ticker}/impact`

Per event, with gains and losses apart. No sum over events: they overlap.

Name: `get_company_impact`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `include_inactive` | query | boolean | default `false` |
| `include_unknown` | query | boolean | default `false` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_CompanyAggregate_](#one_companyaggregate_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### One company and one event

`GET /api/v1/companies/{ticker}/impact/{event_id}`

Answers for all S&P 500 companies. `coverage` tells an effect near zero from missing data.

Name: `get_company_event_impact`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_CompanyImpact_](#one_companyimpact_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### How an assessment changed

`GET /api/v1/companies/{ticker}/impact/{event_id}/history`

Every saved version from a record in which each entry holds the hash of the one before.

Name: `get_company_event_history`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_ImpactHistory_](#one_impacthistory_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Companies touched by an event

`GET /api/v1/events/{event_id}/companies`

Largest first. `direction=unknown` also turns on include_unknown.

Name: `list_event_companies`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `direction` | query | [Direction](#direction) or null |  |
| `min_magnitude` | query | integer or null | at least 0, at most 100 |
| `max_magnitude` | query | integer or null | at least 0, at most 100 |
| `min_confidence` | query | [Confidence](#confidence) or null |  |
| `time_horizon` | query | [Horizon](#horizon) or null |  |
| `sector` | query | string or null | at most 60 characters |
| `exposure_type` | query | [ExposureType](#exposuretype) or null |  |
| `include_unknown` | query | boolean | Also companies without a figure. They are unknown, not zero. (default `false`) |
| `sort` | query | one of `magnitude`, `confidence`, `relevance` | `relevance`: magnitude, but a figure from a filing comes before an average. (default `magnitude`) |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_CompanyImpact_](#many_companyimpact_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Economic impact of an event

`GET /api/v1/events/{event_id}/impact`

Totals for all S&P 500 companies and per sector, with method and assumptions. 404 `not_assessed` if the event has no figures. That does not mean no effect.

Name: `get_event_impact`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_EventImpact_](#one_eventimpact_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Companies

### Search companies

`GET /api/v1/companies`

Name: `list_companies`. Permission: `companies:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `q` | query | string or null | Part of the name, or a ticker. (at most 60 characters) |
| `sector` | query | string or null | at most 60 characters |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_CompanyRef_](#many_companyref_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### One company

`GET /api/v1/companies/{ticker}`

What it does, where it sells, accounts and debt. `missing` says what we do not know.

Name: `get_company`. Permission: `companies:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_CompanyProfile_](#one_companyprofile_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Events that touch a company

`GET /api/v1/companies/{ticker}/events`

Measures with a figure for it, largest first, then news that names it.

Name: `list_company_events`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `include_inactive` | query | boolean | default `false` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_EventSummary_](#many_eventsummary_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### What a company depends on

`GET /api/v1/companies/{ticker}/exposures`

Suppliers, customers, plants, markets and materials, each with a quoted sentence. An empty list means that we found none, not that there are none. `at` gives only what was published by that day.

Name: `list_company_exposures`. Permission: `companies:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `kind` | query | string or null | at most 40 characters |
| `min_confidence` | query | [Confidence](#confidence) or null |  |
| `current_only` | query | boolean | default `true` |
| `at` | query | string or null | form `^\d{4}-\d{2}-\d{2}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `100` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_Dependency_](#many_dependency_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### The whole network of companies

`GET /api/v1/network`

Every relation that the engine holds, with its evidence and dates. `weakest_class=3` leaves out industry averages and hypotheses. `at` gives the network as published by that day.

Name: `list_network`. Permission: `companies:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | string or null | at most 40 characters |
| `weakest_class` | query | integer | at least 1, at most 5, default `5` |
| `current_only` | query | boolean | default `true` |
| `at` | query | string or null | form `^\d{4}-\d{2}-\d{2}$` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `100` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_Relation_](#many_relation_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Graph

### Paths from an event to companies

`GET /api/v1/events/{event_id}/graph`

Ready to draw. Only the largest paths are traced one by one; `not_shown` counts the rest. `all_companies` adds each other company with its total effect, without a traced path.

Name: `get_event_graph`. Permission: `graph:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | path | string | **Required.** form `^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$` |
| `include` | query | one of `largest`, `all_companies` | default `largest` |
| `min_confidence` | query | [Confidence](#confidence) or null |  |
| `relationship` | query | [Relationship](#relationship) or null |  |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_Graph_](#one_graph_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Cross-event

### A company across active events

`GET /api/v1/companies/{ticker}/event-exposure`

A short row per event. Also shows unknown ones, so that a gap is visible.

Name: `get_company_event_exposure`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `ticker` | path | string | **Required.** form `^[A-Za-z][A-Za-z0-9.-]{0,9}$` |
| `include_inactive` | query | boolean | default `false` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_CompanyEventExposure_](#one_companyeventexposure_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Events against companies

`GET /api/v1/impact-matrix`

Pages over companies. Cells without a figure are left out: ask for the pair to see why. With `min_magnitude`, companies without such a cell are left out too.

Name: `get_impact_matrix`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `event_id` | query | list of string or null | Repeatable. (at most 30 values) |
| `ticker` | query | list of string or null | Repeatable. (at most 200 values) |
| `sector` | query | string or null | at most 60 characters |
| `min_magnitude` | query | integer or null | at least 0, at most 100 |
| `include_inactive` | query | boolean | default `false` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [MatrixAnswer](#matrixanswer). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### A sector across active events

`GET /api/v1/sectors/{sector}/event-exposure`

Name: `list_sector_event_exposure`. Permission: `impacts:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `sector` | path | string | **Required.** at most 60 characters |
| `include_inactive` | query | boolean | default `false` |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |
| `limit` | query | integer | at least 1, at most 200, default `50` |
| `cursor` | query | string or null | `page.next_cursor` of the page before. Keep all filters. (at most 300 characters) |

Answer: [Many_SectorEventExposure_](#many_sectoreventexposure_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

## Health

### How fresh each step is

`GET /api/v1/freshness`

When the newest report was published and collected, when events and scores were built, and whether far fewer reports than usual arrived. `alarms` says what needs attention.

Name: `get_freshness`. Permission: `events:read`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `require_fresh` | query | boolean | Answer 503 `stale_data` when the data is too old. (default `false`) |

Answer: [One_DataFreshness_](#one_datafreshness_). Errors: 400, 401, 403, 404, 409, 429, 500, 503.

### Is the data complete and fresh?

`GET /api/v1/health`

No key needed. `degraded`: some part is old or missing. `unavailable`: do not use it.

Name: `get_health`. No key needed.

Answer: [Health](#health).

### Is the server up?

`GET /api/v1/health/live`

Name: `get_live`. No key needed.

Answer: [Live](#live).

### Requests and answer times since the start

`GET /api/v1/metrics`

Permission: `ops:read`.

Name: `get_metrics`. Permission: `ops:read`.

Answer: [Metrics](#metrics). Errors: 401, 403, 429.

## Shapes

A new field or a new word can be added in version 1. See [versioning](versioning.md).

### Accounts

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null |  |
| `cost_of_sales_usd` | number or null |  |
| `net_income_usd` | number or null |  |
| `operating_income_usd` | number or null |  |
| `revenue_usd` | number or null |  |

### Assessment

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | [Confidence](#confidence) |  |
| `coverage` | [Coverage](#coverage) | `below_floor`: a link, but under $0.5m and 0.005% of sales. `no_link_found`: our data shows none, which does not prove zero. `not_assessed`: we lack data. |
| `direction` | [Direction](#direction) | `mixed`: a gain and a loss, both above the floor. |
| `negative_magnitude` | integer or null | The larger of costs and sales at risk. They are not added. (at least 0, at most 100) |
| `net_direction` | [NetDirection](#netdirection) | Of the profit effect. `uncertain`: the range from low to high crosses zero. |
| `overall_magnitude` | integer or null | The larger of both sides. (at least 0, at most 100) |
| `positive_magnitude` | integer or null | at least 0, at most 100 |
| `time_horizon` | [Horizon](#horizon) |  |

### ComingEvent

Something that is not in the score, because it has not happened.

| Field | Type | Notes |
| --- | --- | --- |
| `event_id` | string |  |
| `kind` | string | `measure`: decided or proposed, not in force. `rule`: a possible next step by a general rule. |
| `score_if` | integer or null | The score if this were in force today. Null: no figure. It says nothing about how likely it is. |
| `status` | string |  |
| `title` | string |  |
| `why` | string |  |

### CompanyAggregate

| Field | Type | Notes |
| --- | --- | --- |
| `company` | [CompanyRef](#companyref) |  |
| `events_assessed` | integer |  |
| `events_by_direction` | map of name to integer |  |
| `impacts` | list of [CompanyImpact](#companyimpact) |  |
| `largest_negative` | [EventAmount](#eventamount) or null |  |
| `largest_positive` | [EventAmount](#eventamount) or null |  |
| `largest_sales_at_risk` | [EventAmount](#eventamount) or null |  |
| `total_usd` | null, has a default | Always null: events overlap, so no sum is given. |
| `why_no_total` | string |  |

### CompanyEventExposure

| Field | Type | Notes |
| --- | --- | --- |
| `company` | [CompanyRef](#companyref) |  |
| `events` | list of [EventExposure](#eventexposure) |  |
| `may_overlap` | list of list of string | Groups of events that use the same mechanism. They may count the same cost. |

### CompanyImpact

| Field | Type | Notes |
| --- | --- | --- |
| `assessment` | [Assessment](#assessment) |  |
| `assessment_version` | string | Changes only when the figures or inputs change. |
| `assumptions` | list of string |  |
| `company` | [CompanyRef](#companyref) |  |
| `event` | [EventRef](#eventref) |  |
| `evidence_basis` | string |  |
| `exposures` | list of [Exposure](#exposure) |  |
| `figures` | [Figures](#figures) |  |
| `last_assessed_at` | string or null |  |
| `mitigating_factors` | list of string |  |
| `uncertainties` | list of string |  |

### CompanyNetwork

| Field | Type | Notes |
| --- | --- | --- |
| `company` | [CompanyRef](#companyref) |  |
| `edges` | list of [NetworkEdge](#networkedge) | An edge that several events use carries their sum. |
| `nodes` | list of [NetworkNode](#networknode) |  |
| `score` | integer or null |  |

### CompanyProfile

| Field | Type | Notes |
| --- | --- | --- |
| `accounts` | [Accounts](#accounts) or null |  |
| `debt` | [Debt](#debt) or null |  |
| `events_with_figures` | integer |  |
| `home` | string or null |  |
| `industries` | list of [Share](#share) |  |
| `known` | [Known](#known) or null, has a default |  |
| `missing` | list of string | What we do not know about this company. |
| `name` | string |  |
| `sales_by_country` | list of [Share](#share) |  |
| `sector` | string |  |
| `segments` | list of [Share](#share) |  |
| `sub_industry` | string or null |  |
| `ticker` | string |  |
| `us_share_of_sales` | number or null |  |
| `us_share_range` | list of number or null |  |

### CompanyRef

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string |  |
| `sector` | string |  |
| `ticker` | string |  |

### Condition

| Field | Type | Notes |
| --- | --- | --- |
| `check` | string |  |
| `claim` | string |  |
| `evidence` | list of [Evidence](#evidence) |  |
| `finding` | string |  |
| `mechanism` | string |  |

### Confidence

One of: `high`, `medium`, `low`, `insufficient`.

### Coverage

One of: `estimated`, `below_floor`, `no_link_found`, `not_assessed`.

### DataFreshness

| Field | Type | Notes |
| --- | --- | --- |
| `alarms` | list of string |  |
| `reports` | list of [ReportFlow](#reportflow) |  |
| `sources` | list of [SourceState](#sourcestate) |  |
| `status` | string | `ok` or `attention` |
| `steps` | list of [Step](#step) |  |

### Debt

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null |  |
| `due_within_1_year_usd` | number or null |  |
| `interest_expense_usd` | number or null |  |
| `total_usd` | number or null |  |

### Dependency

A fact about how the company depends on a place, a good or another company.

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null |  |
| `confidence` | [Confidence](#confidence) |  |
| `counterpart` | string | `country:TW`, `commodity:copper`, `company:NVDA`, or a plain name |
| `current` | boolean | False: the newest report does not name it again. |
| `evidence_class` | integer, has a default | 1 to 6, as in `KnownExposure`. (at least 1, at most 6, default `6`) |
| `evidence_ids` | list of string |  |
| `kind` | string | supplier, customer, contract_manufacturer, plant_in, sells_in, uses_commodity, makes_commodity |
| `known_from` | string or null, has a default | Day on which the paper with the sentence was published. The relation itself is often older. |
| `link` | string | confirmed_direct, confirmed_indirect, industry_level, inferred or unverified |
| `not_named_since` | string or null, has a default | Period of the newest report that no longer names it. Null: it still does, or there is no newer report. Not named is not proof that it ended. |
| `recorded_at` | string or null, has a default | When this engine first held the link. |
| `relation_id` | string, has a default | Stays the same when the evidence is renewed. (default ``) |
| `share` | number or null |  |
| `stated_by` | string | `own`: found in its own report. `counterpart`: in the other company's report. |

### Development

| Field | Type | Notes |
| --- | --- | --- |
| `at` | string |  |
| `evidence` | list of [Evidence](#evidence) |  |
| `kind` | string |  |
| `title` | string |  |

### Dimensions

0 to 1, kept apart. None of them is a probability. Null: not worked out.

| Field | Type | Notes |
| --- | --- | --- |
| `credibility` | number or null, has a default | at least 0, at most 1 |
| `economic_significance` | number or null, has a default | at least 0, at most 1 |
| `escalation` | number or null, has a default | at least 0, at most 1 |
| `novelty` | number or null, has a default | at least 0, at most 1 |
| `severity` | number or null, has a default | at least 0, at most 1 |
| `uncertainty` | number or null, has a default | at least 0, at most 1 |

### Direction

One of: `positive`, `negative`, `mixed`, `neutral`, `unknown`.

### Edge

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | [Confidence](#confidence) |  |
| `direction` | [Direction](#direction) |  |
| `evidence_class` | string |  |
| `evidence_ids` | list of string |  |
| `id` | string |  |
| `magnitude_share` | number or null | Of the largest edge in this graph. (at least 0, at most 1) |
| `measure` | string |  |
| `relationship` | [Relationship](#relationship) |  |
| `source` | string |  |
| `target` | string |  |
| `usd` | number or null |  |

### ErrorAnswer

| Field | Type | Notes |
| --- | --- | --- |
| `error` | [ErrorBody](#errorbody) |  |
| `request_id` | string |  |

### ErrorBody

| Field | Type | Notes |
| --- | --- | --- |
| `code` | string | Stable word for programs. See docs/api/errors.md. |
| `details` | list of string, has a default | default `[]` |
| `freshness` | [Freshness](#freshness) or null, has a default |  |
| `message` | string |  |
| `retryable` | boolean | True if the same request can work later. |

### EventAmount

| Field | Type | Notes |
| --- | --- | --- |
| `event_id` | string |  |
| `pct_revenue` | number or null |  |
| `title` | string |  |
| `usd` | number or null |  |

### EventCompanyCell

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | [Confidence](#confidence) |  |
| `coverage` | [Coverage](#coverage) |  |
| `direction` | [Direction](#direction) |  |
| `negative_magnitude` | integer or null |  |
| `positive_magnitude` | integer or null |  |
| `profit_effect_usd` | number or null |  |
| `sales_at_risk_usd` | number or null |  |
| `ticker` | string |  |

### EventDetail

| Field | Type | Notes |
| --- | --- | --- |
| `actors` | list of string |  |
| `assessment_id` | string or null | The assessed measure that holds the figures. Null: no figures yet. That does not mean that there is no effect. |
| `assumptions` | list of string |  |
| `category` | string |  |
| `confidence` | [Confidence](#confidence) | How sure we are that it happened as described. |
| `countries` | list of string |  |
| `dimensions` | [Dimensions](#dimensions) |  |
| `event_id` | string |  |
| `evidence` | list of [Evidence](#evidence) |  |
| `evidence_class` | string | fact, reported, inference, hypothesis or scenario |
| `first_public` | string or null |  |
| `in_effect` | boolean or null | Measures only: does it apply now? |
| `independent_sources` | integer or null |  |
| `languages` | list of string |  |
| `latest_development` | string or null |  |
| `location` | string or null |  |
| `measure_stage` | [MeasureStage](#measurestage) or null, has a default | Only for news on trade, sanctions and rules. Null: no wording states a stage. About 7 in 10 were right in a test of 100 events. No score uses it. |
| `mechanisms` | list of string |  |
| `named_companies` | list of string | Named in the reports. Not the affected ones. |
| `news_event_ids` | list of string | News that belongs to this measure. |
| `organisations` | list of string |  |
| `reach` | [Reach](#reach) or null, has a default | Null: no rule leads from this event to a company. That is not a zero effect. News about a price or an interest rate counts through that price, so it has no reach of its own. |
| `regions` | list of [Region](#region) |  |
| `related_event_ids` | list of string |  |
| `status` | [EventStatus](#eventstatus) |  |
| `summary` | string |  |
| `title` | string |  |
| `type` | [EventType](#eventtype) | `news`: a world event from reports. `assessed_measure`: a measure or shock with figures per company. |
| `uncertainties` | list of string |  |
| `verification` | string | official, corroborated, single_source or disputed |

### EventExposure

| Field | Type | Notes |
| --- | --- | --- |
| `assessment` | [Assessment](#assessment) |  |
| `event` | [EventRef](#eventref) |  |
| `profit_effect_usd` | number or null |  |
| `sales_at_risk_usd` | number or null |  |

### EventImpact

| Field | Type | Notes |
| --- | --- | --- |
| `assessment_version` | string |  |
| `assumptions` | list of string |  |
| `companies_assessed` | integer |  |
| `companies_by_direction` | map of name to integer |  |
| `companies_without_dollars` | integer |  |
| `costs_usd` | [Range](#range) |  |
| `event` | [EventRef](#eventref) |  |
| `evidence` | list of [Evidence](#evidence) |  |
| `gains_usd` | [Range](#range) |  |
| `last_assessed_at` | string or null |  |
| `mechanisms` | list of string |  |
| `method` | [Method](#method) |  |
| `sales_at_risk_usd` | [Range](#range) |  |
| `scope` | string |  |
| `sectors` | list of [SectorTotals](#sectortotals) |  |

### EventRef

| Field | Type | Notes |
| --- | --- | --- |
| `category` | string |  |
| `event_id` | string |  |
| `in_effect` | boolean or null |  |
| `status` | [EventStatus](#eventstatus) |  |
| `title` | string |  |

### EventStatus

One of: `new`, `developing`, `escalating`, `de-escalating`, `reversed`, `resolved`, `dormant`, `in_force`, `signed`, `passed`, `proposed`, `suspended`, `withdrawn`, `ended`.

### EventSummary

| Field | Type | Notes |
| --- | --- | --- |
| `assessment_id` | string or null | The assessed measure that holds the figures. Null: no figures yet. That does not mean that there is no effect. |
| `category` | string |  |
| `confidence` | [Confidence](#confidence) | How sure we are that it happened as described. |
| `countries` | list of string |  |
| `dimensions` | [Dimensions](#dimensions) |  |
| `event_id` | string |  |
| `evidence_class` | string | fact, reported, inference, hypothesis or scenario |
| `first_public` | string or null |  |
| `in_effect` | boolean or null | Measures only: does it apply now? |
| `latest_development` | string or null |  |
| `regions` | list of [Region](#region) |  |
| `status` | [EventStatus](#eventstatus) |  |
| `summary` | string |  |
| `title` | string |  |
| `type` | [EventType](#eventtype) | `news`: a world event from reports. `assessed_measure`: a measure or shock with figures per company. |
| `verification` | string | official, corroborated, single_source or disputed |

### EventType

One of: `news`, `assessed_measure`.

### Evidence

| Field | Type | Notes |
| --- | --- | --- |
| `evidence_id` | string |  |
| `kind` | string | `source`: a document. `company_link`: a sentence in a filing. |
| `language` | string or null, has a default |  |
| `official` | boolean or null, has a default | Null: we do not know. |
| `published_at` | string or null, has a default |  |
| `publisher` | string or null |  |
| `quote` | string or null, has a default |  |
| `retrieved_at` | string or null, has a default |  |
| `title` | string or null |  |
| `url` | string or null |  |

### Exposure

| Field | Type | Notes |
| --- | --- | --- |
| `direction` | [Direction](#direction) |  |
| `evidence_ids` | list of string |  |
| `magnitude` | integer or null | at least 0, at most 100 |
| `mechanism` | string |  |
| `pct_revenue` | number or null |  |
| `relationship` | [Relationship](#relationship) |  |
| `type` | [ExposureType](#exposuretype) |  |
| `usd` | number or null | Central figure. Positive is a gain. |

### ExposureType

One of: `own_costs`, `supply_chain`, `sales`, `gain`.

### Figures

One full year, before the company raises prices or changes suppliers.

| Field | Type | Notes |
| --- | --- | --- |
| `profit_effect_pct_operating_income` | [Range](#range) or null |  |
| `profit_effect_pct_revenue` | [Range](#range) or null |  |
| `profit_effect_usd` | [Range](#range) or null | Net: gains minus costs. Minus is a loss. |
| `sales_at_risk_pct_revenue` | [Range](#range) or null |  |
| `sales_at_risk_usd` | [Range](#range) or null | Lost sales are not lost profit. |

### Freshness

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null | Time of the data itself, not of this answer. UTC. |
| `fresh_until` | string or null | Compare with your own clock as well. |
| `max_age_hours` | integer |  |
| `state` | [FreshnessState](#freshnessstate) | `stale`: older than its limit. Do not act on it. |

### FreshnessState

One of: `fresh`, `stale`, `unknown`.

### Gap

| Field | Type | Notes |
| --- | --- | --- |
| `code` | string | missing, unreadable, invalid, stale, truncated or not_assessed |
| `part` | string | The part of the answer that is missing or cannot be used. |
| `text` | string |  |

### Graph

| Field | Type | Notes |
| --- | --- | --- |
| `conditions` | list of [Condition](#condition) |  |
| `edges` | list of [Edge](#edge) |  |
| `event` | [EventRef](#eventref) |  |
| `nodes` | list of [Node](#node) |  |
| `not_shown` | list of [NotShown](#notshown) | Smaller parts left out of the paths. Ask with include=all_companies to add every company as a node. |
| `unit` | string |  |

### Health

| Field | Type | Notes |
| --- | --- | --- |
| `data_version` | string or null |  |
| `gaps` | list of [Gap](#gap) |  |
| `model_version` | string or null |  |
| `parts` | map of name to [Freshness](#freshness) |  |
| `release_stage` | string |  |
| `status` | string | ok, degraded or unavailable |

### Horizon

One of: `short_term`, `medium_term`, `long_term`.

### ImpactHistory

| Field | Type | Notes |
| --- | --- | --- |
| `current_assessment_version` | string |  |
| `event_id` | string |  |
| `reading` | string |  |
| `ticker` | string |  |
| `versions` | list of [VersionChange](#versionchange) |  |

### Known

What we know about a company, and what not.

| Field | Type | Notes |
| --- | --- | --- |
| `estimated` | integer |  |
| `exposures` | list of [KnownExposure](#knownexposure) |  |
| `last_evidence` | string or null |  |
| `of` | integer |  |
| `shown_by_documents` | integer | Kinds of exposure with evidence of class 1 to 3. |
| `unknown` | list of string |  |

### KnownExposure

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null |  |
| `count` | integer or null | Partners, places or goods that we can name. |
| `evidence_class` | integer | 1 directly disclosed, 2 independently corroborated, 3 strongly supported indirect, 4 industry-level inference, 5 hypothesis, 6 unknown (at least 1, at most 6) |
| `name` | string |  |
| `share_known` | number or null | Part of the whole that has a figure, 0 to 1. Null: no part can be given. |

### Live

| Field | Type | Notes |
| --- | --- | --- |
| `status` | string, has a default | default `ok` |

### Many_CompanyImpact_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [CompanyImpact](#companyimpact) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_CompanyRef_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [CompanyRef](#companyref) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_Dependency_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [Dependency](#dependency) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_Development_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [Development](#development) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_EventSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [EventSummary](#eventsummary) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_Evidence_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [Evidence](#evidence) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_PastScore_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [PastScore](#pastscore) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_Relation_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [Relation](#relation) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_ScoreRow_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [ScoreRow](#scorerow) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_SectorEventExposure_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [SectorEventExposure](#sectoreventexposure) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Many_Storyline_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | list of [Storyline](#storyline) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### Matrix

| Field | Type | Notes |
| --- | --- | --- |
| `events` | list of [EventRef](#eventref) |  |
| `rows` | list of [MatrixRow](#matrixrow) |  |

### MatrixAnswer

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [Matrix](#matrix) |  |
| `meta` | [Meta](#meta) |  |
| `page` | [Page](#page) |  |

### MatrixCell

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | [Confidence](#confidence) |  |
| `coverage` | [Coverage](#coverage) |  |
| `direction` | [Direction](#direction) |  |
| `event_id` | string |  |
| `negative_magnitude` | integer or null |  |
| `positive_magnitude` | integer or null |  |
| `profit_effect_usd` | number or null |  |
| `sales_at_risk_usd` | number or null |  |

### MatrixRow

| Field | Type | Notes |
| --- | --- | --- |
| `cells` | list of [MatrixCell](#matrixcell) |  |
| `company` | [CompanyRef](#companyref) |  |

### MeasureStage

How far a measure of a government has come, read from headlines by fixed wording.

| Field | Type | Notes |
| --- | --- | --- |
| `decided` | boolean | False: nothing is decided yet, or it was refused. |
| `headline` | string | The headline that shows it. |
| `stage` | string | proposed, announced, refused, passed, enacted, in_force, paused or ended. The first three mean that nothing is decided. |
| `votes` | integer | Headlines that state this stage. |
| `votes_of` | integer | Headlines that state any stage. |

### Meta

| Field | Type | Notes |
| --- | --- | --- |
| `api_version` | string, has a default | default `v1` |
| `complete` | boolean | False if `gaps` names something that is missing. |
| `data_version` | string | Changes when any data changes. The same version always gives the same answer. |
| `freshness` | [Freshness](#freshness) |  |
| `gaps` | list of [Gap](#gap), has a default | default `[]` |
| `generated_at` | string or null | When the engine made this data. UTC. |
| `model_version` | string or null | The engine that made the data. |
| `notice` | string |  |
| `release_stage` | string | `preview` until the engine passed its own validation. |

### Method

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | string |  |
| `documentation` | string |  |
| `limits` | list of string |  |
| `magnitude` | string |  |
| `summary` | string |  |
| `time_horizon` | string |  |

### Metrics

| Field | Type | Notes |
| --- | --- | --- |
| `auth_failures` | integer |  |
| `by_route` | map of name to integer |  |
| `by_status` | map of name to integer |  |
| `latency_ms_p50` | number or null |  |
| `latency_ms_p95` | number or null |  |
| `rate_limited` | integer |  |
| `requests` | integer |  |
| `since` | string |  |

### NetDirection

One of: `positive`, `negative`, `neutral`, `uncertain`, `unknown`.

### NetworkEdge

| Field | Type | Notes |
| --- | --- | --- |
| `direction` | [Direction](#direction) |  |
| `event_ids` | list of string |  |
| `negative_pct_sales` | number |  |
| `positive_pct_sales` | number |  |
| `source` | string |  |
| `target` | string |  |

### NetworkNode

| Field | Type | Notes |
| --- | --- | --- |
| `id` | string |  |
| `kind` | [NodeKind](#nodekind) |  |
| `name` | string |  |

### Node

| Field | Type | Notes |
| --- | --- | --- |
| `id` | string |  |
| `kind` | [NodeKind](#nodekind) |  |
| `name` | string |  |
| `usd` | number or null | Central figure for one year. Null: no figure. |

### NodeKind

One of: `event`, `country`, `mechanism`, `commodity`, `industry`, `company`, `buyer`, `possible_consequence`.

### NotShown

| Field | Type | Notes |
| --- | --- | --- |
| `count` | integer |  |
| `kind` | [NodeKind](#nodekind) |  |
| `usd` | number or null |  |

### One_CompanyAggregate_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [CompanyAggregate](#companyaggregate) |  |
| `meta` | [Meta](#meta) |  |

### One_CompanyEventExposure_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [CompanyEventExposure](#companyeventexposure) |  |
| `meta` | [Meta](#meta) |  |

### One_CompanyImpact_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [CompanyImpact](#companyimpact) |  |
| `meta` | [Meta](#meta) |  |

### One_CompanyNetwork_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [CompanyNetwork](#companynetwork) |  |
| `meta` | [Meta](#meta) |  |

### One_CompanyProfile_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [CompanyProfile](#companyprofile) |  |
| `meta` | [Meta](#meta) |  |

### One_DataFreshness_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [DataFreshness](#datafreshness) |  |
| `meta` | [Meta](#meta) |  |

### One_EventDetail_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [EventDetail](#eventdetail) |  |
| `meta` | [Meta](#meta) |  |

### One_EventImpact_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [EventImpact](#eventimpact) |  |
| `meta` | [Meta](#meta) |  |

### One_Evidence_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [Evidence](#evidence) |  |
| `meta` | [Meta](#meta) |  |

### One_Graph_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [Graph](#graph) |  |
| `meta` | [Meta](#meta) |  |

### One_ImpactHistory_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [ImpactHistory](#impacthistory) |  |
| `meta` | [Meta](#meta) |  |

### One_Scorecard_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [Scorecard](#scorecard) |  |
| `meta` | [Meta](#meta) |  |

### One_Storyline_

| Field | Type | Notes |
| --- | --- | --- |
| `data` | [Storyline](#storyline) |  |
| `meta` | [Meta](#meta) |  |

### Page

| Field | Type | Notes |
| --- | --- | --- |
| `limit` | integer |  |
| `next_cursor` | string or null | Send it as `cursor` for the next page. Null: end. |
| `total` | integer |  |

### PastScore

A score as it was on that day. Scores of two versions of the method are not comparable.

| Field | Type | Notes |
| --- | --- | --- |
| `confidence` | string or null |  |
| `event_ids` | list of string |  |
| `generated_at` | string |  |
| `method_version` | string |  |
| `score` | integer or null |  |
| `score_high` | integer or null |  |
| `score_low` | integer or null |  |

### Range

Low, central and high case. The ends are assumptions, not an error margin.

| Field | Type | Notes |
| --- | --- | --- |
| `central` | number or null |  |
| `high` | number or null |  |
| `low` | number or null |  |

### Reach

How much business of the S&P 500 an event touches. Each event alone: do not add two events.

| Field | Type | Notes |
| --- | --- | --- |
| `companies` | integer |  |
| `gain_musd` | number | Millions of dollars a year, central figure. |
| `loss_musd` | number |  |
| `rank` | integer | 1 is the event with the largest gains and losses together. |

### Region

One of: `africa`, `asia`, `europe`, `middle_east`, `north_america`, `latin_america`, `oceania`.

### Relation

One line of the whole network: `subject` is the company whose paper states the relation.

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null |  |
| `confidence` | [Confidence](#confidence) |  |
| `counterpart` | string | `country:TW`, `commodity:copper`, `company:NVDA`, or a plain name |
| `current` | boolean | False: the newest report does not name it again. |
| `evidence_class` | integer, has a default | 1 to 6, as in `KnownExposure`. (at least 1, at most 6, default `6`) |
| `evidence_ids` | list of string |  |
| `kind` | string | supplier, customer, contract_manufacturer, plant_in, sells_in, uses_commodity, makes_commodity |
| `known_from` | string or null, has a default | Day on which the paper with the sentence was published. The relation itself is often older. |
| `link` | string | confirmed_direct, confirmed_indirect, industry_level, inferred or unverified |
| `not_named_since` | string or null, has a default | Period of the newest report that no longer names it. Null: it still does, or there is no newer report. Not named is not proof that it ended. |
| `recorded_at` | string or null, has a default | When this engine first held the link. |
| `relation_id` | string, has a default | Stays the same when the evidence is renewed. (default ``) |
| `share` | number or null |  |
| `stated_by` | string | `own`: found in its own report. `counterpart`: in the other company's report. |
| `subject` | string |  |

### Relationship

One of: `direct`, `indirect`, `downstream`, `speculative`, `aggregate`.

### ReportFlow

Reports that arrived in the last day against the usual number, so that a silent loss shows.

| Field | Type | Notes |
| --- | --- | --- |
| `last_day` | integer |  |
| `low` | boolean |  |
| `usual` | number |  |
| `what` | string |  |

### ScoreBasis

What the score rests on. Parts of the total from 0 to 1, never probabilities.

| Field | Type | Notes |
| --- | --- | --- |
| `event_documented` | number | Events that official papers or market data show. The rest is known from the press only. |
| `size_from_own_figures` | number | Sizes that use figures of the company's own filings. The rest are averages and assumptions. |

### ScoreDriver

One event that reaches the company, in percent of a year's sales.

| Field | Type | Notes |
| --- | --- | --- |
| `basis` | string |  |
| `confidence` | [Confidence](#confidence) |  |
| `counted` | number | Part of the event that counts. News of the same kind at the same place counts 1, then 0.5, then 0.25 and so on. The figures here are already reduced. |
| `direction` | [Direction](#direction) |  |
| `event_id` | string |  |
| `evidence_ids` | list of string |  |
| `kind` | string | `measure`: figures of the engine. `news`: a rough rule for a news event. `chain`: news that hits a customer or supplier. |
| `negative_pct_sales` | [Range](#range) |  |
| `path` | list of string | From the event to the company: country, commodity or other company in between. |
| `positive_pct_sales` | [Range](#range) |  |
| `title` | string |  |
| `why` | string |  |

### ScoreMethod

| Field | Type | Notes |
| --- | --- | --- |
| `combination` | string |  |
| `documentation` | string |  |
| `limits` | list of string |  |
| `news` | string |  |
| `not_a_probability` | string |  |
| `score` | string |  |
| `version` | string |  |

### ScorePart

Everything that reaches the company in the same way.

| Field | Type | Notes |
| --- | --- | --- |
| `drivers` | integer |  |
| `negative_pct_sales` | number |  |
| `part` | number | Of the sum of both sides, from 0 to 1. |
| `positive_pct_sales` | number |  |
| `reach` | string | direct, or indirect: a customer or supplier is hit. |
| `through` | string | How it works, such as `import duty` or `input price`. |
| `timing` | [Timing](#timing) or null, has a default |  |

### ScoreRow

| Field | Type | Notes |
| --- | --- | --- |
| `better_than_pct` | integer or null | Share of S&P 500 companies with a lower score. |
| `change` | integer or null | Against the day in `compared_with`. |
| `confidence` | [Confidence](#confidence) |  |
| `name` | string |  |
| `score` | integer or null | 0 is heavy pressure from current events, 50 is neutral, 100 is strong support. A size, never a probability. Null: nothing is known. (at least 0, at most 100) |
| `score_high` | integer or null |  |
| `score_low` | integer or null |  |
| `sector` | string |  |
| `ticker` | string |  |

### ScoreSide

| Field | Type | Notes |
| --- | --- | --- |
| `magnitude` | integer | Size on the scale of `method.magnitude`. (at least 0, at most 100) |
| `pct_sales` | number | Sum in percent of a year's sales, central figure. |

### Scorecard

| Field | Type | Notes |
| --- | --- | --- |
| `better_than_pct` | integer or null | Share of S&P 500 companies with a lower score. |
| `change` | integer or null | Against the day in `compared_with`. |
| `compared_with` | string or null |  |
| `confidence` | [Confidence](#confidence) |  |
| `could_come_next` | list of [ComingEvent](#comingevent) |  |
| `drivers` | list of [ScoreDriver](#scoredriver) | Largest first, at most 25. |
| `drivers_total` | integer |  |
| `made_of` | list of [ScorePart](#scorepart), has a default | Largest first. The rows add up to `positive` and `negative`. (default `[]`) |
| `method` | [ScoreMethod](#scoremethod) |  |
| `name` | string |  |
| `negative` | [ScoreSide](#scoreside) or null |  |
| `part_from_figures` | number or null | How much of the total comes from figures of the engine. The rest is a rough rule for news. |
| `positive` | [ScoreSide](#scoreside) or null | Null when there is no score: unknown is not zero. |
| `rests_on` | [ScoreBasis](#scorebasis) or null, has a default |  |
| `score` | integer or null | 0 is heavy pressure from current events, 50 is neutral, 100 is strong support. A size, never a probability. Null: nothing is known. (at least 0, at most 100) |
| `score_high` | integer or null |  |
| `score_low` | integer or null |  |
| `score_without_news` | integer or null | Only measures with figures of the engine. |
| `sector` | string |  |
| `ticker` | string |  |

### SectorEventExposure

| Field | Type | Notes |
| --- | --- | --- |
| `companies` | integer |  |
| `companies_by_direction` | map of name to integer |  |
| `costs_usd` | [Range](#range) |  |
| `event` | [EventRef](#eventref) |  |
| `gains_usd` | [Range](#range) |  |
| `most_affected` | list of [EventCompanyCell](#eventcompanycell) |  |
| `sales_at_risk_usd` | [Range](#range) |  |

### SectorTotals

| Field | Type | Notes |
| --- | --- | --- |
| `costs_usd` | [Range](#range) |  |
| `gains_usd` | [Range](#range) |  |
| `sales_at_risk_usd` | [Range](#range) |  |
| `sector` | string |  |

### Share

| Field | Type | Notes |
| --- | --- | --- |
| `as_of` | string or null, has a default |  |
| `name` | string |  |
| `share` | number or null |  |

### SourceState

| Field | Type | Notes |
| --- | --- | --- |
| `expected_every_hours` | number or null |  |
| `last_success` | string or null |  |
| `name` | string |  |
| `newest_item` | string or null |  |
| `status` | string |  |

### Step

| Field | Type | Notes |
| --- | --- | --- |
| `age_hours` | number or null |  |
| `at` | string or null |  |
| `step` | string | newest_report, collected, events_built or scores_built |

### StoryStep

| Field | Type | Notes |
| --- | --- | --- |
| `at` | string |  |
| `event_id` | string or null |  |
| `independent_sources` | integer |  |
| `part` | string or null | The side it shows: fighting, talks, politics and so on |
| `publisher` | string or null |  |
| `speaker` | string or null | The country that speaks in the headline |
| `title` | string |  |
| `url` | string or null |  |

### Storyline

Events that belong together, such as one conflict, with what happened in it.

| Field | Type | Notes |
| --- | --- | --- |
| `countries` | list of string |  |
| `developments` | list of [StoryStep](#storystep) |  |
| `event_ids` | list of string |  |
| `first_seen` | string |  |
| `independent_sources` | integer |  |
| `kind` | string | How it was found, for example `dispute` or `topic` |
| `latest_development` | string |  |
| `storyline_id` | string |  |
| `title` | string |  |

### Timing

When an effect starts and how long it lasts. Not part of the score.

| Field | Type | Notes |
| --- | --- | --- |
| `known_from` | string | `measured` on past cases, `definition` of the measure, or `judgement` |
| `lasts` | string |  |
| `starts` | string |  |

### VersionChange

| Field | Type | Notes |
| --- | --- | --- |
| `assessed_at` | string |  |
| `change_central_usd` | number or null | Profit effect against the version before. |
| `engine_commit` | string or null |  |
| `profit_effect_usd` | [Range](#range) or null |  |
| `record_hash` | string | Hash of the entry in the tamper-evident record. |
| `sales_at_risk_usd` | [Range](#range) or null |  |
| `version` | integer |  |
