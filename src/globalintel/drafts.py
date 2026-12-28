"""Turns new official documents into draft impact events, and lets only checked ones through.

    python -m globalintel.drafts find --db DB --data DIR --since 2026-12-01
    python -m globalintel.drafts check --data DIR
    python -m globalintel.drafts auto --data DIR        accepts by fixed rules, lists the others
    python -m globalintel.drafts list --data DIR
    python -m globalintel.drafts accept ID --name NAME --reason TEXT --data DIR
    python -m globalintel.drafts reject ID --name NAME --reason TEXT --data DIR

A draft holds only numbers that the source states, each with the exact passage. Method and limits:
docs/drafts.md.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from . import drafts_extract as extract
from . import timeline
from .events_auto import by_ai
from .http import Client

# The Federal Register's own site turns programs away. govinfo.gov is the official copy.
HOSTS = {"www.govinfo.gov", "www.whitehouse.gov"}
MAX_SCANS = 150         # pages of one document that are read from pictures
STATUSES = {"in force", "signed, not in force yet", "becomes law without signature",
            "passed, not signed", "proposed", "suspended", "withdrawn", "ended"}
FIELDS = ("id", "title", "summary", "status", "first_public", "as_of", "sources", "assumptions",
          "channels")
# Channel type: its number, and the lowest and highest value that needs no person.
NUMBER = {"import_duty": "rate", "export_limit": "share", "foreign_sales_limit": "share",
          "input_price": "change", "supply_loss": "share", "freight": "rate",
          "interest_rate": "change", "currency": "change", "demand": "change"}
RANGE = {"import_duty": (0.0, 2.0), "input_price": (-0.9, 2.0), "interest_rate": (-0.05, 0.05),
         "currency": (-0.5, 0.5), "demand": (-1.0, 1.0)}  # the others: 0 to 1
NEEDS = {"import_duty": ("countries", "goods"), "export_limit": ("countries", "goods"),
         "foreign_sales_limit": ("countries", "goods"), "freight": ("countries",),  # all goods by sea
         "supply_loss": ("countries", "goods", "users", "months"), "input_price": ("bea",),
         "interest_rate": (), "currency": ("countries",), "demand": ("buyer",)}
BUYERS = {"consumer", "investment", "exports", "defence", "federal_civil", "state_local"}
MAX_DUTY = 500e9        # dollars a year. The whole April 2025 plan is about this large
MIN_DUTY = 1e6          # below this the codes or countries probably miss the trade
MAX_LOSS = 5.0          # percent of revenue of one company
MAX_CAP = 0.10          # share of the duty that rests on "total including the normal duty" rates
MAX_PARTIAL = 0.25      # share of codes that are finer than the trade data
MAX_AGE = 60            # days. An older document may be out of date
SAME_EVENT = 0.5        # share of the draft's trade that an existing event already covers

WATCH = [(re.compile(pattern, re.IGNORECASE), why) for pattern, why in [
    (r"Request for (?:Public )?Comments on Section 232|Initiation of",
     "an investigation starts, no measure yet"),
    (r"^Addressing the Threat to National Security From Imports",
     "an investigation starts, no measure yet"),
    (r"Determination To Extend Section 301 Investigation", "an investigation is extended"),
    (r"Entity List|Unverified List|Military End.User", "names companies, gives no figure"),
    (r"Notice of Final Determination: Case", "a decision about one company"),
]]
# Where the tariff lists of a notice begin: the title of an annex, or a tariff table.
ANNEX_TITLE = re.compile(r"^ *(?:Annex|ANNEX)(?: (?:[A-Z]|[IVX]+|\d+))?[ :.]*$|^-{60,}\n.*Rates of [Dd]uty",
                         re.MULTILINE)
CHANGES = re.compile(r"\b(?:modif\w+|amend\w+|suspension|extension|terminat\w+)\b", re.IGNORECASE)
MEASURE_WORDS = re.compile(
    r"rates? of duty|duty rate|ad valorem|additional dut(?:y|ies)|\btariffs?\b|duty-free"
    r"|excluded from importation|collection of duties", re.IGNORECASE)
DUTY_FREE = re.compile(r"\bDuty.Free\b", re.IGNORECASE)
BLOCKED = re.compile(  # the fixed words of an order that freezes property
    r"All property and interests in property that are in the United States[^\n]{0,400} blocked",
    re.IGNORECASE)
CONTROL_WORDS = re.compile(r"Export Administration Regulations|export controls?\b|license"
                           r" requirement", re.IGNORECASE)
SANCTION_WORDS = re.compile(r"property and interests in property[^.]{0,200}blocked|sanctions? "
                            r"(?:program|provisions?|imposed)", re.IGNORECASE)
WAIVED = re.compile(r"hereby (?:waive|suspend)[^.]{0,60}\bdut(?:y|ies)\b", re.IGNORECASE)


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha(value: object) -> str:
    body = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, suffix=".tmp") as out:
        out.write(json.dumps(value, indent=1, ensure_ascii=False) + "\n")
    Path(out.name).chmod(0o644)
    Path(out.name).replace(path)


# ------------------------------------------------------------------ documents


def rows(db: Path, source: str, since: str) -> list[dict]:
    """Newest version of each document. The store is opened read only."""
    link = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        found = link.execute(
            "SELECT source_key, url, title, published_at, received_at, payload FROM document d"
            " WHERE source=? AND published_at>=? AND version=(SELECT max(version) FROM document"
            " WHERE source=d.source AND source_key=d.source_key) ORDER BY published_at",
            (source, since)).fetchall()
    finally:
        link.close()
    return [dict(zip(("key", "url", "title", "published", "received"), r[:5], strict=True),
                 payload=json.loads(r[5])) for r in found]


def documents(db: Path, since: str) -> list[dict]:
    """White House posts and Federal Register documents. A print of a post joins that post."""
    posts = []
    # A print can appear weeks after the post, so older posts are read to recognise it.
    earlier = (date.fromisoformat(since[:10]) - timedelta(days=30)).isoformat()
    for row in rows(db, "white_house", earlier):
        posts.append({"id": f"wh-{row['key'].rsplit('=', 1)[-1]}", "source": "white_house",
                      "url": row["url"], "title": extract.tidy(row["title"]),
                      "published": row["published"], "received": row["received"],
                      "text": row["payload"].get("text") or "", "prints": [], "record": None})
    out = [p for p in posts if p["published"] >= since]
    letters = {id(p): re.sub(r"[^a-z0-9]", "", p["title"].lower()) for p in posts}
    for row in rows(db, "federal_register", since):
        record = row["payload"]
        name = re.sub(r"[^a-z0-9]", "", extract.tidy(row["title"]).lower())
        signed = record.get("signing_date") or row["published"]
        near = [p for p in posts if same_title(letters[id(p)], name) and abs(
            (date.fromisoformat(p["published"][:10]) - date.fromisoformat(signed)).days) <= 7]
        if near and record["type"] == "Presidential Document":
            near[0]["prints"].append({"url": row["url"], "number": record["document_number"],
                                      "published": row["published"][:10],
                                      "act": act_name(record)})
            continue
        out.append({"id": f"fr-{record['document_number']}", "source": "federal_register",
                    "url": row["url"], "title": extract.tidy(row["title"]),
                    "published": row["published"], "received": row["received"], "text": "",
                    "abstract": extract.tidy(record.get("abstract") or ""), "prints": [],
                    "record": record})
    return out


def same_title(one: str, two: str) -> bool:
    """Two sites print one order with small differences, such as a word left out."""
    return one == two or (one[-12:] == two[-12:] and min(len(one), len(two)) > 40
                          and SequenceMatcher(None, one, two, autojunk=False).ratio() >= 0.9)


def readable(title: str) -> str:
    """A title in capitals, in normal letters."""
    if not title.isupper():
        return title
    small = {"of", "the", "to", "into", "and", "in", "for", "with", "on", "from", "by", "against",
             "a", "an", "its", "their"}
    words = [w if w in small and n else w[:1].upper() + w[1:]
             for n, w in enumerate(title.lower().split())]
    return " ".join(words)


def act_name(record: dict) -> str:
    if record.get("proclamation_number"):
        return f"Proclamation {record['proclamation_number']}"
    if record.get("executive_order_number"):
        return f"Executive Order {record['executive_order_number']}"
    return ""


def decide(doc: dict) -> tuple[str, str, str]:
    """(kind, "draft" | "watch" | "ignore", reason), from the title, the fields and the words."""
    title = doc["title"]
    for pattern, why in WATCH:
        if pattern.search(title) and (doc["record"] is None or timeline.scope(doc["record"])):
            return "", "watch", why
    if doc["record"] is not None:
        kind = timeline.scope(doc["record"])
        if not kind:
            return "", "ignore", "not about duties, export limits, sanctions or trade agreements"
        record = doc["record"]
        if side := timeline.procedural(title, extract.tidy(record.get("action") or ""),
                                       record["type"]):
            return kind, "watch", side
        if record["type"] == "Presidential Document":
            return kind, "draft", "presidential act without a White House post in the store"
        stage, basis = timeline.notice_stage(record, date.today())
        if stage == timeline.NOT_STATED:
            return kind, "watch", "the notice does not state a measure"
        return kind, "draft", f"{stage}: {basis}"
    begins = extract.OPERATIVE.search(doc["text"])
    order = doc["text"][begins.start() if begins else 0:]
    binding = [s for line in order.split("\n") for s in extract.sentences(extract.tidy(line))
               if extract.BINDING.search(s) and not extract.BACKGROUND.search(s)]
    duty = [s for s in binding if MEASURE_WORDS.search(s) or extract.REPLACE.search(s)]
    if timeline.TARIFF_ORDER.search(title) or DUTY_FREE.search(title) or len(duty) >= 3:
        acting = [s for s in duty if re.search(
            r"\d ?(?:percent|%)|shall (?:not |no longer )?(?:be|apply|continue|remain)|suspend"
            r"|terminat|amended|modified|free of the collection of duties", s) and not re.search(
            r"inconsistent with|modifications? to the HTSUS|continue to monitor|general provisions"
            r"|[Nn]othing in this", s)]
        if acting:
            return "tariff", "draft", f"the order acts on duties: “{acting[0][:160]}”"
        return "tariff", "watch", "about duties, but it orders no change of a duty"
    if BLOCKED.search(order) or any(SANCTION_WORDS.search(s) for s in binding):
        return "sanctions", "draft", "the order sets or lifts sanctions"
    if sum(bool(CONTROL_WORDS.search(s)) for s in binding) >= 2:
        return "export_control", "watch", "asks agencies to act on export controls"
    if re.search(r"\bTrade\b.*\bAgreement\b|\bAgreement\b.*\bTrade\b", title):
        return "trade_agreement", "draft", "carries out a trade agreement"
    return "", "ignore", "no duty, export limit or sanction in the order"


# ------------------------------------------------------------------ full text


class Blocked(Exception):
    """The site did not give the text. Nothing is done to get around that."""


class Reader:
    """Fetches full text and annexes from the two official sites, politely and once.

    White House orders come from whitehouse.gov, Federal Register documents from govinfo.gov.
    """

    def __init__(self, folder: Path, client: Client | None = None, offline: bool = False) -> None:
        self.folder, self.offline = folder, offline
        self.client = client or Client(spacing=2.0)
        self.closed: dict[str, str] = {}  # site: why we stopped asking it

    def get(self, url: str) -> httpx.Response:
        host = urlsplit(url).hostname or ""
        if host not in HOSTS:
            raise Blocked(f"{host} is not one of our sources")
        if host in self.closed:
            raise Blocked(self.closed[host])
        try:
            response = self.client.get(url, tries=1)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (401, 403, 429) or code >= 500:  # it asks us to stop, so we stop
                self.closed[host] = f"{host} answered {code}, so it was not asked again"
            raise Blocked(self.closed.get(host, f"{host} answered {code}")) from exc
        except httpx.TransportError as exc:
            # Also what happens when the site sends programs to a host that checks for people.
            self.closed[host] = f"{host} did not give the full text to this program"
            raise Blocked(self.closed[host]) from exc
        if (response.url.host or "") not in HOSTS:
            self.closed[host] = f"{host} sends programs to {response.url.host}"
            raise Blocked(self.closed[host])
        return response

    def read(self, doc: dict) -> dict:
        """{"text", "url", "annexes": [{url, text}], "missing": [...]}, kept on disk."""
        path = self.folder / f"{doc['id']}.json"
        if path.exists():
            kept = json.loads(path.read_text())
            if self.offline or not kept["missing"] and kept["received"] == doc["received"]:
                return kept
        out = {"id": doc["id"], "url": doc["url"], "received": doc["received"],
               "text": doc["text"], "annexes": [], "missing": []}
        if self.offline:
            out["missing"].append("Nothing was fetched in this run.")
            return out
        try:
            if doc["source"] == "white_house":
                page = self.get(doc["url"]).text
                for link in annex_links(page, doc["url"]):
                    try:
                        out["annexes"].append({"url": link, **annex_pages(
                            self.get(link).content, every=True)})
                    except Blocked as exc:
                        out["missing"].append(f"The annex {link} could not be read: {exc}.")
                if not out["annexes"] and re.search(r"\bAnnex\b", doc["text"]):
                    self.annex_in_print(doc, out)
            else:
                record = doc["record"]
                day = (record.get("publication_date") or doc["published"])[:10]
                raw = self.get(govinfo(day, record["document_number"], "html")).text
                begins = ANNEX_TITLE.search(raw)
                out["text"] = unwrap(raw[:begins.start()] if begins else raw)
                tail = layout(raw[begins.start():]) if begins else ""
                if extract.codes_in(tail):
                    out["annexes"].append({"url": doc["url"], "text": tail})
                if "[GRAPHIC]" in raw:  # the lists are pictures here, and pages of the PDF
                    self.annex(govinfo(day, record["document_number"], "pdf"), out,
                               "" if extract.codes_in(tail) else tail.strip()[:3000])
        except Blocked as exc:
            out["missing"].append(f"The full text could not be read: {exc}.")
        write(path, out)
        return out


    def annex(self, link: str, out: dict, title: str = "") -> None:
        """Adds the lists of a PDF. title: words of the text edition that say what a list is for."""
        try:
            found = annex_pages(self.get(link).content)
        except Blocked as exc:
            out["missing"].append(f"The annex {link} could not be read: {exc}.")
            return
        out["missing"] += found.pop("missing", [])
        if found["text"]:
            found["text"] = f"{title}\n{found['text']}".lstrip()
            out["annexes"].append({"url": link, **found})

    def annex_in_print(self, doc: dict, out: dict) -> None:
        """Some annexes are only in the Federal Register's print of a White House order."""
        for item in doc["prints"]:
            self.annex(govinfo(item["published"], item["number"], "pdf"), out)
        if not out["annexes"]:
            out["missing"].append("The order names an annex that was not found.")


