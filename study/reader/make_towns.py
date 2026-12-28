"""Makes data/reader/towns.csv: towns and provinces that are too small or too unclear for cities.csv.

    uv run --with geonamescache python study/reader/make_towns.py

The reader takes them only after "in", "near" and the like. A name that several countries share is
kept only if one of them has at least four fifths of its people. Towns: GeoNames, CC BY 4.0.
Provinces: Natural Earth, public domain (data/geo/places.csv).
"""

import csv
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import geonamescache

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from globalintel.reader.sentence import country_name

COMMON = set((ROOT / "data" / "reader" / "lower.txt").read_text(encoding="utf-8").split()) | {
    *["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"],
    *["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "christmas", "easter", "ramadan"]}
PROVINCE = 1_000_000   # the weight of a province, which has no number of people in our table


def plain(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def main() -> None:
    people: dict[str, Counter] = defaultdict(Counter)
    for city in geonamescache.GeonamesCache(min_city_population=5000).get_cities().values():
        for name in {city["name"], plain(city["name"])}:
            people[name][city["countrycode"]] += max(1000, city["population"])
    with (ROOT / "data" / "geo" / "places.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["kind"] == "province":
                for name in {row["name"], plain(row["name"])}:
                    people[name][row["country"]] += PROVINCE
    with (ROOT / "data" / "reader" / "cities.csv").open(encoding="utf-8") as file:
        known = {row["name"] for row in csv.DictReader(file)}
    rows = []
    for name, homes in people.items():
        code, most = homes.most_common(1)[0]
        if (len(name) > 3 and name[0].isupper() and name not in known
                and name.lower() not in COMMON and not country_name(name)
                and most >= 0.8 * homes.total()):
            rows.append((name, code))
    with (ROOT / "data" / "reader" / "towns.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerows([("name", "country"), *sorted(rows)])
    print(len(rows))


if __name__ == "__main__":
    main()
