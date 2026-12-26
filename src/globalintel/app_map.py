"""Draws the small world map of the app from Natural Earth and saves it as app/world.json.

    python -m globalintel.app_map 110m.geojson 50m.geojson

Run it only when the map itself must change. Both files are in the public domain:
https://github.com/nvkelso/natural-earth-vector (geojson/ne_110m_admin_0_countries.geojson and
geojson/ne_50m_admin_0_countries.geojson). The first gives the outlines, the second the place of
every label, also for countries that are too small to be drawn.
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from pathlib import Path

OUT = Path(__file__).parent / "app" / "world.json"
WIDTH = 2000
A = (1.340264, -0.081106, 0.000893, 0.003796)  # Equal Earth projection, Savric and others 2018


def equal_earth(lon: float, lat: float) -> tuple[float, float]:
    t = math.asin(math.sqrt(3) / 2 * math.sin(math.radians(lat)))
    t2 = t * t
    t6 = t2**3
    x = (2 * math.sqrt(3) * math.radians(lon) * math.cos(t)
         / (3 * (9 * A[3] * t6 * t2 + 7 * A[2] * t6 + 3 * A[1] * t2 + A[0])))
    return x, t * (A[3] * t6 * t2 + A[2] * t6 + A[1] * t2 + A[0])


EDGE = equal_earth(180, 0)[0]
TOP, BOTTOM = equal_earth(0, 84)[1], equal_earth(0, -56)[1]


def place(lon: float, lat: float) -> tuple[float, float]:
    x, y = equal_earth(lon, max(-90, min(90, lat)))
    return (x + EDGE) / (2 * EDGE) * WIDTH, (TOP - y) / (2 * EDGE) * WIDTH


def simplify(points: list, keep: float) -> list:
    """Douglas and Peucker: leave out points that are closer than `keep` to the line."""
    if len(points) < 3:
        return points
    (x1, y1), (x2, y2) = points[0], points[-1]
    length = math.hypot(x2 - x1, y2 - y1)
    far, where = 0.0, 0
    for i, (x, y) in enumerate(points[1:-1], 1):
        gap = (abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length if length
               else math.hypot(x - x1, y - y1))
        if gap > far:
            far, where = gap, i
    if far <= keep:
        return [points[0], points[-1]]
    return simplify(points[:where + 1], keep)[:-1] + simplify(points[where:], keep)


def code(props: dict) -> str:
    found = props.get("ISO_A2_EH") or props.get("ISO_A2") or ""
    return found if len(found) == 2 and found.isalpha() else ""


def outline(geometry: dict) -> str:
    parts = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [
        geometry["coordinates"]]
    out = []
    for polygon in parts:
        ring = simplify([place(*p[:2]) for p in polygon[0]], 1.7)
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in itertools.pairwise(ring)))
        if len(ring) > 3 and area > 14:
            whole = [(round(x), round(y)) for x, y in ring[:-1]]
            steps = [f"{b[0] - a[0]} {b[1] - a[1]}" for a, b in itertools.pairwise(whole)]
            out.append(f"M{whole[0][0]} {whole[0][1]}l" + " ".join(steps).replace(" -", "-") + "z")
    return "".join(out)


def main() -> None:
    small, large = (json.loads(Path(p).read_text())["features"] for p in sys.argv[1:3])
    shapes = [[code(f["properties"]), outline(f["geometry"])] for f in small
              if f["properties"]["ADMIN"] != "Antarctica"]
    points = {code(f["properties"]): [round(v) for v in place(
        f["properties"]["LABEL_X"], f["properties"]["LABEL_Y"])] + [f["properties"]["NAME"]]
        for f in large if code(f["properties"])}
    body = {"source": "Natural Earth, 1:110m and 1:50m countries, naturalearthdata.com",
            "licence": "Public domain. No permission is needed. We simplified the outlines.",
            "width": WIDTH, "height": round(place(0, -56)[1]),
            "shapes": [s for s in shapes if s[1]], "points": points}
    OUT.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{OUT}: {OUT.stat().st_size / 1000:.0f} kB, {len(body['shapes'])} outlines")


if __name__ == "__main__":
    main()