def govinfo(day: str, number: str, form: str) -> str:
    """The official copy of a Federal Register document. form: "html" or "pdf"."""
    end = "htm" if form == "html" else form
    return f"https://www.govinfo.gov/content/pkg/FR-{day}/{form}/{number}.{end}"


def annex_links(page: str, base: str) -> list[str]:
    """PDF annexes linked by the page, without the scan of the signed order itself."""
    found = [urljoin(base, x) for x in re.findall(r'href="([^"]+\.pdf)"', page, re.IGNORECASE)]
    return [x for x in dict.fromkeys(found) if urlsplit(x).hostname == "www.whitehouse.gov"
            and not re.search(r"/(?:eo|proc)-\d+\.pdf$", x)]


def annex_pages(content: bytes, every: bool = False) -> dict:
    """{"text"} of the pages that hold tariff codes, or of all pages.

    Pages that are only a picture are read with tesseract if it is installed, and marked "scanned".
    """
    try:
        pages = pdf_text(content).removesuffix("\f").split("\f")
    except Blocked:
        if not shutil.which("pdftotext"):
            raise
        pages = [""] * scan_count(content)
    pictures = [n for n, page in enumerate(pages) if len(page.split()) < 80
                and not extract.codes_in(page)]
    out: dict = {"text": ""}
    images = scans(content, pictures) if pictures else {}
    if len(images) < len(pictures) and not any(extract.codes_in(p) for p in pages):
        out["missing"] = [f"{len(pictures) - len(images)} pages are pictures and were not read."]
    for n, page in images.items():
        if extract.codes_in(page):
            pages[n] = page
            out["scanned"] = True
    kept = [p for p in pages if every or len(extract.codes_in(p)) >= 3
            or len(extract.HEADING99.findall(p)) >= 3]
    out["text"] = "\n\f".join(kept)
    if every and not out["text"].strip():
        raise Blocked("the PDF holds no text")
    if every:
        out.pop("missing", None)
    return out


