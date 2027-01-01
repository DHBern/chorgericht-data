"""The answers of Claude Opus 5.6 → the reading and the line geometry.

    python scripts/build_reading.py

_ingest/opus_raw.jsonl (scripts/read_opus.py) →
  readings/claude-opus-5-6.jsonl   {"key", "text"}: one line per written line, in reading order
  readings/lines/<volume>.jsonl    {"key", "size", "poly", "text", "gap"}: per line its outline (at most 12 points, in
                                   ten-thousandths of the image width), its text, and 1 where a wider space stands above it
  readings/pages.tsv               column text_lines (reads the column rot)
Only pages the model has answered. Two numbers joined by the model become one outline.
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo  # noqa: E402

READER = "claude-opus-5-6"
ROW = re.compile(r"^\s*\[?(\d+(?:\.\d+)?(?:\s*[+,]\s*\d+(?:\.\d+)?)*)\]?\s*\|\s?(.*)$")


def band(base: list, sp: float, H: int) -> list:
    """An outline from the baseline: the band of the line, at most six points along it."""
    step = max(1, (len(base) - 1) / 5)
    pts = [base[min(len(base) - 1, round(i * step))] for i in range(6)] if len(base) > 6 else base
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    return [[x, max(0, y - .75 * sp)] for x, y in pts] + [[x, min(H, y + .3 * sp)] for x, y in pts[::-1]]


def page(rec: dict, st: Counter) -> list[dict]:
    """Rows of the page: text, outline (pixels), baseline."""
    W, H = rec["size"]
    sp, L, out, used = rec["sp"], rec["lines"], [], set()
    raw = rec["raw"].strip()
    if re.fullmatch(r"\W*LEER\W*", raw):
        return []
    for ln in raw.splitlines():
        if not ln.strip() or ln.strip().startswith("```"):
            continue
        m = ROW.match(ln)
        if not m:
            st["row not understood"] += 1
            # a slip in the number ("194.: 1 | text"): the text counts, its place is unknown
            left, _, text = ln.rpartition("|")
            if left and len(left) < 40 and len(re.findall(r"[^\W\d]", text)) >= 8:
                out.append({"text": re.sub(r"\s+", " ", text).strip(), "poly": None, "base": None})
            continue
        ids, text = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()
        if not re.search(r"\w", text) or text == "LEER":
            st["row without words"] += 1
            continue
        nums = [float(x) for x in re.split(r"\s*[+,]\s*", ids)]
        if "," in ids and len(nums) == 4:
            x0, x1 = sorted((nums[0] / 1000 * W, nums[2] / 1000 * W))
            y0, y1 = sorted((nums[1] / 1000 * H, nums[3] / 1000 * H))
            if x1 - x0 < 5 or y1 - y0 < 5 or x1 > 1.02 * W or y1 > 1.02 * H:
                st["bad box"] += 1
                out.append({"text": text, "poly": None, "base": None})
                continue
            y0 = max(y0, y1 - 2.5 * sp)
            b = [[x0, y1 - .25 * (y1 - y0)], [x1, y1 - .25 * (y1 - y0)]]
            out.append({"text": text, "poly": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "base": b})
            st["box"] += 1
            continue
        ids = [int(n) for n in nums if 1 <= n <= len(L)]
        new = [n for n in ids if n not in used]
        if not ids or not new:
            st["number unknown" if not ids else "number twice"] += 1
            out.append({"text": text, "poly": None, "base": None})
            continue
        used.update(new)
        parts = sorted((L[n - 1]["base"] for n in new), key=lambda b: b[0][0])
        base = [p for b in parts for p in b]
        base = [p for i, p in enumerate(base) if i == 0 or p[0] > max(q[0] for q in base[:i])]
        out.append({"text": text, "poly": band(base, sp, H) if len(base) > 1 else None, "base": base})
    st["lines"] += len(out)
    return out


def main() -> None:
    with (ROOT / "readings" / "pages.tsv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    raw = {}
    for x in (ROOT / "_ingest" / "opus_raw.jsonl").open(encoding="utf-8"):
        r = json.loads(x)
        raw[r["key"]] = r
    st, vols, texts = Counter(), defaultdict(list), []
    for r in rows:
        rec = raw.get(r["key"])
        if not rec:
            st["page not read"] += 1
            r["text_lines"] = 0
            continue
        P = page(rec, st)
        st["pages"] += 1
        st["blank pages"] += not P
        r["text_lines"] = len(P)
        texts.append({"key": r["key"], "text": "\n".join(p["text"] for p in P)})
        if not P:
            continue
        W, H = rec["size"]
        # a page photographed sideways was turned upright for the reading (rot = clockwise degrees that make it upright);
        # the outlines go back to the image as it is published
        turned = r.get("rot") == "270"
        k = 1e4 / (H if turned else W)
        place = (lambda x, y: (H - y, x)) if turned else (lambda x, y: (x, y))
        gap = []
        for a, b in zip([None, *P], P):
            g = 0
            if a and a["base"] and b["base"] and a["base"][0][0] < b["base"][-1][0] and b["base"][0][0] < a["base"][-1][0]:
                x = max(a["base"][0][0], b["base"][0][0])
                g = int(geo.yat(b["base"], x) - geo.yat(a["base"], x) > 1.55 * rec["sp"])
            gap.append(g)
        vols[r["volume"]].append({"key": r["key"], "size": [H, W] if turned else [W, H],
                                  "poly": [[round(v * k) for p in (q["poly"] or []) for v in place(*p)] for q in P],
                                  "text": [q["text"] for q in P], "gap": gap})
    for f in (ROOT / "readings" / "lines").glob("*.jsonl"):
        f.unlink()
    for v, recs in vols.items():
        (ROOT / "readings" / "lines" / (re.sub(r"[^A-Za-z0-9]+", "_", v) + ".jsonl")).write_text(
            "".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in recs), encoding="utf-8")
    (ROOT / "readings" / f"{READER}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in texts), encoding="utf-8")
    with (ROOT / "readings" / "pages.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(dict(st))


if __name__ == "__main__":
    main()
