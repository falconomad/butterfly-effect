# Transmission: how an event reaches a company

`python -m globalintel.transmission` writes `DATA/site/channels.json`. It holds every file in `shocks/` and every scenario case that has channels.

## One event

```
{"event_id", "title", "status", "scenario": true|false, "channels": [types],
 "nodes": [{"id", "kind", "name", "usd_m"}],
 "edges": [{"from", "to", "usd_m", "effect", "measure", "evidence_class", "link"}],
 "not_shown": {kind: {"count", "usd_m"}},
 "conditions": [{"mechanism", "claim", "finding", "check", "sources"}]}
```

Dollars are millions a year, central figure. `null` means that we name the step but do not estimate it. Node kinds: `event`, `country`, `goods`, `industry`, `company`, `buyers`, `channel`, `further`.

## Four kinds of effect

| `effect` | Meaning | `evidence_class` |
| --- | --- | --- |
| `direct` | The event hits the buyer, seller or maker itself | first step: `fact` or `reported`; later steps: `inference` |
| `indirect` | Suppliers pass it on (half of it) | `inference` |
| `downstream` | It may reach households | `hypothesis` |
| `speculative` | Prices, interest rates, an answer from the other country | `hypothesis`, no dollars |

- The first step is `fact` when the event file has an official source, else `reported`. It is `scenario` when the event is not in force or is a case. The word is about the event, not about our dollar figure. All dollars are worked out by us.
- `link` on an edge to a company: `confirmed_direct` (from a filing), `inferred` or `industry_level`.

## Where the dollars come from

The same functions as the numbers per stock. A test checks that the edges to a company add up to the engine's figure, when all edges are kept.

- Goods are BEA industries, not single products.
- `measure` says what an edge counts. Do not add edges with different measures. Do not add steps of a chain: they are the same money further along.
- We keep the 8 largest countries, 10 goods, 12 industries and 15 companies, and the largest edges between them. `not_shown` sums the rest. So the edges shown do not add up to the total.
- For demand, a company's figure is split over its industries by size of business.

## Conditions

`data/mechanisms.csv` lists what would weaken a link, with a source that was opened. `finding` is what that source found, in our words. Most were read as an abstract or summary, not in full. They come from other times and countries, so they show direction, not a rule.