def scan_count(content: bytes) -> int:
    done = subprocess.run(["pdfinfo", "-"], input=content, capture_output=True, timeout=60,
                          check=False)
    match = re.search(rb"Pages:\s+(\d+)", done.stdout)
    return int(match[1]) if match else 0


def scans(content: bytes, pages: list[int]) -> dict[int, str]:
    """Text of page pictures by text recognition. Single characters can be wrong."""
    if not (shutil.which("tesseract") and shutil.which("pdftoppm")) or len(pages) > MAX_SCANS:
        return {}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.pdf"
        path.write_bytes(content)

        def one(n: int) -> tuple[int, str]:
            image = Path(folder) / f"p{n}"
            try:
                subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "-singlefile", "-f",
                                str(n + 1), "-l", str(n + 1), str(path), str(image)],
                               capture_output=True, timeout=60, check=True)
                done = subprocess.run(
                    ["tesseract", f"{image}.png", "-", "--psm", "6"], capture_output=True,
                    timeout=90, check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
            except (subprocess.SubprocessError, OSError):
                return n, ""
            return n, done.stdout.decode("utf-8", "replace")

        with ThreadPoolExecutor(3) as pool:
            return {n: text for n, text in pool.map(one, pages) if text.strip()}


def pdf_text(content: bytes) -> str:
    if not shutil.which("pdftotext"):
        raise Blocked("pdftotext is not installed")
    done = subprocess.run(["pdftotext", "-layout", "-", "-"], input=content, capture_output=True,
                          timeout=120, check=False)
    if done.returncode or not done.stdout.strip():
        raise Blocked("the PDF holds no text")
    return done.stdout.decode("utf-8", "replace")


def layout(text: str) -> str:
    """A table of the Federal Register's text edition, with blanks for the rows of dots."""
    text = re.sub(r"<[^>\n]{1,200}>|\[\[Page \d+\]\]|\[GRAPHIC\].*", "", html.unescape(text))
    text = re.sub(r"^( *)''", r"\1", text.replace("``", "''"), flags=re.MULTILINE)
    return re.sub(r"\.{3,}", "    ", text)


def unwrap(text: str) -> str:
    """Federal Register text: drop markup and page marks, join the lines of a paragraph."""
    text = re.sub(r"<[^>\n]{1,200}>|\[\[Page \d+\]\]", "", text)
    text = re.sub(r"\[GRAPHIC\].*", "", html.unescape(text))
    parts = re.split(r"\n\s*\n|\n(?= {4}\S)", text)
    return "\n".join(" ".join(p.split()) for p in parts if p.strip())


# ------------------------------------------------------------------ drafts


def slug(title: str, day: str) -> str:
    skip = {"the", "of", "to", "into", "and", "in", "united", "states", "for", "with", "on", "its",
            "their", "imports", "a", "from", "by", "against", "additional", "notice", "acts"}
    words = [w for w in re.findall(r"[a-z0-9]+", title.lower().replace("'s", "")) if w not in skip]
    return f"{day[:10]}-{'-'.join(words[:7])}"


def authority(text: str, title: str = "") -> str:
    """The law a duty rests on."""
    clean = re.sub(r"section 301 of title 3|title 3.{0,40}section 301", "", text, flags=re.IGNORECASE)
    for source in (title, clean):
        found = Counter(re.findall(r"\bsection (122|201|203|232|301|338)\b", source, re.IGNORECASE))
        if found:
            best = found.most_common(1)[0][0]
            return "Section 201" if best == "203" else f"Section {best}"
    if re.search(r"International Emergency Economic Powers|IEEPA|national emergency", text, re.IGNORECASE):
        return "IEEPA"
    return ""


def who(rate: float, channels: list[dict]) -> str:
    """Whom a rate is for, when that is short to say."""
    codes = {c for x in channels if x["rate"] == rate for c in x["countries"]}
    if "*" in codes:
        other = any(x["exclude_countries"] for x in channels if x["rate"] == rate)
        return " for all other countries" if other else " for all countries"
    if len(codes) == 1:
        called = [i.strip()[3:] for i in extract.COUNTRY_NAMES.replace("\n", "|").split("|")
                  if i.strip()[:2] in codes]
        return f" for {min(called, key=len)}" if called else ""
    return f" for {len(codes)} countries"


def first_sentence(text: str) -> str:
    """Up to 300 characters. The stop in "U.S. Trade Representative" ends no sentence."""
    first = re.split(r"(?<!\bU\.S)\. (?=[A-Z])", text.strip())[0][:300]
    return first and first.rstrip(".") + "."


def percent(value: float) -> str:
    return f"{value * 100:.4g}%"


def make(docs: list[dict], texts: list[dict], kind: str, today: date) -> dict:
    """One draft from one document, or from notices of one measure published on one day."""
    lead, text = docs[0], texts[0]
    whole = " ".join(t["text"] for t in texts)
    reading, channels, evidence, checks = extract.Reading(), [], [], []
    for part, doc in zip(texts, docs, strict=True):  # several notices of one day: one draft
        if not part["text"]:
            continue
        one = extract.read(part["text"], doc["url"], part["annexes"])
        more, proof, notes = extract.channels(one)
        for n, channel in enumerate(more):
            twin = next((c for c in channels if all(c[k] == channel[k] for k in (
                "rate", "countries", "hs"))), None)
            if twin:  # the same duty, printed twice
                twin["exclude_hs"] = sorted({*twin["exclude_hs"], *channel["exclude_hs"]})
                continue
            evidence += [{**e, "field": f"channels[{len(channels)}].rate"} for e in proof
                         if e["field"] == f"channels[{n}].rate"]
            channels.append(channel)
        checks += notes
        reading.add(one)
    if kind != "tariff":
        channels, evidence = [], []
        checks = ["The rules read duty rates only. The size of this measure needs a person."]
    for part in texts:
        checks += part["missing"]
    if any(a.get("scanned") for t in texts for a in t["annexes"]):
        checks.append("A list was read from a picture by text recognition. Compare its codes with "
                      "the source.")
    if lead["source"] == "federal_register" and not text["text"]:
        checks.append("Only the title and the abstract were read.")
        channels = []
    starts = sorted({r.effective for r in reading.rates if r.effective and r.kind != "later"}
                    or {e["date"] for e in reading.effective})
    starts = [d for d in starts if d >= lead["published"][:7] + "-01"] or starts[-1:]
    # The clause that sets the duty wins over later stages of the same order.
    begins = starts[0] if starts else (lead["record"] or {}).get("effective_on")
    if lead["record"] is not None and lead["record"]["type"] != "Presidential Document":
        stage = timeline.notice_stage(lead["record"], today)[0]
    else:
        stage = timeline.presidential_stage(lead["title"])[0]
    status = {timeline.PROPOSED: "proposed", timeline.PAUSED: "suspended",
              timeline.ENDED: "ended"}.get(stage) or (
        "suspended" if WAIVED.search(whole) else
        "signed, not in force yet" if begins and begins > today.isoformat() else "in force")
    if not begins and kind == "tariff":
        checks.append("No start date was found.")
    if len(starts) > 1:
        checks.append("Several start dates: " + ", ".join(starts))
    if reading.ban_quote or reading.banned_hs:
        checks.append(f"It bans imports of {len(reading.banned_hs)} product groups. The engine has "
                      "no channel for an import ban.")
    acts = reading.acts
    changes = [a for a in acts if a["how"]]
    if stage in (timeline.CHANGED, timeline.PAUSED, timeline.ENDED) or any(
            r.before is not None or r.ends for r in reading.rates):
        checks.append("It changes an earlier order. The rates are compared with no duty at all. "
                      "Against the day before, the change can be smaller.")
    if any(r.ends for r in reading.rates):
        checks.append("It also takes goods off an earlier duty. They are listed in `lifted`.")
    if re.search(r"USMCA|United States-Mexico-Canada Agreement", whole) and any(
            {"CA", "MX", "*"} & set(c["countries"]) for c in channels):
        checks.append("The order mentions USMCA goods. The share that pays nothing or less is not "
                      "in the text.")
    everything = whole + " ".join(a["text"] for t in texts for a in t["annexes"])
    law = authority(whole, lead["title"])
    if law != "Section 232" and extract.OTHER_LAW.search(everything) and any(
            "*" in c["hs"] for c in channels):
        checks.append("The text gives goods under Section 232 duties a different treatment. Their "
                      "codes are not in it, so too much trade may be counted.")
    if re.search(r"content of", whole) and re.search(r"(?:copper|aluminum|steel|metal) content",
                                                     whole):
        checks.append("Part of the duty is charged on the metal content only.")
    if kind == "tariff" and not channels:
        checks.append("No channel could be built from the text.")
    rates = sorted({c["rate"] for c in channels}, reverse=True)
    name = (timeline.measure(lead["title"]) or ("", ""))[1]
    what = ("The order sets" if lead["source"] == "white_house" else "The document sets")
    said = [percent(rate) + who(rate, channels) for rate in rates]
    summary = (f"{what} extra duties of {', '.join(said[:6])}"
               f"{' and others' if len(rates) > 6 else ''}." if rates else
               first_sentence(docs[0].get("abstract") or "") or
               "The document changes trade rules. No rate was read from it.")
    if begins:
        summary += f" Start date in the text: {begins}."
    partial = reading.partial / reading.codes if reading.codes else 0.0
    assumptions = ["All numbers were read from the text by fixed rules.",
                   "Rates are the added duty, compared with no duty at all."]
    if partial:
        assumptions.append("Some goods are listed at eight or ten digits. We work at six, so more "
                           "trade is counted than the order covers.")
    if reading.exempt_hs:
        assumptions.append("Goods on the exemption lists are left out at six digits.")
    draft = {
        "id": slug(lead["title"], lead["published"]), "title": readable(lead["title"]),
        "summary": summary,
        "status": status, "first_public": lead["published"][:10], "as_of": today.isoformat(),
        "sources": [{"url": u, "what it shows": w} for u, w in sources(docs, texts)],
        "assumptions": assumptions, "channels": channels, "draft": True, "kind": kind,
        "measure": name, "authority": law or authority(lead.get("abstract", "")),
        "compared_with": "no duty", "effective": begins, "evidence": evidence,
        "exemptions": reading.exempt_quotes[:8], "changes": changes,
        "replaced": [{"from": r.before, "to": r.rate, "countries": r.countries, "quote": r.quote,
                      "url": r.url, "effective": r.effective} for r in reading.rates
                     if r.before is not None and r.kind in ("added", "cap")],
        "lifted": [{"rate": r.rate, "countries": r.countries, "hs": r.hs, "quote": r.quote,
                    "url": r.url} for r in reading.rates if r.ends],
        "banned_hs": reading.banned_hs, "partial_codes": round(partial, 3),
        "scope_limited": reading.scope_limited, "documents": [d["id"] for d in docs],
        "needs_check": list(dict.fromkeys(checks)),
    }
    return draft


def act_index(db: Path) -> dict[str, dict]:
    """Every numbered order in the store: its title, its addresses and its document."""
    out: dict[str, dict] = {}
    for row in rows(db, "federal_register", "2000-01-01"):
        if name := act_name(row["payload"]):
            out[name] = {"title": extract.tidy(row["title"]), "urls": [row["url"]],
                         "number": row["payload"]["document_number"], "document": None}
        elif found := timeline.measure(row["title"]):  # notices have no number of their own
            entry = out.setdefault(found[1], {"title": found[1], "urls": [], "number": "",
                                              "document": None})
            entry["urls"].append(row["url"])
    for doc in documents(db, "2025-01-20"):
        for item in doc["prints"]:
            if item["act"] in out:
                out[item["act"]]["urls"].insert(0, doc["url"])
                out[item["act"]]["document"] = doc["id"]
    return out


def event_of(act: dict, events: list[dict]) -> list[dict]:
    """The events that rest on an order, automatic drafts of that order first."""
    urls = {address(u) for u in act["urls"]} | {act["number"]}
    found = [e for e in events if act["document"] in e.get("documents", ())
             or f"fr-{act['number']}" in e.get("documents", ())
             or any(address(s["url"]) in urls for s in e["sources"])]
    return sorted(found, key=lambda e: not e.get("draft"))


def link(draft: dict, acts: dict[str, dict], events: list[dict]) -> dict:
    """Ties a draft that changes earlier orders to them, and states each change.

    A replaced rate gets the goods and countries of the channel it replaces, if an event with that
    channel is known. A person must confirm that, so the gate stops such a draft.
    """
    own = {address(s["url"]) for s in draft["sources"]}
    events = [e for e in events if e["id"] != draft["id"]
              and e["first_public"] <= draft["first_public"]
              and not own & {address(s["url"]) for s in e["sources"]}]
    if draft["measure"] in acts and CHANGES.search(draft["title"]):
        draft["changes"].append({"act": draft["measure"], "how": "amends", "quote": draft["title"],
                                 "url": draft["sources"][0]["url"]})
    tied, checks, said = {}, [], []
    for change in draft["changes"]:
        act = acts.get(change["act"])
        change["title"] = act and act["title"]
        change["order"] = act and act["urls"][0]
        tied[change["act"]] = event_of(act, events) if act else []
        change["events"] = [e["id"] for e in tied[change["act"]]]
        if change["events"]:
            checks.append(f"It {change['how']} {change['act']}, which the event "
                          f"{change['events'][0]} rests on. That event may need an update.")
    for item in draft["replaced"]:
        if any(abs(c.get("rate", -1) - item["to"]) < 1e-9 for c in draft["channels"]):
            continue
        cited = [f"{a} {b}" for a, b in extract.ACT.findall(item["quote"])]
        order = sorted(tied, key=lambda act: act not in cited)
        words = f"{percent(item['from'])} becomes {percent(item['to'])}"
        if named := [c for c in item["countries"] if c != "*"]:
            words += f" for {extract.names(named)}"
        match = next(((act, event, channels) for act in order for event in tied[act]
                      if (channels := replaced_channels(item, event))), None)
        if not match:
            where = cited or [a for a in order if tied[a]] or order
            said.append(words + (f" in {where[0]}" if where else ""))
            checks.append(f"A rate in an earlier order changes: {said[-1]}. No event with the old "
                          "rate is known, so its countries and goods are missing.")
            continue
        act, event, channels = match
        item |= {"act": act, "event": event["id"]}
        said.append(f"{words} in {act}")
        for channel in channels:
            draft["evidence"].append({
                "field": f"channels[{len(draft['channels'])}].rate", "value": item["to"],
                "countries": channel["countries"] if len(channel["countries"]) < 27 else
                [f"{len(channel['countries'])} countries"], "kind": "added",
                "quote": item["quote"], "url": item["url"], "effective": item["effective"],
                "before": item["from"]})
            draft["channels"].append(channel)
        checks.append(f"It changes the event {event['id']}: {said[-1]}. Countries and goods were "
                      "taken from that event. Compare them, and update that event if it is live.")
    if said:
        draft["summary"] = re.sub(r"^The document changes trade rules\. No rate was read from it\.",
                                  "", draft["summary"]).strip()
        draft["summary"] = (f"It changes an earlier order: {'; '.join(dict.fromkeys(said))}. "
                            + draft["summary"]).strip()
    if draft["channels"]:
        draft["needs_check"] = [c for c in draft["needs_check"]
                                if c != "No channel could be built from the text."]
    draft["needs_check"] = list(dict.fromkeys(draft["needs_check"] + checks))
    return draft


def replaced_channels(item: dict, event: dict) -> list[dict]:
    """The channels of an event at the old rate, with the new rate and the countries it names."""
    out = []
    named = [c for c in item["countries"] if c != "*"]
    for channel in event["channels"]:
        if channel["type"] != "import_duty" or abs(channel["rate"] - item["from"]) > 1e-9:
            continue
        countries = channel["countries"]
        if named:
            countries = named if "*" in countries else [c for c in named if c in countries]
        if countries:
            out.append({**{k: v for k, v in channel.items() if k not in ("rate_low", "rate_high")},
                        "countries": countries, "rate": round(item["to"], 6)})
    return out


def sources(docs: list[dict], texts: list[dict]) -> list[tuple[str, str]]:
    out = []
    for doc, text in zip(docs, texts, strict=True):
        out.append((doc["url"], doc["title"]))
        out += [(p["url"], f"Federal Register print. {p['act']}".strip()) for p in doc["prints"]]
        out += [(a["url"], "Annex") for a in text["annexes"] if a["url"] != doc["url"]]
    return out


def stamp(draft: dict, texts: list[dict], decision: str) -> dict:
    clean = {k: v for k, v in draft.items() if k not in ("made", "as_of")}
    draft["made"] = {"at": utcnow(), "reason": decision, "draft_sha": sha(clean),
                     "text_sha": sha([[t["text"], t["annexes"], t["missing"]] for t in texts])}
    return draft


def untouched(draft: dict) -> bool:
    """Whether the file is still what the program wrote."""
    clean = {k: v for k, v in draft.items() if k not in ("made", "as_of")}
    return draft.get("made", {}).get("draft_sha") == sha(clean)


def find(db: Path, data: Path, since: str, reader: Reader | None = None,
         today: date | None = None, shocks: Path | None = None) -> dict:
    """Writes drafts and DATA/drafts/found.json, the list of what was looked at and why."""
    folder, today = data / "drafts", today or date.today()
    reader = reader or Reader(folder / "text")
    decided = decisions(folder)
    listed, groups = [], defaultdict(list)
    for doc in documents(db, since):
        kind, verdict, why = decide(doc)
        if verdict == "ignore":
            continue
        listed.append({"document": doc["id"], "title": doc["title"], "url": doc["url"],
                       "published": doc["published"], "kind": kind, "decision": verdict,
                       "reason": why, "draft": None})
        if verdict == "draft":
            key = timeline.measure(doc["title"])
            alone = doc["source"] == "white_house" or not key
            groups[doc["id"] if alone else (key[0], doc["published"])].append(
                (doc, kind, why, listed[-1]))
    made = kept = 0
    acts = act_index(db)
    events = [json.loads(p.read_text()) for p in sorted(shocks.glob("*.json"))] if shocks else []
    events += [json.loads(p.read_text()) for p in sorted(folder.glob("2*.json"))]
    # Oldest first, so that a change finds the draft of the order it changes.
    for group in sorted(groups.values(), key=lambda g: g[0][0]["published"][:10]):
        docs, kind = [g[0] for g in group], group[0][1]
        texts = [reader.read(doc) for doc in docs]
        draft = stamp(link(make(docs, texts, kind, today), acts, events), texts, group[0][2])
        path = folder / f"{draft['id']}.json"
        for *_, line in group:
            line["draft"] = draft["id"]
        if path.exists():
            old = json.loads(path.read_text())
            if old["documents"] != draft["documents"]:
                draft["id"] = f"{draft['id']}-{docs[0]['id'].split('-', 1)[1]}"
                path = folder / f"{draft['id']}.json"
                for *_, line in group:
                    line["draft"] = draft["id"]
                old = json.loads(path.read_text()) if path.exists() else None
            if old and (draft["id"] in decided or not untouched(old)
                        or old["made"]["draft_sha"] == draft["made"]["draft_sha"]):
                kept += 1  # a person's work, a decision or the same draft: never overwritten
                continue
        write(path, draft)
        events = [e for e in events if e["id"] != draft["id"]] + [draft]
        made += 1
    watch = sanctions(db, since)
    result = {"at": utcnow(), "since": since, "new_or_changed": made, "kept": kept,
              "documents": listed, "sanctions": watch}
    write(folder / "found.json", result)
    return result


def sanctions(db: Path, since: str) -> list[dict]:
    """OFAC changes per day. They name people and firms and give no figure, so no draft is made."""
    days: dict[str, dict] = {}
    for row in rows(db, "ofac_change", since):
        day = days.setdefault(row["published"][:10], {"date": row["published"][:10],
                                                      "actions": Counter(), "programs": Counter()})
        day["actions"][row["payload"].get("action") or "change"] += 1
        for program in (row["payload"].get("programs_added") or []) + (
                row["payload"].get("programs_removed") or []):
            day["programs"][program if isinstance(program, str) else program.get("name", "")] += 1
    return [{**d, "actions": dict(d["actions"]), "programs": dict(d["programs"].most_common(5))}
            for d in days.values()]


# ------------------------------------------------------------------ the gate


def valid(event: dict) -> list[str]:
    """Faults of form. An event with one of these can never be published."""
    out = [f"The field “{f}” is missing." for f in FIELDS if f not in event]
    if out:
        return out
    if event["status"] not in STATUSES:
        out.append(f"The status “{event['status']}” is not known.")
    if not event["channels"]:
        out.append("It has no channel, so there is nothing to calculate.")
    for source in event["sources"]:
        if urlsplit(source.get("url", "")).scheme != "https" or not source.get("what it shows"):
            out.append("A source has no https address or no description.")
    for n, channel in enumerate(event["channels"]):
        name = NUMBER.get(channel.get("type"))
        if not name:
            out.append(f"Channel {n} has an unknown type.")
            continue
        for key in (name, f"{name}_low", f"{name}_high"):
            value = channel.get(key)
            if value is None and key != name:
                continue
            if isinstance(value, bool) or not isinstance(value, int | float):
                out.append(f"Channel {n} has no number for “{key}”.")
        for need in NEEDS[channel["type"]]:
            if need == "goods":
                if not channel.get("hs") and not channel.get("bea"):
                    out.append(f"Channel {n} names no goods.")
            elif need == "buyer":
                if channel.get("buyer") not in BUYERS:
                    out.append(f"Channel {n} names no known buyer.")
            elif need == "months":
                if isinstance(channel.get("months"), bool) or not isinstance(
                        channel.get("months"), int | float):
                    out.append(f"Channel {n} does not say how many months the loss lasts.")
            elif not channel.get(need):
                word = {"countries": "country", "users": "user", "bea": "goods"}[need]
                out.append(f"Channel {n} names no {word}.")
    return out


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", extract.tidy(text)).strip()


def quoted(event: dict, texts: dict[str, dict]) -> list[str]:
    """Every rate must stand in a quote, and every quote in the stored text of its source."""
    stored: dict[str, list[str]] = defaultdict(list)
    for item in texts.values():
        stored[item["url"]].append(flat(item["text"]))
        for annex in item["annexes"]:
            stored[annex["url"]].append(flat(annex["text"]))
    out = []
    for n, channel in enumerate(event["channels"]):
        name = NUMBER.get(channel.get("type"), "rate")
        value = channel.get(name)
        if channel.get("type") == "supply_loss" and not any(
                e.get("field") == f"channels[{n}].months" for e in event.get("evidence", [])):
            out.append(f"Channel {n}: no passage is given for the {channel.get('months')} months.")
        proof = [e for e in event.get("evidence", []) if e.get("field") == f"channels[{n}].{name}"]
        if not proof:
            out.append(f"Channel {n}: no passage is given for {value}.")
            continue
        for item in proof:
            quote = flat(item.get("quote", ""))
            # A fall is stated as a plain figure, so only the size is compared.
            if round(abs(float(value or 0)), 6) not in stated(quote):
                out.append(f"Channel {n}: the passage does not contain {percent(value or 0)}.")
                break
            found = stored.get(item.get("url", ""), [])
            # A table row is rebuilt from its cells, so its words are compared line by line.
            if not any(quote in text or heading_match(quote, text) for text in found):
                out.append(f"Channel {n}: the passage was not found in the stored source.")
                break
    return out


def stated(quote: str) -> set[float]:
    """All percent figures of a passage as fractions, also 25 basis points and 1/4 percentage point."""
    out = {round(float(m[1]) / 100, 6) for m in extract.PERCENT.finditer(quote)}
    out |= {round(float(m[1]) / 1e4, 6) for m in re.finditer(
        r"(\d{1,4}(?:\.\d+)?)[ -]basis[ -]points?", quote, re.IGNORECASE)}
    out |= {round((int(m[1] or 0) + int(m[2]) / int(m[3])) / 100, 6) for m in re.finditer(
        r"(?:(\d{1,2})[ -])?\b(\d)/([2-9])[ -]percent", quote, re.IGNORECASE)}
    return out


def heading_match(quote: str, text: str) -> bool:
    if not re.match(r"99\d\d\.\d\d\.\d\d ", quote) or len(quote) < 20:
        return False
    head = quote[:10]
    # All words of the row, in order, close to its heading.
    for match in re.finditer(re.escape(head), text):
        if quote[11:] in text[match.end():match.end() + len(quote) + 200]:
            return True
    return False


def authority_of(event: dict) -> str:
    return event.get("authority") or authority(" ".join(
        [event.get("title", ""), event.get("summary", ""), *event.get("assumptions", [])]),
        event.get("title", ""))


def address(url: str) -> str:
    """One name for a Federal Register document, whichever official site a file cites."""
    match = re.search(r"(?:federalregister|govinfo)\.gov/.*?\b(\d{4}-\d{5})\b", url)
    return match[1] if match else url.rstrip("/")


def same_as(event: dict, others: list[dict], trade) -> list[str]:
    """Existing events that this one may repeat."""
    from .impact import covers

    def mask(item: dict, kind: str = "import_duty"):
        total = None
        for channel in item["channels"]:
            if channel["type"] == kind:
                hit = covers(trade, channel)
                total = hit if total is None else total | hit
        return total

    mine, out = mask(event), []
    kinds = sorted({c["type"] for c in event["channels"]} - {"import_duty"})
    value = trade["imports"].to_numpy()
    own = {address(s["url"]) for s in event["sources"]
           if "/uploads/" not in s["url"]}
    for other in others:
        if other["id"] == event["id"]:
            continue
        if own & {address(s["url"]) for s in other["sources"]}:
            out.append(f"Its source is already used by the event {other['id']}.")
            continue
        if other.get("status") not in ("ended", "withdrawn"):
            out += [f"The event {other['id']} has a channel of the same kind ({kind}) for the same "
                    "goods or countries." for kind in kinds if repeats(event, other, kind)]
        theirs = mask(other)
        if mine is None or theirs is None or other.get("status") in ("ended", "withdrawn"):
            continue
        base = float(value[mine].sum())
        share = float(value[mine & theirs].sum()) / base if base else 0.0
        if share >= SAME_EVENT and authority_of(event) and (
                authority_of(event) == authority_of(other)):
            out.append(f"The event {other['id']} has the same law and covers {share:.0%} of the "
                       "same trade.")
    return out


def repeats(event: dict, other: dict, kind: str) -> bool:
    """Whether two events have a channel of one kind that meets in every field both of them use."""
    def meet(a: list, b: list) -> bool:
        return "*" in a or "*" in b or any(
            str(x).startswith(str(y)) or str(y).startswith(str(x)) for x in a for y in b)

    return any(all(meet(*(v if isinstance(v, list) else [v] for v in (a[k], b[k])))
                   for k in ("countries", "hs", "bea", "buyer") if a.get(k) and b.get(k))
               for a in event["channels"] if a["type"] == kind
               for b in other["channels"] if b["type"] == kind)


def judge(event: dict, texts: dict[str, dict], others: list[dict], engine: dict | None) -> dict:
    """The gate. engine: {"tables", "companies"}, or None to skip the calculation (never passes)."""
    faults = valid(event)
    reasons, facts = list(faults), {}
    if not faults:
        proof = quoted(event, texts)
        reasons += proof
        for n, channel in enumerate(event["channels"]):
            name = NUMBER[channel["type"]]
            values = [channel[k] for k in (name, f"{name}_low", f"{name}_high") if k in channel]
            low, top = RANGE.get(channel["type"], (0.0, 1.0))
            if wrong := [v for v in values if not low <= v <= top]:
                reasons.append(f"Channel {n}: {percent(max(wrong, key=abs))} is outside "
                               f"{low * 100:.0f} to {top:.0%}.")
    if event.get("compared_with") not in ("no duty", "the day before"):
        reasons.append("It does not say what the rates are compared with.")
    reasons += [c.removeprefix("cap: ") for c in event.get("needs_check", [])
                if not c.startswith("cap: ")]
    if (first := event.get("first_public")) and event.get("as_of") and (
            date.fromisoformat(event["as_of"]) - date.fromisoformat(first)).days > MAX_AGE:
        reasons.append(f"The document is more than {MAX_AGE} days old. A later one may have changed "
                       "or ended the measure.")
    if event.get("partial_codes", 0) > MAX_PARTIAL:
        reasons.append(f"{event['partial_codes']:.0%} of the product codes are finer than six "
                       "digits, so too much trade is counted.")
    if event.get("scope_limited"):
        reasons.append("The annex covers only some goods inside a product code.")
    if engine is None:
        reasons.append("The figures were not calculated.")
    elif not faults:
        reasons += figures(event, others, engine, facts)
    reasons = list(dict.fromkeys(reasons))
    return {"id": event["id"], "at": utcnow(), "draft_sha": sha(event), "facts": facts,
            "status": "needs review" if reasons else "passed", "faults": faults,
            "reasons": reasons}


def figures(event: dict, others: list[dict], engine: dict, facts: dict) -> list[str]:
    from . import impact

    tables, companies, out = engine["tables"], engine["companies"], []
    trade = tables.trade
    known = set(trade["country"]) | set(extract.NAMES.values())
    groups = set(trade["hs6"])
    for n, channel in enumerate(event["channels"]):
        named = set(channel.get("countries", [])) | set(channel.get("exclude_countries", []))
        if strange := sorted(named - known - {"*"}):
            out.append(f"Channel {n}: unknown countries {', '.join(strange[:5])}.")
        codes = [c for c in channel.get("hs", []) if c != "*"]
        lost = [c for c in codes if not any(g.startswith(c) for g in groups)]
        if lost:
            out.append(f"Channel {n}: {len(lost)} of {len(codes)} product codes are not in the "
                       f"2024 trade data ({', '.join(lost[:5])}).")
        groups_of = set(tables.c)
        if lost := [c for c in channel.get("bea", []) if c != "*" and not any(
                g.startswith(str(c)) for g in groups_of)]:
            out.append(f"Channel {n}: unknown industry codes {', '.join(map(str, lost[:5]))}.")
    if out:
        facts["unknown"] = True
    try:
        frame, totals = impact.evaluate(tables, event, companies)
    except (KeyError, ValueError) as exc:  # a part that the engine needs is missing
        return [*out, f"The engine could not calculate it: {exc}."]
    duty = float(totals["duty_usd"])
    facts["duty_usd"] = round(duty)
    if any(c["type"] == "import_duty" for c in event["channels"]) and not (
            MIN_DUTY <= duty <= MAX_DUTY):
        out.append(f"The duty on 2024 trade is ${duty / 1e9:.4g}bn, outside the plausible range.")
    caps = {e["field"] for e in event.get("evidence", []) if e.get("kind") == "cap"}
    if caps and duty:
        part = sum(channel["rate"] * float(
            trade["imports"].to_numpy()[impact.covers(trade, channel)].sum()) * 1e6
            for n, channel in enumerate(event["channels"]) if f"channels[{n}].rate" in caps)
        facts["cap_share"] = round(part / duty, 3)
        if part / duty > MAX_CAP:
            out.append(f"{part / duty:.0%} of the duty rests on rates that include the normal duty,"
                       " so the extra duty is overstated.")
    effect = frame.set_index("ticker")["profit_effect_central_pct_revenue"].dropna()
    worst = effect.sort_values().head(15)
    facts["largest_losses_pct_revenue"] = {k: round(float(v), 3) for k, v in worst.items() if v < 0}
    explained = event.get("explained", {})
    for ticker, value in effect[effect < -MAX_LOSS].items():
        if not explained.get(ticker):
            out.append(f"{ticker} would lose {-value:.1f}% of its revenue. Explain or correct it.")
    return out + same_as(event, others, trade)


def publishable(event: dict, review: dict | str) -> dict:
    """The event as it is shown. review: who accepted it and when, or "automatic rules"."""
    drop = {"draft", "needs_check", "made", "documents", "partial_codes", "scope_limited", "kind",
            "replaced"}
    return {k: v for k, v in event.items() if k not in drop} | {"review": review}


def check(data: Path, shocks: Path, engine: dict | None, only: str | None = None) -> list[dict]:
    """Runs the gate on every draft without a decision. It publishes nothing: see drafts_auto.py."""
    folder, out = data / "drafts", []
    decided = decisions(folder)
    others = [json.loads(p.read_text()) for p in sorted(shocks.glob("*.json"))]
    for path in sorted(folder.glob("*.json")):
        if path.name in ("found.json", "waiting.json") or (only and path.stem != only):
            continue
        event = json.loads(path.read_text())
        if event["id"] in decided:
            continue
        texts = {}
        for name in event.get("documents", []):
            if (kept := folder / "text" / f"{name}.json").exists():
                texts[name] = json.loads(kept.read_text())
        result = judge(event, texts, others, engine)
        write(folder / "checks" / f"{event['id']}.json", result)
        if result["status"] != "passed":
            (folder / "published" / path.name).unlink(missing_ok=True)
        before = last_entry(folder, event["id"], "gate")
        if not before or (before["status"], before["draft_sha"]) != (
                result["status"], result["draft_sha"]):
            log(folder, {"action": "gate", "id": event["id"], "name": "automatic gate",
                         "status": result["status"], "draft_sha": result["draft_sha"],
                         "reason": "; ".join(result["reasons"])[:2000]})
        out.append(result)
    return out


# ------------------------------------------------------------------ the reviewer


def entries(folder: Path) -> list[dict]:
    path = folder / "log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def last_entry(folder: Path, name: str, action: str) -> dict | None:
    return next((e for e in reversed(entries(folder)) if e["id"] == name
                 and e["action"] == action), None)


def decisions(folder: Path) -> dict[str, dict]:
    """The latest decision of a person for each draft. Those of an AI stay in the log, unused."""
    return {e["id"]: e for e in entries(folder) if e["action"] in ("accept", "reject")
            and not by_ai(e["name"])}


def log(folder: Path, entry: dict) -> dict:
    """Adds one line. Each line holds the hash of the line before, so a later edit shows."""
    folder.mkdir(parents=True, exist_ok=True)
    before = entries(folder)
    entry = {"at": utcnow(), **entry, "previous": sha(before[-1]) if before else None}
    with (folder / "log.jsonl").open("a") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def review(data: Path, name: str, action: str, who: str, reason: str) -> dict:
    """Accept or reject a draft. Accepting needs a gate result for exactly this version."""
    folder = data / "drafts"
    path = folder / f"{name}.json"
    if not re.fullmatch(r"[a-z0-9-]+", name) or not path.exists():
        raise SystemExit(f"There is no draft {name}.")
    if not who.strip() or not reason.strip():
        raise SystemExit("A name and a reason are needed.")
    if by_ai(who):
        raise SystemExit("Only a person can decide. Fixed rules do it with the command auto.")
    event = json.loads(path.read_text())
    live = folder / "published" / path.name
    if action == "accept":
        kept = folder / "checks" / path.name
        result = json.loads(kept.read_text()) if kept.exists() else None
        if not result or result["draft_sha"] != sha(event):
            raise SystemExit("Run check first: this version has not been through the gate.")
        if result["faults"]:
            raise SystemExit("It cannot be published: " + " ".join(result["faults"]))
    entry = log(folder, {"action": action, "id": name, "name": who, "reason": reason,
                         "draft_sha": sha(event)})
    if action == "accept":
        write(live, publishable(event, {"by": who, "at": entry["at"], "reason": reason}))
    else:
        live.unlink(missing_ok=True)
    return entry


def load_engine(home: Path, tables: Path | None = None) -> dict:
    from . import impact

    here = Path("data")
    return {"tables": impact.load(tables or home / "impact"),
            "companies": impact.read_companies(
                home / "impact/accounts.csv", here / "mapping.csv", here / "us_sales.csv",
                home / "exposures/exposures.parquet")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    home = Path("/home/user/kgi-data")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--data", type=Path, default=home / "live")
    one = commands.add_parser("find", parents=[shared])
    one.add_argument("--db", type=Path, default=home / "events.db")
    one.add_argument("--offline", action="store_true", help="use only texts already kept")
    one.add_argument("--shocks", type=Path, default=Path("shocks"),
                     help="events that a new order may change")
    one.add_argument("--since", default=(date.today() - timedelta(days=14)).isoformat())
    two = commands.add_parser("check", parents=[shared])
    two.add_argument("--shocks", type=Path, default=Path("shocks"))
    two.add_argument("--home", type=Path, default=home, help="folder with the impact tables")
    two.add_argument("--id")
    auto = commands.add_parser("auto", parents=[shared])
    auto.add_argument("--home", type=Path, default=home, help="folder with the impact tables")
    commands.add_parser("list", parents=[shared])
    for name in ("accept", "reject"):
        three = commands.add_parser(name, parents=[shared])
        three.add_argument("id")
        three.add_argument("--name", required=True)
        three.add_argument("--reason", required=True)
    args = parser.parse_args()
    if args.command == "find":
        result = find(args.db, args.data, args.since,
                      Reader(args.data / "drafts/text", offline=args.offline),
                      shocks=args.shocks)
        count = Counter(d["decision"] for d in result["documents"])
        print(f"{count['draft']} documents to draft, {count['watch']} to watch; "
              f"{result['new_or_changed']} drafts written, {result['kept']} left as they were")
    elif args.command == "check":
        for result in check(args.data, args.shocks, load_engine(args.home), args.id):
            print(f"{result['status']:13} {result['id']}")
            for reason in result["reasons"]:
                print(f"              - {reason[:220]}")
    elif args.command == "auto":
        from . import drafts_auto, impact

        print(drafts_auto.summary(drafts_auto.run(args.data, impact.load(args.home / "impact").trade)))
    elif args.command == "list":
        folder = args.data / "drafts"
        decided = decisions(folder)
        for path in sorted((folder / "checks").glob("*.json")):
            result = json.loads(path.read_text())
            word = decided.get(result["id"], {}).get("action") or (
                "auto accept" if (folder / "published" / path.name).exists() else result["status"])
            print(f"{word:13} {result['id']}")
    else:
        entry = review(args.data, args.id, args.command, args.name, args.reason)
        print(f"{entry['action']} {entry['id']} at {entry['at']}")


if __name__ == "__main__":
    main()
