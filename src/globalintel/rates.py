"""The change of the US key interest rate over the last year, as one event with real figures.

    python -m globalintel.rates --data DATA      # writes DATA/rates/us-interest-rates.json

Source: the table of the Federal Reserve with every change of its target range since 2003. We compare
the level now with the level a year ago, because debt that comes due was mostly taken up at older
rates. If both are the same there is no event. What it means for a company: `interest_rate` in docs/impact.md.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

from .http import Client

PAGE = "https://www.federalreserve.gov/monetarypolicy/openmarket.htm"
NAME = "us-interest-rates"
YEAR = re.compile(r"<h4[^>]*>\s*((?:19|20)\d\d)\s*</h4>")
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.DOTALL)


def moves(page: str) -> list[tuple[date, float]]:
    """(day, middle of the new target range in percent), oldest first."""
    parts, out = YEAR.split(page), []
    for year, body in zip(parts[1::2], parts[2::2], strict=True):
        for row in ROW.findall(body):
            cells = [re.sub(r"<[^>]*>|&\w+;", " ", c).strip() for c in CELL.findall(row)]
            if len(cells) != 4:
                continue
            day = re.match(r"([A-Z][a-z]+ \d+)", cells[0])
            level = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", cells[3])]
            if day and 1 <= len(level) <= 2:
                out.append((datetime.strptime(f"{day[1]} {year}", "%B %d %Y").date(), sum(level) / len(level)))
    if len(out) < 10:
        raise ValueError("the table of the Federal Reserve was not understood")
    return sorted(out)


def event(steps: list[tuple[date, float]], today: date) -> dict | None:
    past = today.replace(year=today.year - 1, day=min(today.day, 28))
    before = [level for day, level in steps if day <= past][-1]
    later = [(day, level) for day, level in steps if past < day <= today]
    now = later[-1][1] if later else before
    if now == before:
        return None
    way, points = ("higher" if now > before else "lower"), abs(now - before)
    return {
        "id": NAME, "title": f"US interest rates {points:.2f} points {way} than a year ago",
        "summary": f"The Federal Reserve moved its key rate from {before:.2f}% to {now:.2f}% within a year (middle "
                   "of its range). New loans and floating loans follow it, and so does interest on cash.",
        "status": "in force", "first_public": later[0][0].isoformat(), "as_of": today.isoformat(),
        "sources": [{"url": PAGE, "what it shows": "Every change of the target range, with its day: " + ", ".join(
            f"{day.day} {day:%B %Y} to {level:.2f}%" for day, level in later) + " (middle of the range)."}],
        "assumptions": [
            "The whole change of the key rate reaches new and floating debt, and most of the cash.",
            "Loans with a fixed rate that run longer than a year stay as they are.",
            "Banks and lenders get no figure: we do not estimate their interest income.",
            "Weaker demand from households and other firms is not in the figure."],
        "channels": [{"type": "interest_rate", "change": round((now - before) / 100, 6)}]}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--data", type=Path, required=True)
    folder = ask.parse_args().data / "rates"
    found = event(moves(Client().get(PAGE).text), datetime.now(UTC).date())
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{NAME}.json"
    if found is None:
        path.unlink(missing_ok=True)
        print("The rate is the same as a year ago.")
        return
    new = path.with_suffix(".new")
    new.write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    new.replace(path)
    print(found["title"])


if __name__ == "__main__":
    main()
