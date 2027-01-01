"""Claude Opus 5.6 reads the pages from the image, line by line, through Claude Code (plan quota).

    python scripts/read_opus.py [--keys FILE] [--limit N] [-j 8] [--out readings/opus_raw.jsonl]

For every page: the image (_ingest/pages/<key>.jpg) and the lines kraken found on it
(_ingest/seg/<key>.json, scripts/geo.py joins and orders them). Opus sees the whole page with
numbered baselines and enlarged, overlapping details, and answers one row per written line with the
number of its line, or a box where the line finder missed a line. So every line of the text is tied
to its place on the image. The Transkribus text is not shown to the model: this is a new reading.

Output: one record per page {"key", "raw", "size", "lines": [{"base", "poly"}], "usd", "s", ...};
scripts/build_reading.py makes the reading and the line geometry of it. Resumable. A record is
written only when the answer came from claude-opus-5-6. Stops after 6 failures in a row
(exit 3: usage limit).
"""
import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo  # noqa: E402

MODEL = "claude-opus-5-6"
IMG, SEG = ROOT / "_ingest" / "pages", ROOT / "_ingest" / "seg"
# remarks of the model in its answer ("the row above is malformed, here is the full list"): such an answer is thrown away
REMARK = re.compile(r"(?i)\b(rows?|malformed|ignore|disregard|transcription:?|baselines?|boxes|sideways|rotated|remarks?|placeholder|thousandths|"
                    r"reading order|page number|details are)\b|^Hinweis:|Zeilen oben", re.M)
PROMPT = (ROOT / "prompts" / "chorgericht_page_v1.md").read_text(encoding="utf-8")


def font(s):
    return ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", max(12, int(s)))


def layout(key):
    """Lines in the pixels of the local image."""
    W, H, sp, L = geo.kraken(SEG / f"{key}.json")
    return W, H, sp, L


