"""Shares of sales, capacity and assets by world region, read from the tables of annual reports.

    python -m globalintel.region_sales build --graph GRAPH --accounts ACCOUNTS
    python -m globalintel.region_sales check --graph GRAPH

GRAPH is the folder with text_new/ and texts_new.csv, ACCOUNTS the accounts.csv of the engine.
A figure is taken only when the rows of its table add up to a total, and that total is the revenue
of the company (or the greater part of it). Everything else is left out. Method:
docs/exposure-regions.md.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from globalintel.regions import LANDS, is_country, name_of, of_country, parts

ROOT = Path(__file__).parents[2]
OUT = ROOT / "data" / "region_sales.csv"
GOVERNMENT = ROOT / "data" / "government_sales.csv"
GOVERNMENT_COLUMNS = ["ticker", "buyer", "defence", "share", "year", "accession", "quote", "note"]
GOVERNMENT_READ = ROOT / "study" / "regions" / "government.tsv"
READ = ROOT / "study" / "regions" / "read.tsv"  # sentences and tables that a reader chose
COLUMNS = ["ticker", "region", "region_as_written", "share", "what", "year", "accession", "quote",
           "note"]
YEAR = re.compile(r"\b(20[12]\d)\b")
SALES = re.compile(r"revenue|net sales|\bsales\b|premiums", re.IGNORECASE)
NOT_SALES = re.compile(
    r"income|profit|earnings|expense|tax|assets|cost|employee|pension|benefit|plan|loss|loans|"
    r"deposits|receivable|goodwill|margin|EBITDA|backlog|properties|expenditure|depreciation|"
    r"inventor|volume|debt|securities|bonds|gain|growth|change in|contract liabilit|orders|bookings|"
    r"property|cash|equity|headcount|workforce|remaining performance",
    re.IGNORECASE)
ASSETS = re.compile(r"long-lived assets|property,? (?:plant|and equipment)|"
                    r"(?:identifiable|total) assets|fixed assets|noncurrent assets", re.IGNORECASE)
NOT_ASSETS = re.compile(r"goodwill|pension|plan assets|segment profit|deferred|fair value|"
                        r"expenditure|depreciation|spending|additions|employees", re.IGNORECASE)
TOTAL = re.compile(r"\btotals?\b|^consolidated|^(?:net )?(?:sales|revenues?)\b|worldwide|"
                   r"^net (?:operating )?revenues?|^operating revenues?", re.IGNORECASE)
PART_OF_SALES = 0.7  # a table must hold at least this much of the sales


@dataclass
class Row:
    line: int
    text: str
    label: str
    values: list[float | None]
    percent: bool = False
    plain: list[float | None] = field(default_factory=list)  # the values that are no percent


@dataclass
class Table:
    rows: list[Row]
    start: int
    end: int
    before: list[str] = field(default_factory=list)


def number(cell: str) -> float | None:
    """The number in a cell, None when it holds none. A dash is 0."""
    text = cell.replace("$", "").replace("%", "").replace("€", "").replace(" ", "")
    if text in ("—", "-", "–"):
        return 0.0
    minus = text.startswith("(")
    text = text.strip("()").replace(",", "")
    return -float(text) if minus and re.fullmatch(r"\d*\.?\d+", text) else (
        float(text) if re.fullmatch(r"\d*\.?\d+", text) else None)


def row_of(line: int, text: str) -> Row:
    cells = [c.replace("\u200b", "").strip() for c in text.split(" | ")]
    cells = [c for c in cells if c and c not in ("$", "%", ")", ")%", "|", "€")]
    label = cells.pop(0) if cells and number(cells[0]) is None else ""
    return Row(line, text, label, [number(c) for c in cells],
               bool(cells) and any("%" in c for c in cells),
               [number(c) for c in cells if "%" not in c])


def tables(lines: list[str]) -> list[Table]:
    """Blocks of rows. One line without cells between two rows belongs to the block."""
    out, i = [], 0
    while i < len(lines):
        if " | " not in lines[i]:
            i += 1
            continue
        start = i
        while i < len(lines) and (" | " in lines[i] or (
                i + 1 < len(lines) and " | " in lines[i + 1] and len(lines[i]) < 120)):
            i += 1
        rows = [row_of(n, lines[n]) for n in range(start, i)]
        out.append(Table(rows, start, i, lines[max(0, start - 4):start]))
    return out


def near(a: float, b: float, room: float) -> bool:
    return abs(a - b) <= room


def step(rows: list[Row], k: int) -> float:
    """The last digit that the table prints: 1 for 12,345 and 0.1 for 12.3."""
    digits = 0
    for row in rows:
        cells = [c for c in row.text.split(" | ") if number(c.strip()) is not None]
        if len(cells) > k and (found := re.search(r"\.(\d+)", cells[k])):
            digits = max(digits, len(found[1]))
    return 10.0 ** -digits


def leaves(rows: list[Row], k: int, total: float, room: float) -> list[Row] | None:
    """The rows right above a total that add up to it. Sums inside the table are passed over."""
    for mark_sums in (False, True):
        for start in range(len(rows) - 2, -1, -1):
            part = rows[start:]
            if mark_sums:
                part = without_sums(part, k, room)
            if len(part) >= 2 and near(sum(r.values[k] for r in part), total, room):
                return part
    return None


def without_sums(rows: list[Row], k: int, room: float) -> list[Row]:
    """Rows without those that are the sum of two or more rows right above or right below."""
    kept: list[Row] = []
    skip: set[int] = set()
    values = [r.values[k] for r in rows]
    for i, value in enumerate(values):
        for n in range(2, len(values) - i):
            if value and near(sum(values[i + 1:i + 1 + n]), value, room) and not (
                    re.search("total", rows[i + n].label, re.IGNORECASE)):
                skip.add(i)
                break
        if i in skip:
            continue
        run = 0.0
        for n, row in enumerate(reversed(kept), 1):
            run += row.values[k]
            if value and near(run, value, room) and (
                    n >= 2 or re.search("total", rows[i].label, re.IGNORECASE)):
                break
        else:
            kept.append(rows[i])
    return kept


def scales(revenue: list[float], total: float, last: float = 1.0) -> float:
    """What part of the revenue the total is, for the best unit. 0 when it cannot be, and 1 only
    when it is the revenue to the last digit that the table prints (`last`)."""
    best = 0.0
    for want in revenue:
        for unit in (1, 1e3, 1e6, 1e9):
            part = total * unit / want if want else 0
            if want and abs(total * unit - want) <= max(0.6 * unit * last, 2e-4 * want):
                return 1.0
            if PART_OF_SALES <= part <= 1.1 and abs(part - 1) < abs(best - 1):
                best = part
    return best


def revenue_in(lines: list[str]) -> list[float]:
    """The revenue as the report prints it most often, for reports of another year than accounts."""
    found: Counter = Counter()
    says = re.compile(r"(?:total |consolidated )?(?:net )?(?:operating )?(?:sales|revenues?)"
                      r"(?: and (?:other income|revenues))?", re.IGNORECASE)
    for i, line in enumerate(lines):
        if " | " in line and says.fullmatch((row := row_of(i, line)).label) and row.values \
                and (row.values[0] or 0) >= 1000:
            found[row.values[0]] += 1
    top = [v for v, n in found.most_common(1) if n >= 2]
    return [v * u for v in top for u in (1, 1e3, 1e6)][-1:] if top else []


def header(table: Table, first: int) -> list[str]:
    """Rows above the first figure that are headings, nearest first, and the text before them."""
    out = []
    for row in reversed(table.rows):
        if row.line < first:
            if any(v is not None and not 2000 < v < 2040 for v in row.values):
                break
            out.append(row.text)
        if len(out) > 5:
            break
    told = [t for t in reversed(table.before) if len(t) > 3]
    return out + (told[:1 if len(told[0]) > 60 else 2] if told and first - table.start < 8 else [])


def years_of(heads: list[str], count: int) -> list[int]:
    """The year of each column, when a heading has exactly one year per column."""
    for text in heads:
        cells = [c for c in text.split(" | ") if YEAR.search(c)]
        found = [int(YEAR.search(c)[1]) for c in cells]
        if len(found) == count:
            return found
        if len(found) and count % len(found) == 0 and len(set(found)) == len(found):
            return found if count == len(found) else []
    return []


@dataclass
class Found:
    """A set of rows that add up, and what they measure."""

    what: str
    rows: list[Row]
    leaf: list[Row]
    column: int
    total: float
    part: float          # the part of the sales that the table covers
    basis: str           # words for the note
    year: int
    measured: str = ""   # what the filing says it counts by, for the note
    head: str = ""       # the heading that a table with regions in columns needs in its quote


def by_rows(table: Table, revenue: list[float], year: int) -> list[Found]:
    out = []
    for at, row in enumerate(table.rows):
        if at >= 2 and row.values and len(row.values) != len(table.rows[at - 1].values) and len(
                row.plain) == len(table.rows[at - 1].plain):  # the percents stand only above
            strip = [replace(r, values=r.plain) for r in table.rows]
            table, row = replace(table, rows=strip), strip[at]
        width = len(row.values)
        if at < 2 or not width or not (TOTAL.search(row.label) or not row.label):
            continue
        above = []
        for r in reversed(table.rows[:at]):
            if not r.values:
                if above and not name_of(r.label) and len(above) > 1 and SALES.search(r.label):
                    break
                continue
            if r.label.startswith("%"):
                continue
            if len(r.values) != width or any(v is None for v in r.values[:1]):
                break
            above.append(r)
        above.reverse()
        if len(above) < 2 or not any(region(r.label) for r in above):
            continue
        heads = header(table, above[0].line)
        dates = years_of(heads, width)
        choices = []
        for k in range(width):
            total = row.values[k]
            if not total or total <= 0 or any(r.values[k] is None for r in above):
                continue
            if dates and dates[k] != max(dates):
                continue
            inner = [r.label for r in table.rows if above[0].line - 4 <= r.line < above[0].line
                     and not r.values]
            near_by = " / ".join([row.label, *inner[-2:], *heads[:4]])
            got = kind(table, near_by, row, k, total, revenue, dates)
            if not got:
                continue
            what, part, basis = got
            unit = step(above, k)
            leaf = leaves(above, k, total, unit * (0.51 * len(above) + 0.5) if part != 1 or unit < 1
                          else max(unit * (0.51 * len(above) + 0.5), 2 * unit))
            if not leaf or what == "assets" and not all(
                    name_of(r.label) or PLACELESS.search(r.label) for r in leaf):
                continue
            inside = [r for r in above if r.line >= leaf[0].line]
            choices.append(Found(what, inside, leaf, k, total, part, basis,
                                 max(dates) if dates else year))
            if part == 1:
                break
        # Without a year for each column, a total that is not the revenue counts only in front.
        sums = any(re.search(r"\btotal\s*$", h, re.IGNORECASE) for h in heads[:4])
        choices = [c for c in choices if c.part == 1 or dates or c.column == 0
                   or sums and c.column == width - 1]
        if choices:
            out.append(min(choices, key=lambda c: abs(c.part - 1)))
    return out


def without_total(table: Table, revenue: list[float], year: int) -> list[Found]:
    """Rows of places that add up to the revenue, in a table that prints no total."""
    out, run = [], []
    for row in [*table.rows, Row(0, "", "", [])]:
        if row.values and name_of(row.label) and (not run or len(row.values) == len(run[0].values)):
            run.append(row)
            continue
        if len(run) >= 2 and any(region(r.label) for r in run) and None not in [
                r.values[0] for r in run]:
            total = sum(r.values[0] for r in run)
            dates = years_of(header(table, run[0].line), len(run[0].values))
            if total > 10 and abs(scales(revenue, total) - 1) < 0.002 and (
                    not dates or dates[0] == max(dates)):
                out.append(Found("sales", run, run, 0, total, 1, "the total is our sum of the rows",
                                 dates[0] if dates else year))
        run = [row] if row.values and name_of(row.label) else []
    return out


def region(label: str) -> str:
    """A region name for a row, and nothing for a single country."""
    name = name_of(label)
    return "" if not name or is_country(name.partition(" without ")[0]) else name


def kind(table: Table, near_by: str, row: Row, k: int, total: float, revenue: list[float],
         dates: list[int]) -> tuple[str, float, str] | None:
    """What a total measures: (what, part of the sales, words for the note)."""
    percent = row.percent and near(total, 100, 0.15)
    if re.search(r"capacity by itinerary|passenger capacity", near_by, re.IGNORECASE) and percent:
        return "capacity", 1, "share of passenger capacity"
    if percent:
        if SALES.search(near_by) and not NOT_SALES.search(near_by):
            return "sales", 1, "percent as the filing prints it"
        return None
    if total < 100 and not any(near(total * 1e9, r, 6e7) for r in revenue):
        return None
    part = scales(revenue, total, 1 if total == int(total) else 0.1)
    if part == 1:
        return "sales", 1, ""
    if ASSETS.search(near_by) and not NOT_ASSETS.search(near_by) and not SALES.search(row.label):
        if k == 0 or dates and dates.index(max(dates)) == k:
            return "assets", 1, f"assets in the table: {asset_name(near_by)}"
        return None
    if part and SALES.search(near_by) and not NOT_SALES.search(near_by):
        return "sales", part, f"the table covers {part:.0%} of all sales"
    return None


def asset_name(text: str) -> str:
    return ASSETS.search(text)[0].lower()


PLACELESS = re.compile(r"corporate|other|eliminat|unallocated|headquarters|general|total|goodwill",
                       re.IGNORECASE)


def by_columns(table: Table, revenue: list[float], year: int) -> list[Found]:
    """Regions stand in the heading, and one row has the sales."""
    out = []
    for h, head in enumerate(table.rows):
        cells = [c.replace("\u200b", "").strip() for c in head.text.split(" | ")]
        cells = [c for c in cells if c]
        if sum(bool(region(c)) for c in cells) < 1 or any(number(c) is not None for c in cells):
            continue
        for row in table.rows[h + 1:h + 90]:
            if row.values and any(name_of(c) for c in [row.label]):
                break
            width = len(row.values)
            if width < 3 or any(v is None for v in row.values) or width not in (
                    len(cells), len(cells) - 1):
                continue
            names = cells[-width:]
            for k, value in enumerate(row.values):
                part = scales(revenue, value) if value and value >= 100 else 0
                if abs(part - 1) > 0.003 or not (TOTAL.search(names[k]) or k == width - 1):
                    continue
                if row.label and not YEAR.search(row.label) and not SALES.search(row.label) \
                        and not TOTAL.search(row.label) or NOT_SALES.search(row.label):
                    continue
                fake = [Row(row.line, row.text, n, [v]) for n, v in zip(names, row.values)]
                before = [r for i, r in enumerate(fake) if i < k]
                unit = step([row], 0)
                leaf = leaves(before, 0, value, unit * (0.51 * len(before) + 0.5))
                if leaf and any(region(r.label) for r in leaf):
                    found = YEAR.search(row.label)
                    out.append(Found("sales", before, leaf, 0, value, 1, "", int(found[1]) if found
                                     else year, head.text))
                    break
            if out and out[-1].head == head.text:
                break
    return out


def foot(lines: list[str], table: Table, label: str) -> str:
    """The sentence under a table that says what the region holds."""
    name = re.sub(r"\W*\(?\d?\)?$", "", label).strip()
    mark = re.search(r"\((\d|[a-z])\)\s*$|(?<=[a-zA-Z.])(\d)$", label)
    for line in lines[table.end:table.end + 8]:
        if " | " in line and not re.match(r"\(", line):
            break
        told = re.search(rf"{re.escape(name)}[^.;]{{0,40}}? (?:includes?|comprises|consists? of) "
                         r"[^;]{5,240}?(?:\.(?= |$)|$)", line)
        if told:
            return told[0]
        if mark and re.match(rf"\(?{mark[1] or mark[2]}\)? ?\|? ?(?:Primarily |Mainly )?[Ii]nclud",
                             line):
            return line[:260]
    return ""


def counted_by(lines: list[str], table: Table, first: int) -> str:
    """Whether the table counts sales by the place of the customer or of the seller."""
    near_by = [x for x in lines[max(0, first - 14):first] if " | " not in x][-4:]
    near_by += [x for x in lines[table.end:table.end + 4] if " | " not in x]
    buyer = seller = False
    for text in near_by:
        if len(text) < 600 and SALES.search(text):
            buyer |= bool(BUYER.search(text))
            seller |= bool(SELLER.search(text))
    return "" if buyer == seller else "counted by the place of the " + (
        "customer" if buyer else "seller")


BUYER = re.compile(r"(?:location|domicile|residence|address\w*) of (?:the |our |its |each )?(?:end )?"
                   r"(?:customer|client|user|guest)|customers?.{0,12} location|"
                   r"destination of|(?:delivery|shipping) destination|ship(?:ped)?[- ]to|where (?:the |our )?(?:products|customer)|"
                   r"(?:customers?|clients?) (?:is|are) located", re.IGNORECASE)
SELLER = re.compile(r"country of origin|by origin|originat|selling (?:location|entity|subsidiar)|"
                    r"reporting subsidiar|location of (?:the )?(?:subsidiar|seller|operation|"
                    r"facilit|legal entit|selling)|where (?:the )?sales? (?:was|were|is|are) "
                    r"(?:made|recorded)|shipped from", re.IGNORECASE)


def nested(found: Found) -> bool:
    """The table has places inside places, so that a bare "Other" may belong to one of them."""
    return any(r not in found.leaf and region(r.label) for r in found.rows)


def exact(row: Row, name: str, found: Found) -> str:
    """The name without the places that have a row of their own beside it, since all rows add up."""
    if name.startswith("Other ") or name in ("Rest of world", "Outside the US") or (
            " without " in name or not any(r is row for r in found.leaf)):
        return name
    own, less = parts(name), []
    for other in found.leaf:
        kin = name_of(other.label) if other is not row else ""
        held = of_country("US" if kin == "United States" else kin) if is_country(kin) else (
            parts(kin) if kin and not kin.startswith("Other ") and " " not in kin.replace(
                " America", "").replace("Greater ", "") else frozenset())
        if held and held < own:
            less.append(LANDS.get(kin, kin))
    if len(less) > 3:
        return "Other " + name
    return name + (" without " + " and ".join(less) if less else "")


def label_name(row: Row, found: Found) -> tuple[str, str]:
    """(region, reason for the name) with the other rows of the table in view."""
    name = name_of(row.label)
    others = [name_of(r.label) for r in found.leaf if r is not row]
    if not name and re.fullmatch(r"(?:all )?others?(?: \(?\d?\)?)?|other regions?(?: \(\d\))?",
                                 re.sub(r"\(\d\)|[*\d]$", "", row.label).strip(), re.IGNORECASE) \
            and others and all(others) and len(others) >= 2 and not nested(found):
        return "Rest of world", "after " + "; ".join(
            r.label[:30] for r in found.leaf if r is not row)[:120]
    if name == "Rest of world" and others == ["United States"]:
        return "Outside the US", "the only other row is the US"
    if name == "Rest of world":
        return name, "after " + "; ".join(r.label[:30] for r in found.leaf if r is not row)[:120]
    if name == "Outside the US" and not re.search(r"U\.? ?S|United States", row.label):
        rest = [n for n in others if n]
        if any(n == "US and Canada" or n == "North America" for n in rest) and len(rest) == 1:
            return "Outside North America", "the other row is North America"
        if [n for n in rest if n != "United States"]:
            return "Rest of world", "after " + "; ".join(
                r.label[:30] for r in found.leaf if r is not row)[:120]
        if not rest:
            return "Outside the US", "the filing says only International"
    return name, ""


def once(found: Found) -> bool:
    """No place twice. A table that repeats the places for each segment gives no share."""
    names = [n for n in (name_of(r.label) for r in found.leaf) if n and n != "Rest of world"]
    return len(names) == len(set(names))


def facts(ticker: str, lines: list[str], revenue: list[float], filing: dict) -> list[dict]:
    year = int(filing["fiscal_year_end"][:4])
    found: list[tuple[Table, Found]] = []
    for table in tables(lines):
        found += [(table, f) for f in by_rows(table, revenue, year)]
        found += [(table, f) for f in without_total(table, revenue, year)]
        found += [(table, f) for f in by_columns(table, revenue, year)]
    found = [(t, f) for t, f in found if f.year >= year - 1 and once(f)]
    for table, f in found:
        if f.what == "sales":
            f.measured = counted_by(lines, table, f.rows[0].line)

    def order(item: tuple[Table, Found]) -> tuple:
        places = [bool(name_of(r.label)) for r in item[1].leaf]
        return (-item[1].year, abs(item[1].part - 1) > 0.02, not all(places),
                "percent" in item[1].basis, -sum(bool(region(r.label)) for r in item[1].leaf))

    out: dict[tuple[str, str], dict] = {}
    first: dict[str, int] = {}
    for table, f in sorted(found, key=order):
        first.setdefault(f.what, id(f))
        for row in f.rows:
            name, why = label_name(row, f)
            if not name or is_country(name.partition(" without ")[0]) or not row.values[f.column] or row.values[f.column] < 0:
                continue
            if (f.what, name) in out or row.values[f.column] / f.total < 5e-5:
                continue
            if first[f.what] != id(f) and re.match("Rest of|Other ", name):
                continue  # what is left over means something only beside the rows of its own table
            told = foot(lines, table, row.label)
            if name in ("North America", "Americas") and "Caribbean" in told:
                name = "North America with Caribbean"
            name = exact(row, name, f)
            if (f.what, name) in out:
                continue
            strange = [r.label or "(no name)" for r in f.leaf if not name_of(r.label)
                       and label_name(r, f)[0] != "Rest of world"]
            if re.search(r"(?:and|&) (?:all )?others?\W*\d?\W*$", row.label, re.IGNORECASE):
                why = "the row holds other places too"
            notes = [f.measured, f.basis, why, f"filing: {told}" if told else "",
                     "rows that are no place: " + "; ".join(s[:40] for s in strange[:4])
                     if strange else ""]
            quote = f"{f.head} … {row.text}" if f.head else row.text
            out[f.what, name] = {
                "ticker": ticker, "region": name, "region_as_written": row.label,
                "share": round(row.values[f.column] / f.total, 4), "what": f.what, "year": f.year,
                "accession": filing["accession"], "quote": quote,
                "note": ". ".join(n.rstrip(".") for n in notes if n)}
    return list(out.values())


# ---------------------------------------------------------------- files


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        out = csv.DictWriter(file, columns, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def text_of(graph: Path, filing: dict) -> list[str]:
    path = graph / "text_new" / f"{filing['acc']}.txt.gz"
    return gzip.decompress(path.read_bytes()).decode().split("\n") if path.exists() else []


def share_of(words: str) -> float:
    """0.27, 27%, a/b or a+b/c as a number."""
    if "/" in words:
        part, whole = words.split("/")
        return round(sum(map(float, part.split("+"))) / float(whole), 4)
    return round(float(words[:-1]) / 100, 4) if words.endswith("%") else float(words)


def read_by_hand(filings: list[dict]) -> list[dict]:
    held, out = {f["ticker"]: f for f in filings}, []
    for line in READ.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        ticker, name, written, share, what, quote, note = line.split("\t")
        out.append({"ticker": ticker, "region": name, "region_as_written": written,
                    "share": share_of(share), "what": what,
                    "year": int(held[ticker]["fiscal_year_end"][:4]),
                    "accession": held[ticker]["accession"], "quote": quote,
                    "note": ". ".join(n for n in (note, "chosen by a reader") if n)})
    return out


def government(filings: list[dict]) -> list[dict]:
    """What the US government and defence buyers pay, as a share of sales."""
    held, out = {f["ticker"]: f for f in filings}, []
    for line in GOVERNMENT_READ.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            ticker, buyer, defence, share, quote, note = line.split("\t")
            out.append({"ticker": ticker, "buyer": buyer, "defence": defence,
                        "share": share_of(share), "year": int(held[ticker]["fiscal_year_end"][:4]),
                        "accession": held[ticker]["accession"], "quote": quote, "note": note})
    return sorted(out, key=lambda r: (r["ticker"], -r["share"]))


def joined(found: list[dict], read: list[dict]) -> list[dict]:
    """The rows of the rules and the rows of the reader. The reader's stands where both have one."""
    ours = {(r["ticker"], r["what"], r["region"]) for r in read}
    kept = [r for r in found if (r["ticker"], r["what"], r["region"]) not in ours]
    return sorted(kept + read, key=lambda r: (r["ticker"], r["what"] != "sales", r["what"],
                                              -r["share"], r["region"]))


