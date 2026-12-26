"""Groups US trade and technology documents into events with stages, by fixed rules.

Two documents are one event if they share a docket, an order number, or a named measure from the
table below. A stage is set only where a field or fixed wording of the document shows it, and
each stage carries that reason. Nothing here is a judgement about importance.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from difflib import SequenceMatcher

from .candidates import family, first_official_at
from .store import Store

PROPOSED, SIGNED, IN_FORCE = "proposed", "announced or signed", "in force"
CHANGED, PAUSED, ENDED = "changed", "paused", "withdrawn or ended"
NOT_STATED = "stage not stated"

BIS = "industry-and-security-bureau"
USTR = "trade-representative-office-of-united-states"
OFAC_SOURCES = ("ofac_change_text", "ofac_change")

# Titles that announce a tariff, for orders and proclamations about any country.
TARIFF_ORDER = re.compile(
    r"Adjust(?:ing)? (?:Certain )?Imports|\bTariffs?\b|\bDuties\b|Duty- ?Free|Import Surcharge"
    r"|Positive Adjustment|Section (?:301|232)\b|De Minimis|National Security From Imports"
    r"|Canadian (?:\w+ )*(?:Products|Beverages|Discrimination)|Products of Canada"
    r"|Beneficiary Developing Countries"
    r"|Threats to the United States by the Government of (?:Brazil|the Russian Federation)",
    re.IGNORECASE)
TARIFF_NOTICE = re.compile(
    r"Section 301\b|\b301 (?:Action|Investigation)|Acts, Policies,? and Practices"
    r"|Digital Services Tax|Large Civil Aircraft|\b232\b|Tariff-Related Elements"
    r"|Imposed by Presidential Proclamation|Under Proclamation|Implementation of Duties"
    r"|Tariffs on (?:Steel|Patented)|Tariff Adjustments|Implementing Tariffs|Safeguard Action"
    r"|Import Injury|Non-Reciprocal", re.IGNORECASE)
NOT_TARIFF = re.compile(
    r"Special 301|Tariff[- ]Rate Quota|Information Collection|Collection of Information"
    r"|OMB Review|Emergency Clearance|Order Denying|Continuation of the National Emergency",
    re.IGNORECASE)

# Named measures: key, name on the page, wording of the title. The first match counts.
MEASURES = [(key, name, re.compile(pattern, re.IGNORECASE)) for key, name, pattern in [
    # Section 301
    ("301-china-tech", "Section 301 tariffs on China: technology transfer",
     (r"(?:Technology Transfer|Intellectual Property), (?:Intellectual Property|Innovation),? and "
     r"(?:Innovation|Technology)|China's (?:Laws|Acts), Policies.*Technology Transfer")),
    ("301-china-ships", "Section 301 action on China: shipbuilding and logistics",
     r"Maritime, Logistics, and Shipbuilding"),
    ("301-china-chips", "Section 301 action on China: semiconductor industry",
     r"Targeting (?:of )?the Semiconductor Industry"),
    ("301-china-phase1", "Section 301 investigation of China: Phase One agreement",
     r"Section 301.*Phase One Agreement"),
    ("301-aircraft", "Section 301 action: large civil aircraft dispute with the EU",
     r"Large Civil Aircraft"),
    ("301-dst-france", "Section 301 action: France's digital services tax",
     r"France's Digital Services Tax"),
    ("301-dst", "Section 301 actions: digital services taxes of other countries",
     r"Digital Services Tax"),
    ("301-capacity", "Section 301 investigations: structural excess capacity, many economies",
     r"Structural Excess Capacity"),
    ("301-forced-labor", "Section 301 investigations: bans on forced-labor goods, 60 economies",
     r"Practices of (?:60|Various) Economies"),
    ("301-brazil", "Section 301 action on Brazil", r"Brazil's Acts, Policies"),
    ("301-vietnam-timber", "Section 301 investigation of Vietnam: illegal timber",
     r"Vietnam's Acts, Policies.*Illegal Timber"),
    ("301-nicaragua", "Section 301 action on Nicaragua", r"Nicaragua's Acts, Policies"),
    # Emergency-powers and other tariffs
    ("ieepa-canada", "Emergency tariffs on Canada: illicit drugs", r"Our Northern Border"),
    ("ieepa-mexico", "Emergency tariffs on Mexico: southern border",
     r"Duties.*Our Southern Border"),
    ("ieepa-china", "Emergency tariffs on China: synthetic opioids",
     r"Synthetic Opioid Supply Chain"),
    ("reciprocal", "Reciprocal tariffs, all countries",
     r"Reciprocal Tariff|Reciprocal Trade and Tariffs|Non-Reciprocal Trade"),
    ("de-minimis", "End of duty-free entry for low-value parcels", r"Duty-Free De Minimis"),
    ("ieepa-brazil", "Emergency tariffs on Brazil", r"Government of Brazil"),
    ("ieepa-russia-oil", "Emergency tariffs linked to the Russian government",
     r"Threats to the United States by the Government of the Russian Federation"),
    ("canada-discrimination", "Extra duties and import bans on Canadian products",
     (r"Canadian Discrimination|Discrimination Against the (?:Commerce of the )?United Stat"
     r"|Products of Canada Subject")),
    ("russia-duties", "Higher duties on goods from Russia",
     r"Increasing Duties on Certain Articles From the Russian Federation"),
    ("gsp", "Duty-free lists for developing countries (GSP)",
     r"Generalized System of Preferences|Beneficiary Developing Countries"),
    # Safeguards
    ("201-solar", "Safeguard tariffs on solar cells", r"Crystalline Silicon Photovoltaic"),
    ("201-washers", "Safeguard tariffs on washing machines", r"Large Residential Washers"),
    ("201-quartz", "Safeguard tariffs on quartz surface products", r"Quartz Surface"),
    ("201-fiber", "Safeguard on fine denier polyester fiber", r"Polyester Staple Fiber"),
    # Section 232, by product
    ("232-metals", "Section 232 tariffs on steel, aluminum and copper",
     (r"(?:Imports of|Implementation of Duties on|Tariffs? on|Adjust Imports of|232|Regimes for"
     r"|Request.* for|Remedies Instituted|Effect of).*(?:Steel|Alumin|Copper)"
     r"|232 (?:National Security )?(?:Exclusion|Adjustment)|Commerce (?:Section )?232 Exclusion"
     r"|Exclusions From the Remedies Instituted in Presidential Proclamations")),
    ("232-cars", "Section 232 tariffs on cars and car parts",
     r"Imports of Automobiles|232 Automobile"),
    ("232-trucks", "Section 232 tariffs on trucks and buses",
     r"Imports of (?:Trucks|Medium- and Heavy-Duty Vehicles)"),
    ("232-timber", "Section 232 tariffs on timber and lumber", r"Imports of Timber"),
    ("232-minerals", "Section 232 action on processed critical minerals",
     r"(?:232|Imports of).*Processed Critical Minerals"),
    ("232-chips", "Section 232 tariffs on semiconductors", r"Imports of Semiconductors"),
    ("232-pharma", "Section 232 tariffs on pharmaceuticals",
     r"(?:232|Imports of|Tariff).*Pharmaceutical"),
    ("232-uas", "Section 232 tariffs on drones",
     r"Imports of Unmanned Aircraft|Adjustments for UAS"),
    ("232-aircraft", "Section 232 action on commercial aircraft and engines",
     r"Imports of Commercial Aircraft"),
    ("232-polysilicon", "Section 232 tariffs on polysilicon",
     r"(?:Imports|Stockpiling) of Polysilicon"),
    ("232-wind", "Section 232 tariffs on wind turbines", r"Imports of Wind Turbines"),
    ("232-robots", "Section 232 tariffs on robots and industrial machinery",
     r"Imports of Robotics"),
    ("232-coal", "Section 232 action on anthracite coal", r"Anthracite Coal"),
    ("232-uranium", "Section 232 investigation of uranium", r"Imports of Uranium"),
    ("232-titanium", "Section 232 investigation of titanium sponge", r"Imports of Titanium Sponge"),
    ("232-vanadium", "Section 232 investigation of vanadium", r"Imports of Vanadium"),
    ("232-transformers", "Section 232 investigation of transformer parts",
     r"Imports of (?:Laminations|Transformers)"),
    ("232-magnets", "Section 232 investigation of permanent magnets", r"Imports of Neodymium"),
    ("other-tiktok", "TikTok: sale-or-ban law and its enforcement delays",
     r"TikTok Enforcement Delay|Foreign Adversary Controlled Applications Act|Saving TikTok"),
    ("other-ccmc", "Ban on investing in Chinese military companies",
     r"Securities Investments That Finance"),
    # Export controls
    ("bis-affiliates", "Export controls on affiliates of listed entities (50% rule)",
     r"End-User Controls (?:To Cover|for) Affiliates"),
    ("bis-ai-diffusion", "Export controls: AI diffusion framework",
     r"Framework for Artificial Intelligence Diffusion"),
    ("bis-chips", "Export controls on advanced chips and chip-making equipment",
     (r"Advanced Computing|Semiconductor Manufacturing Items|Advanced Semiconductors"
     r"|Authorized Integrated Circuit")),
    ("bis-tgl-huawei", "Temporary general license for Huawei",
     r"Future Extensions of Temporary General License"),
    ("bis-vehicles", "Ban on Chinese and Russian connected-car technology", r"Connected Vehicles"),
]]
LICENCES = [  # one title, two companies: only the abstract tells them apart
    ("bis-tgl-huawei", "Temporary general license for Huawei", re.compile("Huawei")),
    ("bis-tgl-zte", "Temporary general license for ZTE", re.compile("ZTE|Zhongxing")),
]
# Titles that many separate rules share. An equal title then proves nothing.
SHARED_TITLE = re.compile(
    r"Entity List|Unverified List|Statements? of Legal Authority|Legal Authority Citations"
    r"|Sanctions Against|Validated End-User|Military End.User|End-User and End-Use Based"
    r"|Temporary General License|^The Commerce Control List$|^Burma|Entities",
    re.IGNORECASE)
TITLE_TAIL = re.compile(
    r"; (?:Corrections?|Extension of Comment Period|Delay of Effective Date)$", re.IGNORECASE)

EXCLUSION = re.compile(
    r"\bexclusions?\b|\bexclude (?:certain|particular)|inclusions (?:process|window)",
    re.IGNORECASE)
PROCEDURE = re.compile(
    r"\bcorrect(?:ion|ions|ing)\b|comment period|comment deadline|extension of deadline"
    r"|deadline for (?:written|public)|public briefing|procedures (?:for|to) (?!modif)|user testing"
    r"|(?:cancellation|postponement|change to date).*public hearing|ministerial error"
    r"|conforming amendment|technical (?:amendment|adjustment)|editorial|conference",
    re.IGNORECASE)
DAY = (r"((?:January|February|March|April|May|June|July|August|September|October|November"
       r"|December) \d{1,2}, \d{4})")
EFFECTIVE = re.compile(
    r"^(?:This|The)[^.]{0,120}?(?:is|are|was|were) (?:effective|applicable) "
    r"(?:on |as of |beginning |from )?" + DAY)


@dataclass
class Step:
    """One official act: a document, or a White House post with its Federal Register print."""

    id: str
    title: str
    family: str
    stage: str
    basis: str                      # the field or wording that shows the stage
    public_at: str                  # earliest official time: UTC time, or a date if none is stated
    public_from: str                # what states that time
    received_at: str
    backfilled: bool
    links: list[tuple[str, str]]
    action: str = ""
    signed: str | None = None
    effective: str | None = None
    procedural: str | None = None   # "tariff exclusions" or "procedure"
    versions: int = 1
    names: list[str] = field(default_factory=list)
    keys: dict[str, str] = field(default_factory=dict)  # grouping key: reason in words
    ends: frozenset[str] = frozenset()  # keys of the orders whose duties this act ends


@dataclass
class Event:
    id: str
    title: str
    family: str
    steps: list[Step]               # oldest first
    reasons: list[str]

    @property
    def main(self) -> list[Step]:
        return [step for step in self.steps if not step.procedural]

    @property
    def latest(self) -> Step:
        return self.steps[-1]

    @property
    def trail(self) -> list[str]:
        """Stated stages in order, without repeats next to each other."""
        stages = [step.stage for step in self.main if step.stage != NOT_STATED]
        return [s for i, s in enumerate(stages) if not i or stages[i - 1] != s]

    @property
    def sanctions_list(self) -> bool:
        return self.id.startswith("ofac-")


def plain(text: str | None) -> str:
    return " ".join((text or "").replace("’", "'").replace("‘", "'").split())


def _letters(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", plain(title).lower())


def _moment(stamp: str) -> datetime:
    """For sorting only: a bare date counts as the start of that day."""
    moment = datetime.fromisoformat(stamp)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def measure(title: str, abstract: str = "") -> tuple[str, str] | None:
    for key, name, pattern in MEASURES:
        if pattern.search(title):
            return key, name
    if "Temporary General License" in title:
        for key, name, pattern in LICENCES:
            if pattern.search(abstract):
                return key, name
    return None


def scope(row: dict) -> str | None:
    """The family of a Federal Register document that belongs on the page, or None."""
    title = plain(row["title"])
    slugs = {agency.get("slug") for agency in row["agencies"]}
    if NOT_TARIFF.search(title):
        return None
    if row["type"] == "Presidential Document":
        if TARIFF_ORDER.search(title):
            return "tariff"
        return "other" if family(row) else None
    if slugs & {BIS, USTR} and TARIFF_NOTICE.search(title):
        return "tariff"
    if BIS in slugs and (row["type"] in ("Rule", "Proposed Rule") or "ICTS-" in title):
        return "export_control"
    return family(row)


def effective_date(row: dict) -> str | None:
    """The effective date field, or a date that the "dates" text states in fixed words."""
    if row.get("effective_on"):
        return row["effective_on"]
    match = EFFECTIVE.search(plain(row.get("dates")))
    return datetime.strptime(match[1], "%B %d, %Y").date().isoformat() if match else None


def presidential_stage(title: str) -> tuple[str, str]:
    for stage, pattern in [
        (ENDED, r"^(?:Ending|Terminating|Rescinding|Revoking)\b"),
        (PAUSED, r"^(?:Temporary )?(?:Suspension|Suspending|Pausing)\b(?!.*De Minimis)"),
        (CHANGED, (r"\b(?:Modify|Modifying|Amendments?|Amending)\b|^(?:To )?Further\b|^Extending\b"
                  r"|^(?:To )?Continu|^Strengthening Actions")),
    ]:
        if match := re.search(pattern, title, re.IGNORECASE):
            return stage, f"title says “{match[0]}”"
    return SIGNED, "published as a presidential act"


def notice_stage(row: dict, today: date) -> tuple[str, str]:
    """Stage of an agency document. The order matters: the first wording found counts."""
    title, action, kind = plain(row["title"]), plain(row.get("action")), row["type"]
    effective, abstract = effective_date(row), plain(row.get("abstract"))

    def begins(pattern: str) -> str | None:
        for text in (title, action):
            if match := re.match(pattern, text, re.IGNORECASE):
                return match[0]
        return None

    def says(pattern: str) -> str | None:
        match = re.search(pattern, f"{title} | {action}", re.IGNORECASE)
        return match[0] if match else None

    def started() -> tuple[str, str] | None:
        if effective and effective <= today.isoformat():
            return IN_FORCE, f"effective date {effective}"
        return None

    if kind == "Notice" and "Section 232 National Security Investigation" in title:
        return NOT_STATED, ""
    if found := begins(r"(?:Notice of )?(?:Withdrawal|Rescission|Termination) of"
                       r"|(?:Proposed rule|Final rule|Notice)[;,] (?:withdrawal|rescission)"):
        return ENDED, f"document says “{found}”"
    if found := begins(r"(?:Final|Interim final) rule; (?:stay|delay of (?:effective"
                       r"|implementation) date)"
                       r"|(?:(?:One Year|Extension of the) )?Suspension of (?!License)"):
        return PAUSED, f"document says “{found}”"
    found = re.search(r"\b(?:by suspending|is suspending|determined to suspend|to further suspend)"
                      r"\b(?![^.]*certain products)", abstract)
    if found and not re.search(r"\bproposing\b", abstract):
        return PAUSED, f"abstract says “{found[0]}”"
    if found := begins(r"(?:Notice of )?(?:Conforming Amendment and )?(?:Modification|Revision)\b"
                       r"(?! of License)|(?:Additional )?Implementing Modification"):
        return CHANGED, f"document says “{found}”"
    if found := begins(r"Notice of (?:Determinations? and )?Actions?\b"
                       r"|Notice of Implementation of Action|Implementing Certain"
                       r"|Implementation of Duties|Notice of Reduction of Tariffs"):
        return started() or (SIGNED, f"document says “{found}”")
    if begins(r"Continuation of Actions"):
        return IN_FORCE, "document says “Continuation of Actions”"
    if found := says(r"advance notice of proposed rulemaking"
                     r"|\bproposed (?:rule|action|modification|determination|implementation)\w*"
                     r"|comments on (?:further )?suspen\w+"):
        return PROPOSED, f"document says “{found}”"
    if kind == "Proposed Rule" and re.search("proposed", action, re.IGNORECASE):
        return PROPOSED, f"document says “{action}”"
    if kind == "Rule" and (not action or re.search(r"\brule\b|amendment", action, re.IGNORECASE)):
        if found := started():
            return found
        if action:
            later = f", effective {effective}" if effective else ", no effective date field"
            return SIGNED, f"document says “{action.rstrip('.')}”{later}"
    if kind == "Notice" and re.search(r"\bis proposing\b", abstract):
        return PROPOSED, "abstract says “is proposing”"
    return NOT_STATED, ""


def procedural(title: str, action: str, kind: str = "Notice") -> str | None:
    """Kind of paperwork, or None. The title of a rule may mention a correction it also makes."""
    if EXCLUSION.search(f"{title} | {action}"):
        return "tariff exclusions"
    text = action if action and kind != "Notice" else f"{title} | {action}"
    return "procedure" if PROCEDURE.search(text) else None


def dockets(row: dict) -> list[str]:
    """Docket numbers. The older BIS form ends in a part that counts a rule's documents."""
    found = []
    for text in row.get("docket_ids") or []:
        found += re.findall(r"USTR-\d{4}-\d{4,5}", text)
        for number in re.findall(r"\b\d{6}-\d{4}\b", text):
            found.append(number)
        for whole, first in re.findall(r"\b((\d{9})-\d{4}-\d{2})\b", text):
            found.append(whole if first.endswith("999") else first)
    return found


