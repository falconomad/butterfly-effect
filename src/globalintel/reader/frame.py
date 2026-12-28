"""The form in which every part of the reader says what a headline tells. See docs/reader.md."""

from __future__ import annotations

from dataclasses import asdict, dataclass

KINDS = {
    "attack": "Force used by an armed side: strike, bombing, shelling, invasion, raid, assassination",
    "clash": "Fighting between two sides without a clear attacker, or a report on a war that goes on",
    "threat": "Threat of force, ultimatum, warning of an attack",
    "military_move": "Troops, ships, drills, weapons sent or sold. No force used",
    "truce": "Ceasefire, peace deal, withdrawal, release of prisoners",
    "unrest": "Protests, riots, coup, state of emergency, strike by workers",
    "sanction": "Sanctions, asset freeze, blacklist against a country, firm or person",
    "tariff": "Import duties and trade remedies",
    "export_control": "Limits or bans on exports of goods or technology",
    "trade_limit": "Import bans, investment limits, boycotts, other trade barriers",
    "trade_deal": "Trade agreement, market opening, large purchase between countries",
    "route_closed": "A strait, canal, port, border, airspace or pipeline closed or blocked",
    "supply": "Output or supply of a good or of energy: mine, field, refinery, crop, OPEC quota",
    "price": "A price, index or currency moves",
    "disaster": "Flood, storm, quake, heat, drought, wildfire",
    "outbreak": "Disease among people, animals or plants",
    "cyber": "Attack on computer systems",
    "accident": "Crash, collision, fire, explosion or outage without an attacker",
    "policy": "Law, rule, budget, court ruling or regulation that fits no kind above",
    "central_bank": "Interest rates and other steps of a central bank",
    "politics": "Election, appointment, resignation, domestic politics",
    "diplomacy": "Talks, visits, statements, condemnation, recognition, expulsion",
    "aid": "Relief, loans, evacuation, rescue",
    "other": "None of these, also company news, sport, culture and crime",
}

STATES = {
    "happened": "It was done, or is in force. Also when a side claims it and nothing disputes it",
    "ongoing": "It goes on now",
    "decided": "Formally decided, passed or signed. It takes effect later",
    "planned": "Intended, proposed, being talked about or weighed",
    "threatened": "Someone threatens to do it",
    "possible": "Could happen: fear, risk, forecast, question",
    "denied": "Denied, refused, rejected or blocked. It does not happen",
    "ended": "Something in force was lifted, stopped, reopened, reversed or resumed",
    "past": "About an old event: anniversary, history, review, trial, investigation",
}


@dataclass(frozen=True)
class Frame:
    """One thing that a headline tells. Countries are ISO codes with two letters, and EU."""

    kind: str
    state: str
    actor: tuple[str, ...] = ()   # the side that does it. Empty for nature and for unknown
    target: tuple[str, ...] = ()  # the side that it is done to, or the partner of a deal
    place: tuple[str, ...] = ()   # where it physically happens. Not where it is talked about
    goods: tuple[str, ...] = ()   # names of data/goods_words.csv
    site: str = ""                # port, refinery, oil_field, pipeline, power, ship, airport, factory, city
    route: str = ""               # hormuz, bab_el_mandeb, suez, panama, malacca, taiwan_strait, bosporus...
    firms: tuple[str, ...] = ()   # tickers of our companies that the headline names as involved
    dead: int | None = None
    rate: float | None = None     # a duty or an interest rate in percent
    confidence: float = 1.0       # how sure the reader is, from 0 to 1, checked against labels
    trigger: str = ""             # the words that carry it

    def to_dict(self) -> dict:
        return {k: list(v) if isinstance(v, tuple) else v
                for k, v in asdict(self).items() if v not in ((), "", None)}
