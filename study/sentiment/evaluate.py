"""How good is the tone model on our own headlines, and is each reading given to the right company?

    uv run python study/sentiment/evaluate.py HEADLINES.jsonl [--files model.onnx model_int8.onnx] [--out FILE]

Each line: title, said (the words that the model reads), ticker, language, label (negative, neutral, positive
or "not about it"), mixed (1: good and bad news in one), half ("choose" or "test"). Nothing is taught here.
The limit for sureness is looked at on the half "choose" and reported on the half "test".
"""

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path

from globalintel.sentiment.tone import FOLDER, LABELS, ToneModel

TOPICS = {
    "earnings": r"earnings|\bQ[1-4]\b|quarter|results|Quartal|trimest|résultats|resultados|risultati|conti|receita",
    "rules and courts": r"antitrust|lawsuit|court|regulat|fine[ds]?\b|probe|settle|FTC|\bban|multa|sues?\b|consent|Klage|dwangsom|giudizio",
    "world politics": r"China|tariff|Iran|Taiwan|export|sanction|Singap|Congress|Senat|Lutnick|Drohn|dron",
    "share price": r"shares?\b|stocks?\b|Aktie|acciones|azioni|rall|plunge|Bourse|Borsa|Wall Street"}


def scores(pairs: list[tuple[str, str]]) -> dict:
    """pairs: (true, said)."""
    out, f1s = {"n": len(pairs)}, []
    if not pairs:
        return out
    out["accuracy"] = round(sum(a == b for a, b in pairs) / len(pairs), 3)
    for name in LABELS:
        hit = sum(a == b == name for a, b in pairs)
        said, true = sum(b == name for _, b in pairs), sum(a == name for a, _ in pairs)
        right, found = hit / said if said else None, hit / true if true else None
        f1 = 2 * hit / (said + true) if said + true else 0.0
        f1s.append(f1)
        out[name] = {"precision": right and round(right, 3), "recall": found and round(found, 3),
                     "f1": round(f1, 3), "n": true}
    return out | {"macro_f1": round(sum(f1s) / 3, 3)}


def calibration(rows: list[dict], parts: int = 5) -> tuple[list, float]:
    """In each band of sureness: how sure it was, and how often it was right. Then the mean gap."""
    out, gap = [], 0.0
    for n in range(parts):
        low, high = n / parts, (n + 1) / parts
        held = [r for r in rows if low < r["sure"] <= high]
        if held:
            sure, right = sum(r["sure"] for r in held) / len(held), sum(r["said_label"] == r["label"] for r in held) / len(held)
            out.append({"from": low, "to": high, "n": len(held), "sure": round(sure, 3), "right": round(right, 3)})
            gap += abs(sure - right) * len(held) / len(rows)
    return out, round(gap, 3)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("headlines", type=Path)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--files", nargs="+", default=["model.onnx"])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--wrong", action="store_true")
    args = parser.parse_args()
    lines = [json.loads(x) for x in args.headlines.read_text(encoding="utf-8").splitlines()]
    report = {"headlines": len(lines), "attribution": {
        "right": sum(r["label"] != "not about it" for r in lines), "of": len(lines),
        "by_language": {k: [sum(r["label"] != "not about it" for r in lines if r["language"] == k), n]
                        for k, n in Counter(r["language"] for r in lines).items()}}, "models": {}}
    good = [r for r in lines if r["label"] != "not about it"]
    for file in args.files:
        model = ToneModel(args.folder, file)
        begun = time.monotonic()
        for r, tone in zip(good, model.read([r["said"] for r in good]), strict=True):
            r |= {"said_label": tone.label, "sure": tone.sure, "score": tone.score}
        took = time.monotonic() - begun

        def pairs(rows: list[dict]) -> list[tuple[str, str]]:
            return [(r["label"], r["said_label"]) for r in rows]

        test = [r for r in good if r["half"] == "test"]
        bands, gap = calibration(good)
        report["models"][file] = {
            "all": scores(pairs(good)), "test half": scores(pairs(test)),
            "same as the first file": None, "headlines_a_second": round(len(good) / took, 1),
            "opposite": sum({a, b} == {"negative", "positive"} for a, b in pairs(good)),
            "language": {k: {x: v for x, v in scores(pairs([r for r in good if r["language"] == k])).items() if x in ("n", "accuracy", "macro_f1")}
                         for k in sorted({r["language"] for r in good})},
            "topic": {k: {x: v for x, v in scores(pairs([r for r in good if re.search(p, r["title"], re.IGNORECASE)])).items()
                          if x in ("n", "accuracy", "macro_f1")} for k, p in TOPICS.items()},
            "good and bad news in one": {x: v for x, v in scores(pairs([r for r in good if r["mixed"]])).items() if x in ("n", "accuracy")},
            "calibration": bands, "calibration_gap": gap,
            "limit of sureness": {half: {limit: [round(len(k) / len(h), 2), round(sum(r["label"] == r["said_label"] for r in k) / len(k), 3)]
                                         for limit in (0, .5, .6, .7, .8, .9) if (k := [r for r in h if r["sure"] >= limit])}
                                  for half in ("choose", "test") if (h := [r for r in good if r["half"] == half])}}
        first = report["models"][args.files[0]]
        first.setdefault("_labels", [r["said_label"] for r in good])
        report["models"][file]["same as the first file"] = round(
            sum(a == r["said_label"] for a, r in zip(first["_labels"], good, strict=True)) / len(good), 3)
        if args.wrong:
            for r in good:
                if r["label"] != r["said_label"]:
                    print(f"{r['label'][:3]}>{r['said_label'][:3]} {r['sure']:.2f} {r['ticker']} | {r['said'][:120]}")
    for held in report["models"].values():
        held.pop("_labels", None)
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