def _keys(row: dict) -> dict[str, str]:
    title = plain(row["title"])
    keys = {f"docket:{d}": f"same docket {d}" for d in dockets(row)}
    if found := measure(title, plain(row.get("abstract"))):
        keys[f"measure:{found[0]}"] = "same named measure in the title"
    elif match := re.search(r"([A-Z]\w+'s (?:Acts, Policies|Persistent|Currency).*)$", title):
        keys[f"subject:{_letters(match[1])}"] = "same investigation named in the title"
    for name, word in (("executive_order_number", "Executive Order"),
                       ("proclamation_number", "Proclamation")):
        numbers = re.findall(rf"{word}s? (\d{{4,5}})", title)
        for number in filter(None, [row.get(name), *numbers]):
            keys[f"{word}:{number}"] = f"same {word} {number}"
    number = re.sub(r"^R\d-", "", row["document_number"])
    keys[f"document:{number}"] = "reprint of the same document"
    if row.get("correction_of"):
        original = str(row["correction_of"]).rstrip("/").split("/")[-1].removesuffix(".json")
        keys[f"document:{original}"] = "correction of the same document"
    return keys


def _register_step(record, row: dict, kind: str, received, today: date) -> Step:
    title, action = plain(row["title"]), plain(row.get("action"))
    order = row["type"] == "Presidential Document"
    stage, basis = presidential_stage(title) if order else notice_stage(row, today)
    minute = first_official_at(row)
    side = None if order else procedural(title, action, row["type"])
    if re.match(r"R\d-", row["document_number"]) or row.get("correction_of"):
        side, action = side or "procedure", action or "Correction or reprint"
    return Step(
        id=row["document_number"], title=title, family=kind, stage=stage, basis=basis,
        public_at=minute or row["publication_date"],
        public_from="public inspection" if minute else "Federal Register date",
        received_at=received[0], backfilled=received[1],
        links=[("Federal Register", record["url"])],
        action=action or (row.get("subtype") or "" if order else ""),
        signed=row.get("signing_date"), effective=effective_date(row), procedural=side,
        versions=record["version"], keys=_keys(row),
    )


