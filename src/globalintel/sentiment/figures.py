"""Fixed arithmetic from readings to a company's figures. No model and no chance in here.

Words used below
  text       one story text. The same text on ten sites is one text
  voice      a publisher counts once per company and day, however many texts it prints
  score      the mean tone of the last 7 days, from -1 to 1. A company with too few texts in 7 days gets
             the last 28 days instead, and "window" says so. Each text weighs: how sure we are that it
             is about the firm, divided by the number of texts of that publisher on that day
  error      the standard error of the score. Few texts or texts that disagree make it large
  move_N     the score less the score of N days before, both over the same window. Over 28 days only
             the changes after 30 and 90 days, because shorter ones would compare the same news
  speed      move_7 divided by its own error: how unusual the change is for so few or many texts
Too few texts give None, never 0.
"""

from __future__ import annotations

import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import FIGURES, RULES
from .db import job, utcnow

WEEK, MONTH = 7, 28
LEAST = 5                        # texts in the window for a score
LEAST_COVERAGE = 0.5             # of the news files of the window, or there is no score
MOVES = (1, 7, 30, 90)
SPREAD, SPREAD_WEIGHT = 0.35, 3  # with few texts the variance is pulled to the usual one
FAST = 2.0                       # speed from which a change is called fast
LEVELS = ((60, "high"), (20, "medium"), (LEAST, "low"))
FILES_A_DAY = 192


@dataclass(frozen=True)
class Text:
    text_id: int
    day: str
    publisher: str
    negative: float
    neutral: float
    positive: float
    sure: float
    copies: int                  # articles with this text

    @property
    def score(self) -> float:
        return self.positive - self.negative

    @property
    def label(self) -> str:
        return max(("negative", "neutral", "positive"), key=lambda k: getattr(self, k))


@dataclass
class Day:
    texts: list[Text] = field(default_factory=list)
    unsure: int = 0

    @property
    def articles(self) -> int:
        return sum(t.copies for t in self.texts)

    def weights(self) -> list[tuple[float, float]]:
        """(weight, score) of each text. A publisher has one voice a day."""
        voices = Counter(t.publisher for t in self.texts)
        return [(t.sure / voices[t.publisher], t.score) for t in self.texts]


def publisher(domain: str) -> str:
    """The site without "www." and the like: "finance.yahoo.com" and "yahoo.com" are one."""
    parts = domain.lower().split(".")
    two = len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "gov", "ac", "or", "ne")
    return ".".join(parts[-3:] if two else parts[-2:])


def mean(pairs: list[tuple[float, float]]) -> float | None:
    total = sum(w for w, _ in pairs)
    return sum(w * s for w, s in pairs) / total if total else None


def error(pairs: list[tuple[float, float]]) -> float | None:
    middle, total = mean(pairs), sum(w for w, _ in pairs)
    if middle is None:
        return None
    real = total ** 2 / sum(w * w for w, _ in pairs)     # so many texts of equal weight
    spread = sum(w * (s - middle) ** 2 for w, s in pairs) / total
    pulled = (spread * real + SPREAD * SPREAD_WEIGHT) / (real + SPREAD_WEIGHT)
    return math.sqrt(pulled / real)


def level(texts: int) -> str:
    return next((name for least, name in LEVELS if texts >= least), "too few")


def back(day: str, days: int) -> str:
    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()


@dataclass(frozen=True)
class Week:
    texts: int
    publishers: int
    score: float | None
    error: float | None
    window: int | None = None    # days that the score covers
    window_texts: int = 0


def week(days: dict[str, Day], day: str, coverage: dict[str, float]) -> Week:
    counted = None
    for window in (WEEK, MONTH):
        span = [back(day, n) for n in range(window)]
        held = [days[d] for d in span if d in days]
        pairs = [p for d in held for p in d.weights()]
        if window == WEEK:
            counted = len(pairs), len({t.publisher for d in held for t in d.texts})
        if len(pairs) >= LEAST and sum(coverage.get(d, 0.0) for d in span) / window >= LEAST_COVERAGE:
            return Week(*counted, mean(pairs), error(pairs), window, len(pairs))
    return Week(*counted, None, None)


