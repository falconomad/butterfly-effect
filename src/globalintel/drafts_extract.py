"""Reads duty rates, countries, tariff codes and dates out of official text, by fixed rules.

Nothing here guesses. Each number comes with the exact passage it was read from. What the rules
cannot read is returned as a note for a person. Used by drafts.py. Method: docs/drafts.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

EU = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"]
COUNTRY_NAMES = """
AF Afghanistan|AL Albania|DZ Algeria|AD Andorra|AO Angola|AG Antigua and Barbuda|AR Argentina
AM Armenia|AU Australia|AT Austria|AZ Azerbaijan|BS Bahamas|BH Bahrain|BD Bangladesh|BB Barbados
BY Belarus|BE Belgium|BZ Belize|BJ Benin|BT Bhutan|BO Bolivia|BA Bosnia and Herzegovina|BW Botswana
BR Brazil|BN Brunei|BG Bulgaria|BF Burkina Faso|BI Burundi|CV Cabo Verde|KH Cambodia|CM Cameroon
CA Canada|CF Central African Republic|TD Chad|CL Chile|CN People's Republic of China|CN China|CN PRC
CO Colombia|KM Comoros|CD Democratic Republic of the Congo|CG Republic of the Congo|CR Costa Rica
CI Côte d'Ivoire|CI Cote d'Ivoire|HR Croatia|CU Cuba|CY Cyprus|CZ Czech Republic|CZ Czechia
DK Denmark|DJ Djibouti|DM Dominica|DO Dominican Republic|EC Ecuador|EG Egypt|SV El Salvador
GQ Equatorial Guinea|ER Eritrea|EE Estonia|SZ Eswatini|ET Ethiopia|FK Falkland Islands|FJ Fiji
FI Finland|FR France|GA Gabon|GM Gambia|DE Germany|GH Ghana|GR Greece|GD Grenada|GT Guatemala
GW Guinea-Bissau|GN Guinea|GY Guyana|HT Haiti|HN Honduras|HK Hong Kong|HU Hungary|IS Iceland
IN India|ID Indonesia|IR Iran|IQ Iraq|IE Ireland|IL Israel|IT Italy|JM Jamaica|JP Japan|JO Jordan
KZ Kazakhstan|KE Kenya|KI Kiribati|KP North Korea|KR Republic of Korea|KR South Korea|KR Korea
KW Kuwait|KG Kyrgyzstan|LA Laos|LV Latvia|LB Lebanon|LS Lesotho|LR Liberia|LY Libya
LI Liechtenstein|LT Lithuania|LU Luxembourg|MO Macau|MO Macao|MG Madagascar|MW Malawi|MY Malaysia
MV Maldives|ML Mali|MT Malta|MH Marshall Islands|MR Mauritania|MU Mauritius|MX Mexico
FM Micronesia|MD Moldova|MC Monaco|MN Mongolia|ME Montenegro|MA Morocco|MZ Mozambique|MM Myanmar
MM Burma|NA Namibia|NR Nauru|NP Nepal|NL Netherlands|NZ New Zealand|NI Nicaragua|NG Nigeria
NE Niger|MK North Macedonia|NO Norway|OM Oman|PK Pakistan|PW Palau|PA Panama|PG Papua New Guinea
PY Paraguay|PE Peru|PH Philippines|PL Poland|PT Portugal|QA Qatar|RO Romania|RU Russian Federation
RU Russia|RW Rwanda|KN Saint Kitts and Nevis|LC Saint Lucia|VC Saint Vincent and the Grenadines
WS Samoa|SM San Marino|ST São Tomé and Príncipe|SA Saudi Arabia|SN Senegal|RS Serbia|SC Seychelles
SL Sierra Leone|SG Singapore|SK Slovakia|SI Slovenia|SB Solomon Islands|SO Somalia|ZA South Africa
SS South Sudan|ES Spain|LK Sri Lanka|SD Sudan|SR Suriname|SE Sweden|CH Switzerland|SY Syria
TW Taiwan|TJ Tajikistan|TZ Tanzania|TH Thailand|TL Timor-Leste|TG Togo|TO Tonga
TT Trinidad and Tobago|TN Tunisia|TR Türkiye|TR Turkey|TM Turkmenistan|TV Tuvalu|UG Uganda
UA Ukraine|AE United Arab Emirates|GB United Kingdom|GB UK|UY Uruguay|UZ Uzbekistan|VU Vanuatu
VE Venezuela|VN Vietnam|YE Yemen|ZM Zambia|ZW Zimbabwe
"""
NAMES = {}
for _item in COUNTRY_NAMES.replace("\n", "|").split("|"):
    if _item.strip():
        NAMES[_item.strip()[3:].lower()] = _item.strip()[:2]
COUNTRY = re.compile(
    r"\b(European Union|EU|" + "|".join(sorted(map(re.escape, (
        n for i in COUNTRY_NAMES.replace("\n", "|").split("|") if (n := i.strip()[3:]))),
        key=len, reverse=True)) + r")\b", re.IGNORECASE)

MONTH = (r"(?:January|February|March|April|May|June|July|August|September|October|November"
         r"|December)")
DATE = re.compile(rf"\b({MONTH} \d{{1,2}}, 20\d\d)\b")
PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?(?:percent|per centum|%)", re.IGNORECASE)
HTS = re.compile(r"(?<![\d.])(\d{4}\.\d{2}(?:\.\d{2,4})?(?:\.\d{2})?)(?![\d.]*\d)")
HEADING99 = re.compile(r"99\d\d\.\d\d\.\d\d")
ACT = re.compile(r"\b(Proclamation|Executive Order) (\d{4,5})\b")

# Where the binding part of an order begins.
OPERATIVE = re.compile(
    r"do (?:hereby )?(?:proclaim|determine|order|direct)|hereby (?:determine and )?order"
    r"|hereby (?:determine|direct)\b|it is hereby ordered", re.IGNORECASE)
# Sentences that report the past, a wish of someone else, or a legal power. They bind nothing.
BACKGROUND = re.compile(
    r"\brecommend(?:s|ed|ation)\b|\bproposed\b|\bannounced\b|\bauthorizes?\b(?! to be)|\bwould be\b"
    r"|\bI (?:have |had |also |further |then |thus )*(?:imposed|determined|decided|found|provided"
    r"|raised|declared|concurred|stated|intend|find|increased|reduced|explained|agreed)\b"
    r"|\bmay be imposed\b|\bmay (?:adjust|increase|impose)\b|\bshould\b|\bhas informed me\b"
    r"|\bare presently subject\b|imported into the (?:PRC|People's Republic of China)"
    r"|\bcommitted to\b|\bfor example\b|\bin my judgment\b|\bI may be willing\b", re.IGNORECASE)
BINDING = re.compile(
    r"\bshall\b|\bwill (?:now )?be\b|\b(?:is|are|am) hereby\b|\bI hereby\b|\b(?:is|are) (?:modified"
    r"|amended|adjusted|increased|reduced|suspended|terminated|revoked)\b|ad valorem duty\. \d"
    r"|^\W*\([a-z]+\)\W*(?:\d|increase|decrease)|deleting|striking", re.IGNORECASE)
# A notice that proposes a duty binds nothing yet, but it states the rate. The draft says "proposed".
PROPOSES = re.compile(r"\bproposes to (?:determine|take|impose|apply|consider)\b", re.IGNORECASE)
UNNAMED = re.compile(  # countries that the passage describes but does not name
    r"\b(?:top|largest) \d+\b|any country that|a country that|countries (?:with|that|whose)\b"
    r"|(?:partners|countries) (?:enumerated|listed)|imports? Venezuelan|all other investigated",
    re.IGNORECASE)
REFERENCE = re.compile(  # goods and countries are those of an earlier order
    r"(?:that are|currently|presently) subject to .{0,120}(?:under|imposed (?:by|in)|pursuant to) "
    r"(?:Executive Order|Proclamation)", re.IGNORECASE)
OLD_RATE = re.compile(  # the rate the goods would have paid without this order
    r"(?:otherwise|previously|already) (?:be |been |being )?subject to (?:an? )?(?:additional )?$",
    re.IGNORECASE)
SOME_GOODS = re.compile(  # "products of X" here only narrows goods named before
    r"^\W*(?:\w\W+)?with respect to (?!goods entered|articles entered|all\b)|\bsuch articles that",
    re.IGNORECASE)
OTHER_LAW = re.compile(r"\bsection 232\b", re.IGNORECASE)
NOT_A_DUTY = re.compile(  # what follows or precedes a percent figure that is no duty
    r"^\s*(?:or (?:more|greater|less))?\s*(?:of|increase|decrease|decline|import|net|from Mexico"
    r"|global|higher|lower|non)\b(?! duty)", re.IGNORECASE)
SHARE_BEFORE = re.compile(
    r"(?:accounting for|account for|at least|provided at least|reaching|approximately|exceeds?|over"
    r"|less than|more than|greater than|above|below|threshold of|only|than or equal to)\s*$",
    re.IGNORECASE)
DUTY_WORDS = re.compile(r"\b(?:dut(?:y|ies)|tariffs?|ad valorem|surcharge)\b", re.IGNORECASE)
CAP = re.compile(
    r"\bsum of\b|no higher than|not exceed|shall not result in a tariff|including any duty rate"
    r"|minus (?:the )?Column 1|\bnet of (?:the |a |existing |MFN )|exceeds?\s*$", re.IGNORECASE)
CONDITIONAL = re.compile(
    r"^\W*(?:\([a-z]+\) )?If\b|\bAlternatively, |transship|composed entirely|smelted and cast in the United States|onshoring|non-?U(?:\.S\.|nited"
    r" States) content|overstate?ment|is invalidated|trading partners with whom|assembled in the"
    r"|if the country knowingly|postal item|low-value|prior to 12:01|further action|any ad valorem"
    r"|does not maintain normal|(?<!Trade Representative )(?<!proposes to )determines? that|if .{3,80} finds|should impose|whether",
    re.IGNORECASE)
LATER = re.compile(
    rf"^\W*Effective {MONTH} \d+, 20\d\d, the (?:duty )?rate|shall increase to \d+ percent"
    r"(?! ad valorem) (?:on|4 years|and)|rate shall increase", re.IGNORECASE)
EXEMPT = re.compile(
    r"shall not (?:be subject|apply)|not be subject to|not covered by|are excluded from the action"
    r"|(?:is|are) exempt|shall be exempt|exceptions? (?:to|from)|shall no longer be subject",
    re.IGNORECASE)
FROM_TO = re.compile(
    r"from (?:an additional )?(\d{1,3}(?:\.\d+)?) percent(?: ad valorem)? to (?:an additional )?"
    r"(\d{1,3}(?:\.\d+)?) percent", re.IGNORECASE)
REPLACE = re.compile(
    r"(?:deleting|striking)(?: the words)? [“\"](\d{1,3}(?:\.\d+)?)(?:%| percent),?[”\"].{0,80}?"
    r"inserting(?: in lieu thereof)?(?: the words)? [“\"](\d{1,3}(?:\.\d+)?)(?:%| percent)",
    re.IGNORECASE)
BAN = re.compile(r"excluded from (?:importation|entry)|importation .{0,60}(?:is|are) prohibited"
                 r"|import ban", re.IGNORECASE)
ANNEX_REF = re.compile(
    r"\bAnnex(?:es)?(?: ([IVX]+(?:-[A-C])?|(?-i:[A-D])\b))?(?:, Part ([A-D]))?", re.IGNORECASE)
# Rows of an exemption list that free a good only for one use, or only a part of the code.
ONLY_SOME = re.compile(r"(?:\bPharma\w*|\bAir[a-z]{4,6}|\bE[xX])[\s|_.\]]*$")
ALL_GOODS = re.compile(
    r"\ball (?:articles|imports|goods|products|other articles)\b(?! (?:of articles )?(?:specified|of"
    r" [a-z]))|\bon all goods\b|\bgoods (?:of|from)\b|\barticles of [A-Z]|\bproducts of [A-Z]"
    r"|\barticles (?:that are )?(?:the )?products? of\b", re.IGNORECASE)


@dataclass
class Rate:
    """One duty rate as the text states it."""

    rate: float                       # a fraction: 0.25 is 25 percent
    quote: str
    url: str
    countries: list[str]              # ISO2, or ["*"]
    exclude_countries: list[str] = field(default_factory=list)
    hs: list[str] = field(default_factory=list)   # empty: the text does not say which codes
    annex: str = ""                   # "I", "I-A", "I/A" (part A): list named by the text
    kind: str = "added"               # added, cap (total with the normal duty), conditional, later
    before: float | None = None       # earlier rate named in the same passage
    effective: str | None = None
    where: str = "text"               # text, table, heading (tariff schedule), list (annex)
    heading: str = ""
    ends: bool = False                # the passage lifts this rate


@dataclass
class Reading:
    rates: list[Rate] = field(default_factory=list)
    exempt_hs: list[str] = field(default_factory=list)
    exempt_quotes: list[dict] = field(default_factory=list)
    effective: list[dict] = field(default_factory=list)   # {"date", "quote"}
    acts: list[dict] = field(default_factory=list)        # {"act", "how", "quote"}
    banned_hs: list[str] = field(default_factory=list)
    ban_quote: str = ""
    partial: int = 0                  # codes narrower than six digits
    codes: int = 0
    scope_limited: bool = False       # the annex covers only some goods inside a code
    notes: list[str] = field(default_factory=list)

    def add(self, other: Reading) -> None:
        """Joins the reading of another notice of the same measure."""
        for name in ("rates", "exempt_quotes", "effective", "acts", "notes"):
            mine = getattr(self, name)
            mine += [x for x in getattr(other, name) if x not in mine]
        self.exempt_hs = sorted({*self.exempt_hs, *other.exempt_hs})
        self.banned_hs = sorted({*self.banned_hs, *other.banned_hs})
        self.ban_quote = self.ban_quote or other.ban_quote
        self.partial += other.partial
        self.codes += other.codes
        self.scope_limited |= other.scope_limited


def tidy(text: str) -> str:
    return " ".join(text.replace("’", "'").replace("‘", "'").replace("`", "'")
                    .replace("\u2011", "-").split())


def countries_in(text: str) -> list[str]:
    """Countries named in a passage. Titles of older orders in brackets do not count."""
    text = re.sub(r"\((?![^()]*\bEU\b)[^()]{25,}\)", " ", tidy(text))
    found: list[str] = []
    for match in COUNTRY.finditer(text):
        name = match[1].lower()
        if name in ("eu", "uk", "prc") and not match[1].isupper():
            continue
        if name == "china" and text[max(0, match.start() - 12):match.start()].lower().endswith(
                "republic of "):
            continue
        for code in EU if name in ("european union", "eu") else [NAMES[name]]:
            if code not in found:
                found.append(code)
    return found


def iso_date(text: str) -> str:
    return datetime.strptime(text, "%B %d, %Y").date().isoformat()


def hs_of(codes: list[str]) -> list[str]:
    """Tariff lines to six digits, or four where the source lists a whole heading.

    The trade data has one group for all refined oil, so any line of 2710 stands for 2710.
    """
    out = {re.sub(r"\D", "", c)[:6] for c in codes}
    out = {"2710" if c.startswith("2710") else c for c in out}
    short = tuple(c for c in out if len(c) == 4)
    return sorted(c for c in out if len(c) == 4 or not c.startswith(short or ("x",)))


def codes_in(text: str, table: bool = False) -> list[str]:
    """Tariff codes. table: also bare codes in the first column of a list."""
    found = [m[1] for m in HTS.finditer(text)]
    if table:
        found += re.findall(r"^ {0,12}(\d{8})(?= {2,}|$)", text, re.MULTILINE)
        found += re.findall(r"^ {0,24}(\d{4}(?:\.\d\d)?)(?= {3,}[A-Z])", text, re.MULTILINE)
    return [c for c in dict.fromkeys(found) if not c.startswith(("98", "99", "00")) and c[:2] != "77"
            and not re.match(r"(?:19|20)\d\d$", c)]


def sentences(paragraph: str) -> list[str]:
    parts = re.split(r"(?<=[a-z\d)”\"][.:]) (?=[A-Z(“])|(?<=;) (?=\()", paragraph)
    return [p.strip() for p in parts if p.strip()]


def pieces(sentence: str) -> list[str]:
    """Split where one sentence sets several rates for different goods."""
    if len(PERCENT.findall(sentence)) < 2 or FROM_TO.search(sentence) or CAP.search(sentence):
        return [sentence]
    parts = re.split(r", (?=(?:and|except) (?:for |all |that )?(?:imports|articles|buses|goods))",
                     sentence)
    return parts if all(PERCENT.search(p) for p in parts) else [sentence]


def effective_in(text: str) -> str | None:
    match = re.search(rf"(?:on or after|effective(?: as of| on)?|beginning on|as of)[^;]{{0,90}}?"
                      rf"({MONTH} \d{{1,2}}, 20\d\d)", text, re.IGNORECASE)
    return iso_date(match[1]) if match else None


def is_duty(text: str, match: re.Match) -> bool:
    """Whether this percent figure is a duty rate rather than a share of something."""
    if NOT_A_DUTY.match(text[match.end():]):
        return False
    before = text[max(0, match.start() - 40):match.start()]
    if SHARE_BEFORE.search(before) and not re.search(
            r"(?:rate|duty|tariff)[^.]{0,30}exceeds?\s*$|shall not[^.]*$", before, re.IGNORECASE):
        return bool(CAP.search(text[:match.start()]) and re.search(r"exceeds?\s*$", before))
    near = text[max(0, match.start() - 160):match.end() + 60]
    return bool(DUTY_WORDS.search(near))


def lists_cited(sentence: str) -> str:
    """The annex that holds the goods of a rate: "I-A", "I/B" for a part, "?" if not numbered."""
    match = ANNEX_REF.search(sentence)
    if not match:
        return ""
    return f"{(match[1] or '?').upper()}{'/' + match[2].upper() if match[2] else ''}"


def read_prose(text: str, url: str, out: Reading) -> None:
    lines = [tidy(line) for line in text.split("\n")]
    joined = "\n".join(lines)
    begins = OPERATIVE.search(joined)
    # Long proclamations argue first and order later. Short orders open with the order.
    start = begins.start() if begins else 0
    position, lead = 0, ""
    context: list[str] = []
    for line in lines:
        position += len(line) + 1
        if line.startswith("DATES:") and (date := effective_in(line)):  # of a notice
            out.effective.append({"date": date, "quote": line[:600], "url": url})
        if position < start or not line:
            continue
        for sentence in sentences(line):
            match = re.match(r"^\W*(?:Sec(?:tion|\.) )?\(?(\d+|[a-z])[).]", sentence)
            if match and match[1].isdigit():
                context = []
            if re.search(r":$", sentence) and len(sentence) > 60:
                lead = sentence if DUTY_WORDS.search(sentence) else ""
                context = [lead] if lead else []
            for act, number in ACT.findall(re.sub(r"\([^()]{25,}\)", "", sentence)):
                how = ("ends" if re.search(r"\bterminat|revok|no longer be in effect|rescind", sentence,
                                           re.IGNORECASE)
                       else "suspends" if re.search(r"suspend", sentence, re.IGNORECASE)
                       else "amends" if re.search(
                           r"amend|modif|no longer be subject|supersed|instead be", sentence, re.IGNORECASE)
                       else "")
                if how and not BACKGROUND.search(sentence) and not re.search(
                        r"inconsistent with|as amended[,.)]?$|authority", sentence):
                    name = f"{act} {number}"
                    if not any(a["act"] == name for a in out.acts):
                        out.acts.append({"act": name, "how": how, "quote": sentence[:600],
                                         "url": url})
            if PROPOSES.search(sentence):
                pass
            elif BACKGROUND.search(sentence) or not BINDING.search(sentence):
                continue
            if BAN.search(sentence) and re.search(r"\bshall\b", sentence) and not out.ban_quote:
                out.ban_quote = sentence
            if (EXEMPT.search(sentence) and "shall no longer" not in sentence
                    and len(out.exempt_quotes) < 12):
                out.exempt_quotes.append({"quote": sentence[:600], "annex": lists_cited(sentence),
                                          "url": url})
            for piece in pieces(sentence):
                read_rate(piece, sentence, url, out, " ".join(context))
            if (date := effective_in(sentence)) and not any(
                    d["date"] == date for d in out.effective):
                out.effective.append({"date": date, "quote": sentence[:600], "url": url})
    # A table of countries printed in the order itself: "Algeria30%".
    for line in lines:
        if match := re.fullmatch(r"([A-Za-zÀ-ÿ'().\- ]{4,60}?)\s*(\d{1,3}(?:\.\d+)?)%", line):
            named = countries_in(match[1])
            if named:
                out.rates.append(Rate(float(match[2]) / 100, line, url, named, hs=["*"],
                                      where="table"))


def read_rate(piece: str, sentence: str, url: str, out: Reading, context: str) -> None:
    if match := REPLACE.search(piece):
        out.rates.append(Rate(
            float(match[2]) / 100, sentence, url, countries_in(piece), before=float(match[1]) / 100,
            effective=effective_in(piece), where="replacement",
            heading=" ".join(HEADING99.findall(piece))))
        return
    change = FROM_TO.search(piece)
    done: set[float] = set()
    for match in PERCENT.finditer(piece):
        value = float(match[1]) / 100
        if value in done or not is_duty(piece, match) or OLD_RATE.search(piece[:match.start()]):
            continue
        before = None
        if change:
            before, value = float(change[1]) / 100, float(change[2]) / 100
        elif re.search(r"in lieu of\s*$|rate of duty of\s*$", piece[:match.start()]) and re.search(
                rf"instead be .*|reduced to .*in lieu of {match[1]} percent", piece) and (
                len(PERCENT.findall(piece)) > 1 and "instead" not in piece[:match.start()]):
            continue  # the old rate, named to be replaced
        if value in done:
            continue
        done.add(value)
        kind = ("later" if LATER.search(piece) else "conditional" if CONDITIONAL.search(piece)
                else "cap" if CAP.search(piece) else "added")
        excluded: list[str] = []
        scope = piece
        if hit := re.search(r"\b(?:except(?: for)?|other than)\b(?! as)", piece):
            # After a second rate, the words belong to that rate and exclude nothing from this one.
            own = hit.start() < match.start() or not PERCENT.search(piece[hit.end():])
            excluded = countries_in(piece[hit.end():]) if own or "countries except" in piece else []
            scope = piece[:hit.start()] if excluded or not own else piece
        named = countries_in(scope) or countries_in(context)
        # "with exemptions for the goods in the Annex": that list is not what pays.
        paying = re.split(r",? (?:with (?:certain )?exemptions\b|except (?:as|for)\b)", piece)[0]
        if not PERCENT.search(paying) or not ANNEX_REF.search(piece[len(paying):]):
            paying = piece
        goods = hs_of(codes_in(piece))
        if not goods and ALL_GOODS.search(re.split(r"\bprovided that\b", piece)[0]) and not (
                ANNEX_REF.search(paying) or SOME_GOODS.search(piece)):
            goods = ["*"]
        if not named and (REFERENCE.search(piece) or goods == ["*"] and not re.search(
                r"\ball (?:other )?(?:articles|imports|goods|products)\b|any country", piece,
                re.IGNORECASE)):
            named = [""]  # the countries are those of another order or of an earlier sentence
        out.rates.append(Rate(
            value, sentence, url,
            [] if named == [""] or UNNAMED.search(piece) else named or ["*"],
            excluded, goods, lists_cited(f"{context} {paying}"), kind, before,
            effective_in(piece) or effective_in(context),
            ends="no longer be subject" in piece))


# ------------------------------------------------------------------ annexes

FILLER = re.compile(  # the duty columns of a tariff table, cut out of the description
    r"^(?:\W*\d{1,3}(?:\.\d+)?%\W*|\+|The duty|provided(?: in)?(?: the)?|in the|the(?: applicable)?"
    r"|(?:the )?applicable(?: subheading)?\s*\+?|subheading\W*(?:\d{1,3}(?:\.\d+)?%)?|No change\W*"
    r"|Free.*|duty provided.*)$", re.IGNORECASE)


def split_annex(text: str) -> list[tuple[str, str]]:
    """Parts of an annex: ("I-A", text), ("I/B", text). One unnamed part if it has no titles."""
    marks = []
    annex = ""
    for match in re.finditer(r"^[ \f]*(?:ANNEX(?:[ ]+([IVX]+(?:-[A-C])?|[A-D]))?\b[ ]*(?::.*|\(.*)?$"
                             r"|Part ([A-D])\.)", text, re.MULTILINE | re.IGNORECASE):
        if match[2]:
            marks.append((match.start(), f"{annex or '?'}/{match[2].upper()}"))
        else:
            annex = (match[1] or "?").upper()
            marks.append((match.start(), annex))
    if not marks:
        return [("?", text)]
    ends = [m[0] for m in marks[1:]] + [len(text)]
    return [(name, text[start:end]) for (start, name), end in zip(marks, ends, strict=True)]


def heading_range(text: str) -> list[str]:
    """'9903.82.65–9903.82.67 and 9903.90.01' -> each heading."""
    out = []
    for first, last in re.findall(r"(99\d\d\.\d\d\.\d\d)(?:\s*[–—−-]\s*(99\d\d\.\d\d\.\d\d))?", text):
        a, b = first, last or first
        if a[:7] == b[:7]:
            out += [f"{a[:8]}{n:02d}" for n in range(int(a[-2:]), int(b[-2:]) + 1)]
        else:
            out += [a, b]
    return out


def note_lists(text: str) -> dict[str, list[str]]:
    """Which tariff codes a US note gives to each chapter 99 heading."""
    found: dict[str, list[str]] = {}
    blocks = re.split(r"\n(?=\s*[“\"]?\(?(?:[a-z]{1,3}|\d{1,2})[).]\s)", text)
    active: list[str] = []
    for block in blocks:
        flat = tidy(block)
        match = re.search(
            r"(?:headings?|subheadings?) ((?:99\d\d\.\d\d\.\d\d[\s,–—−-]*(?:and |or )?)+)"
            r"(?:shall )?(?:appl(?:y|ies)|provides?)\b", flat, re.IGNORECASE)
        codes = codes_in(re.split(r"\n\s*Heading\s*/", block)[0])
        if match:
            active = heading_range(match[1])
        if codes and active and (match or re.match(r"\W*\(?(?:[ivx]+|\d+)[).]", flat)):
            for heading in active:
                found.setdefault(heading, []).extend(codes)
    return found


def subdivisions(text: str) -> dict[tuple[str, str, str], list[str]]:
    """Codes of each subdivision of a US note: ("43", "c", "4") -> codes."""
    found: dict[tuple[str, str, str], list[str]] = {}
    note = letter = number = ""
    for line in text.split("\n"):
        flat = tidy(line)
        if match := (re.search(r"U\.S\. note (\d+)\b(?=.{0,80}(?:inserted|modified|amended))", flat)
                     or re.match(r"[“\"](\d+)\. ", flat)):
            note, letter, number = match[1], "", ""
        rest = re.sub(r"^[“\"]?\d*\.?\s*", "", flat) if re.match(r"[“\"]?\d+\. \(", flat) else flat
        if match := re.match(r"[“\"]?\(([a-z]{1,2})\)(?:\((\d+)\))?", rest):
            letter, number = match[1], match[2] or ""
        elif match := re.match(r"[“\"]?\(?(\d+)[).]\s", rest):
            number = match[1]
        elif match := re.search(r"new subdivision \(([a-z]+)\)(?:\((\d+)\))?", flat):
            letter, number = match[1], match[2] or ""
        if HEADING99.search(line):
            continue
        for code in codes_in(line):
            for key in {(note, letter, number), (note, letter, "")}:
                found.setdefault(key, []).append(code)
    return found


def cited_codes(words: str, lists: dict[tuple[str, str, str], list[str]]) -> list[str]:
    """Codes of the subdivisions that the description of a heading points to."""
    note = re.search(r"note (\d+)", words)
    out: list[str] = []
    for letter, first, last in re.findall(
            r"(?:subdivisions? |and |or |, )\(([a-z]{1,2})\)(?:\((\d+)\))?(?:\s*[–—-]\s*\((\d+)\))?",
            words):
        numbers = [str(n) for n in range(int(first), int(last or first) + 1)] if first else [""]
        for number in numbers:
            for key, codes in lists.items():
                if key[1:] == (letter, number) and (not note or key[0] in (note[1], "")):
                    out += codes
    return out


def heading_rows(text: str) -> list[dict]:
    """Rows of a chapter 99 table: heading, description, added or total rate, exact text."""
    rows, current = [], None
    for line in text.split("\n"):
        match = re.match(r"^\W{0,16}(99\d\d\.\d\d\.\d\d)(?: {2,}|\s*$)(.*)$", line)
        # A line with several headings is a list, not a row of the table.
        if match and (len(HEADING99.findall(line)) == 1
                      or not re.match(r"\s*99\d\d", match[2])):
            current = {"heading": match[1], "words": [], "duty": [], "raw": [match[1]]}
            rows.append(current)
            line = match[2]
        if current is None:
            continue
        if re.match(r"\s*(?:\d+\. |[A-Z]\. )", line) and len(current["raw"]) > 2:
            current = None
            continue
        if line.strip():
            current["raw"].append(line)
        for part in filter(None, (p.strip() for p in re.split(r"\s{2,}", line))):
            clean = part.strip(" .”“\"")
            if FILLER.match(clean) or re.search(r"\+\s*\d", clean):
                current["duty"].append(clean)
            elif clean:
                current["words"].append(clean)
    out = []
    for row in rows:
        duty = " ".join(row["duty"])
        values = {float(v) / 100 for v in re.findall(r"(\d{1,3}(?:\.\d+)?)\s?%", duty)}
        out.append({"heading": row["heading"], "words": tidy(" ".join(row["words"])),
                    "rate": values.pop() if len(values) == 1 else None, "many": len(values) > 1,
                    "added": "+" in " ".join(row["raw"]), "raw": tidy(" ".join(row["raw"]))[:900]})
    return out


def read_annex(text: str, url: str, out: Reading) -> dict[str, list[str]]:
    """Adds the rates of one annex document. Returns the codes of each of its parts."""
    parts: dict[str, list[str]] = {}
    notes, lists = note_lists(text), subdivisions(text)
    if re.search(r"Scope\s+Limitations|marked with “?Ex|for use in|Ex\b.{0,40}defined", text):
        out.scope_limited = True
    for row in heading_rows(text):
        listed = codes_in(row["words"]) + (cited_codes(row["words"], lists)
                                           or notes.get(row["heading"], []))
        if row["rate"] is None:
            if listed and not row["many"] and "quota" not in row["words"]:
                if re.search(r"for use in|civil aircraft|imported for|certified by", row["words"]):
                    out.notes.append(f"Heading {row['heading']} exempts goods by their use. "
                                     "That exemption is not counted.")
                elif countries_in(row["words"]):
                    out.notes.append(f"Heading {row['heading']} exempts goods of single countries. "
                                     "That exemption is not counted.")
                else:
                    out.exempt_hs = sorted(set(out.exempt_hs) | set(hs_of(listed)))
            continue
        words = row["words"]
        if hit := re.match(r"Except [^,]{0,200}?(?:headings?|products described in|provided for in)"
                           r"[^A-Za-z]*(?:99[\d.,–—− -]+(?:and |or )?)+,?\s*", words):
            words = words[hit.end():]
        named = countries_in(words)
        excluded: list[str] = []
        if cut := re.search(r"other than|except (?:for )?(?:articles|products) (?:the product )?of",
                            words):
            excluded, named = countries_in(words[cut.end():]), countries_in(words[:cut.start()])
        everything = re.search(r"articles the product of|articles of any country", words) and not (
            listed or re.search(r"subdivision \([a-z]+\) (?:of|to)", words) and notes)
        out.rates.append(Rate(
            row["rate"], row["raw"], url, named or ["*"], excluded,
            hs_of(listed) or (["*"] if everything else []),
            kind=("conditional" if CONDITIONAL.search(words) else
                  "added" if row["added"] else "cap"),
            effective=effective_in(tidy(text[:1500])), where="heading", heading=row["heading"]))
        count_codes(listed, out)
    table = "\n".join(line for line in text.split("\n") if not HEADING99.search(line))
    before = ""  # a title and note without codes belong to the list that follows
    for name, body in split_annex(table):
        codes = codes_in(body, table=True)
        head = tidy(before + body[:1800])
        before = "" if codes else body[:1800]
        if not codes:
            continue
        if codes:
            parts.setdefault(name, []).extend(codes)
        if re.search(r"not covered by the (?:proposed )?action|excluded from the action"
                     r"|exempt(?:ed)? from", head):
            rows = body.split("\n")
            free = [line for line in rows if not ONLY_SOME.search(line)]
            if len(free) < len(rows):
                out.notes.append("The exemption list frees some goods only for one use. They are "
                                 "counted as paying.")
                codes = codes_in("\n".join(free), table=True)
                parts[name] = codes
            out.exempt_hs = sorted(set(out.exempt_hs) | set(hs_of(codes)))
            out.exempt_quotes.append({"quote": head[:400], "annex": name, "url": url})
        elif re.search(r"excluded from importation", head):
            out.banned_hs = sorted(set(out.banned_hs) | set(hs_of(codes)))
            out.ban_quote = out.ban_quote or head[:400]
        elif match := re.search(
                r"(?:A |: )(\d{1,3}(?:\.\d+)?)% (?:ad valorem )?Section (\d+) (?:tariff|duty)"
                r"(?: shall (no longer )?apply)?", head, re.IGNORECASE):
            sentence = next((s for s in sentences(head) if match[0][:25] in s), head)[:700]
            out.rates.append(Rate(
                float(match[1]) / 100, sentence, url, countries_in(sentence) or ["*"],
                hs=hs_of(codes), annex=name, where="list", ends=bool(match[3])))
            count_codes(codes, out)
    # A plain table of countries and rates.
    for line in text.split("\n"):
        match = re.fullmatch(r"\s*([A-Za-zÀ-ÿ'`’().\- ]{4,60}?)\s{3,}(\d{1,3}(?:\.\d+)?)%\s*",
                             line)
        if match and (named := countries_in(match[1])):
            out.rates.append(Rate(float(match[2]) / 100, tidy(line), url, named, hs=["*"],
                                  where="table"))
    return parts


def read_exempt_notes(text: str, url: str, out: Reading) -> None:
    """"(ii) As provided in heading X, the duty shall not apply to articles classifiable in ..."."""
    flat = tidy(text)
    for part in re.split(r"(?=\([ivx]+\) As provided in heading )", flat)[1:]:
        head = part[:700]
        if not re.search(r"shall not apply to (?:articles|goods|products)[^:]{0,160} classifiable in "
                         r"the following", head):
            continue
        named = set(countries_in(head.split("classifiable")[0]))
        if named and named != {c for r in out.rates for c in r.countries}:
            out.notes.append("Some goods are exempt only for single countries. They are counted as "
                             "paying.")
            continue
        if re.search(r"for use in|civil aircraft", head[:400]):
            out.notes.append("Some goods are exempt only for one use. They are counted as paying.")
            continue
        # The list ends where the next numbered sentence starts.
        body = re.split(r"\([ivxa-z]+\) (?=[A-Z])", part[5:])[0]
        if codes := codes_in(body):
            out.exempt_hs = sorted({*out.exempt_hs, *hs_of(codes)})
            out.exempt_quotes.append({"quote": head[:400], "annex": "", "url": url})


def count_codes(codes: list[str], out: Reading) -> None:
    """How many codes are finer than the six digits of the trade data."""
    digits = {re.sub(r"\D", "", c) for c in codes}
    out.codes += len(digits)
    out.partial += sum(len(d) > 6 and d[6:].strip("0") != "" for d in digits)


def read(text: str, url: str, annexes: list[dict]) -> Reading:
    """Everything the rules can read. annexes: [{"url", "text"}]."""
    out = Reading()
    lines = text.split("\n")
    cut = next((n for n, x in enumerate(lines) if re.fullmatch(
        r"\s*(?:ANNEX(?: [IVX]+)?|.{0,80} Annex:)\s*", x, re.IGNORECASE) and len("".join(lines[n:])) > 1500), None)
    body = "\n".join(lines[:cut])
    read_prose(body, url, out)
    parts: dict[str, list[str]] = {}
    inline = [{"url": url, "text": "\n".join(lines[cut:])}] if cut is not None else []
    for annex in [*annexes, *inline]:
        for name, codes in read_annex(annex["text"], annex["url"], out).items():
            if name == "?" and (match := re.search(r"annex[-_ ]?([ivx]+)(?:[-_.]|$)",
                                                   annex["url"].rsplit("/", 1)[-1], re.IGNORECASE)):
                name = match[1].upper()
            parts.setdefault(name, []).extend(codes)
    for item in [{"url": url, "text": text}, *annexes]:
        read_exempt_notes(item["text"], item["url"], out)
    # Lists that the order itself calls exempt.
    for item in out.exempt_quotes:
        if item["annex"] in parts and item["annex"] != "?":
            out.exempt_hs = sorted(set(out.exempt_hs) | set(hs_of(parts[item["annex"]])))
    for rate in out.rates:
        if not rate.hs and rate.where == "text":
            listed = parts.get(rate.annex) or (
                parts.get("?") if rate.annex and len(parts) == 1 else None)
            if listed:
                rate.hs = hs_of(listed)
                count_codes(listed, out)
    return out


# ------------------------------------------------------------------ from rates to channels


def overlap(a: list[str], b: list[str]) -> bool:
    if "*" in a or "*" in b:
        return True
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)


def within(a: list[str], b: list[str]) -> bool:
    return "*" in b or ("*" not in a and all(x.startswith(tuple(b)) for x in a))


def unreliable(rates: list[Rate]) -> bool:
    """Tariff headings that got the same list of goods at different rates were not told apart."""
    seen: dict[tuple, set[float]] = {}
    for rate in rates:
        if rate.countries == ["*"] and rate.hs != ["*"] and rate.kind != "conditional":
            seen.setdefault(tuple(rate.hs), set()).add(rate.rate)
    return any(len(v) > 1 for v in seen.values())


def channels(reading: Reading) -> tuple[list[dict], list[dict], list[str]]:
    """The import duty channels, the evidence of each, and what a person must look at."""
    checks = list(reading.notes)
    live = [r for r in reading.rates if r.kind in ("added", "cap") and not r.ends and r.rate > 0]
    by = {w: [r for r in live if r.where == w] for w in ("heading", "list", "table", "text")}
    headings = [r for r in by["heading"] if r.hs]
    if headings and unreliable(headings):
        checks.append("The tariff schedule table has several rates for one list of goods. "
                      "The rules could not tell them apart, so the table was not used.")
        headings = []
    # An order about some goods does not reach all goods of a country it gives its own rate.
    broad = any(r.countries == ["*"] and r.hs == ["*"] for r in live) or bool(by["table"])
    narrow = not broad and any(
        r.countries == ["*"] and (r.hs != ["*"]) and r.annex != "" or r.where == "list"
        or r.where == "heading" and r.hs and r.hs != ["*"] for r in live)
    if narrow:
        for rate in live:
            if rate.hs == ["*"]:
                rate.hs = []
    headings = [r for r in headings if r.hs]
    # A list without a country belongs to the country that the order names for that list or rate.
    for rate in by["list"]:
        owners = [r for r in by["text"] + headings if r.rate == rate.rate
                  and (r.where == "heading" or r.annex in (rate.annex, "", "?")
                       or len({x.annex for x in by["text"]}) == 1)]
        named = {tuple(r.countries) for r in owners}
        if rate.countries == ["*"] and named and ("*",) not in named and () not in named:
            rate.countries = list(min(named, key=len))
    chosen: list[Rate] = list(headings)

    def known(rate: Rate) -> bool:
        return any(abs(r.rate - rate.rate) < 1e-9 and set(rate.countries) <= set(r.countries)
                   and within(rate.hs, r.hs) for r in chosen)

    for rate in by["list"]:
        if rate.hs and not known(rate):
            chosen.append(rate)
    if not headings:
        chosen += [r for r in by["table"] if not known(r)]
    structured = bool(chosen)
    general = sorted({c for r in chosen + by["text"] if r.countries == ["*"] and r.hs != ["*"]
                      for c in r.hs})
    for rate in by["text"]:
        if narrow and not rate.hs and rate.countries not in ([], ["*"]) and not headings:
            rate.hs = general  # its own rate on the goods of the order
        alike = [r for r in chosen if abs(r.rate - rate.rate) < 1e-9]
        same = alike and (rate.countries == ["*"] or set(rate.countries) <= {
            c for r in alike for c in r.countries})
        if structured and (same or not rate.hs):
            if not same and rate.countries != ["*"]:
                checks.append(f"The order states {rate.rate:.4g} for {names(rate.countries)}, "
                              "but no list of goods was found for it.")
            continue
        if not rate.countries:
            checks.append(f"A rate of {rate.rate:.0%} applies to countries that the text describes "
                          f"but does not name: “{rate.quote[:200]}”")
        elif not rate.hs:
            checks.append(f"No product codes were found for the rate of {rate.rate:.4g} on "
                          f"{names(rate.countries)}: “{rate.quote[:200]}”")
        elif not known(rate):
            chosen.append(rate)
    grouped: dict[tuple, list[Rate]] = {}
    for rate in chosen:
        key = (rate.rate, rate.kind, tuple(rate.hs), tuple(rate.exclude_countries),
               rate.countries == ["*"])
        grouped.setdefault(key, []).append(rate)
    for key in list(grouped):  # one rate for the same countries on two lists: one channel
        if key not in grouped:
            continue
        twin = next((k for k in grouped if k != key and k[:2] == key[:2] and k[3:] == key[3:]
                     and "*" not in k[2] + key[2] and {c for r in grouped[k] for c in r.countries}
                     == {c for r in grouped[key] for c in r.countries}), None)
        if twin:
            merged = (*key[:2], tuple(hs_of([*key[2], *twin[2]])), *key[3:])
            rates = grouped.pop(key) + grouped.pop(twin)
            grouped[merged] = rates + grouped.get(merged, [])
    made, evidence = [], []
    for (value, kind, goods, excluded, _), rates in sorted(
            grouped.items(), key=lambda item: -item[0][0]):
        countries = list(dict.fromkeys(c for r in rates for c in r.countries))
        channel = {"type": "import_duty", "countries": countries,
                   "exclude_countries": list(excluded), "hs": list(goods),
                   "exclude_hs": reading.exempt_hs if "*" in goods else [],
                   "rate": round(value, 6)}
        n = len(made)
        made.append(channel)
        for rate in rates:
            evidence.append({"field": f"channels[{n}].rate", "value": round(value, 6),
                             "countries": rate.countries if len(rate.countries) < 27 else
                             [f"{len(rate.countries)} countries"],
                             "kind": kind, "quote": rate.quote, "url": rate.url,
                             "effective": rate.effective, "before": rate.before})
    for channel in made:
        if channel["countries"] != ["*"]:
            continue
        own = {c for other in made if "*" not in other["countries"]
               and overlap(other["hs"], channel["hs"]) for c in other["countries"]}
        channel["exclude_countries"] = sorted(own | set(channel["exclude_countries"]))
    for i, a in enumerate(made):
        for b in made[i + 1:]:
            if set(a["countries"]) & set(b["countries"]) and overlap(a["hs"], b["hs"]):
                checks.append(f"Two rates, {a['rate']:.4g} and {b['rate']:.4g}, cover the same goods"
                              " and countries. The engine would add them up.")
    if any(r.kind == "cap" for rates in grouped.values() for r in rates):
        checks.append("cap: some rates are a total that includes the normal duty. They are counted "
                      "in full here, so the extra duty is overstated where a normal duty exists.")
    for rate in reading.rates:
        if rate.kind == "later":
            checks.append(f"A later rate of {rate.rate:.4g} is announced and not counted: "
                          f"“{rate.quote[:200]}”")
    conditional = list(dict.fromkeys(f"{r.rate:.4g}" for r in reading.rates
                                     if r.kind == "conditional"))
    if conditional:
        checks.append("Rates that hold only under a condition were left out: "
                      + ", ".join(conditional))
    return made, evidence, list(dict.fromkeys(checks))


def names(countries: list[str]) -> str:
    if countries == ["*"]:
        return "all countries"
    if len(countries) > 6:
        return f"{len(countries)} countries"
    return ", ".join(countries) or "unnamed countries"