def _ended_orders(title: str, text: str) -> frozenset[str]:
    """Orders whose duties the sentence with "shall no longer be in effect" names."""
    if not title.startswith("Ending"):
        return frozenset()
    found = re.search(r"[^.\n]*shall no longer be in effect", text)
    numbers = re.findall(r"Executive Order (\d{5})", found[0]) if found else []
    return frozenset(f"Executive Order:{n}" for n in numbers)


def _same_title(post: str, printed: str, exact: bool) -> bool:
    if exact:
        return post == printed or (len(post) >= 40 and printed.startswith(post))
    return len(post) >= 40 and SequenceMatcher(None, post, printed).ratio() >= 0.93


def _add_white_house(store: Store, steps: list[Step], first_seen: dict) -> None:
    """Join each post to its Federal Register print, or add it alone if it is on the subject."""
    orders = [step for step in steps if step.signed and step.procedural is None]
    posts = store.latest("white_house")
    pairs: dict[str, Step] = {}
    for exact in (True, False):  # equal titles first, then the only print left with a close title
        for record in posts:
            letters, day = _letters(record["title"]), _moment(record["published_at"]).date()
            if record["source_key"] in pairs:
                continue
            taken = {step.id for step in pairs.values()}
            same = [s for s in orders if s.id not in taken
                    and -2 <= (day - date.fromisoformat(s.signed)).days <= 7
                    and _same_title(letters, _letters(s.title), exact)]
            if same and (exact or len(same) == 1):
                pairs[record["source_key"]] = min(same, key=lambda s: (s.signed, s.id))
    for record in posts:
        row = json.loads(record["payload"])
        title, posted = plain(record["title"]), record["published_at"]
        received = first_seen["white_house", record["source_key"]]
        if step := pairs.get(record["source_key"]):
            if _moment(posted) < _moment(step.public_at) or "T" not in step.public_at:
                step.public_at, step.public_from = posted, "White House post"
            if received[0] < step.received_at:
                step.received_at, step.backfilled = received
            step.links.insert(0, ("White House", record["url"]))
            step.ends = _ended_orders(title, plain_lines(row.get("text")))
            continue
        fake = {"title": title, "type": "Presidential Document", "agencies": []}
        if not (kind := scope(fake)):
            continue
        stage, basis = presidential_stage(title)
        found = measure(title)
        steps.append(Step(
            id=f"wh-{record['source_key'].rsplit('=', 1)[-1]}", title=title, family=kind,
            stage=stage, basis=basis, public_at=posted, public_from="White House post",
            received_at=received[0], backfilled=received[1],
            links=[("White House", record["url"])],
            action="White House post, no Federal Register print matched",
            versions=record["version"],
            keys={f"measure:{found[0]}": "same named measure in the title"} if found else {},
            ends=_ended_orders(title, plain_lines(row.get("text"))),
        ))


