"""Read-only HTTP API, version 1. It serves the files in DATA/site and computes nothing new.

    python -m globalintel.api --data DIR [--host 127.0.0.1] [--port 8321]

Standard library only: there are a dozen GET addresses over JSON files that change once a day.
FastAPI would add a framework, a server and a second description of the same data next to
schemas/v1. `application` is plain WSGI, so any WSGI server can run it.

Rules: GET only. A file that is missing, damaged, does not fit its schema or is too old is refused
with 503 and a reason. The reader must then do what it does without this engine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from . import health, schema
from .health import DATA, MAX_AGE_HOURS, made_at, moment, records, stamp, utcnow

VERSION = "v1"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}")
MOST, USUAL = 500, 100
CLOCK_SLACK = timedelta(minutes=5)
# These depend on yesterday's news, so they are only as fresh as the last collection that worked.
FROM_NEWS = {"events", "relations", "channels", "scenarios", "forecasts"}
NOTICE = "Research information. It is not a forecast of prices and not an instruction to trade."
TITLES = {200: "OK", 304: "Not Modified", 400: "Bad Request", 404: "Not Found",
          405: "Method Not Allowed", 500: "Internal Server Error", 503: "Service Unavailable"}


class Refused(Exception):
    def __init__(self, status: int, code: str, text: str, **more) -> None:
        super().__init__(text)
        self.status, self.code, self.more = status, code, more


class Files:
    """Reads the contract files and keeps each one until it changes on disk."""

    def __init__(self, site: Path, now: Callable[[], datetime] = utcnow) -> None:
        self.site, self.now = site, now
        self._kept: dict[Path, tuple[tuple, object, list[str]]] = {}

    def _read(self, path: Path, name: str) -> tuple[object, list[str], float]:
        try:
            info = path.stat()
            mark = (info.st_mtime_ns, info.st_size, info.st_ino)
            if (kept := self._kept.get(path)) is None or kept[0] != mark:
                body = json.loads(path.read_text(encoding="utf-8"))
                kept = (mark, body, schema.errors(body, name, most=3))
                self._kept[path] = kept
        except FileNotFoundError:
            raise Refused(503, "missing", f"{path.name} has not been made yet.") from None
        except (OSError, ValueError):
            raise Refused(503, "unreadable", f"{path.name} cannot be read.") from None
        return kept[1], kept[2], info.st_mtime

    def _collected(self) -> datetime | None:
        try:
            body, wrong, _ = self._read(self.site / "health.json", "health")
        except Refused:
            return None
        return None if wrong else moment(body.get("collected_at"))

    def impact(self, impact_id: str) -> dict:
        """The numbers of one event. Their age is that of the list impacts.json, made with them."""
        body, wrong, _ = self._read(self.site / "impacts" / f"{impact_id}.json", "impact")
        if wrong:
            raise Refused(503, "invalid", f"The file for {impact_id} does not fit its schema.",
                          details=wrong)
        return body

    def get(self, name: str, *, allow_stale: bool = False) -> tuple[object, dict]:
        """The file's content and its freshness. Raises Refused if it must not be used."""
        body, wrong, changed = self._read(self.site / f"{name}.json", name)
        if wrong:
            raise Refused(503, "invalid", f"The file for {name} does not fit its schema.",
                          details=wrong)
        said = made_at(body)
        made = said or datetime.fromtimestamp(changed, UTC)
        collected = self._collected() if name in FROM_NEWS else None
        if name in FROM_NEWS and collected is None and not allow_stale:
            # A file made today from last week's news is old. Without this time we cannot tell.
            raise Refused(503, "unknown_freshness", "We do not know when news was last collected.")
        basis = min(made, collected) if collected else made
        limit = timedelta(hours=MAX_AGE_HOURS[name])
        state = "stale" if self.now() - basis > limit else "fresh"
        freshness = {"state": state, "as_of": stamp(basis), "fresh_until": stamp(basis + limit),
                     "max_age_hours": MAX_AGE_HOURS[name],
                     "basis": "last collection" if basis is not made
                     else "generated_at" if said else "file time"}
        if basis > self.now() + CLOCK_SLACK:
            raise Refused(503, "future", f"The file for {name} carries a time in the future.",
                          freshness=freshness)
        if name in FROM_NEWS and collected is None:
            freshness["warning"] = "We do not know when news was last collected."
        if state == "stale" and not allow_stale:
            raise Refused(503, "stale", f"The data for {name} is too old to use.",
                          freshness=freshness)
        about = {"generated_at": stamp(made), "freshness": freshness,
                 "model_version": body.get("model_version") if isinstance(body, dict) else None}
        return body, about


