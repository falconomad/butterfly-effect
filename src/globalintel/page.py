"""Writes the events as one HTML file: no map, no score, no request to any other site.

Document text comes from outside, so every string is escaped, and only https links to US
government hosts become links.
"""

from __future__ import annotations

import base64
import hashlib
import re
import sqlite3
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .store import Store
from .timeline import NOT_STATED, Event, Step, build

BERLIN, NEW_YORK = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
EVIDENCE = "Fact: official document"
QUIET = "Nothing new passed the checks."
WINDOW = timedelta(days=60)          # "latest events", counted back from the newest document
SANCTIONS_WINDOW = timedelta(days=365)  # older sanctions days are counted, not listed
FAMILIES = {
    "tariff": "Tariff", "export_control": "Export control", "sanctions": "Sanctions",
    "other": "Other order about China",
}
SOURCES = {
    "fr_bis": "Federal Register: export controls (BIS)",
    "fr_ofac": "Federal Register: sanctions (OFAC)",
    "fr_ustr": "Federal Register: trade representative (USTR)",
    "fr_president": "Federal Register: presidential documents",
    "white_house": "White House: presidential actions",
    "ofac_change": "OFAC: list changes since September 2022",
    "ofac_change_text": "OFAC: list changes 2016 to September 2022",
    "ofac_sdn": "OFAC: current SDN list",
    "ofac_consolidated": "OFAC: current consolidated list",
    "screening_list": "Consolidated Screening List",
}

CSS = """
:root{color-scheme:light dark;--bg:#f6f0e4;--card:#fffaf0;--ink:#231d15;--soft:#5b5041;
--line:#8a7c67;--link:#7a3a00;--warn:#8c1d10}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0e0d0c;--card:#191714;--ink:#ece6db;--soft:#b5ab9b;
--line:#7d7365;--link:#f2b272;--warn:#ff9e8c}}
:root[data-theme=dark]{color-scheme:dark;--bg:#0e0d0c;--card:#191714;--ink:#ece6db;--soft:#b5ab9b;
--line:#7d7365;--link:#f2b272;--warn:#ff9e8c}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}
body{margin:0 auto;padding:16px;max-width:860px;background:var(--bg);color:var(--ink);
font:1rem/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
h1{font-size:1.6rem;line-height:1.2;margin:.4em 0}h2{font-size:1.25rem;margin:2em 0 .5em}
h3{font-size:1.05rem;line-height:1.35;margin:0 0 .3em}p{margin:.3em 0}
a{color:var(--link);display:inline-flex;align-items:center;min-height:44px;margin-right:16px}
:focus-visible{outline:3px solid var(--link);outline-offset:2px}
.m{color:var(--soft);font-size:.875rem}.warn{color:var(--warn);font-weight:600}
.ev,.src{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;
margin:0 0 12px}
details.ev{padding:0}summary{min-height:44px;padding:10px 12px;cursor:pointer}
summary b{font-size:1rem}summary .m{display:block}.in{padding:0 12px 12px}
ol,ul.c{list-style:none;margin:0;padding:0}ol>li{border-top:1px solid var(--line);padding:10px 0}
.in details{border-top:1px solid var(--line)}.in details summary{padding:10px 0}
form{display:grid;gap:8px;grid-template-columns:1fr}form[hidden],.ev[hidden]{display:none}
label{font-size:.875rem;color:var(--soft)}
input,select{display:block;width:100%;min-height:44px;font:inherit;color:var(--ink);
background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px}
@media(min-width:600px){form{grid-template-columns:1fr 2fr}body{padding:24px}}
"""

JS = """
const f=document.forms[0],E=[...document.querySelectorAll('.ev')].map(e=>
[e,e.textContent.toLowerCase()]);
function go(){const w=f.q.value.toLowerCase().split(/\\s+/),k=f.k.value;let n=0;
for(const[e,t]of E){e.hidden=!((!k||e.dataset.f===k)&&w.every(x=>t.includes(x)));
if(!e.hidden&&e.tagName==='DETAILS')n++}
document.getElementById('n').textContent=n+' events match'}
function jump(){const e=document.getElementById(location.hash.slice(1));
if(e&&e.tagName==='DETAILS'){e.open=true;e.scrollIntoView()}}
f.hidden=false;f.addEventListener('input',go);f.addEventListener('submit',e=>e.preventDefault());
addEventListener('hashchange',jump);go();jump()
"""


