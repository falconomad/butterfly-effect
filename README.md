# Kaibo Intel

Follows world events and official trade actions, and estimates what each one costs, brings or puts at
risk for every S&P 500 company, in dollars and in percent of sales. It does not forecast share
prices. It is separate from kaibo: no orders, no trading keys, no writes to kaibo.

Rules that the code enforces:

- Every document keeps two times: when it was published and when we first received it.
- Received documents are never changed or deleted. A changed source adds a new version.
- Every figure and link says what it rests on: official or company document, press, our estimate,
  or what-if.
- Only free sources.

## Parts

| Part | Code | Description |
| --- | --- | --- |
| Official documents and world news, grouped into events | `events*.py`, `sources/` | `docs/news.md` |
| Duty rates read from official announcements | `drafts*.py` | `docs/drafts.md` |
| Numbers per stock | `impact.py`, `shocks/` | `docs/impact.md`, `docs/shocks.md` |
| Supply loss, freight, rates, currency, demand | `impact.py`, `transmission.py` | `docs/transmission.md` |
| What-if cases and the calculator | `scenarios.py`, `whatif.py` | `docs/scenarios.md` |
| Suppliers, customers, plants, materials | `graph*.py`, `data/links.csv` | `docs/graph.md` |
| Relations between countries | `geopolitics.py` | `docs/relations.md` |
| Prices, rates, ship traffic, price reactions | `markets.py`, `reactions.py` | `docs/markets.md` |
| Tests of ideas and the record of our numbers | `hypotheses.py`, `ledger.py` | `docs/validation.md`, `docs/ledger.md` |
| The app | `app_build.py`, `app/` | `docs/app.md` |
| One score per company | `scorecard.py`, `chains.py` | `docs/scorecard.md`, `docs/chains.md` |
| The public page | `network_page.py`, `page_files.py`, `network/` | `docs/design.md`, `docs/app.md` |
| The API: send a ticker, get a scorecard | `webapi/`, `openapi/`, `sdk/python` | `docs/api/README.md` |
| Market sentiment: how news about a company is worded. Apart from the score | `sentiment/`, `network/sentiment.js` | `docs/sentiment.md` |
| Daily run, health | `pipeline.py`, `health.py` | `docs/operations.md`, `docs/daily-job.md` |
| Hourly news run on GitHub | `seed.py`, `scripts/hourly.sh` | `docs/hourly.md` |
| Upgrade of the engine: baseline, weaknesses, changes of method | `study/recall/` | `docs/upgrade/PROGRESS.md` |
| Exchange rates and raw material prices against a year ago | `swings.py` | `docs/swings.md` |
| Sizes of wars and disasters, from past trade | `study/sizes/measure.py` | `docs/event-sizes.md` |

How the parts fit together: `docs/contracts.md`. How good it is: `docs/evaluation.md`. How kaibo could
read it later: `docs/api/kaibo.md` and `docs/kaibo-integration.md`.

**The score and the API are a preview.** They are not validated, and the API is not hosted anywhere. The score is
a size, not a probability.

## Use

```
uv sync
uv run python -m globalintel.pipeline steps                 # what the daily run does
uv run python -m globalintel.pipeline daily --data DATA     # collect, calculate, build the app
uv run python -m globalintel.impact tables                  # once: trade and industry tables
uv run python -m globalintel.webapi serve --data DATA       # the API on this machine, see docs/api
uv run pytest
```

Price data is not in this repository, because its source states no licence (`docs/prices.md`).
Contains data from CEPII BACI (Etalab Open Licence 2.0), The GDELT Project
(https://www.gdeltproject.org/), the US Bureau of Economic Analysis, the US Census Bureau, IMF
PortWatch, SEC filings (partly through `alea-institute/kl3m-data-edgar-10-k`, CC BY 4.0) and Natural
Earth.
