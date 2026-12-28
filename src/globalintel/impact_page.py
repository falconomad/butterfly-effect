"""Writes the impact numbers as a small web page: one index.html and one JSON file per event.

    python -m globalintel.impact_page --results DIR --out DIR

Every CSV in the results folder becomes an event. Its title, sources and assumptions come from the
file with the same name in shocks/. The page reads text from the JSON as text, never as markup.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import sys
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

LEVELS = ("low", "central", "high")
# Below both of these a figure is shown as "No link found".
TINY_USD_M, TINY_PCT = 0.5, 0.005
STATUS = {  # file wording: (order in the list, words, what it means for the numbers)
    "in force": (0, "In force", "The figures are for one full year."),
    "passed, not signed": (1, "Passed, not signed yet",
                           "It has no effect yet. The figures show a full year if it takes effect."),
    "becomes law without signature": (1, "Becomes law without signature",
                                      ("It is not in force yet. The figures show a full year "
                                       "once it applies.")),
    "proposed": (2, "Proposed",
                 "It has no effect yet. The figures show a full year if it takes effect."),
    "signed, not in force yet": (1, "Signed, not in force yet",
                                 "It has no effect yet. The figures show a full year once it applies."),
    "suspended": (3, "On hold",
                  "It is not applied now. The figures show a full year if it took effect."),
    "withdrawn": (4, "Withdrawn",
                  "It no longer applies in this form. The figures show a full year of it."),
    "ended": (5, "Ended", "It is over. The figures show a full year of it with today's accounts."),
}
EVIDENCE = {
    "company filing": ["From a company filing",
                       "The company's own sales figure for the country is used."],
    "industry estimate": ["Industry estimate",
                          ("An average for its industry, scaled to the company. "
                           "The company itself may differ a lot.")],
    "company filing and industry estimate": ["Company filing and industry estimate",
                                          ("Part comes from the company's own filing, "
                                           "part from industry averages.")],
    "company link": ["From a company filing",
                     "The company's report names the place, supplier or customer that is hit."],
    "company link and industry estimate": ["Company filing and industry estimate",
                                           ("The link is in the company's report. "
                                            "Its size is an industry average.")],
    "no link found": ["No link found",
                      "Our data shows no link. This does not mean that the company is safe."],
}
NOTES = [  # pattern in the CSV, plain words, kinds of event it matters for (empty: all)
    (r"US share of the business not known.*",
     ("We do not know how much of its business is in the US. We assume 75%, "
      "with a range from 50% to 100%."), {"import_duty", "freight", "demand", "currency"}),
    (r"US share of the business only roughly known.*",
     ("We only roughly know how much of its business is in the US, "
      "so the range is wider."), {"import_duty", "freight", "demand", "currency"}),
    (r"import share of its goods as the company or the press stated it",
     "The share of its goods that is imported comes from the company's own words or the press.",
     {"import_duty", "freight"}),
    (r"passes goods or transport on at cost.*",
     ("Part of its business passes goods or transport on at cost. Suppliers or customers "
      "normally carry that part, so it is not counted here."), set()),
    (r"China share of sales from (?:the )?(?:FY)?(\d+)(?: filing)?",
     r"Its share of sales in China is the \1 figure.",
     {"export_limit", "foreign_sales_limit"}),
    (r"makes goods that compete with the taxed imports.*",
     ("It makes goods that compete with the taxed imports. It may gain from that. "
      "This possible gain is not counted."), set()),
    (r"cost of sales missing: (\d+)% of revenue assumed",
     r"Its cost of sales is missing in our data. We assume \1% of revenue.",
     {"import_duty", "freight", "input_price"}),
    (r"US metal prices rise with the duty.*",
     ("It makes metal in the US. Dearer imports let it charge more. The size of this gain follows a US "
      "government study of the 2018 metal duties, so it is a rough estimate."), set()),
    (r"fuel cost as the company reported it",
     "Its fuel bill comes from its own annual report. Fuel price insurance (hedges) is not counted.",
     set()),
    (r"debt not known.*", "We do not know its debt, so extra interest is not estimated.", set()),
    (r"bank or lender.*",
     "It is a bank or lender. What higher or lower rates do to its lending income is not estimated.",
     set()),
    (r"debt due within a year not reported.*",
     "It does not report how much debt is due within a year. We assume 7%, with a range from 0 to 14%.",
     set()),
    (r"no operating profit known.*",
     "We do not know its operating profit, so we only estimate the change in its sales.", set()),
    (r"accounts missing.*",
     "We have no accounts for this company, so we can only show percentages.", set()),
    (r"no industry assigned", "We have not assigned it to an industry.", set()),
]
WORDS = [
    ("Section 232", "A US law that allows duties on imports for reasons of national security."),
    ("Section 301", "A US law that allows duties in answer to unfair trade practices."),
    ("USMCA", "The trade agreement between the US, Mexico and Canada."),
    ("HS", "The international list of product codes that customs offices use."),
    ("Brent", "The most widely used world price for crude oil."),
]


def plain(value: float, digits: int = 4) -> float | int | None:
    """A short number for the JSON file, or None if there is none."""
    if value is None or not math.isfinite(value):
        return None
    short = float(f"{value:.{digits}g}")
    return int(short) if short.is_integer() else short


def day(value: str) -> str:
    try:
        found = date.fromisoformat(str(value))
    except ValueError:
        return "Date not known"
    return f"{found.day} {found:%b %Y}"


def notes_for(raw: str, kinds: set[str]) -> list[str]:
    out = []
    for part in filter(None, (p.strip() for p in raw.split(";"))):
        for pattern, words, only in NOTES:
            if re.fullmatch(pattern, part):
                if not only or not kinds or only & kinds:
                    out.append(re.sub(pattern, words, part))
                break
        else:
            out.append(f"{part[0].upper()}{part[1:]}.")
    return out


def three(row: dict, name: str, scale: float = 1.0) -> list[float]:
    return [float(row.get(name.format(x), math.nan)) / scale for x in LEVELS]


def side(values: list[float]) -> int:
    """-1 for a cost, 1 for a gain, 0 for nothing. The central figure decides."""
    value = values[1] or values[2]
    return 0 if not math.isfinite(value) or value == 0 else (1 if value > 0 else -1)


def total(rows: list[list[float]]) -> list[float | int | None]:
    return [plain(math.fsum(column)) for column in zip(*rows, strict=True)] if rows else [0, 0, 0]


def read_results(path: Path) -> pd.DataFrame:
    # "NA" can be a ticker or a country, so only an empty cell is a missing value.
    frame = pd.read_csv(path, keep_default_na=False, na_values=[""])
    needed = {"ticker", "profit_effect_central_usd", "sales_at_risk_central_usd", "evidence"}
    if missing := needed - set(frame.columns):
        raise ValueError(f"{path.name}: no column {', '.join(sorted(missing))}")
    if frame["ticker"].duplicated().any():
        raise ValueError(f"{path.name}: a ticker appears twice")
    return frame


def read_companies(members: Path, accounts: Path) -> dict[str, list]:
    """ticker: name, sector, revenue in $m, year end, and 0 usable, 1 loss, 2 no operating income"""
    listed = pd.read_csv(members, dtype=str, keep_default_na=False)
    books = pd.read_csv(accounts, keep_default_na=False, na_values=[""]).set_index("ticker")
    added = Path("data/accounts_added.csv")
    if added.exists():
        for row in pd.read_csv(added).to_dict("records"):
            if row["ticker"] in books.index and pd.isna(books.at[row["ticker"], "revenue"]):
                books.at[row["ticker"], "revenue"] = row["revenue"]
    out = {}
    for row in listed.to_dict("records"):
        ticker = row["Symbol"]
        book = books.loc[ticker] if ticker in books.index else {}
        income = float(book.get("operating_income", math.nan))
        ends = book.get("fiscal_year_end", "")
        out[ticker] = [
            row["Security"], row["GICS Sector"], plain(float(book.get("revenue", math.nan)) / 1e6),
            day(ends) if isinstance(ends, str) and ends else "",
            2 if not math.isfinite(income) else int(income <= 0)]
    return out


def sources(items: list) -> list[list[str]]:
    """Address, site name and what it shows. Anything but https becomes text without a link."""
    out = []
    for item in items:
        parts = urlsplit(item.get("url", ""))
        host = (parts.hostname or "").removeprefix("www.")
        safe = item["url"] if parts.scheme == "https" and host else ""
        out.append([safe, host or "Source", item.get("what it shows", "")])
    return out


def event_data(frame: pd.DataFrame, shock: dict, companies: dict[str, list], name: str) -> dict:
    """Everything the page needs for one event. Dollars are in millions."""
    kinds = {c.get("type", c.get("kind")) for c in shock.get("channels", [])}
    notes: list[str] = []
    evidence: list[list[str]] = []
    rows, sums = [], {"cost": [], "gain": [], "sales": []}
    no_dollars = 0

    def place(values: list, value: object) -> int:
        if value not in values:
            values.append(value)
        return values.index(value)

    for row in frame.to_dict("records"):
        ticker = row["ticker"]
        sector = companies.get(ticker, ["", "Sector not known"])[1]
        profit, sales = three(row, "profit_effect_{}_usd", 1e6), three(
            row, "sales_at_risk_{}_usd", 1e6)
        profit_pct = three(row, "profit_effect_{}_pct_revenue")
        sales_pct = three(row, "sales_at_risk_{}_pct_revenue")
        known = math.isfinite(profit[1])
        no_dollars += not known
        effect = risk = 0
        if side(profit) or side(profit_pct):
            # Without accounts the split is in percent of revenue, as the total is.
            unit, scale = ("usd", 1e6) if known else ("pct_revenue", 1)
            split = [float(row.get(f"{part}_central_{unit}", math.nan)) / scale
                     for part in ("direct_cost", "supplier_cost", "gain")]
            income = [plain(v) for v in three(row, "profit_effect_{}_pct_operating_income")]
            effect = [[plain(v) for v in profit] if known else 0, [plain(v) for v in profit_pct],
                      0 if None in income else income, [plain(v) for v in split]]
            if known:
                sums["cost" if side(profit) < 0 else "gain"].append((sector, profit))
        if side(sales) or side(sales_pct):
            risk = [[plain(v) for v in sales] if math.isfinite(sales[1]) else 0,
                    [plain(v) for v in sales_pct]]
            if math.isfinite(sales[1]):
                sums["sales"].append((sector, sales))
        raw = row.get("note")
        found = notes_for(raw, kinds) if isinstance(raw, str) else []
        proof = EVIDENCE.get(row["evidence"], [str(row["evidence"]).capitalize(), ""])
        rows.append([ticker, place(evidence, proof), [place(notes, n) for n in found],
                     effect, risk])

    sectors = []
    for sector in sorted({s for items in sums.values() for s, _ in items}):
        sectors.append([sector] + [total([v for s, v in sums[k] if s == sector]) for k in sums])
    order, words, meaning = STATUS.get(
        shock.get("status", ""), (5, str(shock.get("status") or "Status not known").capitalize(),
                                  "The figures are for one full year."))
    if shock.get("status") == "becomes law without signature" and shock.get("law_on"):
        words = f"Becomes law on {day(shock['law_on'])} without signature"
    own = {frozenset({"import_duty"}): "Own import costs",
           frozenset({"input_price"}): "Own costs for dearer goods",
           frozenset({"interest_rate"}): "Interest on its debt, less interest on its cash"}
    costs = frozenset(kinds & {"import_duty", "input_price"}) or frozenset(
        kinds & {"interest_rate"})
    text = " ".join([shock.get("title", ""), shock.get("summary", ""),
                     *shock.get("assumptions", [])])
    return {
        "id": name, "title": shock.get("title") or name.replace("-", " ").capitalize(),
        "status": words, "order": order, "meaning": meaning,
        "first": str(shock.get("first_public", "")), "date": day(shock.get("first_public", "")),
        "checked": day(shock.get("as_of", "")),
        "summary": shock.get("summary") or "We have no description of this event yet.",
        "own": own.get(costs, "Own direct costs"),
        "totals": {k: total([v for _, v in items]) for k, items in sums.items()},
        "sectors": sectors, "no_dollars": no_dollars, "evidence": evidence, "notes": notes,
        "assumptions": shock.get("assumptions", []), "sources": sources(shock.get("sources", [])),
        "words": [[w, m] for w, m in WORDS if re.search(rf"\b{w}\b", text)], "rows": rows,
    }


def dump(data: dict) -> str:
    """Compact JSON with one company per line, so that a change is easy to read."""
    def tight(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    head = tight({k: v for k, v in data.items() if k != "rows"})
    return f'{head[:-1]},"rows":[\n' + ",\n".join(map(tight, data["rows"])) + "\n]}\n"


CSS = """
:root{color-scheme:light;--bg:#f6f0e4;--card:#fffaf0;--ink:#231d15;--soft:#5b5041;
--line:#8a7c67;--hair:#ddd1bc;--link:#7a3a00;--warn:#8c1d10;--cost:#c04a12;--gain:#257de0}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#0e0d0c;
--card:#191714;--ink:#ece6db;--soft:#b5ab9b;--line:#7d7365;--hair:#37322b;--link:#f2b272;
--warn:#ff9e8c;--cost:#e76624;--gain:#338ced}}
:root[data-theme=dark]{color-scheme:dark;--bg:#0e0d0c;--card:#191714;--ink:#ece6db;--soft:#b5ab9b;
--line:#7d7365;--hair:#37322b;--link:#f2b272;--warn:#ff9e8c;--cost:#e76624;--gain:#338ced}
*{box-sizing:border-box;min-width:0}[hidden]{display:none!important}
body{margin:0 auto;padding:16px;max-width:1140px;background:var(--bg);color:var(--ink);
font:1rem/1.5 system-ui,sans-serif;overflow-wrap:break-word}
h1{font-size:1.6rem;line-height:1.2;margin:.4em 0}h2{font-size:1.35rem;line-height:1.25;margin:0}
h3{font-size:1.15rem;margin:2em 0 .4em}h4{font-size:1rem;margin:1.2em 0 .3em}p{margin:.4em 0}
a{color:var(--link)}:focus-visible{outline:3px solid var(--link);outline-offset:2px}
#title{outline:0}.m{color:var(--soft);font-size:.875rem}.warn{color:var(--warn);font-weight:600}
.box{background:var(--card);border:1px solid var(--line);border-radius:8px}
summary{cursor:pointer;min-height:44px}
#pick{margin:16px 0}#pick>summary{padding:10px 12px;font-weight:600}
#pick ul{list-style:none;margin:0;padding:0}
#pick li a{display:block;padding:10px 12px;border-top:1px solid var(--hair);color:var(--ink);
text-decoration:none;line-height:1.35}
#pick li a:hover b,.row>summary:hover b{text-decoration:underline}
#pick a[aria-current]{box-shadow:inset 4px 0 var(--link)}#pick a .m{display:block}
.tag{display:inline-block;border:1px solid var(--line);border-radius:99px;padding:1px 10px;
font-size:.875rem;font-weight:600;margin:0 8px 0 0}
#total{padding:14px 16px;margin:16px 0 0}
#total>div+div{border-top:1px solid var(--hair);margin-top:12px;padding-top:12px}
.big{font-size:2.6rem;line-height:1.1;font-weight:650;margin:.1em 0}
.key{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px}
.cost{background:var(--cost)}.gain{background:var(--gain)}
#sectors{display:grid;padding:4px 0}
#sectors button{display:block;width:100%;min-height:44px;padding:7px 12px;border:0;background:none;
color:inherit;font:inherit;text-align:left;cursor:pointer;border-radius:8px}
#sectors button:hover,#sectors button[aria-pressed=true]{background:var(--hair)}
.top{display:flex;justify-content:space-between;gap:12px;font-size:.9375rem}
.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.bar{height:10px;border-radius:0 4px 4px 0;min-width:2px;margin:3px 0 0}
#find{display:grid;gap:8px;grid-template-columns:minmax(0,1fr) minmax(0,1fr);margin:0 0 8px}
#find label{font-size:.875rem;color:var(--soft)}#find .wide{grid-column:1/-1}
input,select{display:block;width:100%;min-height:44px;font:inherit;color:var(--ink);
background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px}
#list{overflow:hidden}.row+.row{border-top:1px solid var(--hair)}
.row>summary{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 12px;padding:9px 12px;
list-style:none}.row>summary::-webkit-details-marker{display:none}
.row>summary:focus-visible{outline-offset:-3px}
.row b{margin-right:6px}.row .num b{margin:0}.row[open]>summary{background:var(--hair)}
.in{padding:4px 12px 16px;max-width:640px}
table{border-collapse:collapse;width:100%;font-size:.9375rem;margin:.4em 0}
th,td{text-align:right;padding:7px 0 7px 8px;border-bottom:1px solid var(--hair);
font-variant-numeric:tabular-nums;font-weight:400;vertical-align:bottom}td{white-space:nowrap}
th:first-child,td:first-child{text-align:left;padding-left:0}thead th{color:var(--soft);
font-size:.875rem}tr.sum>*{font-weight:650}
#how{margin:2em 0}#how>summary{padding:10px 12px;font-weight:600}
#how>div{padding:0 16px 16px;max-width:75ch}#how li{margin:.4em 0}#how ul{padding-left:1.2em}
#how .src{list-style:none;padding:0}#how .src a{display:inline-flex;align-items:center;
min-height:44px;overflow-wrap:anywhere}
@media(min-width:600px){body{padding:24px}#find{grid-template-columns:2fr 1.3fr 1.3fr}
#find .wide{grid-column:auto}#total{display:flex;gap:8px 32px;flex-wrap:wrap}
#total>div{flex:1 1 240px}#total>p{flex:1 1 100%}
#total>div+div{border:0;margin:0;padding:0}}
@media(min-width:1000px){#grid{display:grid;grid-template-columns:320px minmax(0,1fr);gap:28px;
align-items:start}#pick{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto}
main{margin-top:16px}}
"""

JS = r"""
const $=i=>document.getElementById(i),D=JSON.parse($('d').textContent),C=D.companies;
const wide=matchMedia('(min-width:1000px)');
let E=null,ticket=0;
// Text always goes in as text, never as markup.
function h(tag,props,...kids){const e=document.createElement(tag);
for(const k in props||{}){if(k==='class')e.className=props[k];else if(k==='width')
e.style.width=props[k];else e.setAttribute(k,props[k])}
e.append(...kids.filter(x=>x!==null&&x!==undefined&&x!==false));return e}
function usd(v,sign=true){const a=Math.abs(v);if(!a)return'$0';
const s=sign?(v<0?'\u2212':'+'):'';
if(a<.05)return'under $0.1m';
if(a>=999.5){const b=a/1e3;return s+'$'+(b>=99.95?b.toFixed(0):b.toFixed(1))+'bn'}
return s+'$'+(a>=99.95?a.toFixed(0):a.toFixed(1))+'m'}
function pct(v,sign=true){const a=Math.abs(v);if(!a)return'0%';if(a<.005)return'under 0.01%';
return(sign?(v<0?'\u2212':'+'):'')+(a>=99.95?a.toFixed(0):a>=9.995?a.toFixed(1):a.toFixed(2))+'%'}
const span=(x,f,s)=>x[0]===x[2]?'No range':'Range '+f(x[0],s)+' to '+f(x[2],s);
// One stock under the chosen measure: dollars, % of revenue, % of operating income.
function part(r){const sales=$('measure').value==='sales',p=sales?r[4]:r[3];
if(!p)return null;const u=p[0]||null,c=u?u[1]:null,q=p[1][1];
if((c===null||Math.abs(c)<D.tiny[0])&&Math.abs(q)<D.tiny[1])return null;
return{sales,u,rev:p[1],inc:sales?null:p[2]||null,split:sales?null:p[3],
word:sales?'sales at risk':q<0?'cost':'gain'}}
const none=r=>!part(r);
function picker(){const list=$('events');list.replaceChildren(...D.events.map(e=>h('li',null,
h('a',{href:'#'+e.id},h('b',null,e.title),h('span',{class:'m'},e.status+'. First public '+
e.date+'.')))));}
function figure(x,label,kind,sales){return h('div',null,h('div',{},kind?h('span',
{class:'key '+kind,'aria-hidden':'true'}):null,label),
h('p',{class:'big'},usd(x[1],!sales)),h('p',{class:'m'},'Low '+usd(x[0],!sales)+
'. High '+usd(x[2],!sales)+'.'))}
function totals(){const t=E.totals,box=$('total'),two=t.cost[1]&&t.gain[1],out=[];
if(t.cost[2])out.push(figure(t.cost,two?'S&P 500 companies that pay more overall':'Extra costs for S&P 500 companies',two?'cost':''));
if(t.gain[2])out.push(figure(t.gain,two?'S&P 500 companies that earn more overall':'Extra income for S&P 500 companies',two?'gain':''));
if(t.sales[2])out.push(figure(t.sales,'Sales at risk for S&P 500 companies','',true));
if(!out.length)out.push(h('div',null,h('p',{class:'big'},'No link found'),
h('p',{class:'m'},'Our data links no S&P 500 company to this event.')));
let s=E.meaning;if(t.cost[2])s+=' They are before companies raise prices, change suppliers or '+
'get refunds. Some costs count twice: at a supplier, and at the customer it passes them on to.';
if(t.sales[2])s+=' Lost sales are not lost profit, so do not add them to costs.';
if(E.no_dollars)s+=' '+E.no_dollars+' companies without accounts are not in the total.';
out.push(h('p',{class:'m'},s));box.replaceChildren(...out)}
function sectors(){const sales=$('measure').value==='sales',i=$('sector').value;
const rows=E.sectors.map(s=>({n:s[0],b:sales?[['cost',s[3],'at risk']]:
[['cost',s[1],'cost'],['gain',s[2],'gain']]})).map(s=>({...s,b:s.b.filter(x=>x[1][1])}))
.filter(s=>s.b.length);
const big=s=>Math.max(...s.b.map(x=>Math.abs(x[1][1]))),top=Math.max(...rows.map(big),0);
rows.sort((a,b)=>big(b)-big(a));$('bysector').hidden=!rows.length;
const gains=rows.some(s=>s.b.some(x=>x[0]==='gain')),costs=rows.some(s=>s.b.some(x=>
x[0]==='cost'));$('legend').hidden=!(gains&&costs);
$('sectors').replaceChildren(...rows.map(s=>{const b=h('button',{type:'button',
'aria-pressed':String(i===s.n),title:s.b.map(x=>x[2]+': '+span(x[1],usd,!sales)).join('. ')},
h('span',{class:'top'},h('span',null,s.n),h('span',{class:'num'},s.b.map(x=>usd(x[1][1],!sales)+
' '+x[2]).join(', '))),...s.b.map(x=>h('span',{class:'bar '+x[0],style:'display:block',
width:Math.abs(x[1][1])/top*100+'%'})));
b.addEventListener('click',()=>{const on=$('sector').value===s.n;$('sector').value=on?'':s.n;
sectors();list();if(!on)$('stocks').scrollIntoView()});return b}))}
function table(p){const s=!p.sales,cols=[['In dollars',p.u,usd],['% of revenue',p.rev,pct]];
if(s)cols.push(['% of operating income',p.inc,pct]);
return h('table',null,h('thead',null,h('tr',null,h('th',{scope:'col'},p.sales?'Sales at risk':
p.word==='cost'?'Cost':'Gain'),...cols.map(c=>h('th',{scope:'col'},c[0])))),h('tbody',null,
...['Low','Central','High'].map((n,i)=>h('tr',i===1?{class:'sum'}:null,h('th',{scope:'row'},n),
...cols.map(c=>h('td',null,c[1]?c[2](c[1][i],s):'Not known'))))))}
function open(r,box){const c=C[r[0]]||[r[0],'',null,'',2],p=part(r),out=[],ps=[];
const about=[c[1]];if(c[2])about.push('Revenue '+usd(c[2],false)+(c[3]?' in the year to '+c[3]:''));
out.push(h('p',{class:'m'},about.filter(Boolean).join('. ')+'.'));
if(p){out.push(table(p));
if(p.split){const f=p.u?usd:pct,[d,s,g]=p.split,line=(n,v)=>h('tr',null,h('th',{scope:'row'},n),
h('td',null,f(v)));out.push(h('h4',null,'What the central figure is made of'),h('table',null,
h('tbody',null,line(E.own,-d),line('Costs passed on by suppliers',-s),line('Gains',g),
h('tr',{class:'sum'},h('th',{scope:'row'},p.word==='cost'?'Total cost':'Total gain'),h('td',null,
(p.u?f(p.u[1]):f(p.rev[1])+' of revenue'))))));
if(p.inc&&p.inc[1]<=-100)ps.push('This cost is larger than its operating income for the year. '+
'It is a figure before the company responds.');
if(!p.inc)ps.push(c[4]===1?'It had an operating loss, so there is no % of operating income.':
'We have no usable operating income for it, so there is no % of operating income.')}
}else{ps.push('No link found. The figure is zero, or below $0.5 million and below 0.005% of '+
'revenue. This does not mean that the company is safe.')}
if(p)for(const n of r[2])ps.push(E.notes[n]);
if(ps.length)out.push(h('h4',null,'Notes'),...ps.map(x=>h('p',null,x)));
if(p){const e=E.evidence[r[1]];out.push(h('h4',null,'How well we know this'),
h('p',null,h('b',null,e[0]+'. '),e[1]))}
box.replaceChildren(...out)}
function item(r){const c=C[r[0]]||[r[0]],p=part(r),by=$('sort').value;
let main='No link found',left='',right='';
if(p){const s=!p.sales;main=p.u?usd(p.u[1],s)+' '+p.word:
p.word[0].toUpperCase()+p.word.slice(1)+', dollars not known';
right=by==='inc'?(p.inc?pct(p.inc[1],s)+' of op. income':'Op. income not known'):
pct(p.rev[1],s)+' of revenue';left=p.u?span(p.u,usd,s):span(p.rev,pct,s)}
const d=h('details',{class:'row','data-t':r[0]},h('summary',null,h('span',null,h('b',null,r[0]),
c[0]),h('span',{class:'num'},p?h('b',null,main):h('span',{class:'m'},main)),
p?h('span',{class:'m'},left):null,p?h('span',{class:'m num'},right):null));
d.addEventListener('toggle',()=>{if(d.open&&!d.children[1]){const b=h('div',{class:'in'});
open(r,b);d.append(b)}});return d}
function size(r){const p=part(r),by=$('sort').value;if(!p)return-2;
const x=by==='inc'?p.inc:by==='rev'?p.rev:p.u;return x?Math.abs(x[1]):-1}
function list(){const q=$('q').value.trim().toLowerCase(),s=$('sector').value;
const hit=E.rows.filter(r=>{const c=C[r[0]]||[r[0],''];
return(!s||c[1]===s)&&(!q||r[0].toLowerCase().startsWith(q)||c[0].toLowerCase().includes(q))})
.map(r=>[size(r),r]).sort((a,b)=>b[0]-a[0]||(a[1][0]<b[1][0]?-1:1)).map(x=>x[1]);
const zero=hit.filter(none).length;$('n').textContent='Showing '+hit.length+' of '+E.rows.length+
' stocks. '+(zero?'No link found for '+zero+' of them.':'');
$('list').replaceChildren(...(hit.length?hit.map(item):[h('p',{style:'padding:0 12px'},
'No stock matches. Try another name, or choose all sectors.')]))}
function how(){const li=x=>h('li',null,x);$('assume').replaceChildren(...E.assumptions.map(li));
$('assumeh').hidden=!E.assumptions.length;$('sourceh').hidden=!E.sources.length;
$('src').replaceChildren(...E.sources.map(s=>h('li',null,s[0]?h('a',{href:s[0],rel:'noreferrer'},
s[1]):h('b',null,s[1]),h('div',null,s[2]))));
$('wordsh').hidden=!E.words.length;$('words').replaceChildren(...E.words.map(w=>h('li',null,
h('b',null,w[0]+': '),w[1])))}
function draw(){const t=E.totals,both=(t.cost[2]||t.gain[2])&&t.sales[2];
$('measurebox').hidden=!both;$('measure').value=t.sales[2]&&!both?'sales':'profit';
$('title').textContent=E.title;$('status').textContent=E.status;
$('date').textContent='First public '+E.date+'. Checked '+E.checked+'.';
$('summary').textContent=E.summary;$('q').value='';$('sector').value='';$('sort').value='usd';
redraw();totals();how();$('event').hidden=false}
function redraw(){const o=$('sort').querySelector('[value=inc]');
o.hidden=o.disabled=$('measure').value==='sales';if(o.disabled&&$('sort').value==='inc')
$('sort').value='usd';sectors();list()}
async function load(jump){const id=location.hash.slice(1),e=D.events.find(x=>x.id===id)||
D.events[0],mine=++ticket;if(!e){$('state').textContent='No events yet.';return}
for(const a of $('events').querySelectorAll('a')){if(a.hash==='#'+e.id)
a.setAttribute('aria-current','true');else a.removeAttribute('aria-current')}
if(!wide.matches)$('pick').open=false;$('state').textContent='Loading the numbers.';
$('state').className='m';$('state').hidden=false;
try{const r=await fetch('data/'+encodeURIComponent(e.id)+'.json');
if(!r.ok)throw Error(r.status);const x=await r.json();if(mine!==ticket)return;E=x;draw();
$('state').hidden=true;if(jump){$('event').scrollIntoView();$('title').focus({preventScroll:true})}}
catch(x){if(mine!==ticket)return;$('event').hidden=true;$('state').className='warn';
$('state').textContent='The numbers for this event did not load. Reload the page to try again.'}}
picker();$('sector').append(...[...new Set(Object.values(C).map(c=>c[1]))].sort().map(s=>
h('option',{value:s},s)));
$('find').addEventListener('submit',e=>e.preventDefault());$('q').addEventListener('input',list);
$('sort').addEventListener('change',list);$('sector').addEventListener('change',()=>{sectors();
list()});$('measure').addEventListener('change',redraw);
const fit=()=>{$('pick').open=wide.matches};wide.addEventListener('change',fit);fit();
addEventListener('hashchange',()=>load(true));load(false)
"""

BODY = """
<header><h1>What events cost S&amp;P 500 companies</h1>
<p>Pick an event. See what it may cost or bring each company, in dollars.</p>
<p class="m">This is not a forecast of share prices, and it is not advice.</p></header>
<div id="grid"><nav aria-label="Events"><details id="pick" class="box" open>
<summary>Choose an event (@COUNT@)</summary><ul id="events"></ul></details></nav>
<main><p id="state" class="m" role="status">Loading the numbers.</p>
<noscript><p class="warn">This page needs JavaScript to show the numbers.</p></noscript>
<article id="event" hidden><h2 id="title" tabindex="-1"></h2>
<p><span id="status" class="tag"></span><span id="date" class="m"></span></p>
<p id="summary"></p><section id="total" class="box" aria-label="Total"></section>
<section id="bysector"><h3>By sector</h3>
<p class="m">Central figures. Tap a sector to see only its stocks.</p>
<p id="legend" class="m"><span class="key cost"></span>Cost &nbsp; <span class="key gain"></span>Gain
</p><div id="sectors" class="box"></div></section>
<section id="stocks"><h3>All stocks</h3><form id="find">
<label class="wide">Search<input id="q" type="search" autocomplete="off"
placeholder="Ticker or name"></label>
<label>Sector<select id="sector"><option value="">All sectors</option></select></label>
<label>Sort by<select id="sort"><option value="usd">Dollars</option>
<option value="rev">% of revenue</option><option value="inc">% of operating income</option>
</select></label>
<label id="measurebox" class="wide" hidden>Show<select id="measure">
<option value="profit">Costs and gains</option><option value="sales">Sales at risk</option></select>
</label></form><p id="n" class="m" role="status"></p>
<p class="m">Tap a stock to see how its figure is made up.</p>
<div id="list" class="box"></div></section>
<details id="how" class="box"><summary>How this is worked out</summary><div>
<h4>The method</h4><ul>
<li>We take the size of the event, such as a new duty and the goods it covers.</li>
<li>US statistics show what each industry buys, and how much of it is imported. That gives a cost
per dollar of sales.</li>
<li>We scale this to each company with the yearly figures in its filings.</li>
<li>We add the costs that suppliers may pass on.</li>
<li>For limits on sales abroad, we use the company's own sales figure for the country if it gives
one. If not, we use the industry average.</li></ul>
<h4>How close they are</h4><ul>
<li>We compared the August 2025 tariff figures with the yearly costs that 30 of these companies
reported. For 22 of them our figure was between half and double the reported one.</li>
<li>The largest misses were Howmet and Constellation Brands, where our figure was far too high.</li>
<li>The other events could not be checked this way.</li></ul>
<h4>What the numbers do not show</h4><ul>
<li>They are before companies raise prices, change suppliers or get refunds. The real cost can be
much lower.</li>
<li>Low, central and high are our assumptions. They are not margins of error, and the true figure
can lie outside.</li>
<li>Low assumes that suppliers pass on none of their cost, central half of it, high all of it.</li>
<li>What industries buy is from 2017. Trade figures are from 2024.</li>
<li>Most figures start from an industry average. Two companies in one industry can differ a lot.</li>
<li>US makers may gain when foreign rivals pay a duty. This gain is not counted.</li>
<li>Costs of factories abroad and changes in exchange rates are left out. Answers by other countries
are left out unless the event lists them.</li>
<li>Do not add events together. Some cover the same duties.</li></ul>
<div id="assumeh"><h4>Assumptions for this event</h4><ul id="assume"></ul></div>
<div id="wordsh"><h4>Words used</h4><ul id="words"></ul></div>
<div id="sourceh"><h4>Sources for this event</h4><ul id="src" class="src"></ul></div>
<h4>Data used for all events</h4><ul>
<li>US Bureau of Economic Analysis (BEA): what industries buy and import, 2017.</li>
<li>CEPII, BACI trade data, 2024. Etalab Open Licence 2.0. We grouped the products by industry.</li>
<li>US Census Bureau: list that links products to industries, 2022.</li>
<li>US Securities and Exchange Commission (SEC): company filings.</li></ul></div></details>
</article></main></div>
"""


def render(events: list[dict], companies: dict[str, list]) -> str:
    index = {"tiny": [TINY_USD_M, TINY_PCT], "companies": companies,
             "events": [{k: e[k] for k in ("id", "title", "status", "date")} for e in events]}
    data = json.dumps(index, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    digest = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    search = ("Estimated yearly cost, gain or sales at risk of trade and economic events for each "
              "S&P 500 company. Pick an event, then search, filter and sort all stocks, and tap one "
              "to see low, central and high figures. A plain phone-first table with sector bars. "
              "Not a forecast of share prices.")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="script-src 'sha256-{digest}'; \
object-src 'none'; base-uri 'none'; form-action 'none'">
<title>Event costs by stock</title>
<meta name="claude:search" content="{escape(search)}">
<style>{CSS}</style></head><body>{BODY.replace("@COUNT@", str(len(events)))}
<script type="application/json" id="d">{data}</script>
<script>{JS}</script></body></html>
"""


