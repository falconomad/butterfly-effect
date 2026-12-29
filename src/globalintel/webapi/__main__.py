"""Run and manage the API.

    uv run python -m globalintel.webapi serve    --environment development
    uv run python -m globalintel.webapi keys     create|list|rotate|revoke ...
    uv run python -m globalintel.webapi webhooks add|list|disable|rotate|run ...
    uv run python -m globalintel.webapi openapi  [--write | --publish]

Keys and webhooks are managed here only, on the server's own machine. The API has no address for it.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import sys
import tempfile
from pathlib import Path

from ..health import DATA
from . import contract
from .auth import ENVIRONMENTS, KAIBO, SCOPES, Audit, Keys


def local(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def described() -> dict:
    from .app import create_app
    with tempfile.TemporaryDirectory() as folder:
        return create_app(Path(folder), Keys(Path(folder) / "keys.db", "development")).openapi()


def serve(args: argparse.Namespace, state: Path) -> int:
    import uvicorn

    from .app import create_app
    if not local(args.host) and not (args.tls_cert and args.tls_key) and not args.behind_tls_proxy:
        print("Refused: outside this machine the API needs TLS. Give --tls-cert and --tls-key, or"
              " --behind-tls-proxy if a proxy in front of it ends TLS.", file=sys.stderr)
        return 2
    keys = Keys(state / "keys.db", args.environment)
    if not keys.listed():
        print("There is no key yet. Make one: python -m globalintel.webapi keys create --service"
              f" NAME --environment {args.environment}", file=sys.stderr)
    app = create_app(args.data, keys, Audit(args.audit_log))
    # Reading takes milliseconds. One process keeps the rate limit exact.
    uvicorn.run(app, host=args.host, port=args.port, workers=1, access_log=False,
                server_header=False, timeout_keep_alive=20, limit_concurrency=200,
                timeout_graceful_shutdown=10, ssl_certfile=args.tls_cert, ssl_keyfile=args.tls_key,
                proxy_headers=args.behind_tls_proxy)
    return 0


def manage_keys(args: argparse.Namespace, state: Path) -> int:
    keys = Keys(state / "keys.db", args.environment)
    if args.action == "list":
        for row in keys.listed():
            print("  ".join(f"{k}={v}" for k, v in row.items() if v is not None))
        return 0
    if args.action == "create":
        scopes = args.scope or list(KAIBO)
        key_id, key = keys.create(args.service or "", scopes, days=args.days,
                                  per_minute=args.per_minute)
    elif args.action == "rotate":
        key_id, key = keys.rotate(args.key_id, grace_hours=args.grace_hours, days=args.days)
    else:
        keys.revoke(args.key_id)
        print(f"{args.key_id} no longer works")
        return 0
    print(f"id  {key_id}\nkey {key}\nKeep the key in a secret store. It is not shown again.")
    return 0


def openapi(args: argparse.Namespace) -> int:
    import json
    spec = described()
    if args.write or args.publish:
        contract.CURRENT.parent.mkdir(exist_ok=True)
        contract.CURRENT.write_text(contract.text(spec), encoding="utf-8")
    old = json.loads(contract.PUBLISHED.read_text()) if contract.PUBLISHED.exists() else None
    broken = contract.breaking(old, spec) if old else []
    for line in broken:
        print(f"breaking: {line}")
    if args.publish and not broken:
        contract.PUBLISHED.write_text(contract.text(spec), encoding="utf-8")
    if contract.differences(spec):
        print("openapi/v1.json differs from the server. Run with --write.")
        return 1
    print(f"{len(spec['paths'])} addresses, description and server agree")
    return 1 if broken else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--state", type=Path, help="folder for keys and webhooks, never shared"
                        " (default: KAIBO_INTEL_STATE, or the folder api next to DATA)")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("serve")
    run.add_argument("--data", type=Path, default=DATA)
    run.add_argument("--host", default="127.0.0.1")
    run.add_argument("--port", type=int, default=8321)
    run.add_argument("--tls-cert")
    run.add_argument("--tls-key")
    run.add_argument("--behind-tls-proxy", action="store_true")
    run.add_argument("--audit-log", type=Path, help="default: standard output")

    key = commands.add_parser("keys")
    key.add_argument("action", choices=["create", "list", "rotate", "revoke"])
    key.add_argument("key_id", nargs="?")
    key.add_argument("--service")
    key.add_argument("--scope", action="append", choices=list(SCOPES),
                     help="repeatable; default: what kaibo needs")
    key.add_argument("--days", type=int, default=90)
    key.add_argument("--per-minute", type=int, default=120)
    key.add_argument("--grace-hours", type=float, default=24)

    hook = commands.add_parser("webhooks")
    hook.add_argument("action", choices=["add", "list", "disable", "rotate", "run"])
    hook.add_argument("hook_id", nargs="?")
    hook.add_argument("--data", type=Path, default=DATA)
    hook.add_argument("--service")
    hook.add_argument("--url")
    hook.add_argument("--type", action="append", help="repeatable; default: all types")

    for sub in (run, key, hook):
        sub.add_argument("--environment", choices=ENVIRONMENTS,
                         default=os.environ.get("KAIBO_INTEL_ENVIRONMENT", "development"))
    spec = commands.add_parser("openapi")
    spec.add_argument("--write", action="store_true", help="update openapi/v1.json")
    spec.add_argument("--publish", action="store_true",
                      help="also make it the promise, unless it breaks the one before")
    args = parser.parse_args(argv)
    state = args.state or Path(os.environ.get("KAIBO_INTEL_STATE") or (
        getattr(args, "data", DATA).resolve().parent / "api"))
    try:
        if args.command == "serve":
            return serve(args, state)
        if args.command == "keys":
            if args.action in ("rotate", "revoke") and not args.key_id:
                raise ValueError("Give the id of the key.")
            return manage_keys(args, state)
        if args.command == "webhooks":
            from .webhooks import manage
            return manage(args, state)
        return openapi(args)
    except ValueError as wrong:
        print(wrong, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
