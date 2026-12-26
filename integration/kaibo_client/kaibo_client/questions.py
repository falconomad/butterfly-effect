"""The questions that kaibo has, each answered with the client. Plain values come back."""

from __future__ import annotations

from typing import Any

from butterfly_effect_client import Client


def latest_significant_events(api: Client, least: float = 0.5) -> list[dict[str, Any]]:
    """News above a significance, and measures that apply now and have figures."""
    # A measure has no significance score, so it needs its own request.
    news = api.list_events(type="news", min_economic_significance=least).data
    measures = api.list_events(type="assessed_measure", status="in_force", has_figures=True).data
    found = sorted([*news, *measures], key=lambda e: e.latest_development or "", reverse=True)
    return [{"event_id": e.event_id, "title": e.title, "type": str(e.type),
             "at": e.latest_development, "confidence": str(e.confidence)} for e in found]


def exposed_companies(api: Client, event_id: str) -> list[dict[str, Any]]:
    found = api.collect(api.list_event_companies, event_id)
    return [{"ticker": i.company.ticker, "direction": str(i.assessment.direction),
             "magnitude": i.assessment.overall_magnitude,
             "confidence": str(i.assessment.confidence)} for i in found]


def impact_of(api: Client, ticker: str) -> list[dict[str, Any]]:
    """Per event. There is no sum, because events overlap."""
    impacts = api.get_company_impact(ticker, include_unknown=True).data.impacts
    return [{"event_id": i.event.event_id, "direction": str(i.assessment.direction),
             "net": str(i.assessment.net_direction), "coverage": str(i.assessment.coverage),
             "profit_effect_usd": i.figures.profit_effect_usd
             and i.figures.profit_effect_usd.central} for i in impacts]


def score_of(api: Client, ticker: str) -> dict[str, Any]:
    """One size for everything current. 50 is neutral, None is unknown. Not a probability."""
    card = api.get_scorecard(ticker).data
    return {"score": card.score, "low": card.score_low, "high": card.score_high,
            "without_news": card.score_without_news, "change": card.change,
            "confidence": str(card.confidence),
            "drivers": [{"event_id": d.event_id, "kind": d.kind, "direction": str(d.direction),
                         "why": d.why} for d in card.drivers],
            "could_come_next": [{"event_id": c.event_id, "title": c.title, "status": c.status,
                                 "score_if": c.score_if} for c in card.could_come_next]}


def network_of(api: Client, ticker: str) -> list[dict[str, Any]]:
    """The lines of the network by name, with the events that use each line."""
    net = api.get_company_network(ticker).data
    names = {n.id: n.name for n in net.nodes}
    return [{"from": names[e.source], "to": names[e.target], "direction": str(e.direction),
             "event_ids": e.event_ids} for e in net.edges]


def lowest_scores(api: Client, most: int = 10) -> list[dict[str, Any]]:
    """The companies under the most pressure. Those without a score are left out."""
    return [{"ticker": c.ticker, "score": c.score, "confidence": str(c.confidence)}
            for c in api.list_scorecards(sort="lowest", min_score=0, limit=most).data]


def events_of_company(api: Client, ticker: str) -> list[str]:
    return [e.event_id for e in api.collect(api.list_company_events, ticker)]


def gains_and_losses(api: Client, ticker: str, event_id: str) -> dict[str, dict[str, float | None]]:
    """Both sides, never netted. None is unknown."""
    out: dict[str, dict[str, float | None]] = {"positive": {}, "negative": {}}
    for x in api.get_company_event_impact(ticker, event_id).data.exposures:
        out.setdefault(str(x.direction), {})[str(x.type)] = x.usd
    return out


def paths(api: Client, event_id: str, ticker: str, most: int = 20) -> list[list[str]]:
    """Ways through the graph from the event to the company, as names. At most `most`."""
    graph = api.get_event_graph(event_id).data
    names = {n.id: n.name for n in graph.nodes}
    after: dict[str, list[str]] = {}
    for e in graph.edges:
        after.setdefault(e.source, []).append(e.target)
    goal, out = f"company:{ticker}", []

    def walk(place: str, so_far: list[str]) -> None:
        if place == goal:
            out.append([names[p] for p in so_far])
            return
        for following in after.get(place, []):
            if following not in so_far and len(out) < most:
                walk(following, [*so_far, following])

    start = f"event:{graph.event.event_id}"
    walk(start, [start])
    return out


def change_since_last_version(api: Client, ticker: str, event_id: str) -> dict[str, Any] | None:
    """None if there is no earlier version to compare with."""
    versions = api.get_company_event_history(ticker, event_id).data.versions
    if len(versions) < 2:
        return None
    last = versions[-1]
    return {"from_version": last.version - 1, "to_version": last.version,
            "assessed_at": last.assessed_at, "change_usd": last.change_central_usd}


def evidence_for(api: Client, ticker: str, event_id: str) -> list[dict[str, Any]]:
    impact = api.get_company_event_impact(ticker, event_id).data
    ids = dict.fromkeys(e for x in impact.exposures for e in x.evidence_ids)
    found = [api.get_evidence(e).data for e in ids]
    return [{"id": e.evidence_id, "kind": e.kind, "publisher": e.publisher, "url": e.url,
             "quote": e.quote} for e in found]


def freshness(api: Client) -> dict[str, dict[str, Any]]:
    """Per part: its state after a check with our own clock."""
    return {name: {"as_of": f.as_of, "fresh_until": f.fresh_until, "problem": f.problem()}
            for name, f in api.get_health().parts.items()}


def low_confidence(api: Client, event_id: str) -> list[dict[str, Any]]:
    """Conclusions that rest on an average or on an assumption, with the reasons."""
    found = api.collect(api.list_event_companies, event_id, include_unknown=True)
    return [{"ticker": i.company.ticker, "confidence": str(i.assessment.confidence),
             "coverage": str(i.assessment.coverage), "why": i.uncertainties,
             "basis": i.evidence_basis}
            for i in found if i.assessment.confidence not in ("high", "medium")]