def save(path: Path, text: str) -> int:
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)
    return path.stat().st_size


def build(results: Path, out: Path, shocks: Path, members: Path, accounts: Path) -> list[dict]:
    """Write the page for every CSV in the results folder. Returns the events in page order."""
    companies = read_companies(members, accounts)
    events = []
    for path in sorted(results.glob("*.csv")):
        if not re.fullmatch(r"[A-Za-z0-9-]+", path.stem):
            raise ValueError(f"{path.name}: use only letters, digits and hyphens in the name")
        frame, about = read_results(path), shocks / f"{path.stem}.json"
        shock = json.loads(about.read_text()) if about.exists() else {}
        if not shock:
            print(f"warning: {path.stem} has no description in {shocks}", file=sys.stderr)
        if gap := set(companies) ^ set(frame["ticker"]):
            print(f"warning: {path.stem} and the member list differ in {len(gap)} tickers",
                  file=sys.stderr)
        events.append(event_data(frame, shock, companies, path.stem))
    events.sort(key=lambda e: e["first"], reverse=True)
    events.sort(key=lambda e: e["order"])
    folder = out / "data"
    folder.mkdir(parents=True, exist_ok=True)
    for event in events:
        save(folder / f"{event['id']}.json", dump(event))
    names = {event["id"] for event in events}
    for old in folder.glob("*.json"):  # only files that this command wrote for a dropped event
        if old.stem not in names and old.read_text()[:200].startswith(f'{{"id":"{old.stem}"'):
            old.unlink()
    save(out / "index.html", render(events, companies))
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shocks", type=Path, default=Path("shocks"))
    parser.add_argument("--members", type=Path, help="default: members.csv beside the results")
    parser.add_argument("--accounts", type=Path, help="default: accounts.csv beside the results")
    args = parser.parse_args()
    home = args.results.resolve().parent
    events = build(args.results, args.out, args.shocks, args.members or home / "members.csv",
                   args.accounts or home / "accounts.csv")
    for event in events:
        size = (args.out / "data" / f"{event['id']}.json").stat().st_size
        cost, gain, sales = (event["totals"][k][1] / 1000 for k in ("cost", "gain", "sales"))
        print(f"{event['id']}: {len(event['rows'])} stocks, {size / 1000:.0f} kB, cost "
              f"${cost:.1f}bn, gain ${gain:.1f}bn, sales at risk ${sales:.1f}bn")
    print(f"index.html: {(args.out / 'index.html').stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main()
