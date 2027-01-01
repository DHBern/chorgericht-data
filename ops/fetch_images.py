"""Page images of Transkribus collection 112481, through the signed links of a logged-in session.

Runs on tei inside the agentic_historian checkout (files.transkribus.eu refuses anonymous requests):

    cd ~/agentic_historian
    PYTHONPATH=./agentic_historian:$PWD .venv/bin/python3 <this file> OUT [--docs 746917,…] [--workers 8]

Writes OUT/pages/<key>.jpg (upright, longest side at most 4032 px) and OUT/thumbs/<key>.jpg (longest
side 160 px), both without metadata. The links expire on the full hour: they are read again per
document. Resumable. Posts nothing.
"""
import argparse
import io
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

from agentic_historian.ruemlang import transkribus_pages as tp
from ingest_transkribus import COL, slug

Image.MAX_IMAGE_PIXELS = None
SIDE, THUMB = 4032, 160


def save(im, dest, q):
    tmp = dest.with_suffix(".part")
    im.save(tmp, "JPEG", quality=q)
    tmp.replace(dest)


def one(job):
    key, p, out = job
    dest, th = out / "pages" / f"{key}.jpg", out / "thumbs" / f"{key}.jpg"
    if dest.exists() and dest.stat().st_size and th.exists():
        return "kept"
    err = ""
    for k in range(4):
        try:
            raw = urllib.request.urlopen(p["url"], timeout=120).read()
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            if im.size != (int(p["width"]), int(p["height"])):
                return f"SIZE {key} {im.size} {p['width']}x{p['height']}"
            im.info.clear()
            im.thumbnail((SIDE, SIDE), Image.LANCZOS)
            save(im, dest, 87)
            im.thumbnail((THUMB, THUMB))
            save(im, th, 80)
            return "fetched"
        except Exception as e:  # noqa: BLE001
            err = repr(e)[:100]
            if "403" in err:
                break
            time.sleep(2 * (k + 1))
    return f"FAIL {key} {err}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--docs", default="")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    for d in ("pages", "thumbs"):
        (a.out / d).mkdir(parents=True, exist_ok=True)
    ts = tp.TkSession().authenticate()
    docs = [d for d in ts.get_json(f"{tp.API}/collections/{COL}/list", "list") if not d["title"].startswith("TRAINING_")]
    want = {int(x) for x in a.docs.split(",") if x}
    docs = [d for d in docs if not want or d["docId"] in want]
    if want:
        docs.sort(key=lambda d: a.docs.index(str(d["docId"])))
    for d in docs:
        for attempt in range(4):        # links that expired on the full hour: read them again
            t = time.time()
            c = ts.get_json(f"{tp.API}/collections/{COL}/{d['docId']}/fulldoc", str(d["docId"]))
            jobs = [(f"{slug(d['title'])}_p{int(p['pageNr']):04d}", p, a.out) for p in c["pageList"]["pages"]]
            with ThreadPoolExecutor(a.workers) as ex:
                res = list(ex.map(one, jobs))
            bad = [r for r in res if r[:4] in ("SIZE", "FAIL")]
            print(f"{d['title']}: {len(jobs)} pages, {res.count('fetched')} fetched, {len(bad)} bad, {time.time() - t:.0f} s", *bad[:3], flush=True)
            if not any(r[:4] == "FAIL" for r in bad):
                break
            time.sleep(20)
        if len(bad) > 0.5 * len(jobs):
            sys.exit("most images of a document failed")
    print("done", flush=True)


if __name__ == "__main__":
    main()