def rows(body: object, name: str) -> list[dict]:
    found = records(body, name)
    if isinstance(found, dict):  # a table by id
        return [v if isinstance(v, dict) else {"id": k, "value": v} for k, v in found.items()]
    return found if isinstance(found, list) else []


def _about(row: dict) -> set[str]:
    """The ids a record belongs to: a news event, a file of estimates, or both."""
    return {row.get("event_id"), row.get("impact_id")} - {None}


# ---------------------------------------------------------------- one event with everything we have


def _part(files: Files, name: str, stale: bool, gaps: list[dict]) -> tuple[object, dict] | None:
    """A file that adds to an event. If it cannot be used, the gap is named, never hidden."""
    try:
        return files.get(name, allow_stale=stale)
    except Refused as no:
        gaps.append({"part": name, "reason": no.code, "text": str(no)})
        return None


def intelligence(files: Files, event_id: str, stale: bool = False) -> tuple[dict, dict]:
    """The combined record: what happened, how it may work through, and how sure we are."""
    body, about = files.get("events", allow_stale=stale)
    event = next((e for e in rows(body, "events") if e.get("event_id") == event_id), None)
    if event is None:
        raise Refused(404, "not_found", f"No event {event_id}.")
    gaps: list[dict] = []
    parts = {}

    def matching(name: str) -> list[dict]:
        part = _part(files, name, stale, gaps)
        if part is None:
            return []
        parts[name] = part[1]["generated_at"]
        return [r for r in rows(part[0], name) if _about(r) & ids]

    impact, impact_id = None, event.get("impact_id")
    # Channels, cases and price reactions are made per file of estimates and carry its id.
    ids = {event_id, impact_id} - {None}
    channels, scenarios = matching("channels"), matching("scenarios")
    reactions = matching("reactions")
    if impact_id and ID.fullmatch(str(impact_id)) and (
            listed := _part(files, "impacts", stale, gaps)):
        try:
            impact = files.impact(impact_id)
            parts["impacts"] = listed[1]["generated_at"]
        except Refused as no:
            gaps.append({"part": "impacts", "reason": no.code, "text": str(no)})
    companies = [{"ticker": t, "basis": "named in the event", "evidence": None,
                  "profit_effect_usd_m": None, "sales_at_risk_usd_m": None}
                 for t in event.get("companies") or []]
    known = {c["ticker"]: c for c in companies}
    for ticker, proof, _notes, effect, risk in (impact or {}).get("rows", []):
        if not effect and not risk:
            continue
        row = known.setdefault(ticker, {"ticker": ticker, "basis": "estimated from exposure"})
        if row not in companies:
            companies.append(row)
        row |= {"evidence": impact["evidence"][proof][0],
                "profit_effect_usd_m": effect[0] or None if effect else None,
                "sales_at_risk_usd_m": risk[0] or None if risk else None}
    companies.sort(key=lambda c: -max((abs(v[1] or 0) for v in (
        c["profit_effect_usd_m"], c["sales_at_risk_usd_m"]) if v), default=0))
    industries = [{"industry": s[0], "cost_usd_m": s[1], "gain_usd_m": s[2],
                   "sales_at_risk_usd_m": s[3]} for s in (impact or {}).get("sectors", [])]
    size = event.get("dimensions") or {}
    record = {
        "event_id": event_id, "event_category": event["category"],
        "event_status": event["status"], "title": event["title"], "summary": event["summary"],
        "evidence_class": event["evidence_class"], "verification": event["verification"],
        "first_public": event.get("first_public"),
        "latest_development": event.get("latest_development"),
        "affected_regions": event.get("countries") or [], "economic_transmission": channels,
        "affected_industries": industries, "affected_companies": companies,
        "market_reaction": reactions, "scenarios": scenarios,
        "evidence": event.get("sources") or [], "history": event.get("history") or [],
        "uncertainty": {
            "uncertainty": size.get("uncertainty"), "credibility": size.get("credibility"),
            "independent_sources": event.get("independent_sources"),
            "assumptions": (impact or {}).get("assumptions", []),
            "missing_parts": gaps},
        "parts_generated_at": {"events": about["generated_at"], **parts}, "notice": NOTICE}
    return record, about


