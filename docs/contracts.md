# Module contracts, version 1

Every module reads and writes the files below, so that parts can be built and tested alone.
Python 3.12, standard library first, pandas/numpy allowed, no new dependency without a reason.
Runtime data lives outside the repository: `DATA` (default `/home/user/kgi-data/live`), and what the
interface reads is in `DATA/site/*.json`. The document store is SQLite (`store.py`, append-only).

Evidence words, used everywhere in `evidence_class`:
`fact` (official or company document says it), `reported` (press says it), `inference` (we derive it),
`hypothesis`, `scenario`. Company links also carry `link`: `confirmed_direct`, `confirmed_indirect`,
`industry_level`, `inferred`, `unverified`.

Every record that states something has `sources`: a list of
`{"url", "publisher", "title", "published_at", "retrieved_at", "official": true|false, "language"}`.
Times are UTC ISO 8601. Unknown is `null`, never a guess. Numbers are never invented.

| File in DATA/site | Written by | Content |
| --- | --- | --- |
| `events.json` | `events.py` | World and policy events with their history |
| `series.json` | `markets.py` | Prices, rates, ship traffic, with date and source |
| `relations.json` | `geopolitics.py` | Country pairs and actors, and how they changed |
| `companies.json` | `graph.py` | Profile of each S&P 500 company |
| `links.json` | `graph.py` | Supplier, customer, plant, commodity and country links with evidence |
| `channels.json` | `transmission.py` | Per event: the steps from event to industry to company |
| `impacts/<id>.json`, `impacts.json` | `impact_page.py` | Numbers per stock (exists) |
| `scorecards.json` | `scorecard.py` | One score per company with the events behind it (`docs/scorecard.md`) |
| `chains.json` | `chains.py` | What may follow an event (`docs/chains.md`) |
| `scenarios.json` | `scenarios.py` | Conditional cases per event |
| `hypotheses.json` | `hypotheses.py` | Questions, tests and verdicts |
| `whatif.json` | `whatif.py` | Effect per stock of a step in duty, prices, rates, orders |
| `reactions.json` | `reactions.py` | What prices did around an event |
| `forecasts.json` | `ledger.py` | What we said, when, and how it turned out |
| `health.json` | `health.py` | Sources, last success, stale or failed jobs, versions, evaluation |

These files are internal and can change. Other programs read the API instead: `openapi/v1.json`, described in `docs/api/`. It has its own shapes, so a change here does not break a reader.

## Event

```
{"event_id", "title", "category", "summary", "evidence_class",
 "countries": [ISO2], "actors": [names], "organisations": [], "companies": [tickers], "location",
 "first_seen", "first_public", "latest_development",
 "verification": "official|corroborated|single_source|disputed",
 "status": "new|developing|escalating|de-escalating|reversed|resolved|dormant",
 "dimensions": {"severity", "novelty", "escalation", "credibility", "uncertainty", "economic_significance"},
 "history": [{"at", "kind": "new_event|new_development|repeat|new_evidence|material_change|official_confirmation|contradiction|reversal", "title", "sources"}],
 "independent_sources", "languages", "related": [event_ids], "impact_id": null|shock file id, "sources"}
```

Dimensions are 0 to 1 or null, kept apart, never merged into one score. Each has a one-line rule in
the module's document. `category` is one of: conflict, diplomacy, sanctions, tariff, export_control,
politics, election, trade_agreement, resource_disruption, infrastructure_attack, shipping,
regulation, central_bank, economic_policy, macro_data, disaster, corporate, technology.

An event also has `title_from`: `headline`, `data` (put together by a fixed rule, because no headline is
in English) or `editor`. `events.json` also has `method` (`fixed rules`, or a text that names the AI
edits) and `moved`: an id shown earlier -> the id it is part of now. The time of a file is
`generated_at` or `built_at`.

## Company link

```
{"from", "to", "kind": "supplier|customer|contract_manufacturer|plant_in|sells_in|uses_commodity|makes_commodity|competitor",
 "link", "confidence": "high|medium|low", "as_of", "valid_from", "quote", "sources"}
```
Tickers for S&P 500 companies, ISO2 for countries (`country:TW`), `commodity:copper`, else a plain name.

## Rules

- A source that fails must not stop the others; it is reported in `health.json`.
- Nothing is overwritten silently: histories are appended.
- No order, portfolio or strategy output. The engine never talks to kaibo.
- Plain English in every string the reader sees: short sentences, no em-dashes.
