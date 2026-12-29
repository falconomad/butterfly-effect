# Keys and permissions

Send the key in a header with each request:

```
Authorization: Bearer kbi_live_...
```

A key in the address is not accepted. Addresses end up in logs.

## Manage keys

Only on the server's own machine, with a command. The API has no address for it.

```
uv run python -m globalintel.webapi --state STATE keys create --service kaibo --environment production --days 90
uv run python -m globalintel.webapi --state STATE keys list   --environment production
uv run python -m globalintel.webapi --state STATE keys rotate KEY_ID --environment production --grace-hours 24
uv run python -m globalintel.webapi --state STATE keys revoke KEY_ID --environment production
```

- `STATE` is a folder that only the server's user may read. Never put it into a repository or a shared folder.
- The key is shown once. Put it into a secret store. We keep only its SHA-256.
- A key lasts 1 to 366 days, 90 if you say nothing.
- `--per-minute` sets its limit (`rate-limits.md`).
- `--environment` is `development` if you say nothing. The variable `KAIBO_INTEL_ENVIRONMENT` changes that.

## Development and production

| | Development | Production |
| --- | --- | --- |
| Key starts with | `kbi_dev_` | `kbi_live_` |
| Works on a server started with | `--environment development` | `--environment production` |

A key of one environment does not work in the other, even if both use the same key file.

## Permissions

| Permission | Opens |
| --- | --- |
| `events:read` | Events, their timeline and evidence |
| `companies:read` | Company profiles and dependencies |
| `impacts:read` | Scorecards, figures per event and company, sector view, matrix |
| `graph:read` | Paths from an event to companies, and the network of a company |
| `ops:read` | Request counts and answer times |

- Each one is a permission to read. No address writes, so no key can change anything.
- Give a key only what it needs: `--scope events:read --scope impacts:read`.
- Without `--scope` a key gets what kaibo needs: the first four.
- `reference.md` names the permission of each address.

## The identity of kaibo

Kaibo gets its own key with the service name `kaibo`. Use one key per program and per environment. The audit log then shows who asked. The key opens nothing but this API. It is not a trading key, and this engine never holds a key of kaibo.

## Change a key without a stop

1. `keys rotate KEY_ID` makes a new key with the same rights. The old one works for 24 more hours, or for `--grace-hours`.
2. Give the new key to the program and start it again.
3. Look at `keys list`: `replaced_by` names the new key.

Each key has its own limit, so for that time the program has two.

## If a key leaked

`keys revoke KEY_ID`. It stops at once: the server looks at the file on each request. Then make a new one. `rotate` is not enough, because the old key goes on working for the grace time.

## TLS

- On the same machine (`127.0.0.1`) plain `http` is allowed.
- On any other address the server does not start without TLS. This holds in both environments. Give `--tls-cert` and `--tls-key`, or `--behind-tls-proxy` if a proxy in front of it ends TLS.
- `--behind-tls-proxy` is your promise. The server cannot check it. Only the proxy may reach the port.
- Set `FORWARDED_ALLOW_IPS` to the address of the proxy if it is not on the same machine. Otherwise all failed logins count for the proxy, and one guesser blocks the others from seeing the right error.

## What is logged

One line of JSON per request: time, request id, trace id, service, key id, method, address pattern, status and time taken. It holds no key, no ticker, no event id and no search value. A request id that looks like one of our keys is replaced. The log goes to standard output, or to the file after `--audit-log`.
