# Webhooks

A webhook is a small signed note to your program when something changed. It is optional. Asking once a day with `ETag` works as well (`rate-limits.md`).

A note is a hint to read the API again. It never holds figures to act on.

**Nothing is sent today.** No receiver is set up, and the daily run does not call the sender. See "Sending" below.

## Kinds of notes

| `type` | When |
| --- | --- |
| `score.changed` | The score of at least one company moved by 10 points or more |
| `event.created` | A new measure with figures, or a news event with an economic significance of 0.6 or more |
| `event.escalated` | The status of an event became `escalating` |
| `event.resolved` | It ended, was reversed, withdrawn or suspended |
| `assessment.changed` | For at least one company the direction changed, or a magnitude by 10 points or more |
| `exposure.changed` | A supplier, customer, plant or market of a company changed |

A changed score sends no note. If a part of the data is missing or damaged, that is no news. Neither is its return.

## Set up

On the server's own machine:

```
uv run python -m globalintel.webapi --state STATE webhooks add --service kaibo --environment production \
  --url https://receiver.example.org/kaibo-intel --type event.created --type assessment.changed
uv run python -m globalintel.webapi --state STATE webhooks list    --environment production
uv run python -m globalintel.webapi --state STATE webhooks rotate  HOOK_ID --environment production
uv run python -m globalintel.webapi --state STATE webhooks disable HOOK_ID --environment production
```

- `add` shows the secret once. Unlike keys, the server must keep it readable, because it signs with it. It is in `STATE/webhooks.db`, which only the server's user may read.
- Without `--type` the receiver gets all kinds.
- After `rotate` both secrets sign for 24 hours.

## Sending

```
uv run python -m globalintel.webapi --state STATE webhooks run --data DATA --environment production
```

This compares the data with the last run, writes notes and sends what is due. Start it after the daily run, and every few minutes for the later tries. The first run only remembers the state and sends nothing.

## What you receive

```
POST /kaibo-intel
X-Kaibo-Intel-Event-Id: chg_...
X-Kaibo-Intel-Delivery-Id: dlv_...
X-Kaibo-Intel-Timestamp: 1798286400
X-Kaibo-Intel-Schema-Version: 1
X-Kaibo-Intel-Signature: v1=<hex>,v1=<hex>
```

```json
{"event_id": "chg_...", "type": "event.resolved",
 "data": {"event_id": "chip-limit", "title": "...", "status": "ended", "previous_status": "in_force",
          "address": "/api/v1/events/chip-limit"},
 "schema_version": "1", "occurred_at": "2026-12-26T12:00:00+00:00", "data_version": "..."}
```

The example is made up. `event_id` at the top is the id of the note. The one in `data` is the event.

## Check each note

1. Take the raw body as bytes, before anything reads it.
2. Compute HMAC-SHA256 with your secret over `TIMESTAMP.DELIVERY_ID.` and then the body.
3. Compare it with each `v1=` value, in constant time. One must fit.
4. Refuse a note that is more than 5 minutes old.
5. Remember `event_id` and drop a note that you have already.
6. Answer 200 to 299 quickly. Do the work later.

`sdk/python` does steps 2 to 5.

## Tries

Up to seven tries: at once, then after 1 minute, 5 minutes, 30 minutes, 2 hours, 8 hours and 24 hours. The times are the earliest: a try happens when `webhooks run` runs. Then the note is given up, and `webhooks list` counts it. A redirect counts as a failure. The delivery id stays the same on each try. Notes can arrive twice or in another order.

## Where notes may go

- Only to `https` addresses. On a developer machine plain `http` works too.
- Never into a private network. The address is checked when you add it and again before each try, and the connection goes to the address that was checked.
- The sender does not use a proxy from the environment.
