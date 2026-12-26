"""Accepts a draft without a person, only when nothing in the official text is left unexplained.

    python -m globalintel.drafts auto --data DIR

`drafts check` must have passed first. The tests here read the text again, apart from the rules that
made the draft: every rate, date, country and product code of the order must be in the draft. One that
is not stops it. A missing event is better than a wrong one. Method: docs/drafts.md.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from . import drafts
from . import drafts_extract as extract

REVIEW = "automatic rules"
LOW, HIGH = 0.01, 1.5      # a duty outside of this is read by a person
WAIT = 120                 # most days between the order and its start
AGE = 30                   # most days between the order and the reading
FINER = 0.05               # most codes that are finer than the trade data
# Words that change what is paid in a way that one rate per good and country cannot say.
SPECIAL = [(re.compile(pattern, re.IGNORECASE), why) for pattern, why in [
    (r"\bquotas?\b|in-quota|over-quota", "a quota"),
    (r"\bUSMCA\b|United States-Mexico-Canada Agreement", "goods under the USMCA"),
    (r"\bcents\b|\$ ?\d[\d.,]* ?(?:/|per )|\bper (?:kilogram|kg|ton|tonne|liter|litre|head|unit)\b",
     "a duty per unit"),
    (r"(?:metal|steel|alumin(?:i)?um|copper) content|non-U\.?S\.? content",
     "a duty on a part of the value"),
    (r"\b(?:is|are) prohibited|excluded from (?:importation|entry)", "a ban"),
    (r"\b(?:stayed|enjoined|vacated)\b", "a court decision"),
    (r"for (?:a period of )?\d+ days|shall (?:expire|terminate) on|until \w+ \d+, 20\d\d",
     "an end date"),
    (r"\d{4}\.\d\d(?:\.\d\d)* (?:through|to) \d{4}\.\d\d", "a range of product codes"),
    (r"\bshall (?:increase|decrease|rise|be increased|be reduced)\b[^.]{0,60}\d",
     "a rate that changes later"),
    (r"\bexclusion (?:process|request)|inclusions? process", "a process for exclusions"),
]]
NUMBER_WORDS = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty"
    r"|fifty|sixty|seventy|eighty|ninety|hundred)(?:[- ]\w+)? (?:percent|per centum)\b", re.IGNORECASE)
FREED = re.compile(r"shall not (?:be subject|apply to)|(?:is|are|shall be) exempt|not be subject to"
                   r"|shall exclude", re.IGNORECASE)
EXCEPTION = re.compile(r"(?<=\w), except .*$|(?<=\w) (?:except for|other than) .*$", re.IGNORECASE | re.DOTALL)
# Small exemptions with fixed words. They do not stop a draft, and the event says that it counts them.
SMALL = [
    (re.compile(r"except that goods entered for consumption[^;]{0,300}?in transit on the final mode of"
                r" transport[^;]{0,250}?shall not be subject to such additional dut(?:y|ies)"),
     "Goods that were already on their way at the start are free. They are counted as paying."),
    (re.compile(r"shall exclude those encompassed by 50 U\.S\.C\. 1702\(b\)"),
     "Books, films, gifts and baggage are free by law. They are counted as paying."),
]
DAY = re.compile(rf"\b{extract.MONTH} \d{{1,2}}, 20\d\d\b")


def order(text: str) -> str:
    """The binding part of an order. A text without the usual words is taken whole."""
    begins = extract.OPERATIVE.search(text)
    return text[begins.start():] if begins else text


def sentences(text: str) -> list[str]:
    return [s for line in text.split("\n") for s in extract.sentences(line)]


def small(texts: dict[str, dict]) -> list[str]:
    """What the event has to say about small exemptions that are not counted."""
    return [note for pattern, note in SMALL if any(pattern.search(t["text"]) for t in texts.values())]


def refusals(event: dict, texts: dict[str, dict]) -> list[str]:
    """Why a person has to read this draft. Empty: every test holds."""
    out = _form(event)
    if not texts or set(texts) != set(event.get("documents", ())):
        return [*out, "The official text is not kept."]
    body, lists = "", ""
    for item in texts.values():
        out += item["missing"]
        if any(a.get("scanned") for a in item["annexes"]):
            out.append("A list is a picture.")
        if re.search(r"\b(?:Annex|ANNEX)\b", item["text"]) and not item["annexes"]:
            out.append("The order names an annex that is not kept.")
        text = order(item["text"])
        for pattern, _ in SMALL:
            text = pattern.sub("", text)
        body += "\n" + text
        lists += "\n" + "\n".join(a["text"] for a in item["annexes"])
    if len(body) < 300:
        out.append("The text is too short to be the whole order.")
    if out or not event["channels"]:
        return list(dict.fromkeys(out))
    whole = f"{body}\n{lists}"
    out += [f"The text speaks of {why}." for pattern, why in SPECIAL if pattern.search(whole)]
    out += _rates(event, body, whole) + _dates(event, whole)
    out += _countries(event, body, lists) + _codes(event, body, whole)
    return list(dict.fromkeys(out))


def _form(event: dict) -> list[str]:
    out = []
    if event.get("kind") != "tariff" or any(
            c["type"] != "import_duty" for c in event["channels"]):
        out.append("Only duties are accepted by rule.")
    if event["status"] not in ("in force", "signed, not in force yet"):
        out.append(f"The status is “{event['status']}”.")
    addresses = [s["url"] for s in event["sources"]] + [e["url"] for e in event.get("evidence", ())]
    if any(urlsplit(a).scheme != "https" or urlsplit(a).hostname not in drafts.HOSTS | {
            "www.federalregister.gov"} for a in addresses):
        out.append("A source is not an official site.")
    if any(event.get(k) for k in ("changes", "replaced", "lifted")) or drafts.CHANGES.search(
            event["title"]):
        out.append("It changes an earlier order.")
    if any(not n.startswith("cap: ") for n in event.get("needs_check", ())):  # the gate limits caps
        out.append("The reading rules left a note.")
    if event.get("banned_hs"):
        out.append("It bans imports.")
    if event.get("scope_limited") or event.get("partial_codes", 0) > FINER:
        out.append("The list of goods is finer than six digits.")
    if not event.get("authority"):
        out.append("The law behind the duty was not found.")
    if (date.fromisoformat(event["as_of"]) - date.fromisoformat(event["first_public"])).days > AGE:
        out.append(f"It was read more than {AGE} days after it was published.")
    return out


def _figures(text: str) -> set[float]:
    return {round(float(m[1]) / 100, 6) for m in extract.PERCENT.finditer(text)}


def _rates(event: dict, body: str, whole: str) -> list[str]:
    """Every percent figure of the order is a rate of the draft, and the other way round."""
    mine = {round(c["rate"], 6) for c in event["channels"]}
    out = [f"A rate of {drafts.percent(r)} is outside {LOW:.0%} to {HIGH:.0%}."
           for r in sorted(mine) if not LOW <= r <= HIGH]
    if any(k in c for c in event["channels"] for k in ("rate_low", "rate_high")):
        out.append("A rate is a range.")
    if left := sorted(_figures(whole) - mine):
        out.append(f"Figures in the text that the draft does not use: "
                   f"{', '.join(map(drafts.percent, left[:6]))}.")
    if lost := sorted(mine - _figures(body)):
        out.append(f"The order itself does not state {', '.join(map(drafts.percent, lost[:6]))}.")
    if NUMBER_WORDS.search(whole):
        out.append("A percentage is written in words.")
    return out


def _dates(event: dict, whole: str) -> list[str]:
    start = event.get("effective")
    if not start or not re.fullmatch(r"20\d\d-\d\d-\d\d", start):
        return ["No start date was read."]
    out = []
    first = date.fromisoformat(event["first_public"])
    if not -7 <= (date.fromisoformat(start) - first).days <= WAIT:
        out.append(f"The start date {start} is far from the day of the order.")
    if {e.get("effective") for e in event["evidence"]} - {start, None}:
        out.append("The rates start on different days.")
    days = {extract.iso_date(m[0]) for m in DAY.finditer(whole)}
    if start not in days:
        out.append("The start date is not in the text.")
    if later := sorted(d for d in days if d > start):
        out.append(f"The text names a later day: {', '.join(later[:3])}.")
    return out


def _pays(channel: dict, country: str) -> bool:
    return country in channel["countries"] or (
        "*" in channel["countries"] and country not in channel["exclude_countries"])


def _countries(event: dict, body: str, lists: str) -> list[str]:
    """A sentence that gives a rate to a country must agree with the draft, and no country is added."""
    out, channels = [], event["channels"]
    named = set(extract.countries_in(body)) | set(extract.countries_in(lists))
    mine = {c for x in channels for c in [*x["countries"], *x["exclude_countries"]]} - {"*"}
    if extra := sorted(mine - named):
        out.append(f"Countries that the text does not name: {', '.join(extra[:5])}.")
    stated = set()
    for sentence in sentences(body):
        rates, here = _figures(sentence), extract.countries_in(sentence)
        stated |= set(here) if rates else set()
        main = EXCEPTION.sub("", sentence)       # "25 percent, except for goods of X"
        for country in extract.countries_in(main) if len(rates) == 1 else ():
            if country != "US" and not any(
                    round(c["rate"], 6) in rates and _pays(c, country) for c in channels):
                out.append(f"The order and the draft give {country} another rate.")
    if quiet := sorted(mine - stated):
        out.append(f"No sentence with a rate names {', '.join(quiet[:5])}.")
    twice = {c for n, x in enumerate(channels) for y in channels[n + 1:]
             if extract.overlap(x.get("hs", []), y.get("hs", [])) for c in mine if _pays(x, c) and _pays(y, c)}
    if twice:
        out.append(f"Two rates for one good: {', '.join(sorted(twice)[:5])}.")
    free = {str(h) for c in channels for h in c["exclude_hs"]}
    for sentence in filter(FREED.search, sentences(body)):
        here = [c for c in extract.countries_in(sentence) if c != "US"]
        codes = extract.hs_of(extract.codes_in(sentence))
        if not here + codes or any(_pays(x, c) for x in channels for c in here) or any(
                not c.startswith(tuple(free) or "x") for c in codes):
            out.append("The order frees some goods, and the draft does not.")
    if any(extract.UNNAMED.search(s) for s in sentences(body) if extract.PERCENT.search(s)):
        out.append("A rate is for countries that are described, not named.")
    return out


def _codes(event: dict, body: str, whole: str) -> list[str]:
    channels = event["channels"]
    said = set(extract.hs_of(extract.codes_in(whole)))
    used = {str(c) for x in channels for c in [*x.get("hs", ()), *x["exclude_hs"]]} - {"*"}
    if left := sorted(s for s in said if not any(s.startswith(u) for u in used)):
        return [f"{len(left)} product codes of the text are not in the draft: {', '.join(left[:5])}."]
    if extra := sorted(u for u in used if not any(s.startswith(u) for s in said)):
        return [f"{len(extra)} product codes are not in the text: {', '.join(extra[:5])}."]
    if any("*" in x.get("hs", ()) for x in channels) and not re.search(
            r"\ball (?:articles|imports|goods|products)\b", body, re.IGNORECASE):
        return ["The order does not say that all goods pay."]
    return []


def run(data: Path, trade) -> dict:
    """Publishes the drafts that pass every test, takes back those that do not, and lists the rest."""
    folder = data / "drafts"
    decided, waiting, accepted = drafts.decisions(folder), [], []
    every = {p.stem: json.loads(p.read_text()) for p in sorted(folder.glob("2*.json"))}
    later = {name: event["id"] for event in every.values() for change in event.get("changes", ())
             for name in change.get("events", ())}
    live = [json.loads(p.read_text()) for p in sorted((folder / "published").glob("*.json"))
            if p.stem in decided]
    for name, event in every.items():
        if name in decided:
            continue
        kept = folder / "checks" / f"{name}.json"
        result = json.loads(kept.read_text()) if kept.exists() else {}
        if result.get("draft_sha") != drafts.sha(event):
            why = ["This version has not been through the check."]
        elif result["status"] != "passed":
            why = result["reasons"]
        else:
            texts = {d: json.loads(p.read_text()) for d in event["documents"]
                     if (p := folder / "text" / f"{d}.json").exists()}
            why = refusals(event, texts) + drafts.same_as(event, live, trade)
        if name in later:
            why = [*why, f"A later document changes it: {later[name]}."]
        path = folder / "published" / f"{name}.json"
        if why:
            waiting.append({"id": name, "title": event["title"], "url": event["sources"][0]["url"],
                            "why": why})
            path.unlink(missing_ok=True)
        else:
            accepted.append(name)
            live.append(event)
            shown = drafts.publishable(event, REVIEW)
            drafts.write(path, shown | {"assumptions": [*shown["assumptions"], *small(texts)]})
        action, before = "auto wait" if why else "auto accept", next(
            (e for e in reversed(drafts.entries(folder)) if e["id"] == name
             and e["action"].startswith("auto ")), None)
        now = {"action": action, "draft_sha": drafts.sha(event), "reason": "; ".join(why)[:2000]}
        if not before or any(before[k] != v for k, v in now.items()):
            drafts.log(folder, {**now, "id": name, "name": REVIEW})
    out = {"at": drafts.utcnow(), "accepted": accepted, "waiting": waiting}
    drafts.write(folder / "waiting.json", out)
    return out


def summary(result: dict) -> str:
    lines = [f"{len(result['accepted'])} accepted by rule, {len(result['waiting'])} wait for a person"]
    lines += [f"accepted  {name}" for name in result["accepted"]]
    for item in result["waiting"]:
        more = f" (and {len(item['why']) - 1} more)" if len(item["why"]) > 1 else ""
        lines.append(f"waits     {item['id']}: {item['why'][0][:160]}{more}")
    return "\n".join(lines)
