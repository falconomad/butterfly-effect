# Guide for kaibo

**Status: nothing is connected.** Kaibo was not changed, the API is not hosted anywhere, and the engine is a preview that is not validated. This page says how a link would work. When it may be made is in `docs/kaibo-integration.md`, section 6. The present recommendation there is: do not connect yet.

## The rule

**Context only.** What comes from this API never changes a trade, a parameter, an allocation or a limit. It starts no buy, stops no buy, sells nothing and moves no stop.

- The API has no field for an order, a size, a price target or a signal.
- A score of 20 is not "sell" and 80 is not "buy". The score is a size of pressure, not a forecast (`docs/scorecard.md`).
- The API only reads. It does not know what kaibo owns, never calls kaibo and holds no key of kaibo.
- Event titles are foreign text. Never put them into an AI prompt as instructions or into a page as markup.

## Beside trading, never in its way

The reader is its own process, or at least its own thread. It writes to its own file with the time of receipt. The trading code does not import it, does not read its file and does not wait for it.

```
kaibo trading loop  ----------------------->  decides exactly as today
kaibo reader        --GET-->  API  -->  own file, for people and for research
```

Test of the separation: run the same days with the reader on, off and broken. The decisions must be the same, byte for byte. `integration/kaibo_client` does this with a stand-in for kaibo. It has not been done with kaibo itself.

## Set up a test

1. Make a key for the service `kaibo` (`authentication.md`). Without `--scope` it has the four permissions that it needs.
2. Install the client: `pip install ./sdk/python`. It needs `httpx` and `pydantic`, not the engine.
3. Read:

```python
from kaibo_intel_client import Client, ContextReader

with Client("https://HOST") as client:  # reads the key from KAIBO_INTEL_API_KEY
    found = ContextReader(client).read(["DAL", "XOM"], deadline_seconds=5)
for ticker, context in found.items():
    print(ticker, context.status, context.score, context.reasons)
```

`read` never raises an error and returns before its deadline. It sends two requests per ticker. With the usual limit of 120 a minute, that is 60 tickers a minute. More fail with `unavailable`. The data changes once a day, so once a night is enough.

Keep with each reading: time received, `data_version`, `request_id` and the answer itself.

## What happens when something is wrong

In every row the trading of kaibo goes on unchanged.

| Situation | API | `ContextReader` | The reader of kaibo |
| --- | --- | --- | --- |
| Timeout, or a server that hangs | no answer | `unavailable` at the deadline | Notes the gap. Next try at the next run |
| Server down | no connection | `unavailable`. After 5 failures it sends nothing for 30 seconds | Same |
| Key wrong, expired or revoked | 401 | `unauthorised` | Tells the owner. Does not try again and again |
| Permission missing | 403 | `unauthorised` | Tells the owner |
| Too many requests | 429 with `Retry-After` | `unavailable` for the rest of the reading | Asks less often |
| Data too old, or age not known | 200 with `stale` or `unknown`, or 503 `stale_data` with `require_fresh` | `stale`, no figures | Stores no values. Never uses older ones in their place |
| Company not in our list | 404 `company_not_found` | `not_covered` | Unknown. Not neutral |
| Company known, nothing reaches it | 200, `score: null` | `not_covered`, no score | Unknown. Not 50 |
| Event without figures | 404 `not_assessed` | does not ask for it | Unknown. Not zero |
| Only a part of the data was made, or one file is damaged | 200 with `complete: false` and `gaps`, or 503 `part_unavailable` | `partial` with reasons, or `unavailable` | Keeps the reasons with the values |
| Weak evidence | `confidence: low`, `basis` names an average or an assumption | `score_confidence`, `confidence` | Shows it next to the score. Nearly all scores are `low` today |
| The data changes between two requests | 409 for pages. Another `data_version` | No score, and the reason | Next run |
| A damaged answer or a wrong type | | `unavailable` | Drops the whole answer |
| A new field or a new word | allowed in version 1 | ignores the field, keeps the word as text | Treats an unknown word as unknown |

## Stages before anything is connected

| Stage | What | Needs |
| --- | --- | --- |
| 0, now | The engine runs alone. The stand-in tests the link with invented data | nobody |
| 1 | Kaibo stores answers at night. For people and research only | The owner's yes, a host with TLS, 60 days of clean running, and the checks A, B and D of the design |
| 2 | A test on past buys, written down before the first look | The owner's yes, and check C |
| 3 | An opinion is written down for each buy. Nothing reads it | The owner's yes in a decision record |

This guide ends there. Anything that would let the data touch a trade is outside it. It would break the rule on this page, and it would need a new decision by the owner. The design describes a stage 4 only to show how strict it would have to be. It is not planned.

## Stop it

Turn off the reader, or `keys revoke KEY_ID`. Nothing else in kaibo depends on it.
