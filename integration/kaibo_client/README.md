# A stand-in for kaibo

This small program plays the part of kaibo in tests. It is not kaibo. It sends no orders. Kaibo itself was not changed.

It imports only the client from `sdk/python`.

| File | What it does |
| --- | --- |
| `kaibo_client/questions.py` | The questions that kaibo has, each answered with the client |
| `kaibo_client/reader.py` | Reads context beside the trading loop and keeps it in its own file |
| `kaibo_client/trading.py` | A fake trading loop with invented prices. It does not know the reader |
| `tests/fixture_data.py` | Makes a small data folder. **All of it is invented test data** |
| `tests/api_process.py` | Starts the real API over that folder |

## Run it

```
export KAIBO_INTEL_API_KEY=... PYTHONPATH=sdk/python/src:integration/kaibo_client
python -m kaibo_client --url http://127.0.0.1:8321 --ticker DAL --event hormuz-oil-shock-2026
python -m kaibo_client.reader --url http://127.0.0.1:8321 --out context.jsonl DAL XOM
```

## Test it

```
python -m pytest integration/kaibo_client/tests
```

`test_kaibo_workflow.py` asks the questions to the real server. The scorecards in the test data are made by the real `globalintel.scorecard`.

`test_kaibo_webhooks.py` lets the real sender deliver notes to a small receiver that checks them with the client: a second try after an error, a double, a changed body, a new secret.

`test_kaibo_failures.py` breaks the API in many ways while the fake loop trades: down, slow, wrong key, no permission, too many requests, old data, missing parts, missing or damaged scorecards, damaged answers, killed. Each time the decisions must be the same as without a reader, byte for byte, and no day of the loop may wait.