def open_readonly(path: str | Path) -> Store:
    """The store for reading only, as one unchanging view while a loader may be writing."""
    store = Store.__new__(Store)
    uri = f"{Path(path).resolve().as_uri()}?mode=ro"
    store.db = sqlite3.connect(uri, uri=True, isolation_level=None)
    store.db.row_factory = sqlite3.Row
    store.db.execute("BEGIN")
    return store


def day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def when(stamp: str) -> str:
    """A time in Berlin and New York, or the bare date if the source states no time."""
    if "T" not in stamp:
        return f"{day(date.fromisoformat(stamp))} (no time stated)"
    moment = datetime.fromisoformat(stamp)
    here, there = moment.astimezone(BERLIN), moment.astimezone(NEW_YORK)
    other = "" if here.date() == there.date() else f"{day(there)}, "
    return f"{day(here)}, {here:%H:%M} Berlin / {other}{there:%H:%M} New York"


def link(label: str, url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme == "https" and (parts.hostname or "").endswith(".gov"):
        return f'<a href="{escape(url)}" rel="noreferrer">{escape(label)}</a>'
    return f'<span class="m">{escape(label)}: no safe official link</span>'


def _links(step: Step) -> str:
    many = len(step.links) > 1
    return " ".join(
        link(f"{label} source{f' {n}' if many and label == 'OFAC' else ''}", url)
        for n, (label, url) in enumerate(step.links, 1))


def _received(step: Step) -> str:
    archive = " (archive load)" if step.backfilled else ""
    return f"Received: {when(step.received_at)}{archive}"


def _facts(step: Step) -> str:
    """The lines under a title that are the same in both lists."""
    dates = [f"{word} {day(date.fromisoformat(value))}"
             for word, value in (("Signed", step.signed), ("Effective", step.effective)) if value]
    if step.versions > 1:
        dates.append(f"The source changed this record; version {step.versions} is shown")
    extra = f'<p class="m">{escape(". ".join(dates))}</p>' if dates else ""
    return (f'<p class="m">First public: {escape(when(step.public_at))}, '
            f"{escape(step.public_from)}<br>{escape(_received(step))}</p>{extra}")


def _step(step: Step) -> str:
    why = f" ({step.basis})" if step.basis else ""
    names = ""
    if step.names:
        shown = "; ".join(step.names[:12])
        more = f"; and {len(step.names) - 12} more" if len(step.names) > 12 else ""
        names = f'<p class="m">{escape(shown + more)}</p>'
    return (f"<li><p><b>{escape(step.stage.capitalize())}</b>"
            f'<span class="m">{escape(why)}</span></p><p>{escape(step.title)}</p>{names}'
            f"{_facts(step)}<p>{_links(step)}</p></li>")


def _trail(event: Event) -> str:
    trail = event.trail
    if not trail:
        return NOT_STATED.capitalize()
    text = ", then ".join(trail[-3:])
    return f"Stages: {'earlier steps, then ' if len(trail) > 3 else ''}{text}"


def _family(event: Event) -> str:
    return FAMILIES[event.family]


def _timeline(event: Event) -> str:
    main = [step for step in reversed(event.steps) if not step.procedural]
    folds = ""
    for kind in ("tariff exclusions", "procedure"):
        steps = [step for step in reversed(event.steps) if step.procedural == kind]
        if steps:
            words = {"tariff exclusions": "tariff exclusions",
                     "procedure": "corrections, comment dates and other formalities"}[kind]
            folds += (f"<details><summary>Procedural: {words} ({len(steps)})</summary>"
                      f"<ol>{''.join(map(_step, steps))}</ol></details>")
    reasons = f"Grouped by rule: {'; '.join(event.reasons)}." if event.reasons else ""
    count = len(event.steps)
    return (
        f'<details class="ev" id="{escape(event.id)}" data-f="{event.family}"><summary>'
        f"<b>{escape(event.title)}</b>"
        f'<span class="m">{_family(event)}. {count} document{"s" if count > 1 else ""}, newest '
        f"{day(_day(event.latest.public_at))}. {escape(_trail(event))}.</span></summary>"
        f'<div class="in"><p class="m">{EVIDENCE}. {escape(reasons)}</p>'
        f"<ol>{''.join(map(_step, main))}</ol>{folds}</div></details>")


def _card(event: Event, since: date) -> str:
    recent = [s for s in event.steps if _day(s.public_at) >= since]
    step = next((s for s in reversed(recent) if not s.procedural), recent[-1])
    title = "" if event.title == step.title else f"<p>{escape(step.title)}</p>"
    side = f"Procedural: {step.procedural}. " if step.procedural else ""
    others = len(recent) - 1
    more = f"All {len(event.steps)} documents" if len(event.steps) > 1 else "Timeline"
    also = f" {others} more in this period." if others else ""
    return (
        f'<article class="ev" data-f="{event.family}"><h3>{escape(event.title)}</h3>{title}'
        f'<p class="m">{_family(event)}. {side}<b>{escape(step.stage.capitalize())}</b>.{also}<br>'
        f"{EVIDENCE}</p>{_facts(step)}"
        f'<p>{_links(step)} <a href="#{escape(event.id)}">{more}</a></p></article>')


def _day(stamp: str) -> date:
    """The New York day, because all sources are in the United States."""
    if "T" not in stamp:
        return date.fromisoformat(stamp)
    return datetime.fromisoformat(stamp).astimezone(NEW_YORK).date()


def health(store: Store, now: datetime) -> tuple[str, list[str]]:
    """Source cards, and the sources that are not in order."""
    runs: dict[str, list[sqlite3.Row]] = {name: [] for name in SOURCES}
    for row in store.db.execute("SELECT * FROM job_run ORDER BY id"):
        runs.setdefault(row["job"], []).append(row)
    cards, bad = [], []
    for job, rows in runs.items():
        name, last = SOURCES.get(job, job), rows[-1] if rows else None
        lines = []
        if last is None:
            state = "Never run in this database"
        else:
            if last["error"]:
                state = "Last run failed"
            elif not last["finished_at"]:
                state = "Last run not finished: still running, or stopped"
            elif now - datetime.fromisoformat(last["finished_at"]) > timedelta(hours=36):
                state = "Last run is older than 36 hours"
            else:
                state = "OK"
            lines.append(f"Last run: {when(last['started_at'])}")
            counts = [f"{last[key]:,}" if last[key] is not None else "not known"
                      for key in ("seen", "added")]
            failed = sum(bool(row["error"]) for row in rows)
            lines.append(f"Seen: {counts[0]}. Added: {counts[1]}. "
                         f"Failed runs so far: {failed} of {len(rows)}")
            if last["error"]:  # an address in an error can carry a signature or a key
                error = re.sub(r"\w+://\S+", "[address removed]", last["error"])
                lines.append(f"Error: {error[:300]}")
        if state != "OK":
            bad.append(f"{name}: {state[0].lower()}{state[1:]}")
        mark = "" if state == "OK" else ' class="warn"'
        cards.append(f'<li class="src"><h3>{escape(name)}</h3><p{mark}>{escape(state)}</p>'
                     f'<p class="m">{"<br>".join(map(escape, lines))}</p></li>')
    return f'<ul class="c">{"".join(cards)}</ul>', bad


def _gaps(events: list[Event], hidden: list[Event], bad: list[str]) -> list[str]:
    steps = {step.id: step for event in events for step in event.steps}.values()
    gaps = list(bad)
    register = [s for s in steps if any(label == "Federal Register" for label, _ in s.links)]
    dated = sum("T" not in s.public_at for s in register)
    if dated:
        gaps.append(f"{dated:,} of {len(register):,} Federal Register items have no stored time of "
                    "day, so only the publication date is shown. The text was often public earlier")
    loaded = sum(s.backfilled for s in steps)
    if loaded:
        gaps.append(f"{loaded:,} of {len(steps):,} items came from an archive load. Their "
                    "received time does not show how fast we would have had them")
    unknown = sum(s.stage == NOT_STATED for s in steps)
    if unknown:
        gaps.append(f"{unknown:,} items do not state a stage in a field or in fixed wording")
    if hidden:
        years = Counter(_day(e.latest.public_at).year for e in hidden)
        by_year = ", ".join(f"{year}: {years[year]}" for year in sorted(years))
        gaps.append(f"{len(hidden):,} older sanctions-list days are counted but not listed, to "
                    f"keep this page small ({by_year})")
    if any(e.sanctions_list for e in events):
        gaps.append("OFAC states a day for its list changes, never a time")
    return gaps


def render(store: Store, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    today = now.astimezone(NEW_YORK).date()
    events = build(store, today)
    cards, bad = health(store, now)
    newest = max((_day(e.latest.public_at) for e in events), default=today)
    since = newest - WINDOW
    hidden = [e for e in events
              if e.sanctions_list and _day(e.latest.public_at) < newest - SANCTIONS_WINDOW]
    left_out = {e.id for e in hidden}
    listed = [e for e in events if e.id not in left_out]
    latest = [e for e in listed if _day(e.latest.public_at) >= since]
    yesterday = today - timedelta(days=1)
    fresh = [e for e in latest if any(
        _day(s.public_at) >= yesterday or (not s.backfilled and _day(s.received_at) >= yesterday)
        for s in e.steps)]
    if fresh:
        new = "<ul>" + "".join(f'<li><a href="#{escape(e.id)}">{escape(e.title)}</a></li>'
                               for e in fresh) + "</ul>"
    else:
        new = f"<p><b>{QUIET}</b></p>"
    if bad:
        new += (f'<p class="warn">This may be incomplete: {len(bad)} of {len(SOURCES)} sources '
                'are not in order.</p><p><a href="#sources">See source health</a></p>')
    options = "".join(f'<option value="{k}">{v}</option>' for k, v in FAMILIES.items())
    gaps = "".join(f"<li>{escape(gap)}.</li>" for gap in _gaps(events, hidden, bad))
    digest = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; \
style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>US trade and technology controls</title>
<meta name="claude:search" content="Timeline of official US tariffs, export controls and sanctions. \
Open an event to see its stages, dates and official sources. Filter by kind or search by word.">
<style>{CSS}</style></head><body>
<header><h1>US trade and technology controls</h1>
<p>What US authorities published, when it was first public, and when we received it.</p>
<p class="m">Page built: {when(now.isoformat())}. Newest document: {day(newest)}.</p>
<nav><a href="#latest">Latest</a><a href="#events">All events</a><a href="#sources">Sources</a>
<a href="#help">How to read this</a></nav></header>
<main><section><h2>Since yesterday</h2>{new}</section>
<form hidden><label>Kind<select name="k"><option value="">All kinds</option>{options}</select>
</label><label>Search<input name="q" type="search" autocomplete="off"></label>
<p class="m" id="n" role="status"></p></form>
<section id="latest"><h2>Latest events</h2>
<p class="m">{day(since)} to {day(newest)}: {len(latest)} events, newest first.</p>
{"".join(_card(e, since) for e in latest) or f"<p>{QUIET}</p>"}</section>
<section id="events"><h2>All events</h2>
<p class="m">{len(listed)} events. Open one to see its timeline, newest step first.</p>
{"".join(map(_timeline, listed))}</section>
<section id="sources"><h2>Known gaps</h2><ul>{gaps or "<li>None found.</li>"}</ul>
<h2>Source health</h2>{cards}</section>
<section id="help"><h2>How to read this</h2><ul>
<li>“{EVIDENCE}” means that the item is an official document or list. The grouping into events
and the event names are ours, made by fixed rules.</li>
<li>A stage is shown only if a field or fixed wording of the document states it. It describes the
measure at the time of that document. A court ruling or an unpublished change is not seen here.</li>
<li>“First public” is the first official time we hold: the White House post, the early copy at
the Federal Register, or the publication date. A speech or press release can be earlier.</li>
<li>“Archive load” means that we collected the item later, not when it came out.</li>
<li>This page does not rate importance and gives no advice.</li></ul></section></main>
<script>{JS}</script></body></html>
"""


def write_page(db: str | Path, out: str | Path, now: datetime | None = None) -> int:
    """Write the page and return its size in bytes. The database is never changed."""
    store = open_readonly(db)
    try:
        data = render(store, now).encode()
    finally:
        store.db.close()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")
    part.write_bytes(data)
    part.replace(out)
    return len(data)
