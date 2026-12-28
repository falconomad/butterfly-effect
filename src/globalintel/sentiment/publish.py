"""Writes the files that the page reads: HOME/out/. Also a second set with share prices, for the owner only.

Share prices may not be shown to others (docs/prices.md), so they are never in HOME/out/. They go to
HOME/private/, and only when a price table is given.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import FIGURES, RULES, TABLES, figures
from .db import utcnow
from .figures import Day, back, level
from .names import TWINS

PARTS = 24
HISTORY = 100       # days in a company's chart
ARTICLES = 25       # newest articles on a company's page
FEED = 14           # days in the feed
TOP = 8
FORM = 1            # of these files. The page refuses a form that it does not know


def tight(body: object) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def companies() -> dict[str, tuple[str, str, str]]:
    """ticker -> name, sector, CIK"""
    with (TABLES / "full_names.csv").open(encoding="utf-8", newline="") as f:
        return {r["ticker"]: (r["name"].removesuffix(" (The)"), r["sector"], r["cik"]) for r in csv.DictReader(f) if r["cik"]}


def articles(db: sqlite3.Connection, model: str, first: str) -> dict[str, list[dict]]:
    """Per company, newest first: one entry per text, with the number of its copies."""
    held: dict[tuple[str, int], dict] = {}
    for r in db.execute("""SELECT a.text_id, a.title, a.url, a.domain, a.language, a.published_at, m.ticker, m.sure, m.said,
            t.label, t.positive, t.negative, t.neutral
            FROM article a JOIN mention m ON m.article_id = a.id AND m.rules = ? AND m.use = 'about'
            JOIN tone t ON t.said_key = m.said_key AND t.model = ? WHERE a.day >= ? ORDER BY a.published_at, a.id""",
                        (RULES, model, first)):
        old = held.get((r["ticker"], r["text_id"]))
        if old:
            old["copies"] += 1
            continue
        held[r["ticker"], r["text_id"]] = {
            "title": r["title"], "url": r["url"], "site": figures.publisher(r["domain"]), "language": r["language"],
            "at": r["published_at"][:16], "label": r["label"], "score": round(r["positive"] - r["negative"], 2),
            "sure": round(max(r["positive"], r["negative"], r["neutral"]), 2), "firm_sure": r["sure"],
            "part": r["said"] if r["said"] != r["title"] else None, "copies": 1}
    out: dict[str, list[dict]] = defaultdict(list)
    for (ticker, _), body in held.items():
        out[ticker].append(body)
    for rows in out.values():
        rows.sort(key=lambda a: (a["at"], a["url"]), reverse=True)
    return out


ARTICLE = ("title", "url", "site", "language", "at", "label", "score", "sure", "firm_sure", "copies", "part")


def _labels(days: dict[str, Day], day: str, window: int) -> list[int]:
    count = Counter(t.label for n in range(window) for t in days.get(back(day, n), Day()).texts)
    return [count["positive"], count["neutral"], count["negative"]]


def market(cards: dict[str, dict], held: dict[str, dict[str, Day]], series: dict[str, dict[str, figures.Week]], day: str) -> dict:
    """All companies together. Each company counts once, however much is written about it."""
    def mean_at(d: str) -> tuple[float | None, int]:
        found = [w.score for s in series.values() if (w := s.get(d)) and w.window == figures.WEEK]
        return (round(sum(found) / len(found), 4), len(found)) if len(found) >= 30 else (None, len(found))

    line = [[d := back(day, n), *mean_at(d)] for n in reversed(range(HISTORY))]
    scored = [c["score"] for c in cards.values() if c["window"] == figures.WEEK]
    spread = math.sqrt(sum((s - sum(scored) / len(scored)) ** 2 for s in scored) / len(scored) / len(scored)) if len(scored) > 1 else None
    texts: dict[int, figures.Text] = {}
    for days in held.values():
        for n in range(figures.WEEK):
            for t in days.get(back(day, n), Day()).texts:
                texts[t.text_id] = t
    count = Counter(t.label for t in texts.values())
    return {"score": line[-1][1], "error": spread and round(spread, 4), "companies": line[-1][2], "line": line,
            "move_7": None if None in (line[-1][1], line[-8][1]) else round(line[-1][1] - line[-8][1], 4),
            "move_30": None if None in (line[-1][1], line[-31][1]) else round(line[-1][1] - line[-31][1], 4),
            "texts": len(texts), "articles": sum(t.copies for t in texts.values()),
            "publishers": len({t.publisher for t in texts.values()}),
            "labels": [count["positive"], count["neutral"], count["negative"]]}


def movers(cards: dict[str, dict]) -> dict[str, list[str]]:
    """Changes over 7 days that stand out from the error. "fast" is beyond twice the error."""
    clear = {t: c for t, c in cards.items() if c["speed"] is not None and c["week_texts"] >= 10 and abs(c["speed"]) >= 1}
    order = sorted(clear, key=lambda t: (-clear[t]["speed"], t))
    return {"better": [t for t in order if clear[t]["speed"] > 0][:TOP],
            "worse": [t for t in reversed(order) if clear[t]["speed"] < 0][:TOP],
            "fast": [t for t in sorted(clear, key=lambda t: (-abs(clear[t]["speed"]), t)) if abs(clear[t]["speed"]) >= figures.FAST][:TOP]}


def build(db: sqlite3.Connection, home: Path, model: str, *, now: datetime | None = None, prices: Path | None = None) -> dict:
    now = now or datetime.now(UTC)
    day = f"{now:%Y-%m-%d}"
    first = back(day, HISTORY + figures.MONTH + 90)
    held, read, firms = figures.load(db, model, first, day), figures.coverage(db), companies()
    news = articles(db, model, back(day, max(FEED, 90)))
    cards, series, parts = {}, {}, defaultdict(dict)
    left_out = defaultdict(Counter)
    for t, use, n in db.execute("SELECT m.ticker, m.use, count(*) FROM mention m JOIN article a ON a.id = m.article_id WHERE m.rules = ?"
                                " AND a.day > ? AND m.use != 'about' GROUP BY 1, 2", (RULES, back(day, figures.WEEK))):
        left_out[t][use] = n
    rows = []
    for number, (ticker, (name, sector, _)) in enumerate(sorted(firms.items())):
        own = TWINS.get(ticker, ticker)
        if own not in cards:
            known: dict[str, figures.Week] = {}
            cards[own] = figures.figures(held.get(own, {}), day, read, known)
            for n in range(HISTORY):
                d = back(day, n)
                known.setdefault(d, figures.week(held.get(own, {}), d, read))
            series[own] = known
        card, mine, days = cards[own], news.get(own, []), held.get(own, {})
        labels = _labels(days, day, card["window"] or figures.MONTH)
        rows.append([ticker, name, sector, number % PARTS, card["score"], card["score_error"], level(card["window_texts"]) if card["score"] is not None else "too few",
                     card["week_texts"], card["week_publishers"], card["move_7"], card["move_30"], card["speed"], mine[0]["at"] if mine else None, labels, card["window"], card["window_texts"]])
        count = [Counter(t.label for t in days.get(back(day, n), Day()).texts) for n in range(HISTORY)]
        week = [a for a in mine if a["at"][:10] > back(day, card["window"] or figures.MONTH)]
        parts[number % PARTS][ticker] = {
            **{k: card[k] for k in ("move_1", "move_7", "move_30", "move_90", "speed", "unsure")},
            "line": [[None if (w := series[own][back(day, n)]).score is None else round(w.score, 3), w.error and round(w.error, 3), w.window_texts,
                      count[n]["positive"], count[n]["neutral"], count[n]["negative"]] for n in reversed(range(HISTORY))],
            "sites": Counter(a["site"] for a in week).most_common(8), "languages": Counter(a["language"] for a in week).most_common(),
            "sure": round(sum(a["sure"] for a in week) / len(week), 2) if week else None,
            "left_out": dict(left_out[own].most_common()), "same_as": own if own != ticker else None,
            "articles": [[a[k] for k in ARTICLE] for a in mine[:ARTICLES]]}
    out = home / "out"
    new = home / "out.new"
    shutil.rmtree(new, ignore_errors=True)
    (new / "companies").mkdir(parents=True)
    (new / "feed").mkdir()
    for number, body in parts.items():
        (new / "companies" / f"{number}.json").write_text(tight(body), encoding="utf-8")
    feed: dict[str, list] = defaultdict(list)
    for ticker, found in news.items():
        for a in found:
            if a["at"][:10] > back(day, FEED):
                feed[a["at"][:10]].append([ticker, *(a[k] for k in ARTICLE)])
    for d, found in feed.items():
        found.sort(key=lambda a: (a[5], a[2], a[0]), reverse=True)
        (new / "feed" / f"{d}.json").write_text(tight(found), encoding="utf-8")
    newest = db.execute("SELECT max(name) FROM slot WHERE state = 'read'").fetchone()[0]
    overview = {
        "form": FORM, "at": utcnow(), "day": day, "first_day": back(day, HISTORY - 1), "model": model, "rules": RULES, "figures": FIGURES,
        "news_until": f"{newest[:4]}-{newest[4:6]}-{newest[6:8]}T{newest[8:10]}:{newest[10:12]}" if newest else None,
        "coverage": [[back(day, n), round(read.get(back(day, n), 0), 2)] for n in reversed(range(HISTORY))],
        "market": market(cards, held, series, day), "movers": movers(cards), "article": ARTICLE,
        "feed": {d: len(v) for d, v in sorted(feed.items(), reverse=True)}, "companies": rows}
    (new / "overview.json").write_text(tight(overview), encoding="utf-8")
    shutil.rmtree(out, ignore_errors=True)
    new.rename(out)
    if prices:
        private(home, prices, cards, series, day)
    return {"companies": len(rows), "with_score": sum(r[4] is not None for r in rows),
            "bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file())}


# ---------------------------------------------------------------- with share prices, for the owner only


def private_page(home: Path, page: Path, out: Path) -> dict:
    """A copy of the whole page with the price comparison in it. Only for the owner: never put it on a public site."""
    prices = home / "private" / "prices.json"
    if not prices.exists():
        raise SystemExit("There is no price comparison. Run: python -m globalintel.sentiment site --prices TABLE")
    shutil.copytree(page, out, dirs_exist_ok=True)
    shutil.rmtree(out / "sentiment", ignore_errors=True)
    shutil.copytree(home / "out", out / "sentiment")
    overview = json.loads((home / "out" / "overview.json").read_text(encoding="utf-8"))
    (out / "sentiment" / "overview.json").write_text(tight(overview | {"private": True}), encoding="utf-8")
    shutil.copy(prices, out / "sentiment" / "prices.json")
    return {"files": sum(p.is_file() for p in out.rglob("*"))}


def apart(card_day: figures.Week, before: figures.Week | None, share: float) -> str | None:
    """Wording and share price that went different ways over 30 days. share: against the middle company."""
    if card_day.score is None:
        return None
    if before and before.score is not None:
        move, noise = card_day.score - before.score, math.hypot(card_day.error, before.error)
        if move > 2 * noise and share < -.05:
            return "wording better, share weaker"
        if move < -2 * noise and share > .05:
            return "wording worse, share stronger"
    if card_day.score > 2 * card_day.error and share < -.10:
        return "worded well, share fell"
    if card_day.score < -2 * card_day.error and share > .10:
        return "worded badly, share rose"
    return None


def private(home: Path, prices: Path, cards: dict, series: dict[str, dict[str, figures.Week]], day: str) -> None:
    import pandas as pd
    table = pd.read_parquet(prices, columns=["date", "ticker", "adj_close"])
    table = table[table["date"] >= pd.Timestamp(back(day, HISTORY + 10))].pivot_table(index="date", columns="ticker", values="adj_close")
    last = table.index.max()
    month = table.loc[:last - timedelta(days=30)].iloc[-1]
    change = table.iloc[-1] / month - 1
    middle, end = change.median(), f"{last:%Y-%m-%d}"
    body = {"until": end, "dates": [f"{d:%Y-%m-%d}" for d in table.index], "companies": {}}
    for ticker in cards:
        if ticker not in table or not math.isfinite(change[ticker]):
            continue
        week = series[ticker].get(end)
        body["companies"][ticker] = {
            "line": [round(v, 2) if math.isfinite(v) else None for v in table[ticker].tolist()], "change_30": round(change[ticker], 4),
            "against_middle": round(change[ticker] - middle, 4),
            "apart": apart(week, series[ticker].get(back(end, 30)), change[ticker] - middle) if week else None}
    (home / "private").mkdir(exist_ok=True)
    (home / "private" / "prices.json").write_text(tight(body), encoding="utf-8")
