# Butterfly Effect

Records official US trade and technology actions, groups them into events with stages, and
estimates what each event costs or puts at risk for every S&P 500 company, in dollars.
It does not forecast share prices. It is separate from kaibo: no orders, no trading keys, no
writes to kaibo.

Rules that the code enforces:

- Every document keeps two times: when it was published and when we first received it.
- Received documents are never changed or deleted. A changed source adds a new version.
- Only free sources.

## Use

```
uv sync
uv run python -m globalintel.cli backfill --db events.db     # once
uv run python -m globalintel.cli daily --db events.db        # every day
uv run python -m globalintel.cli page --db events.db --out index.html
uv run python -m globalintel.accounts --help                   # company accounts
uv run python -m globalintel.impact tables                    # once: trade and industry tables
uv run python -m globalintel.impact run --out results         # every event in shocks/, all stocks
uv run python -m globalintel.impact_page --results results --out site
uv run pytest
```

The historical test is described in `study/PLAN.md`. Price data is not in this repository, because
its source states no licence (`docs/prices.md`).

Impact numbers: `docs/impact.md`. Events: `docs/shocks.md`. Contains data from CEPII BACI (Etalab Open
Licence 2.0), the US Bureau of Economic Analysis, the US Census Bureau and SEC filings.
