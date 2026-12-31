# Errors

Every error of the API has this form:

```json
{"error": {"code": "not_assessed", "message": "...", "retryable": false, "details": [], "freshness": null},
 "request_id": "cb982d12a3030080943915dd"}
```

- Decide by `code`. The text in `message` can change.
- `retryable: true` means that the same request can work later. Obey `Retry-After` if it is there.
- Name the `request_id` when you report a problem. You can send your own in `X-Request-Id`: 8 to 64 letters, digits, dots, hyphens or underscores.

| Status | `code` | Meaning | What to do |
| --- | --- | --- | --- |
| 400 | `invalid_request` | A value is wrong, or a parameter is not known. `details` names it | Correct the request |
| 400 | `invalid_cursor` | The cursor is damaged or belongs to another request | Start without a cursor |
| 401 | `missing_key` | No `Authorization: Bearer` header | Send the key |
| 401 | `invalid_key` | Unknown key, or a key of the other environment | Check key and server |
| 401 | `expired_key` | Its time is over | Make a new one |
| 401 | `revoked_key` | It was stopped | Make a new one |
| 403 | `missing_permission` | The key may not read this | Use a key with the permission in the message |
| 404 | `not_found` | No such address | Check the address |
| 404 | `event_not_found` | No such event | Look in `/events` |
| 404 | `company_not_found` | Not in our S&P 500 list | Treat it as not covered |
| 404 | `sector_not_found` | No such sector. `details` lists them | Use one of the list |
| 404 | `storyline_not_found` | No such storyline. Ids can go when the data changes | Read `/storylines` again |
| 404 | `evidence_not_found` | No such evidence. Ids can go when the data changes | Read the event again |
| 404 | `not_assessed` | The event is known but has no figures | **Unknown, not zero** |
| 405 | `read_only` | Only GET is allowed | |
| 409 | `data_changed` | The data changed between two pages | Start again without a cursor |
| 429 | `rate_limited` | Too many requests, or too many failed logins | Wait for `Retry-After` |
| 500 | `internal_error` | A fault on our side. The answer never says more | Try again, then report it |
| 503 | `part_unavailable` | A part of the data is missing or damaged. `details` names it | Treat it as unknown |
| 503 | `stale_data` | You sent `require_fresh=true` and the data is too old or its age is not known | Do not use old data in its place |

A 503 of the API has `Retry-After: 3600`, because the data changes about once a day.

## Answers that are not errors but need care

| Sign | Meaning |
| --- | --- |
| `meta.freshness.state` is `stale` or `unknown` | The answer has status 200 but is old. Send `require_fresh=true` to get an error |
| `meta.complete` is false | `meta.gaps` names what is missing. The rest is good |
| `score: null`, `direction: "unknown"` | We do not know. It is not zero |
| `coverage: "no_link_found"` | Our data shows no link. That is no proof |

## Answers that do not come from the API

A proxy can answer 502 or 504. The server answers 503 with plain text if more than 200 requests are open at once. Both have no JSON body. Read the status first.
