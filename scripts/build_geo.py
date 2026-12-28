"""Make the computed tables of data/geo from Natural Earth. Needed only when the sources change.

    uv run --with shapely --with scipy python scripts/build_geo.py RAW

RAW holds the files of nvkelso/natural-earth-vector (geojson/): ne_10m_admin_0_map_units,
ne_10m_admin_0_countries, ne_10m_geography_marine_polys, ne_10m_populated_places, ne_10m_ports,
ne_10m_admin_1_states_provinces. Also wri.csv (Global Power Plant Database), en_US.dic
(LibreOffice), first.csv (US first names) and surnames.csv (US Census). The
addresses are in docs/geography.md.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import Point, shape

from globalintel import places

RAW, OUT = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "data" / "geo"
EARTH = 6371.0
REACHES = (200, 500)
# Parts that Natural Earth shows alone, as it draws who holds a place and not who owns it.
PART_OF = {"Somaliland": "SO", "Northern Cyprus": "CY", "Cyprus No Mans Area": "CY",
           "Dhekelia Sovereign Base Area": "CY", "Akrotiri Sovereign Base Area": "CY",
           "US Naval Base Guantanamo Bay": "CU", "Korean Demilitarized Zone (south)": "KR",
           "Korean Demilitarized Zone (north)": "KP"}
DROP = {"Clipperton Island"}  # a reef near Mexico, which would make France its neighbour
UKRAINE = {"Crimea", "Sevastopol"}  # by UN resolution 68/262
SKIP_SEA = {"river", "lagoon", "fjord", "inlet", "reef", "sound"}
BAYS = {"Bay of Bengal", "Bay of Biscay", "Bay of Fundy", "Hudson Bay", "Baffin Bay",
        "Chesapeake Bay", "Bight of Benin", "Bight of Biafra"}
RENAME = {"Bab el Mandeb": None, "Taiwan Strait": None, "Straits of Florida": None,
          "Yucatan Channel": None, "Luzon Strait": None, "Korea Strait": None,
          "Strait of Malacca": None, "Strait of Singapore": None, "Bosporus": None,
          "Dardanelles": None, "Strait of Gibraltar": None, "Bo Hai": "Bohai Sea",
          "INDIAN OCEAN": "Indian Ocean", "SOUTHERN OCEAN": "Southern Ocean",
          "Golfo de California": "Gulf of California", "Golfo de Panamá": "Gulf of Panama",
          "Bahía de Campeche": "Gulf of Mexico", "Gulf of Honduras": "Caribbean Sea",
          "Sea of Crete": "Aegean Sea", "Inner Sea": "Seto Inland Sea",
          "Inner Seas": None, "Estrecho de Magellanes": "Strait of Magellan"}
CALLED = {"Persian Gulf": "Arabian Gulf", "Gulf of Mexico": "Gulf of America",
          "Sea of Japan": "East Sea", "South China Sea": "West Philippine Sea",
          "Caribbean Sea": "", "Mediterranean Sea": "Mediterranean", "Black Sea": "",
          "North Atlantic Ocean": "Atlantic|Atlantic Ocean|North Atlantic",
          "North Pacific Ocean": "Pacific Ocean|North Pacific", "Baltic Sea": "the Baltic Sea"}
SHORT = {"US": "United States", "GB": "United Kingdom", "CD": "DR Congo", "CG": "Congo Republic",
         "CZ": "Czechia", "FM": "Micronesia", "ST": "Sao Tome and Principe", "TR": "Turkey",
         "CI": "Ivory Coast", "SZ": "Eswatini", "VA": "Vatican City", "BS": "Bahamas",
         "GM": "Gambia", "PS": "Palestinian Territories", "TL": "Timor-Leste", "MO": "Macau",
         "HK": "Hong Kong", "CN": "China", "KR": "South Korea", "KP": "North Korea",
         "RS": "Serbia", "TZ": "Tanzania", "CV": "Cape Verde", "MF": "Saint Martin",
         "AX": "Aland Islands", "BQ": "Caribbean Netherlands", "CW": "Curacao"}
TOO_SMALL = [("IT", "VA"), ("BW", "ZM")]  # borders that the map cannot show
SPELT = {"Kiev": "Kyiv", "Kobenhavn": "Copenhagen", "Washington, D.C.": "Washington",
         "Nukualofa": "Nuku'alofa", "Agana": "Hagatna", "Guatemala": "Guatemala City"}
# Words of the dictionary that nearly always mean the city in a headline.
MOSTLY_CITY = frozenset(re.findall(r"\w+", """
Shanghai Manila Hamburg Cologne Phoenix Muscat Panama Chihuahua Wellington
Cayenne Astrakhan Madras Bologna Anchorage Mecca Oxford Bursa Curacao Liege Cairns Ganja
Balboa"""))
CAPITAL = {"IL": "Jerusalem", "BO": "La Paz", "ZA": "Pretoria", "CI": "Yamoussoukro",
           "NL": "Amsterdam", "LK": "Colombo", "CL": "Santiago", "BJ": "Porto-Novo",
           "NG": "Abuja", "TZ": "Dodoma", "PS": "Ramallah", "MM": "Naypyidaw"}


def load(name: str) -> list[dict]:
    with (RAW / f"{name}.geojson").open(encoding="utf-8") as f:
        return json.load(f)["features"]


def fold(text: str) -> str:
    text = text.replace("ø", "o").replace("Ø", "O").replace("ł", "l").replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).replace("’", "'")


def write(name: str, head: list[str], rows: list) -> None:
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(head)
        out.writerows(rows)
    print(name, len(rows), (OUT / name).stat().st_size)


def globe(lonlat: np.ndarray) -> np.ndarray:
    lon, lat = np.radians(lonlat[:, 0]), np.radians(lonlat[:, 1])
    return np.c_[np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]


def km(chord: np.ndarray | float) -> np.ndarray | float:
    return 2 * EARTH * np.arcsin(np.clip(np.asarray(chord) / 2, 0, 1))


def chord(length: float) -> float:
    return 2 * np.sin(length / EARTH / 2)


def outline(geometry) -> np.ndarray:
    return shapely.get_coordinates(shapely.segmentize(geometry, 0.05))


def inside(geometry) -> np.ndarray:
    """Points about evenly spread over an area. The third number is the weight of each."""
    west, south, east, north = geometry.bounds
    step = max(0.02, min(0.5, (geometry.area / 1500) ** 0.5))
    x, y = np.meshgrid(np.arange(west + step / 2, east, step),
                       np.arange(south + step / 2, north, step))
    x, y = x.ravel(), y.ravel()
    ok = shapely.contains_xy(geometry, x, y)
    if not ok.any():
        point = geometry.representative_point()
        x, y, ok = np.array([point.x]), np.array([point.y]), np.array([True])
    return np.c_[x[ok], y[ok], np.cos(np.radians(y[ok]))]


def countries() -> tuple[dict, dict]:
    shapes, facts = defaultdict(list), {}
    for f in load("ne_10m_admin_0_map_units"):
        p = f["properties"]
        code = PART_OF.get(p["GEOUNIT"], p["ISO_A2_EH"])
        code = "SY" if code == "XD" else code  # the zone of the UN on the Golan
        if code in (None, "-99") or len(code) != 2 or p["GEOUNIT"] in DROP:
            continue
        shapes[code].append(shape(f["geometry"]))
        if p["GEOUNIT"] not in PART_OF and p["ISO_A2_EH"] == code:
            facts.setdefault(code, p)
    for f in load("ne_10m_admin_0_countries"):  # the whole country has the better name and GDP
        p = f["properties"]
        code = p["ISO_A2_EH"]
        if code in facts and p["ADMIN"] not in PART_OF and p["GDP_MD"] >= 0 \
                and p["TYPE"] != "Lease" and facts[code].get("whole", -1) < p["GDP_MD"]:
            facts[code] = p | {"whole": p["GDP_MD"]}
    merged = {code: shapely.union_all([shapely.make_valid(s) for s in parts])
              for code, parts in shapes.items()}
    states = load("ne_10m_admin_1_states_provinces")
    crimea = shapely.union_all([shape(f["geometry"]) for f in states
                                if f["properties"]["name"] in UKRAINE])
    merged["RU"] = merged["RU"].difference(crimea.buffer(0.001))
    merged["UA"] = shapely.union_all([merged["UA"], crimea])
    return merged, facts


def main() -> None:
    land, facts = countries()
    codes = sorted(land)
    points = {c: outline(land[c]) for c in codes}
    trees = {c: cKDTree(globe(points[c])) for c in codes}
    print(len(codes), "countries")

    # -- distances and land borders
    pairs, borders = [], defaultdict(set)
    apart = {}
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            small, big = (a, b) if len(points[a]) < len(points[b]) else (b, a)
            gap = float(km(trees[big].query(trees[small].data)[0].min()))
            apart[a, b] = apart[b, a] = gap
            pairs.append((a, b, round(gap)))
            if gap < 1:
                shared = land[a].buffer(0.002).intersection(land[b].buffer(0.002))
                if shared.area > 0.004 * 0.008:  # a strip of at least about 1 km
                    borders[a].add(b)
                    borders[b].add(a)
    for a, b in TOO_SMALL:
        borders[a].add(b)
        borders[b].add(a)
    write("distances.csv", ["a", "b", "km"], pairs)

    # -- cities
    cities, capitals = [], {}
    for f in load("ne_10m_populated_places"):
        p = f["properties"]
        code = PART_OF.get(p["ADM0NAME"], p["ISO_A2"])
        if p["ADM0NAME"] == "Kosovo":
            code = "XK"
        if p["ADM1NAME"] in UKRAINE or p["NAMEASCII"] in ("Sevastopol", "Simferopol", "Kerch"):
            code = "UA"
        if code not in land:
            code = next((c for c in codes if land[c].distance(
                Point(p["LONGITUDE"], p["LATITUDE"])) < 0.05), None)
            if code is None:
                continue
        names = [p["NAMEASCII"] or p["NAME"], p["NAME_EN"]]
        names += re.split(r"[|,]", p["NAMEALT"] or "") + [p["NAMEPAR"]]
        cities.append((names, code, p["ADM1NAME"] or "", p["LATITUDE"], p["LONGITUDE"],
                       max(p["POP_MAX"], 0), p["FEATURECLA"]))
        rank = (names[0] == CAPITAL.get(code) or p["NAME_EN"] == CAPITAL.get(code),
                p["FEATURECLA"] == "Admin-0 capital",
                p["FEATURECLA"].startswith("Admin-0"), p["POP_MAX"])
        if rank > capitals.get(code, ((False,),))[0]:
            capitals[code] = rank, names[0], p["LATITUDE"], p["LONGITUDE"]
    people = defaultdict(list)
    for _, code, _, lat, lon, n, _ in cities:
        people[code].append((lon, lat, max(n, 1000)))

    # -- seas
    seas = defaultdict(list)
    kinds = {}
    for f in load("ne_10m_geography_marine_polys"):
        p = f["properties"]
        name, kind = p.get("name"), p["featurecla"]
        if not name or kind in SKIP_SEA or (kind == "bay" and name not in {
                *BAYS, "Bahía de Campeche"}):
            continue
        name = RENAME.get(name, name)
        if name:
            seas[fold(name)].append(shapely.make_valid(shape(f["geometry"])))
            kinds[fold(name)] = kind if kind in ("ocean", "strait") else "sea"
    seas = {n: shapely.union_all(s) for n, s in seas.items()}
    kinds["Strait of Magellan"] = kinds["English Channel"] = "strait"
    coast, sea_parts, sea_rows = defaultdict(list), [], []
    for name, area in sorted(seas.items()):
        grid = inside(area)
        ball = globe(grid[:, :2])
        middle = area.representative_point()
        at = []
        for c in codes:
            if area.distance(land[c]) > 0.05:  # about 5 km: the two maps do not meet exactly
                continue
            away = km(trees[c].query(ball)[0])
            shares = [round(float(grid[away <= r, 2].sum() / grid[:, 2].sum()), 3) for r in REACHES]
            coast[c].append(name)
            sea_parts.append((c, name, *shares))
            at.append(c)
        if at:
            sea_rows.append((name, kinds[name], round(middle.y, 2), round(middle.x, 2),
                             " ".join(at), CALLED.get(name, "")))
    write("seas.csv", ["name", "kind", "lat", "lon", "countries", "also_called"], sea_rows)
    write("sea_parts.csv", ["country", "sea", "part_200", "part_500"], sea_parts)

    # -- the part of the people of b that live near a
    parts = []
    for a in codes:
        for b in codes:
            if a == b or apart[a, b] > REACHES[-1]:
                continue
            spots = np.array(people.get(b) or [(*land[b].representative_point().coords[0], 1)])
            away = km(trees[a].query(globe(spots[:, :2]))[0])
            shares = [round(float(spots[away <= r, 2].sum() / spots[:, 2].sum()), 3)
                      for r in REACHES]
            parts.append((a, b, *shares))
    write("parts.csv", ["country", "other", "part_200", "part_500"], parts)

    # -- straits and canals
    rows = []
    with (OUT / "routes.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            spot = globe(np.array([[float(r["lon"]), float(r["lat"])]]))
            for c in codes:
                gap = float(km(trees[c].query(spot)[0][0]))
                if gap <= REACHES[-1]:
                    rows.append((r["name"], c, round(gap)))
    write("route_km.csv", ["route", "country", "km"], rows)

    # -- countries
    fips = {iso: old for old, iso in places.FROM_FIPS.items() if old != "WE"}
    with (RAW / "surnames.csv").open(encoding="utf-8") as f:
        surnames = [r["name"].title() for r in csv.DictReader(f) if int(r["rank"]) <= 3000]
    rows = []
    for c in codes:
        p = facts[c]
        name = SHORT.get(c) or fold(p.get("NAME_LONG") or p["GEOUNIT"])
        spot = land[c].representative_point()
        _, capital, lat, lon = capitals.get(c, (0, "", spot.y, spot.x))
        also = {fold(p[k]) for k in ("NAME_EN", "ADMIN", "FORMAL_EN", "NAME_LONG") if p.get(k)}
        old = fips.get(c) or p.get("FIPS_10") or ""
        rows.append((c, "XKX" if c == "XK" else p["ISO_A3_EH"], old.replace("-99", ""), name,
                     p["REGION_UN"], p["SUBREGION"], SPELT.get(capital, capital),
                     round(lat, 2), round(lon, 2),
                     max(p.get("GDP_MD") or 0, 0), " ".join(sorted(borders[c])),
                     "|".join(sorted(coast[c])), "|".join(sorted(also - {name}))))
    write("countries.csv", ["iso2", "iso3", "fips", "name", "region", "subregion", "capital",
                            "lat", "lon", "gdp_musd", "land_neighbours", "coasts", "also_called"],
          rows)

    # -- places
    words = set()
    for line in (RAW / "en_US.dic").open(encoding="utf-8", errors="replace"):
        word, _, flags = line.strip().partition("/")
        if word.islower():
            words.add(word)
            words |= {word + "s"} if "S" in flags else set()
            words |= {word + "ing", word.rstrip("e") + "ing"} if "G" in flags else set()
            words |= {word + "ed", word.rstrip("e") + "ed"} if "D" in flags else set()
    first = defaultdict(float)
    with (RAW / "first.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if int(r["year"]) >= 1940:
                first[r["name"]] += float(r["percent"])
    first = sorted(first, key=first.get, reverse=True)[:1200]
    named = {}

    def add(name, kind, code, area, lat, lon, size) -> None:
        name = re.sub(r"\s+", " ", fold(name or "").strip())
        if len(name) < 3 or not re.match(r"^[A-Z][A-Za-z' .-]+$", name) or name.isupper():
            return
        if len(name) == 3 and size < 300_000:
            return
        flag = "plant" if kind == "nuclear" else \
            "word" if name.lower() in words and name not in MOSTLY_CITY else \
            "person" if name in first or name in surnames else ""
        if kind == "province" and flag == "word":
            return  # Eastern, Central, Islands
        key = name, code, kind
        if key not in named or named[key][-2] < size:
            named[key] = (name, kind, code, fold(area), round(lat, 2), round(lon, 2), size, flag)

    for names, code, area, lat, lon, n, what in cities:
        if n < 20_000 and not what.startswith("Admin-0 capital"):
            continue
        for i, name in enumerate(dict.fromkeys(x for x in names if x)):
            if name not in names[:2] and fold(name).strip() == fold(area):
                continue  # "Ohio" is noted as another name of Columbus
            if i < 2 or n >= 500_000:  # other spellings only of large cities
                add(name, "city", code, area, lat, lon, n)
    count = defaultdict(int)
    states = load("ne_10m_admin_1_states_provinces")
    for f in states:
        count[f["properties"]["iso_a2"]] += 1
    for f in states:
        p = f["properties"]
        code = "UA" if p["name"] in UKRAINE else PART_OF.get(p["admin"], p["iso_a2"])
        if code not in land or not p["name"]:
            continue
        area = shape(f["geometry"]).area
        if count[p["iso_a2"]] > 60 and area < 0.5 or p["type_en"] in ("Parish", "Municipality"):
            continue  # hundreds of small communes, with names that mean something else elsewhere
        for name in dict.fromkeys((p["name"], p.get("name_en"), p.get("woe_name"))):
            name = re.sub(r"( Province| Governorate| Region| Oblast| Krai| Prefecture| County"
                          r"| District| State| Department|^Province of )$", "", fold(name or ""))
            add(name, "province", code, name, p["latitude"], p["longitude"], int(area * 1000))
    for f in load("ne_10m_ports"):
        x, y = f["geometry"]["coordinates"][:2]
        code = min(codes, key=lambda c: land[c].distance(Point(x, y)))
        if land[code].distance(Point(x, y)) < 0.5:
            add(f["properties"]["name"], "port", code, "", y, x, 0)
    code_of = {f[1]: f[0] for f in rows} | places.FROM_ISO3
    plants = defaultdict(float)
    with (RAW / "wri.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["primary_fuel"] == "Nuclear" and code_of.get(r["country"]) in land:
                name = re.sub(r"^(Kernkraft(werk)?|Cn|PSEG|TalenEnergy|Dae|Joseph M|Edwin I"
                              r"|James A|Donald C|H B|R E|V C) | (A|B|Gr|I|Ii)$|\(.*?\)|\b(Nuclear|Power|Plant|Station"
                              r"|NPP|Generating"
                              r"|Generation"
                              r"|Electric|Atomic|Unit)\b.*|[-\s]+\d+.*$", "", r["name"]).strip(" -")
                plants[name, code_of[r["country"]]] += float(r["capacity_mw"])
                add(name if not name.isupper() else name.title(), "nuclear", code_of[r["country"]],
                    "", float(r["latitude"]), float(r["longitude"]), 0)
    # A nuclear plant or port with the name of a city there tells nothing new.
    cities_of = {(n, c) for n, c, k in named if k == "city"}
    keep = [v for (n, c, k), v in named.items() if k not in ("port", "nuclear") or
            (n, c) not in cities_of]
    write("places.csv", ["name", "kind", "country", "area", "lat", "lon", "size", "flag"],
          sorted(keep, key=lambda r: (r[0], -r[6], r[2], r[1])))
    write("person_names.csv", ["name", "kind"], [(n, "first") for n in sorted(first)] +
          [(n, "last") for n in sorted(surnames)])

    # -- checks of the tables written by hand
    ports = []
    with (OUT / "sites.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            spot = Point(float(r["lon"]), float(r["lat"]))
            gap = float(km(trees[r["country"]].query(globe(np.array(spot.coords)))[0][0]))
            if not land[r["country"]].contains(spot) and gap > 60:
                print("CHECK", r["name"], r["country"], round(gap), "km from the country")
    harbours = [(v[0], v[2], v[4], v[5]) for v in named.values() if v[1] == "port"]
    ball = globe(np.array([(lon, lat) for *_, lat, lon in harbours]))
    for c in codes:
        away = km(trees[c].query(ball)[0])
        ports += [(c, *harbours[i][:2], round(float(away[i]))) for i in np.nonzero(
            away <= REACHES[-1])[0] if harbours[i][1] != c]
    write("ports_near.csv", ["country", "port", "port_country", "km"], ports)


if __name__ == "__main__":
    main()