# ---------------------------------------------------------------- the addresses


def _one(query: dict, name: str, pattern: str = r"[\w:. -]{1,120}") -> str | None:
    values = query.get(name)
    if not values:
        return None
    if len(values) > 1 or not re.fullmatch(pattern, values[0]):
        raise Refused(400, "bad_query", f"The value of {name} is not valid.")
    return values[0]


def _page(found: list, query: dict) -> tuple[list, dict]:
    limit = int(_one(query, "limit", r"\d{1,4}") or USUAL)
    offset = int(_one(query, "offset", r"\d{1,7}") or 0)
    if not 1 <= limit <= MOST:
        raise Refused(400, "bad_query", f"limit must be between 1 and {MOST}.")
    return found[offset:offset + limit], {"total": len(found), "limit": limit, "offset": offset}


FILTERS: dict[str, dict[str, Callable[[dict, str], bool]]] = {
    "events": {
        "category": lambda r, v: r.get("category") == v,
        "status": lambda r, v: r.get("status") == v,
        "country": lambda r, v: v in (r.get("countries") or []),
        "company": lambda r, v: v in (r.get("companies") or []),
        "since": lambda r, v: (at := moment(r.get("latest_development"))) is not None
        and at >= moment(v)},
    "companies": {"sector": lambda r, v: r.get("sector") == v},
    "links": {"company": lambda r, v: v in (r.get("from"), r.get("to")),
              "kind": lambda r, v: r.get("kind") == v, "link": lambda r, v: r.get("link") == v},
    "impacts": {},
    "scenarios": {"event_id": lambda r, v: v in _about(r)},
    "reactions": {"event_id": lambda r, v: v in _about(r)},
}
KEY = {"events": "event_id", "companies": "ticker"}