def tiles(key, W, H, sp, L, d):
    im = Image.open(IMG / f"{key}.jpg").convert("RGB")
    assert im.size == (W, H), f"image {im.size}, lines {W}x{H}"
    ov = im.copy()
    dr = ImageDraw.Draw(ov)
    f = font(max(sp * .6, W / 110))
    for i, l in enumerate(L, 1):
        dr.line([tuple(p) for p in l["base"]], fill=[(220, 0, 0), (0, 90, 220)][i % 2], width=max(2, W // 1100))
        x, y = l["base"][0]
        dr.text((max(0, x - f.size * 1.3), y - f.size), str(i), fill=(0, 130, 0), font=f)
    ov.thumbnail((1700, 1700))
    ov.save(d / "overview.jpg", quality=85)
    if len(L) >= 4:
        xs = [p[0] for l in L for p in l["base"]]
        ys = [p[1] for l in L for p in l["base"]]
        x0, x1 = max(0, min(xs) - sp * 1.2), min(W, max(xs) + sp * 1.2)
        y0, y1 = max(0, min(ys) - sp * 2), min(H, max(ys) + sp * 1.5)
    else:
        x0, y0, x1, y1 = 0, 0, W, H
    s = min(1.5, max(46 / sp, .3))
    TW, TH = 1700, 1250
    # an open book is cut at the gutter, so that no line is divided between two details
    gx = split(L, W)
    cols = [(x0, gx), (gx, x1)] if gx and x0 < gx < x1 else None
    if not cols:
        nx = max(1, math.ceil((x1 - x0) * s / TW))
        ox = (x1 - x0) / nx * .06 if nx > 1 else 0
        cols = [(x0 + (x1 - x0) * c / nx - ox, x0 + (x1 - x0) * (c + 1) / nx + ox) for c in range(nx)]
    else:
        s = min(s, TW / max(b - a for a, b in cols))
        cols = [(cols[0][0], gx + sp * .8), (gx - sp * .8, cols[1][1])]
    ny = max(1, math.ceil((y1 - y0) * s / TH))
    while len(cols) * ny > 12:
        s *= .9
        ny = max(1, math.ceil((y1 - y0) * s / TH))
    oy = sp * 1.6 if ny > 1 else 0
    names = []
    for c, (a0, a1) in enumerate(cols):
        a0, a1 = max(0, a0), min(W, a1)
        for r in range(ny):
            b0, b1 = max(0, y0 + (y1 - y0) * r / ny - oy), min(H, y0 + (y1 - y0) * (r + 1) / ny + oy)
            t = im.crop((int(a0), int(b0), int(a1), int(b1)))
            t = t.resize((max(1, round(t.width * s)), max(1, round(t.height * s))), Image.LANCZOS)
            g = 64
            q = Image.new("RGB", (t.width + g, t.height), "white")
            q.paste(t, (g, 0))
            dq = ImageDraw.Draw(q)
            for i, l in enumerate(L, 1):
                bx0, bx1 = l["base"][0][0], l["base"][-1][0]
                if bx1 < a0 + sp * .9 or bx0 > a1 - sp * .9:
                    continue
                y = (geo.yat(l["base"], max(a0, bx0)) - b0) * s
                if not 0 < y < t.height + 5:
                    continue
                if bx0 <= a0 + 90 / s:
                    dq.text((6, y - 26), str(i), fill=(0, 120, 0), font=font(24))
                else:
                    dq.text((g + (bx0 - a0) * s - 34, y - 26), str(i), fill=(0, 150, 0), font=font(20))
            n = f"detail_{'abcdefgh'[c]}{r + 1}.jpg"
            q.save(d / n, quality=88)
            names.append(n)
    return names, len(cols), ny, bool(gx)


def split(L, W):
    """x of the gutter of an open book, or None."""
    mid = [(l["base"][0][0], l["base"][-1][0]) for l in L]
    best = None
    for g in range(35, 66):
        x = W * g / 100
        c = sum(a + .01 * W < x < b - .01 * W for a, b in mid)
        left, right = sum(b <= x + .01 * W for a, b in mid), sum(a >= x - .01 * W for a, b in mid)
        if min(left, right) >= 1 and c <= .06 * len(L) and (best is None or (c, abs(g - 50)) < best[:2]):
            best = (c, abs(g - 50), x)
    if not best:
        return None
    # middle of the widest free strip around that x
    x = best[2]
    lo = max([b for a, b in mid if b <= x + .01 * W] or [x])
    hi = min([a for a, b in mid if a >= x - .01 * W] or [x])
    return (lo + hi) / 2 if hi > lo else x


def message(names, nc, ny, book, n):
    m = ("\n\n# The page\n\noverview.jpg shows the whole image; a line finder has drawn "
         f"{n} numbered baselines on it (green numbers at the start of each line). The enlarged details are "
         f"{', '.join(names)}: ")
    m += ("a = left page, b = right page" if book else f"{nc} column(s) from left to right, overlapping (a, b, …)")
    m += f", each in {ny} part(s) from top to bottom, overlapping by a line or two. In them the green numbers are the same line numbers. "
    m += ("All files are in the current directory. Open the overview and every detail with the Read tool (all in one go) "
          "and transcribe from the enlarged details. Write a line that appears in two details once.\n\n"
          "# The answer\n\nOne row per written line, in reading order, fields separated by ' | ', nothing else, no remarks:\n\n"
          "12 | text of the line with number 12\n"
          "7+8 | when the numbers 7 and 8 mark parts of one and the same written line: its whole text once\n"
          "x0,y0,x1,y1 | text of a written line that has no number; the box around it in thousandths of the width and height of overview.jpg\n\n"
          "A number without writing (stain, fold, finger, ribbon, single flourish, show-through) is left out. The line finder errs: "
          "a written line may have no number, a number may stand in the middle of a line, the numbering may not follow the reading order. "
          "The text decides. If there is no writing at all, answer only: LEER")
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", type=Path)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("-j", type=int, default=8)
    ap.add_argument("--effort", default="low")
    ap.add_argument("--out", type=Path, default=ROOT / "_ingest" / "opus_raw.jsonl")
    ap.add_argument("--keep", type=Path)
    a = ap.parse_args()
    with (ROOT / "readings" / "pages.tsv").open(encoding="utf-8") as fh:
        keys = [r["key"] for r in csv.DictReader(fh, delimiter="\t")]
    if a.keys:
        want = set(a.keys.read_text().split())
        keys = [k for k in keys if k in want]
    done = {json.loads(x)["key"] for x in a.out.open(encoding="utf-8")} if a.out.exists() else set()
    todo = [k for k in keys if k not in done and (IMG / f"{k}.jpg").exists() and (SEG / f"{k}.json").exists()]
    todo = todo[: a.limit or None]
    print(f"{len(done)} read, {len(todo)} to read now", flush=True)
    lock, st, t00 = threading.Lock(), {"row": 0, "ok": 0, "usd": 0.0, "limit": False}, time.time()

    def one(k):
        if st["row"] >= 6:
            return
        d = Path(tempfile.mkdtemp(prefix="cg-"))
        try:
            W, H, sp, L = layout(k)
            names, nc, ny, book = tiles(k, W, H, sp, L, d)
            if a.keep:
                shutil.copytree(d, a.keep / k, dirs_exist_ok=True)
            j, t0 = None, time.time()
            for _ in range(4):
                try:
                    r = subprocess.run(["claude", "-p", "--model", MODEL, "--effort", a.effort, "--allowedTools", "Read", "--tools", "Read",
                                        "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "", "--no-session-persistence",
                                        "--system-prompt", "You transcribe historical manuscript pages.", "--output-format", "json"],
                                       input=PROMPT + message(names, nc, ny, book, len(L)), capture_output=True, text=True, timeout=900, cwd=d)
                    j = json.loads(r.stdout)
                    if not j.get("is_error"):
                        bad = REMARK.search(j["result"])
                        if not bad:
                            break
                        print(k, "remark in the answer, asked again:", bad.group(), flush=True)
                        j = {"is_error": True, "result": "remark in the answer", "modelUsage": {}}
                except Exception as e:  # noqa: BLE001
                    print(k, "retry", type(e).__name__, flush=True)
            if not j or j.get("is_error") or set(j.get("modelUsage", {})) != {MODEL}:
                msg = str((j or {}).get("result"))
                with lock:
                    st["row"] += 1
                    st["limit"] |= any(w in msg.lower() for w in ("limit", "429"))
                print(k, "FAIL", list((j or {}).get("modelUsage", {})), msg[:160], flush=True)
                return
            rec = {"key": k, "raw": j["result"], "size": [W, H], "sp": round(sp, 1),
                   "lines": [{"base": l["base"], "poly": l["poly"]} for l in L], "details": len(names), "effort": a.effort,
                   "model": MODEL, "s": round(time.time() - t0), "usd": j.get("total_cost_usd"), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            with lock:
                st["row"] = 0
                st["ok"] += 1
                st["usd"] += rec["usd"] or 0
                with a.out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                if st["ok"] % 20 == 0 or len(todo) < 30:
                    print(f"{time.strftime('%H:%M')} {st['ok']}/{len(todo)} {k} {len(L)} lines, {len(names)} details, {len(j['result'])} chars, "
                          f"{rec['s']} s; {st['usd'] / st['ok']:.3f} USD/page, {(time.time() - t00) / st['ok']:.1f} s/page", flush=True)
        except Exception as e:  # noqa: BLE001
            print(k, "ERR", type(e).__name__, str(e)[:200], flush=True)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    with ThreadPoolExecutor(a.j) as ex:
        list(ex.map(one, todo))
    print(f"done: {st['ok']} read, {st['usd']:.2f} USD", flush=True)
    sys.exit(3 if st["limit"] else 1 if st["row"] >= 6 else 0)


if __name__ == "__main__":
    main()
