"""Finds S&P 500 companies in a headline. A wrong company is worse than a missed one.

A name in data/sentiment/names.csv has one of four kinds:
strong  the name alone is enough ("Nvidia")
weak    a money word in the headline or the firm among the page's organisations is needed ("Visa")
org     the firm must be among the page's organisations, or its ticker in the headline ("Ford")
brand   a product or unit of the firm, handled like weak ("Instagram")
`org_only_in` lists the languages where the name is also a common word or another firm, so that it
counts as org there: "Meta" is a goal in Spanish, "Merck" is another company in Germany.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from . import TABLES

LANGUAGES = {"eng": "en", "deu": "de", "fra": "fr", "spa": "es", "ita": "it", "por": "pt",
             "nld": "nl", "jpn": "ja"}    # what the sentiment model was taught
TWINS = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA"}  # second shares of one company

MONEY = re.compile(r"""\b(?:shares?|stocks?|shareholders?|investors?|earnings|profits?|revenues?|sales
 |dividends?|buybacks?|guidance|outlook|forecasts?|quarter(?:ly)?|Q[1-4]|results|analysts?|price\ targets?
 |upgrades?d?|downgrades?d?|valuation|market\ cap|merger|acqui\w+|takeover|bid|IPO|bonds?|debt|layoffs?
 |job\ cuts|CEO|CFO|EPS|deal|lawsuit|sues?|sued|antitrust|fined?|billions?|millions?|bn|NYSE|NASDAQ|Wall\ Street
 |Aktien?|Kursziel|Quartal\w*|Gewinn\w*|Umsatz\w*|Verlust\w*|Analysten?|Dividenden?|Börse|Anleger|Milliarden?
 |Millionen|Übernahme|Prognose
 |actions?|bourse|bénéfices?|chiffre\ d'affaires|trimestre\w*|résultats|dividendes?|milliards?|rachat|analystes?
 |acciones|bolsa|beneficios?|ganancias|ingresos|ventas|resultados|dividendos?|millones|analistas?|demanda|multa
 |azioni|borsa|utili|ricavi|trimestrale|risultati|dividendo|miliard[io]|milioni|analisti|acquisizione
 |ações|lucros?|receitas?|vendas|bilhões|bi|milhões|prejuízo|aquisição
 |aandel(?:en)?|beurs|winst|omzet|kwartaal\w*|miljard|miljoen|beleggers)\b|[$€£]\ ?\d|\d\ ?%|株|決算|利益|売上"""
                   .replace("\n", ""), re.IGNORECASE | re.VERBOSE)

# Names inside other names. They are taken out before the search.
NOT_THE_FIRM = re.compile(r"""\b(?:Big\ Apple|Apple\ (?:pies?|cider|trees?|orchards?|harvest|juice|sauce|crumble|cake|picking|growers?|farm\w*|crops?|butter|fritters?|crisp|season|Martin|y\ Moses|et\ Moses|Hospitality|Rush|Bottom|Valley|Blossom|Orchard|Pie|Cider|Tree|Hill|Creek|Festival|Crisp)|Fiona\ Apple
 |Pineapple|Adam's\ Apple|Tesla\ (?:coil|Museum|Tower|Band)|Nikola\ Tesla|Chevron\ (?:Park|Championship)|Amazon\ (?:rainforest|River|basin|jungle|forest|region|tribe\w*)
 |(?:selva|río|rio|rivière|floresta)\ \w*\ ?Amaz\w+|Citi\ (?:Field|Bike|Open)|Visa\ (?:Holders?|Applica\w+|Rules?|Fees?|Ban\w*|Program\w*|Approvals?|Restrictions?|Lottery|Bulletin|Interview\w*|Status|Bond|free|applica\w+|ban\w*|holders?|rules?|fees?|waiver|requirement\w*|program\w*|policy|scheme|bond\w*|curbs|restrictions?|sponsor\w*|fraud|scam)
 |(?:H-1B|H1B|EB-5|[Gg]olden|[Ss]tudent|[Tt]ourist|student|tourist|work|H-?1B|gold|travel|entry|Schengen|US|UK|digital\ nomad|transit|e-|family|immigrant)\ [Vv]isas?|(?:Paris|Nicky|Perez|Kathy)\ Hilton|(?:Chad|Rob)\ Lowe(?:'s)?|Berkshire\ (?:County|East|Museum|Mountain\w*|Eagle)|(?:West|Royal)\ Berkshire|Lilly\ Endowment|Merck\ KGaA
 |Allstate\ (?:Arena|Sugar\ Bowl)|Sugar\ Bowl|MSCI\ (?:World|Emerging|ACWI|EM|EAFE|index\w*|USA|China|India|Asia)|S&P\ Global\ (?:PMI|Market\ Intelligence)
 |Oracle\ (?:Park|Red\ Bull\w*|Arena|bones?|cards?)|Red\ Bull\ Racing|Target\ (?:Field|Center|price)|price\ target|Intel\ (?:agenc\w+|chief|committee|report|official\w*|leak\w*|sharing|briefing)
 |Nasdaq\ (?:Composite|100|index|futures|\d+)|Nasdaq-\w+|Dow\ Jones|Dow\ (?:futures|falls|rises)|Fox\ (?:News|Sports|Business|Weather|\d+)|Meta\ (?:Quest\ guide|description|analysis)|Delta\ (?:State|variant|County|del|force)|Niger\ Delta
 |Robinhood\ Airport|Hershey\ (?:Bears|Park|PA)|Coach\ [A-Z]\w+|[Hh]ead\ Coach|(?:on|bad|good|new|Israeli|US|U\.S\.)\ Intel\.|Everest\ Group\ (?:U\.S\.|PEAK|[Rr]eport)|PEAK\ Matrix|Kraft\ (?:Group|Paper)|Robert\ Kraft|Humana\ (?:Festival|Building)|Johnson\ &\ Johnson\ (?:Snack|Snacks)
 |Huntington\ (?:Beach|Park|Library|Disease|disease)|Citizens\ Bank\ Park|PNC\ (?:Park|Arena)|Wells\ Fargo\ (?:Center|Championship)|American\ Express\ Tournament|State\ Farm\ Arena|Capital\ One\ Arena
 |Moda\ Center|Ball\ (?:State|Arena)|Mercedes-Benz\ Stadium|Lowe's\ Motor\ Speedway|Slack\ (?:season|demand)|Gemini\ (?:horoscope|exchange|season|Trust)|Android\ \d+
 |Visa-(?:Politik|Pflicht|Regel\w*|Antr\w+|Bestimm\w+|Verfahren|Vergabe|Sperre\w*|free)|Visa,\ (?:[Ff]ees?|[Ee]ntry|[Pp]assport\w*)|(?:Visa|VISA)\ (?:american[ao]s?|de|para|Schengen|gratis|humanitaria|laboral|processing|appointment\w*|office\w*|denial\w*|overstay\w*|issu\w+|revo\w+|suspen\w+)
 |Coca-Cola\ (?:FEMSA|Europacific\ Partners|HBC|Hellenic|Bottl\w+|Içecek|Andina|Consolidated|Beverages|Amatil|Arena|Music|Park|Stage|Theatre|Roxy|Coliseum)|Les\ Schwab|Southern\ Co-op|Meta\ Critical|Alliant\ Energy\ Center|(?:Rupert|Rob|Chad|Nick|Derek)\ Lowe's|Eaton\ (?:County|Rapids|Centre|Center|Fire|Canyon)|(?:Doug|Ben|Conor|Bob)\ Casey's|(?:Christina|Adriana|Eugen)\ Block|(?:Xcel|Chase|Target|Amica|Paycom|Kia|Ford|Allstate|Honda|Footprint)\ (?:Energy\ )?(?:Center|Arena|Stadium|Field)|Dominion\ Energy\ (?:Center|Christmas\ Parade|Riverrock)|Ford\ (?:Foundation|Center|Theatre)|Tom\ Ford|Harrison\ Ford|(?:Doug|Rob|Gerald)\ Ford|Ford\ government)\b"""
                          .replace("\n", ""), re.VERBOSE)
TICKER = re.compile(r"(?:\((?:NYSE|NASDAQ|Nasdaq|NasdaqGS|NYSEARCA)\s?:\s?([A-Z.]{1,5})\)|(?:NYSE|NASDAQ):\s?([A-Z.]{1,5})\b"
                    r"|(?<!\w)\$([A-Z]{2,5})\b(?!\d)|\(([A-Z]{2,5})\)(?=\s+(?:Stock|Shares|Price|Earnings|Q\d)))")
SUFFIX = re.compile(r"\b(?:inc|incorporated|corp|corporation|company|companies|co|plc|ltd|limited|group|holdings?|the|cos|com"
                    r"|technologies|technology|platforms|international|energy)\b|[^a-z0-9& ]")


def plain(name: str) -> str:
    """A firm's name without its legal form: "nvidia corporation" and "Nvidia" are one."""
    return " ".join(SUFFIX.sub(" ", name.lower()).split())


@dataclass(frozen=True)
class Found:
    ticker: str
    name: str         # as written in the headline
    kind: str         # strong, weak, org, brand or ticker
    proof: str        # name, money, organisation or ticker: why we believe that it is this firm
    start: int
    end: int


class Names:
    def __init__(self, tables: Path = TABLES) -> None:
        with (tables / "names.csv").open(encoding="utf-8", newline="") as f:
            self.rows = list(csv.DictReader(f))
        self.known = {r["name"]: r for r in self.rows}
        self.tickers = {r["ticker"] for r in self.rows} | set(TWINS)

    @cached_property
    def pattern(self) -> re.Pattern[str]:
        parts = sorted(self.known, key=len, reverse=True)
        # "3.3M", "$3M" and "co-Nike" are no names. German joins words: "Nvidia-Aktie" is one.
        return re.compile(r"(?<![\w$€£.,&/@#-])(?:" + "|".join(map(re.escape, parts)) + r")(?![\w&+])")

    @cached_property
    def in_japanese(self) -> dict[str, str]:
        with (TABLES / "names_ja.csv").open(encoding="utf-8", newline="") as f:
            return {r["name"]: r["ticker"] for r in csv.DictReader(f)}

    @cached_property
    def firms(self) -> dict[str, set[str]]:
        """ticker -> its names without legal form. Short ones are left out: "ge" is in too much."""
        out: dict[str, set[str]] = {}
        for r in self.rows:
            if r["kind"] != "brand":
                out.setdefault(r["ticker"], set()).add(plain(r["name"]))
        with (TABLES / "full_names.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                out.setdefault(r["ticker"], set()).add(plain(r["name"]))
        return out

    def among(self, ticker: str, organisations: list[str]) -> bool:
        firms = self.firms.get(ticker, set())
        return any(plain(o) in firms for o in organisations)

    def ours(self, organisations: list[str]) -> list[str]:
        """Only the firms in our list. The rest is of no use later and takes much room."""
        known = self._all_firms
        return [o for o in organisations if plain(o) in known]

    @cached_property
    def _all_firms(self) -> set[str]:
        return set().union(*self.firms.values())

    def possible(self, title: str, language: str) -> bool:
        """A quick first look, used while reading the news files."""
        return bool(self.pattern.search(title) or TICKER.search(title)
                    or language == "jpn" and any(n in title for n in self.in_japanese))

    def find(self, title: str, language: str, organisations: list[str]) -> list[Found]:
        blank = NOT_THE_FIRM.sub(lambda m: " " * len(m[0]), title)
        found: dict[str, Found] = {}
        for m in TICKER.finditer(title):
            symbol = next(filter(None, m.groups()))
            symbol = TWINS.get(symbol, symbol)
            if symbol in self.tickers:
                found.setdefault(symbol, Found(symbol, m[0], "ticker", "ticker", *m.span()))
        # "PSA:" at the start is mostly no share, so the page must also name the firm.
        if ((m := re.match(r"([A-Z]{2,5}): ", title)) and m[1] in self.tickers
                and self.among(m[1], organisations)):
            found.setdefault(m[1], Found(m[1], m[1], "ticker", "organisation", 0, len(m[1])))
        money = bool(MONEY.search(title))
        for m in self.pattern.finditer(blank):
            row = self.known[m[0]]
            ticker, kind = row["ticker"], row["kind"]
            where = row["org_only_in"].split("|")
            if language in where or where == ["*"]:
                kind = "org"
            if ticker in found and found[ticker].kind in ("ticker", "strong"):
                proof = found[ticker].proof      # the ticker proves the name beside it
            elif kind == "strong":
                proof = "name"
            elif self.among(ticker, organisations):
                proof = "organisation"
            elif money and kind in ("weak", "brand"):
                proof = "money"
            else:
                continue
            old = found.get(ticker)
            if old is None or old.kind == "ticker" or old.start > m.start():
                found[ticker] = Found(ticker, m[0], kind, proof, *m.span())
        if language == "jpn":
            for name, ticker in self.in_japanese.items():
                if (at := title.find(name)) >= 0:
                    found.setdefault(ticker, Found(ticker, name, "strong", "name", at, at + len(name)))
        return sorted(found.values(), key=lambda f: f.start)
