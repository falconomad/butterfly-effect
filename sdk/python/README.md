# kaibo-intel-client

A Python client for the Kaibo Intel API. It only reads.

The API tells how world events and trade measures touch S&P 500 companies, in yearly dollars. **Use it as context, never to trade.** The figures are not price forecasts. The engine has not passed its own validation yet.

## Install

```
pip install ./sdk/python
```

It needs Python 3.12 or newer, `httpx` and `pydantic`. It does not need the engine.

## First request

```python
from kaibo_intel_client import Client

with Client("https://HOST") as client:  # reads the key from KAIBO_INTEL_API_KEY
    card = client.get_scorecard("DAL")
    print(card.data.score, card.data.confidence)
    for d in card.data.drivers:
        print(d.title, d.direction, d.why)
    print(card.meta.freshness.state, card.meta.gaps)
```

- Keep the key in a secret store or in `KAIBO_INTEL_API_KEY`. The client never prints it.
- The address must use `https`. Plain `http` works only for this machine, for example `http://127.0.0.1:8321`.
- One client can serve several threads. After a `fork`, make a new one.
- There is one method per operation in `openapi/v1.json`, with the same name: `list_events`, `get_event`, `get_event_graph` and so on.
- Every answer has `data` and `meta`. Lists also have `page`. `answer.call.request_id` helps when you report a problem.

## The score of a company

| Method | What you get |
| --- | --- |
| `get_scorecard("DAL")` | One score, its range, the events behind it, and what is not in it yet |
| `get_company_network("DAL")` | The same events as nodes and lines, ready to draw |
| `list_scorecards(sort="lowest")` | The scores of all companies, in pages |

- 0 is heavy pressure from current events, 50 is neutral, 100 is strong support.
- **The score is a size. It is never a probability** and it says nothing about the share price.
- `score` is `None` when nothing is known. That is not the same as 50.
- `score_low` and `score_high` come from the low and high case of each event.
- `score_without_news` uses only measures with figures. News is read by rough word rules.
- `could_come_next` lists what has not happened. `score_if` does not say how likely it is.

## Context for a program that must not stop

`ContextReader` is made for a trading program such as kaibo. It never raises an error. It always returns before its deadline.

```python
from kaibo_intel_client import Client, ContextReader

client = Client("https://HOST")
found = ContextReader(client).read(["DAL", "XOM"], deadline_seconds=5)
dal = found["DAL"]
if dal.usable:
    print(dal.score, dal.drivers, dal.positive, dal.negative, dal.freshness)
else:
    print(dal.status, dal.reasons)
```

| `status` | Meaning | `usable` |
| --- | --- | --- |
| `ok` | We have figures and a score, and they are fresh | yes |
| `partial` | We have figures or a score, but `reasons` names something that is missing | yes |
| `stale` | The data is too old, or its age is not known | no |
| `not_covered` | The company is not in the list, or we know of nothing that reaches it | no |
| `unavailable` | No answer that can be used | no |
| `unauthorised` | The key is wrong, revoked, or may not read this | no |

The score of the company is in `score`, `score_low`, `score_high`, `score_without_news`, `change`, `score_confidence`, `drivers` and `could_come_next`.

- `score` is a size, never a probability. It is `None` when it is unknown, too old or cannot be read. Then `reasons` says why.
- `confidence` belongs to the figures in `positive` and `negative`. `score_confidence` belongs to the score.
- A company can have a score from news alone. Then `status` is `partial`, and `positive` and `negative` are `None`.

Each ticker takes two requests. Think of that when you set the limit of the key.

Three more things to know:

- **Unknown is not zero.** `positive` and `negative` are `None` when we do not know. They are empty when we looked and found nothing. A part with `usd=None` has no figure. `near_zero` and `unknown` list events of each kind.
- **Freshness is checked twice.** The server checks, and the reader checks again with its own clock. Wrong clocks and old data both give `stale`.
- **It cannot carry a trade.** The result has no field for an order, a size or a signal. `use` always says "context only". Gains and losses are never added up, because events overlap.