def plain_lines(text: str | None) -> str:
    return "\n".join(plain(line) for line in (text or "").split("\n"))


def _group(steps: list[Step]) -> list[Event]:
    """Steps that share any key are one event."""
    parent = {step.id: step.id for step in steps}

    def root(name: str) -> str:
        while parent[name] != name:
            name = parent[name]
        return name

    owner: dict[str, str] = {}
    for step in steps:
        for key in step.keys:
            parent[root(step.id)] = root(owner.setdefault(key, step.id))
    # Equal long titles of rules, close in time: a proposal, its final rule and its reprints.
    titles: dict[str, Step] = {}
    same_title = set()
    for step in sorted(steps, key=lambda s: _moment(s.public_at)):
        name = TITLE_TAIL.sub("", step.title)
        if step.family == "tariff" or len(name) < 30 or SHARED_TITLE.search(name):
            continue
        before = titles.get(_letters(name))
        near = before and _moment(step.public_at) - _moment(before.public_at) < timedelta(days=730)
        if near and root(step.id) != root(before.id):
            parent[root(step.id)] = root(before.id)
            same_title.update((step.id, before.id))
        titles[_letters(name)] = step

    groups = defaultdict(list)
    for step in steps:
        groups[root(step.id)].append(step)
    names = {key: name for key, name, _ in MEASURES + LICENCES}
    events = []
    for members in groups.values():
        members.sort(key=lambda s: (_moment(s.public_at), s.id))
        shared = Counter(key for step in members for key in step.keys)
        named = [key.removeprefix("measure:") for key, _ in shared.most_common()
                 if key.startswith("measure:")]
        words = {key: text for step in members for key, text in step.keys.items()}
        reasons = sorted({words[key] for key, count in shared.items() if count > 1})
        if any(step.id in same_title for step in members):
            reasons.append("same title within two years")
        first = next((s for s in members if not s.procedural), members[0])
        kinds = Counter(step.family for step in members)
        events.append(Event(
            id=re.sub(r"[^A-Za-z0-9-]", "-", named[0] if named else first.id),
            title=names[named[0]] if named else first.title,
            family=kinds.most_common(1)[0][0], steps=members, reasons=reasons,
        ))
    _share_endings(events, steps)
    return events


