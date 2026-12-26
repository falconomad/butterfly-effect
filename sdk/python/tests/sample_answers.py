"""Invented answers in the shape of v1. For tests only: no company and no figure is real."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx


def reply(body: Any, status: int = 200, **headers: str) -> httpx.Response:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return httpx.Response(status, stream=httpx.ByteStream(raw), headers={
        k.replace("_", "-"): v for k, v in headers.items()})


def refusal(status: int, code: str, *, retryable: bool = False, message: str = "No.",
            freshness: dict | None = None, **headers: str) -> httpx.Response:
    return reply({"error": {"code": code, "message": message, "retryable": retryable,
                            "details": [], "freshness": freshness},
                  "request_id": "from-the-server"}, status, **headers)


def age(hours: float = 1, state: str = "fresh", now: datetime | None = None) -> dict:
    made = (now or datetime.now(UTC)) - timedelta(hours=hours)
    return {"state": state, "as_of": made.isoformat(),
            "fresh_until": (made + timedelta(hours=36)).isoformat(), "max_age_hours": 36}


def meta(version: str = "v-1", gaps: list | None = None, **more: Any) -> dict:
    return {"api_version": "v1", "release_stage": "preview",
            "generated_at": datetime.now(UTC).isoformat(), "data_version": version,
            "model_version": "test", "freshness": age(), "complete": not gaps, "gaps": gaps or [],
            "notice": "Test data."} | more


def company(ticker: str = "TSTA") -> dict:
    return {"ticker": ticker, "name": f"{ticker} test company", "sector": "Industrials"}


def pages(items: list, start: int, size: int, version: str = "v-1") -> dict:
    end = start + size
    return {"data": items[start:end], "meta": meta(version),
            "page": {"total": len(items), "limit": size,
                     "next_cursor": str(end) if end < len(items) else None}}


def exposure(direction: str, usd: float | None, kind: str = "own_costs") -> dict:
    return {"type": kind, "relationship": "direct", "mechanism": "Test mechanism",
            "direction": direction, "magnitude": 40, "usd": usd, "pct_revenue": None,
            "evidence_ids": ["src_0123456789abcdef"]}


def impact(event_id: str, coverage: str = "estimated", exposures: list | None = None,
           confidence: str = "medium", ticker: str = "TSTA") -> dict:
    return {
        "event": {"event_id": event_id, "title": f"Test event {event_id}", "category": "tariff",
                  "status": "in_force", "in_effect": True},
        "company": company(ticker),
        "assessment": {"direction": "mixed", "positive_magnitude": 40, "negative_magnitude": 40,
                       "net_direction": "uncertain", "overall_magnitude": 40,
                       "confidence": confidence, "time_horizon": "medium_term",
                       "coverage": coverage},
        "figures": dict.fromkeys(("profit_effect_usd", "profit_effect_pct_revenue",
                                  "profit_effect_pct_operating_income", "sales_at_risk_usd",
                                  "sales_at_risk_pct_revenue")),
        "exposures": exposures or [], "evidence_basis": "Test basis", "mitigating_factors": [],
        "assumptions": [], "uncertainties": [], "last_assessed_at": None,
        "assessment_version": "a1"}


def aggregate(impacts: list, ticker: str = "TSTA", **about: Any) -> dict:
    return {"data": {"company": company(ticker), "events_assessed": len(impacts),
                     "events_by_direction": {}, "largest_positive": None, "largest_negative": None,
                     "largest_sales_at_risk": None, "total_usd": None, "why_no_total": "Overlap.",
                     "impacts": impacts}, "meta": meta(**about)}


def driver(event_id: str = "e1", up: float = 0, down: float = 1.5, kind: str = "measure") -> dict:
    def three(size: float) -> dict:
        return {"low": size / 2, "central": size, "high": size * 2}

    return {"event_id": event_id, "title": f"Test event {event_id}", "kind": kind,
            "direction": "positive" if up else "negative", "positive_pct_sales": three(up),
            "negative_pct_sales": three(down), "counted": 1.0,
            "path": [event_id, "country:QA", "company:TSTA"], "why": "Test reason",
            "basis": "Test basis", "confidence": "low",
            "evidence_ids": ["src_0123456789abcdef"]}


def scorecard(score: int | None = 23, ticker: str = "TSTA", drivers: list | None = None,
              card: dict | None = None, **about: Any) -> dict:
    known = score is not None
    return {"data": company(ticker) | {
        "score": score, "score_low": 10 if known else None, "score_high": 40 if known else None,
        "change": -4 if known else None, "better_than_pct": 5 if known else None,
        "confidence": "low" if known else "insufficient", "compared_with": "2026-01-01",
        "score_without_news": 30 if known else None,
        "positive": {"magnitude": 0, "pct_sales": 0},
        "negative": {"magnitude": 54, "pct_sales": 1.5}, "part_from_figures": 0.5,
        "drivers_total": 1, "drivers": [driver()] if drivers is None else drivers,
        "could_come_next": [{"event_id": "e5", "title": "Test plan", "kind": "measure",
                             "status": "Proposed", "score_if": 20, "why": "Not in force."}],
        "method": {"version": "1", "score": "s", "combination": "c", "news": "n",
                   "not_a_probability": "It is a size.", "limits": [], "documentation": "d"},
        } | (card or {}), "meta": meta(**about)}


def health(gaps: list | None = None) -> dict:
    return {"status": "degraded" if gaps else "ok", "release_stage": "preview",
            "data_version": "v-1", "model_version": "test", "parts": {"impacts": age()},
            "gaps": gaps or []}
