"""Write entries/gleiche_faelle.csv: the entries on the same case at the other court of Bern.

    python scripts/gleiche_faelle.py

The pairs come from vernetzte-vormoderne (links/gegenstuecke, rows with ``fall``), at a fixed
commit; they were proposed by a program and read by Claude Opus 5.6, nobody checked them.
Title and date come from the other edition itself, as it stands on its main branch:
vernetzte-vormoderne keeps an older state of the Turmbücher. The same script serves both
repositories (DHBern/turmbuecher-data and DHBern/chorgericht-data).
"""

from __future__ import annotations

import csv
import io
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = "https://raw.githubusercontent.com/"
COMMIT = "4e4e329"      # thodel/vernetzte-vormoderne


def fetch(path: str) -> str:
    with urllib.request.urlopen(RAW + path, timeout=120) as r:
        return r.read().decode("utf-8")


def entries(text: str) -> dict[str, dict]:
    return {e["id"]: e for e in map(json.loads, text.splitlines())}


def main() -> None:
    own = entries((ROOT / "entries" / "entries.jsonl").read_text(encoding="utf-8"))
    turm = next(iter(own)).startswith("B_IX_")
    other = "chorgericht-data" if turm else "turmbuecher-data"
    there = entries(fetch(f"DHBern/{other}/main/entries/entries.jsonl"))
    table = fetch(f"thodel/vernetzte-vormoderne/{COMMIT}/links/gegenstuecke/{'turm' if turm else 'chor'}.csv")
    rows = []
    for r in csv.DictReader(io.StringIO(table)):
        if "fall" not in r["belege"].split():
            continue
        a, b = r["stueck"], r["gegenstueck"]
        if a not in own or b not in there:
            print(f"  {a} ↔ {b}: no such entry any more, left out", file=sys.stderr)
            continue
        e = there[b]
        day, year = e.get("date") or e.get("datum") or "", str(e.get("year") or "")
        when = day if day.startswith(year) else year      # a misread day is dropped, the year is checked
        rows.append([a, b, when, e["title"],
                     f"https://dhbern.github.io/{other}/#/e/{b}/1"])
    with (ROOT / "entries" / "gleiche_faelle.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["eintrag", "gegenstueck", "datum", "titel", "url"])
        w.writerows(sorted(rows))
    print(f"{len(rows)} pairs, {len({r[0] for r in rows})} entries here, {len({r[1] for r in rows})} there")


if __name__ == "__main__":
    main()
