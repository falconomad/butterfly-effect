# Examples

Real answers over the data of 26 December 2026, asked from a test server on one machine. `...` marks what was cut. The numbers change with the data. Preview: not validated.

In all of them:

```
export KAIBO_INTEL_API_KEY=...
api() { curl -sS -H "Authorization: Bearer $KAIBO_INTEL_API_KEY" "http://127.0.0.1:8321/api/v1$1"; }
```

## One scorecard

`api /companies/DAL/scorecard`

```json
{"data": {
  "ticker": "DAL", "name": "Delta Air Lines", "sector": "Industrials",
  "score": 18, "score_low": 14, "score_high": 40, "change": null, "better_than_pct": 1,
  "confidence": "medium", "compared_with": null, "score_without_news": 18,
  "positive": {"magnitude": 0, "pct_sales": 0.0},
  "negative": {"magnitude": 64, "pct_sales": 3.5259},
  "part_from_figures": 0.98, "drivers_total": 13,
  "drivers": [
    {"event_id": "hormuz-oil-shock-2026", "title": "Oil price rise after the Strait of Hormuz closed, 2026",
     "kind": "measure", "direction": "negative",
     "positive_pct_sales": {"low": 0.0, "central": 0.0, "high": 0.0},
     "negative_pct_sales": {"low": 0.0, "central": 3.365, "high": 6.571},
     "counted": 1.0, "path": ["hormuz-oil-shock-2026", "mechanism:input_price", "company:DAL"],
     "why": "Own costs for dearer goods", "basis": "Company filing and industry estimate",
     "confidence": "medium", "evidence_ids": ["src_36e119eb383d5143", "..."]},
    {"event_id": "ev-20261212-34e8479c20",
     "title": "Russian crude output falls to lowest since 2003 after Ukraine strikes refineries",
     "kind": "news", "direction": "negative",
     "negative_pct_sales": {"low": 0.02326, "central": 0.06977, "high": 0.2093}, "...": "...",
     "path": ["ev-20261212-34e8479c20", "commodity:diesel_and_fuel", "company:DAL"],
     "why": "Less supply: its industry buys it.", "confidence": "low"},
    "... 11 more"],
  "could_come_next": [
    {"event_id": "russia-oil-buyers-duties-2026", "kind": "measure", "status": "On hold", "score_if": 18,
     "why": "Not in force. It is not in the score.", "...": "..."}, "..."],
  "method": {"version": "1", "score": "50 + (positive magnitude - negative magnitude) / 2", "...": "..."}},
 "meta": {
  "api_version": "v1", "release_stage": "preview", "generated_at": "2026-12-26T17:30:15+00:00",
  "data_version": "65af8e216186df243dd2", "model_version": "0.1.0+7ea3bb646d2b",
  "freshness": {"state": "fresh", "as_of": "2026-12-26T14:26:07+00:00",
                "fresh_until": "2026-12-28T02:26:07+00:00", "max_age_hours": 36},
  "complete": true, "gaps": [],
  "notice": "Research information. It is not a forecast of prices, not a probability and not an instruction to trade."}}
```

`change` is null because this was the first day with scores.

## A company without a score

`api /companies/COR/scorecard`

```json
{"data": {"ticker": "COR", "name": "Cencora", "score": null, "score_low": null, "score_high": null,
          "confidence": "insufficient", "drivers_total": 0, "drivers": [], "...": "..."}, "meta": {"...": "..."}}
```

We know of nothing that reaches it. That is not a good score and not 50.

## The companies under the most pressure

`api '/scorecards?limit=2'`

```json
{"data": [
  {"ticker": "LUV", "name": "Southwest Airlines", "sector": "Industrials", "score": 17, "score_low": 13,
   "score_high": 41, "change": null, "better_than_pct": 0, "confidence": "medium"},
  {"ticker": "ROST", "name": "Ross Stores", "sector": "Consumer Discretionary", "score": 17, "score_low": 14,
   "score_high": 21, "change": null, "better_than_pct": 0, "confidence": "low"}],
 "page": {"total": 503, "limit": 2, "next_cursor": "WzIs..."}, "meta": {"...": "..."}}
```

