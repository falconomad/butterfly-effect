"""The picture library of the page: finds freely licensed pictures on Wikimedia Commons and keeps small copies.

    python study/pictures/make.py find "Federal Reserve Eccles Building" ...   candidates, with a contact sheet
    python study/pictures/make.py build                                        reads picks.json, writes the library

A picture is taken only if Commons gives an author and one of the licences in FREE. It needs Pillow. This runs by
hand when the library grows. The half-hourly run only copies the finished files.
"""
import html
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "src/globalintel/network/pictures"
API = "https://commons.wikimedia.org/w/api.php?"
AGENT = {"User-Agent": "news-page-pictures/1.0 (small manual picture library)"}
FREE = re.compile(r"^(CC0|Public domain|CC BY(-SA)? [1-4]\.[05]( [a-z]{2})?)$", re.IGNORECASE)
RULES = ("words", "at", "cat", "only")
FIELDS = "url|size|mime|extmetadata"


def ask(url: str) -> bytes:
    """The address may be shared with others, so a refusal is normal: wait as long as the answer says, then a bit more."""
    for n in range(40):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                time.sleep(1)
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or n == 39:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 5) + 1 + n % 4)
    raise RuntimeError(url)


def api(**set_) -> dict:
    base = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": FIELDS, "iiurlwidth": "960"}
    for _ in range(12):
        got = json.loads(ask(API + urllib.parse.urlencode(base | set_)))
        if "error" not in got:
            return got
        print("   ", got["error"].get("code"), flush=True)
        time.sleep(8)
    return got


def plain(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def facts(page: dict) -> dict | None:
    info = page["imageinfo"][0]
    meta = {k: plain(str(v["value"])) for k, v in info["extmetadata"].items()}
    lic, by = meta.get("LicenseShortName", ""), meta.get("Artist", "")
    if not FREE.match(lic) or not by or info["mime"] not in ("image/jpeg", "image/png", "image/webp"):
        return None
    if info["width"] < 960 or info["width"] < info["height"]:
        return None
    return {"title": page["title"], "by": by[:90], "lic": lic, "lurl": meta.get("LicenseUrl", ""),
            "src": info["descriptionurl"], "thumb": (info.get("thumburl") or info["url"]).replace("//thumb.", "//upload."),
            "date": meta.get("DateTimeOriginal", "")[:40], "says": meta.get("ImageDescription", "")[:160]}


def find(words: list[str], rows: int = 5) -> None:
    sheet = Image.new("RGB", (rows * 300, 190 * len(words)), "white")
    draw = ImageDraw.Draw(sheet)
    for y, w in enumerate(words):
        try:
            got = api(generator="search", gsrsearch=f"{w} filetype:bitmap", gsrnamespace="6", gsrlimit="24",
                      iiurlwidth="330")
        except (OSError, KeyError, ValueError) as e:
            print(f"== {w}: {e}")
            continue
        pages = sorted(got.get("query", {}).get("pages", {}).values(), key=lambda p: p["index"])
        good = [f for f in map(facts, pages) if f][:rows]
        print(f"== {w}")
        for n, f in enumerate(good):
            print(f"  {n} {f['title']} | {f['lic']} | {f['by'][:40]} | {f['date'][:16]} | {f['says'][:70]}")
            try:
                pic = ImageOps.fit(Image.open(io.BytesIO(ask(f["thumb"]))).convert("RGB"), (290, 163))
                sheet.paste(pic, (n * 300, y * 190 + 18))
            except (OSError, KeyError, ValueError) as e:
                print("    no picture:", e)
        draw.text((4, y * 190 + 3), w, "black")
    sheet.save("/tmp/pictures.jpg", quality=80)


def build() -> None:
    picks, done = json.loads((HERE / "picks.json").read_text()), {}
    path = OUT / "list.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    have = {n for n, p in picks.items() if n in old and old[n]["title"] == p["file"] and (OUT / "l" / f"{n}.webp").exists()}
    need, known = sorted({p["file"] for n, p in picks.items() if n not in have}), {}
    for n in range(0, len(need), 50):
        for page in api(titles="|".join(need[n:n + 50]))["query"]["pages"].values():
            known[page["title"]] = facts(page) if "imageinfo" in page else None
    for name, p in picks.items():
        if name in have:
            f = old[name]
        else:
            f = known.get(p["file"])
            if not f:
                print(f"left out: {name}, no free licence or author, or too small")
                continue
            pic = ImageOps.exif_transpose(Image.open(io.BytesIO(ask(f["thumb"])))).convert("RGB")
            for folder, size, q in (("l", (960, 540), 74), ("s", (288, 192), 72)):
                (OUT / folder).mkdir(parents=True, exist_ok=True)
                ImageOps.fit(pic, size, Image.Resampling.LANCZOS, centering=(0.5, p.get("y", 0.5))).save(
                    OUT / folder / f"{name}.webp", quality=q, method=6)
            f = {"f": f"{name}.webp", **{k: f[k] for k in ("title", "by", "lic", "lurl", "src", "date")}}
        f = {k: v for k, v in f.items() if k not in RULES}
        rules = {k: p[k] for k in RULES if p.get(k)}
        done[name] = f | {"what": p["what"], "by": p.get("by", f["by"])} | rules
        path.write_text(json.dumps(done | {k: v for k, v in old.items() if k in picks and k not in done},
                                   ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        print(len(done), name, flush=True)
    for folder in ("l", "s"):
        for file in (OUT / folder).glob("*.webp"):
            if file.stem not in done:
                file.unlink()


if __name__ == "__main__":
    find(sys.argv[2:]) if sys.argv[1:2] == ["find"] else build()
