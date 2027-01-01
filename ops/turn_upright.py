"""Turns the local copies of the pages photographed sideways upright (column rot of readings/pages.tsv: 270).

    python ops/turn_upright.py            # _ingest/pages/<key>.jpg; the original goes to _ingest/pages_orig/

Line finder (ops/seg_kraken.py) and reader (scripts/read_opus.py) work on the upright image;
scripts/build_reading.py turns the line outlines back to the published image.
"""
import csv
import os
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
P, O = ROOT / "_ingest" / "pages", ROOT / "_ingest" / "pages_orig"
O.mkdir(exist_ok=True)
with (ROOT / "readings" / "pages.tsv").open(encoding="utf-8") as fh:
    for r in csv.DictReader(fh, delimiter="\t"):
        s, o = P / f"{r['key']}.jpg", O / f"{r['key']}.jpg"
        if r["rot"] != "270" or o.exists():
            continue
        t = s.with_suffix(".tmp")
        Image.open(s).transpose(Image.ROTATE_90).save(t, "JPEG", quality=93)
        os.rename(s, o)
        os.rename(t, s)
