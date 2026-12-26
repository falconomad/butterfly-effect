# Limits, pages and caching

## Requests per minute

- Each key has its own limit: 120 a minute if nothing else was set. `keys create --per-minute` sets 1 to 6000.
- The number fills up again steadily, not at the full minute. After a pause you can send the full number at once.
- Every request with a good key counts, also one that ends with 304, 400, 403 or 404.
- 60 failed logins a minute are allowed per network address. After that a failed login gets 429. A good key from the same address still works.

| Header | Meaning |
| --- | --- |
| `RateLimit-Limit` | Requests a minute |
| `RateLimit-Remaining` | What is left now |
| `RateLimit-Reset` | Seconds until the full number is back |
| `Retry-After` | With 429 and 503: wait so many seconds |

The count lives in the memory of one process. So the server runs one process, and a restart sets the count back. If you run several servers, divide the limit.

The data changes about once a day. Asking more often than once an hour brings nothing.

## Pages

Lists have `limit` (1 to 200) and `page`:

```json
"page": {"total": 503, "limit": 2, "next_cursor": "WzIs..."}
```

- Send `next_cursor` as `cursor` with the same filters. You may change `limit`.
- `next_cursor: null` is the end.
- A cursor is tied to one state of the data. If the data changed in between, you get 409 `data_changed`. Start again. So you never get a list that mixes two days.

## Ask only for changes

Each answer that has `meta` also has an `ETag`. Send it back:

```
If-None-Match: "0ffd6b9d03edeee64304f8d46f72aba9"
```

If nothing changed, you get 304 without a body. `X-Data-Version` changes when any part of the data changes. When data grows old, `freshness` in the body changes, and so does the `ETag`.

## Size and speed

Measured on 26 December 2026 with 200 requests per address, real data, client and server on one machine: 95% of the answers took less than 7 ms. The first answer after new data took about 0.5 s, because the server reads all files again. The largest of these answers was a graph with all companies, 181 KB. Over a real network it will take longer. Nobody has measured many clients at once.