def answer(files: Files, path: str, query: dict) -> dict:
    """The body for one address. Raises Refused for everything that is not an answer."""
    parts = [p for p in path.split("/") if p]
    if not parts or parts[0] != VERSION:
        raise Refused(404, "not_found", "Addresses start with /v1.")
    name, rest = parts[1] if len(parts) > 1 else "", parts[2:]
    if any(not ID.fullmatch(p) for p in rest):
        raise Refused(400, "bad_id", "The id in the address is not valid.")
    stale = _one(query, "allow_stale", "[01]") == "1"
    allowed = {"allow_stale"} | (
        {"limit", "offset", *FILTERS[name]} if name in FILTERS and not rest else set())
    if unknown := set(query) - allowed:
        raise Refused(400, "bad_query", f"Not known here: {', '.join(sorted(unknown))[:80]}.")
    if not name:
        return {"api_version": VERSION, "notice": NOTICE, "addresses": [
            "/v1/events", "/v1/events/{event_id}", "/v1/events/{event_id}/intelligence",
            "/v1/companies", "/v1/companies/{ticker}", "/v1/links", "/v1/impacts",
            "/v1/impacts/{impact_id}", "/v1/scenarios", "/v1/reactions", "/v1/health",
            "/v1/schemas", "/v1/schemas/{name}"]}
    if name == "schemas" and len(rest) < 2:
        if not rest:
            return {"api_version": VERSION, "schemas": schema.names()}
        if rest[0] not in schema.names():
            raise Refused(404, "not_found", f"No schema {rest[0]}.")
        return schema.load(rest[0])
    more: dict = {}
    if name == "health" and not rest:
        # An old report about our health is still the best answer to "what is wrong?".
        data, about = files.get("health", allow_stale=True)
    elif name == "events" and len(rest) == 2 and rest[1] == "intelligence":
        data, about = intelligence(files, rest[0], stale)
    elif name == "impacts" and len(rest) == 1:
        body, about = files.get("impacts", allow_stale=stale)
        if rest[0] not in {r.get("impact_id") for r in rows(body, "impacts")}:
            raise Refused(404, "not_found", f"No impact {rest[0]}.")
        data = files.impact(rest[0])
    elif name in KEY and len(rest) == 1:
        body, about = files.get(name, allow_stale=stale)
        data = next((r for r in rows(body, name) if r.get(KEY[name]) == rest[0]), None)
        if data is None:
            raise Refused(404, "not_found", f"No record {rest[0]}.")
    elif name in FILTERS and not rest:
        body, about = files.get(name, allow_stale=stale)
        found = rows(body, name)
        for field, test in FILTERS[name].items():
            if value := _one(query, field):
                if field == "since" and moment(value) is None:
                    raise Refused(400, "bad_query", "since must be a date or a UTC time.")
                found = [r for r in found if test(r, value)]
        data, more["page"] = _page(found, query)
    else:
        raise Refused(404, "not_found", "There is nothing at this address.")
    if about["model_version"] is None:
        about["model_version"] = _version(files)
    return {"api_version": VERSION, **about, **more, "data": data}


def _version(files: Files) -> str | None:
    """The engine that made the files. Not the one that serves them: those can differ."""
    try:
        return files.get("health", allow_stale=True)[0]["model_version"]
    except Refused:
        return None


class Application:
    def __init__(self, site: Path, now: Callable[[], datetime] = utcnow) -> None:
        self.files = Files(site, now)

    def __call__(self, environ: dict, start_response: Callable) -> Iterable[bytes]:
        headers = [("Content-Type", "application/json; charset=utf-8"),
                   ("Cache-Control", "no-cache"), ("X-Content-Type-Options", "nosniff")]
        try:
            if environ["REQUEST_METHOD"] != "GET":
                headers.append(("Allow", "GET"))
                raise Refused(405, "read_only", "This API can only be read.")
            query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
            status, body = 200, answer(self.files, environ.get("PATH_INFO", ""), query)
        except Refused as no:
            status = no.status
            body = {"api_version": VERSION,
                    "error": {"code": no.code, "message": str(no), **no.more}}
            if status == 503:
                headers.append(("Retry-After", "3600"))
        except Exception as exc:  # noqa: BLE001 - one bad request must not end the server
            print(f"error: {health.safe(f'{type(exc).__name__}: {exc}')}", flush=True)
            status, body = 500, {"api_version": VERSION, "error": {
                "code": "internal", "message": "This request failed on our side."}}
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        if status == 200:
            tag = f'"{hashlib.sha256(raw).hexdigest()[:32]}"'
            headers.append(("ETag", tag))
            wanted = [t.strip().removeprefix("W/")
                      for t in environ.get("HTTP_IF_NONE_MATCH", "").split(",")]
            if tag in wanted or "*" in wanted:
                start_response("304 Not Modified", headers[1:])
                return [b""]
        headers.append(("Content-Length", str(len(raw))))
        start_response(f"{status} {TITLES[status]}", headers)
        return [raw]


class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class Handler(WSGIRequestHandler):
    timeout = 20  # a slow or silent reader does not hold a thread for ever


def serve(data: Path, host: str = "127.0.0.1", port: int = 8321) -> WSGIServer:
    return make_server(host, port, Application(data / "site"), Server, Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--host", default="127.0.0.1", help="only this machine by default")
    parser.add_argument("--port", type=int, default=8321)
    args = parser.parse_args()
    with serve(args.data, args.host, args.port) as server:
        print(f"http://{args.host}:{server.server_port}/v1", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