def figures(days: dict[str, Day], day: str, coverage: dict[str, float], known: dict[str, Week] | None = None) -> dict:
    """All figures of one company on one day."""
    known = {} if known is None else known

    def at(d: str) -> Week:
        if d not in known:
            known[d] = week(days, d, coverage)
        return known[d]

    this, own = at(day), days.get(day, Day())
    moves = {}
    for n in MOVES:
        before = at(back(day, n))
        fair = this.score is not None and before.window == this.window and (this.window == WEEK or n >= MONTH)
        moves[n] = this.score - before.score if fair else None
    before = at(back(day, WEEK))
    speed = None if moves[7] is None else moves[7] / math.hypot(this.error, before.error)
    labels = Counter(t.label for t in own.texts)

    def tidy(value: float | None) -> float | None:
        return None if value is None else round(value, 4)

    return {
        "positive": labels["positive"], "negative": labels["negative"], "neutral": labels["neutral"],
        "texts": len(own.texts), "articles": own.articles, "unsure": own.unsure,
        "average": tidy(sum(t.score for t in own.texts) / len(own.texts)) if own.texts else None,
        "weighted": tidy(mean(own.weights())),
        "week_texts": this.texts, "week_publishers": this.publishers,
        "score": tidy(this.score), "score_error": tidy(this.error), "window": this.window, "window_texts": this.window_texts,
        **{f"move_{n}": tidy(v) for n, v in moves.items()}, "speed": tidy(speed),
        "publishers": len({t.publisher for t in own.texts}), "coverage": round(coverage.get(day, 0.0), 3)}


# ---------------------------------------------------------------- from the database


def coverage(db: sqlite3.Connection) -> dict[str, float]:
    """Per day: the part of the news files that was read."""
    return {f"{d[:4]}-{d[4:6]}-{d[6:]}": n / FILES_A_DAY for d, n in db.execute(
        "SELECT substr(name, 1, 8), count(*) FROM slot WHERE state = 'read' GROUP BY 1")}


def load(db: sqlite3.Connection, model: str, first: str, last: str, rules: str = RULES) -> dict[str, dict[str, Day]]:
    """company -> day -> what was read. A text belongs to the day on which it first came out."""
    groups: dict[tuple[str, int], list[sqlite3.Row]] = defaultdict(list)
    out: dict[str, dict[str, Day]] = defaultdict(lambda: defaultdict(Day))
    unsure = set()
    for r in db.execute("""SELECT a.text_id, a.published_at, a.day, a.domain, m.ticker, m.use, m.sure,
            t.negative, t.neutral, t.positive
            FROM article a JOIN mention m ON m.article_id = a.id AND m.rules = ?1
            LEFT JOIN tone t ON t.said_key = m.said_key AND t.model = ?2
            WHERE a.day BETWEEN ?3 AND ?4 AND m.use IN ('about', 'unsure')""", (rules, model, back(first, 4), last)):
        if r["use"] == "unsure":
            if (r["ticker"], r["text_id"]) not in unsure and r["day"] >= first:
                unsure.add((r["ticker"], r["text_id"]))
                out[r["ticker"]][r["day"]].unsure += 1
        elif r["negative"] is not None:
            groups[r["ticker"], r["text_id"]].append(r)
    for (ticker, text_id), rows in groups.items():
        rows.sort(key=lambda r: (r["published_at"], r["domain"]))
        day = rows[0]["day"]
        if day < first:
            continue
        n = len(rows)
        out[ticker][day].texts.append(Text(
            text_id, day, publisher(rows[0]["domain"]), *(sum(r[k] for r in rows) / n for k in ("negative", "neutral", "positive")),
            sure=max(r["sure"] for r in rows), copies=n))
    for days in out.values():
        for held in days.values():
            held.texts.sort(key=lambda t: t.text_id)
    return out


COLUMNS = ("positive", "negative", "neutral", "texts", "articles", "unsure", "average", "weighted", "week_texts",
           "week_publishers", "score", "score_error", "window", "window_texts", "move_1", "move_7", "move_30", "move_90", "speed", "publishers", "coverage")


def snapshots(db: sqlite3.Connection, model: str, days: Iterable[str], companies: dict[str, str]) -> dict:
    """Stores finished days. Nothing is overwritten: a count that differs adds a revision."""
    days = sorted(days)
    if not days:
        return {"days": 0, "rows_new": 0}
    held, read = load(db, model, back(days[0], MOVES[-1] + MONTH), days[-1]), coverage(db)
    marks = ",".join("?" * (8 + len(COLUMNS)))
    with job(db, "snapshots") as count, db:
        for ticker, number in companies.items():
            mine, known = held.get(ticker, {}), {}
            for day in days:
                new = figures(mine, day, read, known)
                if not new["window_texts"] and not new["week_texts"] and not new["unsure"]:
                    continue      # nothing was read, so there is nothing to say
                count.seen += 1
                old = db.execute(f"SELECT revision, {', '.join(COLUMNS)} FROM snapshot WHERE ticker=? AND day=? AND model=?"
                                 " AND rules=? AND figures=? ORDER BY revision DESC LIMIT 1",
                                 (ticker, day, model, RULES, FIGURES)).fetchone()
                values = tuple(new[c] for c in COLUMNS)
                if old and tuple(old)[1:] == values:
                    continue
                db.execute(f"INSERT INTO snapshot (ticker, day, model, rules, figures, revision, made_at, company_id,"
                           f" {', '.join(COLUMNS)}) VALUES ({marks})",
                           (ticker, day, model, RULES, FIGURES, old["revision"] + 1 if old else 1, utcnow(), number, *values))
                count.added += 1
    return {"days": len(days), "rows_new": count.added}