def problems(rows: list[dict], graph: Path) -> list[str]:
    """What is wrong with the file: a quote that is not in the text, or a share that cannot be."""
    filings = {f["accession"]: f for f in read_csv(graph / "texts_new.csv")}
    out, held = [], ("", [])
    for r in rows:
        where = f"{r['ticker']} {r.get('region') or r.get('buyer')}"
        if r["accession"] not in filings:
            out.append(f"{where}: the report {r['accession']} is not in the list")
            continue
        if held[0] != r["accession"]:
            held = (r["accession"], text_of(graph, filings[r["accession"]]))
        for part in r["quote"].split(" … "):
            if not any(part in line for line in held[1]):
                out.append(f"{where}: not in the text: {part[:80]}")
        if not 0 < float(r["share"]) <= 1:
            out.append(f"{where}: share {r['share']}")
    return out


def build(graph: Path, accounts: Path) -> list[dict]:
    books = {r["ticker"]: r for r in read_csv(accounts)}
    filings = read_csv(graph / "texts_new.csv")
    with ProcessPoolExecutor() as pool:
        done = pool.map(one, [graph] * len(filings), filings,
                        [books.get(f["ticker"], {}) for f in filings], chunksize=8)
        return joined([row for rows in done for row in rows], read_by_hand(filings))


def one(graph: Path, filing: dict, book: dict) -> list[dict]:
    lines = text_of(graph, filing)
    same = book.get("fiscal_year_end", "")[:7] == filing["fiscal_year_end"][:7]
    revenue = [float(book["revenue"])] if same and book.get("revenue") else revenue_in(lines)
    return facts(filing["ticker"], lines, revenue, filing)


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("step", choices=["build", "check"])
    ask.add_argument("--graph", type=Path, required=True)
    ask.add_argument("--accounts", type=Path)
    args = ask.parse_args()
    if args.step == "build":
        rows = build(args.graph, args.accounts)
        write_csv(OUT, rows, COLUMNS)
        print(len(rows), "rows,", len({r["ticker"] for r in rows}), "companies")
        write_csv(GOVERNMENT, government(read_csv(args.graph / "texts_new.csv")),
                  GOVERNMENT_COLUMNS)
    for path in (OUT, GOVERNMENT):
        wrong = problems(read_csv(path), args.graph)
        print(path.name, "wrong:", len(wrong), *wrong[:20], sep="\n  ")


if __name__ == "__main__":
    main()
