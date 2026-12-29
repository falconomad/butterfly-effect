"""How fast is each part, and how much memory does it need?

    uv run python study/sentiment/speed.py --home HOME [--files model.onnx model_fp16.onnx] [--only-model] [--out FILE]

On a Mac: KAIBO_INTEL_TONE_PROVIDER=CoreMLExecutionProvider runs the same model on Apple's own chip parts.
Each model file is measured in a process of its own, so that the memory of one does not count for another.
The headlines are real ones from HOME/sentiment.db. The whole measurement takes about two minutes.
"""

import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from globalintel.sentiment import RULES, collect, db, figures, health, intake, publish
from globalintel.sentiment.names import LANGUAGES
from globalintel.sentiment.tone import FOLDER, ToneModel


def memory() -> int:
    """The most memory that this process ever used, in MB."""
    top = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(top / (1 << 20 if sys.platform == "darwin" else 1 << 10))


def texts(home: Path, most: int) -> list[str]:
    con = db.read_only(home)
    return [r[0] for r in con.execute("SELECT said FROM mention WHERE use='about' AND rules=? GROUP BY said_key ORDER BY said_key LIMIT ?",
                                      (RULES, most))]


def model(home: Path, folder: Path, file: str) -> dict:
    said, before, begun = texts(home, 1000), memory(), time.perf_counter()
    held = ToneModel(folder, file)
    out = {"load_seconds": round(time.perf_counter() - begun, 2)}
    held.read(said[:32])
    singles = []
    for t in said[:50]:
        begun = time.perf_counter()
        held.read([t])
        singles.append(1000 * (time.perf_counter() - begun))
    out["one_ms_median"], out["one_ms_slowest"] = round(statistics.median(singles), 1), round(max(singles), 1)
    for n in (100, 1000):
        begun = time.perf_counter()
        held.read(said[:n])
        out[f"seconds_for_{n}"] = round(time.perf_counter() - begun, 2)
    return out | {"headlines_a_second": round(1000 / out["seconds_for_1000"]), "file_mb": round((folder / file).stat().st_size / 1e6),
                  "memory_mb_before": before, "memory_mb_most": memory(), "runs_on": held.model.get_providers()[0]}


def day(home: Path) -> dict:
    """The work of one day without the download and the model: store, count, build the page's files."""
    out, con = {}, db.connect(home)
    last = con.execute("SELECT max(day) FROM article").fetchone()[0]
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        begun = time.perf_counter()
        name = f"{figures.back(last, 5).replace('-', '')}140000/"
        for stream in collect.STREAMS:
            collect.read_slot(name + stream)
        out["seconds_to_get_and_read_2_of_192_files"] = round(time.perf_counter() - begun, 2)
        code, files = {v: k for k, v in LANGUAGES.items()}, defaultdict(list)
        busy = con.execute("SELECT day FROM article GROUP BY day ORDER BY count(*) DESC LIMIT 1").fetchone()[0]
        for r in con.execute("SELECT * FROM article WHERE day=?", (busy,)):
            files[f"{datetime.fromisoformat(r['seen_at']):%Y%m%d%H%M%S}/english"].append(collect.Article(
                r["url"], r["domain"], r["title"], code[r["language"]], r["published_at"], r["seen_at"],
                json.loads(r["organisations"]), json.loads(r["sketch"])))
        fresh = db.connect(copy)
        begun = time.perf_counter()
        intake.take(fresh, [(n, part, "") for n, part in files.items()], backfilled=True)
        out["articles_on_the_busiest_day"] = sum(map(len, files.values()))
        out["seconds_to_store_a_day"] = round(time.perf_counter() - begun, 2)
        version = health.last_model(con)
        begun = time.perf_counter()
        publish.build(con, copy, version)
        out["seconds_to_build_the_page_files"] = round(time.perf_counter() - begun, 2)
        out["page_files_mb"] = round(sum(p.stat().st_size for p in (copy / "out").rglob("*.json")) / 1e6, 2)
    return out | {"database_mb": round((home / db.FILE).stat().st_size / 1e6), "memory_mb_most": memory()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--files", nargs="+", default=["model.onnx", "model_fp16.onnx", "model_int8.onnx"])
    parser.add_argument("--only-model", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--one", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        print(json.dumps(day(args.home) if args.one == "day" else model(args.home, args.folder, args.one)))
        return
    report = {"machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} processors", "models": {}}
    for part in [*args.files, *([] if args.only_model else ["day"])]:
        done = subprocess.run([sys.executable, __file__, "--home", args.home, "--folder", args.folder, "--one", part],
                              capture_output=True, text=True, check=True)
        found = json.loads(done.stdout.splitlines()[-1])
        if part == "day":
            report["a day without the model"] = found
        else:
            report["models"][part] = found
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