def _share_endings(events: list[Event], steps: list[Step]) -> None:
    """Show an act that ends the duties of several orders in the event of each order."""
    for step in steps:
        for event in events if step.ends else ():
            if step not in event.steps and any(step.ends & s.keys.keys() for s in event.steps):
                event.steps.append(step)
                event.steps.sort(key=lambda s: (_moment(s.public_at), s.id))
                event.reasons.append("the ending order names an order of this event")


def _sanctions(store: Store, first_seen: dict) -> list[Event]:
    """OFAC list changes, one event for each day and program.

    The baseline of 2022-09-22 is no change. Corrections of labels name no program and are left out.
    """
    groups = defaultdict(list)
    for source in OFAC_SOURCES:
        for record in store.latest(source):
            row = json.loads(record["payload"])
            if row["action"] == "baseline":
                continue
            for word in ("added", "removed"):
                for program in row[f"programs_{word}"]:
                    groups[record["published_at"], program].append((word, record))
    events = []
    for (day, program), changes in groups.items():
        count = Counter(word for word, _ in changes)
        stage, basis = {
            ("added",): (IN_FORCE, "OFAC lists the entries as added on this day"),
            ("removed",): (ENDED, "OFAC lists the entries as removed on this day"),
        }.get(tuple(sorted(count)), (CHANGED, "OFAC lists entries as added and as removed"))
        parts = [f"{count[word]} {word}" for word in ("added", "removed") if count[word]]
        title = f"OFAC sanctions list, program {program}: {', '.join(parts)}"
        received = min(first_seen[r["source"], r["source_key"]] for _, r in changes)
        links = [("OFAC", url) for url in sorted({record["url"] for _, record in changes})]
        name = f"ofac-{day}-{re.sub(r'[^A-Za-z0-9]+', '-', program)}"
        step = Step(
            id=name, title=title, family="sanctions", stage=stage, basis=basis, public_at=day,
            public_from="OFAC action date", received_at=received[0], backfilled=received[1],
            links=links, action="Change of the sanctions lists",
            names=[f"{word}: {plain(record['title'].split(': ', 1)[-1])}"
                   for word, record in changes],
        )
        events.append(Event(name, title, "sanctions", [step], ["same day and same program"]))
    return events


def build(store: Store, today: date | None = None) -> list[Event]:
    """All events, newest first."""
    today = today or datetime.now(UTC).date()
    first_seen = {
        (r["source"], r["source_key"]): (r["received_at"], bool(r["backfilled"]))
        for r in store.db.execute(
            "SELECT source, source_key, received_at, backfilled FROM document WHERE version=1")
    }
    steps = []
    for record in store.latest("federal_register"):
        row = json.loads(record["payload"])
        if kind := scope(row):
            received = first_seen["federal_register", record["source_key"]]
            steps.append(_register_step(record, row, kind, received, today))
    _add_white_house(store, steps, first_seen)
    events = _group(steps) + _sanctions(store, first_seen)
    return sorted(events, key=lambda e: (_moment(e.latest.public_at), e.id), reverse=True)