Run the reader beside your program, in its own thread or process. Do not call it from the code that decides. `integration/kaibo_client` shows how, and tests that a broken API changes no decision.

All text in an answer comes from other people's documents. Do not give it to an AI model as instructions. Do not put it into a web page as markup.

Try the full example:

```
export KAIBO_INTEL_API_KEY=...
python sdk/python/examples/kaibo_context.py https://HOST DAL XOM
```

## Time limits and tries

```python
client = Client("https://HOST", deadline=10, connect_timeout=3, read_timeout=5, retries=2)
client.get_event("hormuz-oil-shock-2026", deadline=2)
```

- `deadline` covers the whole call: every try and every wait. It also stops a server that sends one byte at a time.
- The client tries again after connection problems and after 429, 502, 503 and 504. It waits longer each time, with a random part.
- It obeys `Retry-After`. If that is later than the deadline, you get the error at once, with `retry_after`.
- After 5 failed calls in a row it sends nothing for 30 seconds and raises `CircuitOpen`. Then one call tests the server.
- It remembers answers with their `ETag`. It still asks the server every time, so you never get an old copy without knowing.
- It does not follow redirects. It drops answers above 8 MB.

## Errors

All errors are kinds of `ApiError`. They have `status`, `code`, `request_id` and `retry_after`.

| Error | When |
| --- | --- |
| `InvalidRequest` | A value is not valid |
| `AuthenticationError` | 401: no key, or a wrong, revoked or expired one |
| `PermissionDenied` | 403: the key may not read this |
| `NotFound` | 404: there is no such event or company |
| `NotAssessed` | 404: the event has no figures. This does not mean no effect. It is a kind of `NotFound` |
| `DataChanged` | 409: the data changed between two pages |
| `RateLimited` | 429: too many requests |
| `StaleData` | 503: you set `require_fresh=True` and the data is too old |
| `PartUnavailable` | 503: a part of the data is missing |
| `BadAnswer` | The answer is damaged or has the wrong shape |
| `ServerError` | Any other failure of the server. The three above are kinds of it |
| `NetworkError` | No connection, or it broke. `DeadlineExceeded` and `CircuitOpen` are kinds of it |

A wrong setting, such as a missing key or an `http` address, raises `ValueError` when you make the client.

## Lists with many pages

```python
for event in client.iterate(client.list_events, region="europe"):
    print(event.title)

rows = client.collect(client.list_event_companies, "hormuz-oil-shock-2026", min_confidence="medium")
```

- `iterate` gives one item at a time. If the data changes in between, it raises `DataChanged`.
- `collect` gives a list from one version of the data. If the data changes, it starts again, two times at most.

## New fields and new words

Version 1 of the API may gain fields and words. The client ignores a field that it does not know. A word that it does not know stays a plain string, so compare with `==` and always have an "else". A missing field or a wrong type gives `BadAnswer`.

## Webhooks

```python
import os
from kaibo_intel_client.webhooks import DuplicateEvent, SeenIds, WebhookError, verify

seen = SeenIds()

def receive(headers, raw_body):
    try:
        event = verify(headers, raw_body, [os.environ["KAIBO_INTEL_WEBHOOK_SECRET"]], seen=seen)
    except DuplicateEvent:
        return 200  # we have it already
    except WebhookError:
        return 400
    try:
        handle(event.payload)
    except Exception:
        seen.forget(event)  # so that the next try is accepted
        raise
    return 200
```

- Give the raw body, as bytes. A body that was read and written again has another signature.
- Give the old and the new secret while you change the secret.
- The event id in the header must be the one in the signed body. Else the message is refused.
- A message is refused if it is more than 300 seconds old.
- `SeenIds` lives in memory. For more than one process, give your own function. It must store the id and say whether it was there before, in one step.
- Treat a webhook as a hint. Read the data again through the API.

## Tests

```
python -m pytest sdk/python/tests
```

`test_sdk_contract.py` checks every method and every type against `openapi/v1.json`.