The next page: the same address with `&cursor=WzIs...`.

## The network of a company

`api /companies/DAL/network`

```json
{"data": {"company": {"ticker": "DAL", "...": "..."}, "score": 18,
  "nodes": [
    {"id": "event:ev-20261212-34e8479c20", "kind": "event", "name": "Russian crude output falls to lowest ..."},
    {"id": "commodity:diesel_and_fuel", "kind": "commodity", "name": "diesel and fuel"},
    {"id": "company:DAL", "kind": "company", "name": "Delta Air Lines"}, "..."],
  "edges": [
    {"source": "event:ev-20261212-34e8479c20", "target": "commodity:diesel_and_fuel", "direction": "negative",
     "positive_pct_sales": 0.0, "negative_pct_sales": 0.06977, "event_ids": ["ev-20261212-34e8479c20"]},
    "..."]}, "meta": {"...": "..."}}
```

## One company and one event, gains and losses apart

`api /companies/DAL/impact/hormuz-oil-shock-2026`

```json
{"data": {
  "assessment": {"direction": "mixed", "positive_magnitude": 50, "negative_magnitude": 66,
                 "net_direction": "negative", "overall_magnitude": 66, "confidence": "medium",
                 "time_horizon": "medium_term", "coverage": "estimated"},
  "figures": {"profit_effect_usd": {"low": 0.0, "central": -2132000000.0, "high": -4163000000.0},
              "sales_at_risk_usd": null, "...": "..."},
  "exposures": [
    {"type": "own_costs", "direction": "negative", "usd": -2703000000.0, "...": "..."},
    {"type": "supply_chain", "direction": "negative", "usd": -39860000.0, "...": "..."},
    {"type": "gain", "direction": "positive", "usd": 610700000.0, "...": "..."}],
  "assumptions": ["All changes are measured from $72, the Brent price at the end of February 2026 before the closure.", "..."],
  "...": "..."}, "meta": {"...": "..."}}
```

The figures are for one full year, before the company raises prices. The scorecard uses the net of both sides, here 3.365% of sales.

## The same event and a company without a link

`api /companies/COR/impact/hormuz-oil-shock-2026`

```json
{"data": {"assessment": {"direction": "unknown", "positive_magnitude": null, "negative_magnitude": null,
          "confidence": "insufficient", "coverage": "no_link_found", "...": "..."},
  "uncertainties": ["Our data shows no link. That does not prove that there is none.", "..."],
  "...": "..."}, "meta": {"...": "..."}}
```

## News

`api '/events?type=news&min_severity=0.8&limit=1'`

```json
{"data": [{"event_id": "ev-20261212-3f0f8a7ac9", "type": "news",
  "title": "Ebola death toll surpasses 7,000 in DR Congo", "category": "disaster", "status": "developing",
  "verification": "corroborated", "confidence": "medium", "countries": ["CD"],
  "dimensions": {"severity": 1.0, "novelty": 0.63, "escalation": 1.0, "credibility": 0.9,
                 "uncertainty": 0.4, "economic_significance": 0.05},
  "assessment_id": null, "in_effect": null, "...": "..."}],
 "page": {"total": 5, "limit": 1, "next_cursor": "..."}, "meta": {"...": "..."}}
```

## An event without figures

`api /events/ev-20261212-34e8479c20/impact` gives 404:

```json
{"error": {"code": "not_assessed",
  "message": "Event ev-20261212-34e8479c20 has no figures per company yet. This is not a zero effect.",
  "retryable": false, "details": [], "freshness": null}, "request_id": "cb982d12a3030080943915dd"}
```

## A wrong parameter

`api '/events?statu=new'` gives 400:

```json
{"error": {"code": "invalid_request", "message": "A parameter is not known here.", "retryable": false,
  "details": ["statu: unknown"], "freshness": null}, "request_id": "cb82f1abc86f322564f7a43e"}
```

## With the Python client

```python
from kaibo_intel_client import Client

with Client("http://127.0.0.1:8321") as client:  # reads the key from KAIBO_INTEL_API_KEY
    card = client.get_scorecard("DAL")
    print(card.data.score, card.data.confidence, card.meta.freshness.state)
```
