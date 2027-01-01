"""The names of the entity recognition per entry → entries/namen.jsonl.

    python scripts/ner_entries.py

entities/claude-opus-5-6.jsonl marks names on pages; an entry is a run of lines of the same reading
(entries/entries.jsonl, ``spans``). A name belongs to the entry in which it begins.
Output: {"id", "per": [[form in the source, origin or null], …], "orte": [normalised form, …]}, each form
once. The origin is the place marked directly after the name with «von», «v.», «us», «de» between them and
nothing else («Hans Müller von Belp»), in its normalised form. scripts/places.py and scripts/register.py
read it next to the persons and places of the entries.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READER = "claude-opus-5-6"
FROM = re.compile(r"[\s,]*(?:von|vonn|vo\u0304|v\.?|vß|vs|us|uß|auß|aus|de|d')[\s¬]*", re.I)


def jsonl(p: str) -> list[dict]:
    return [json.loads(x) for x in (ROOT / p).open(encoding="utf-8")]


def form(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[¬=-]\s*\n\s*", "", text).replace("\n", " ")).strip(" .,;:")


def main() -> None:
    text = {r["key"]: r["text"] for r in jsonl(f"readings/{READER}.jsonl")}
    ents = {r["key"]: r["entities"] for r in jsonl(f"entities/{READER}.jsonl")}
    n = [0, 0, 0]
    with (ROOT / "entries" / "namen.jsonl").open("w", encoding="utf-8") as fh:
        for e in jsonl("entries/entries.jsonl"):
            per, orte = {}, {}
            for key, a, b in e["spans"]:
                es = ents.get(key) or []
                for i, x in enumerate(es):
                    if not a <= text[key].count("\n", 0, x["start"]) <= b:
                        continue
                    if x["type"] == "place":
                        orte[x.get("norm") or form(x["text"])] = 1
                    elif x["type"] == "per":
                        y = es[i + 1] if i + 1 < len(es) else None
                        near = y and y["type"] == "place" and FROM.fullmatch(text[key][x["end"]:y["start"]])
                        name = form(x["text"])
                        per[name] = per.get(name) or (y.get("norm") or form(y["text"]) if near else None)
            if per or orte:
                fh.write(json.dumps({"id": e["id"], "per": list(per.items()), "orte": list(orte)}, ensure_ascii=False) + "\n")
                n = [n[0] + 1, n[1] + len(per), n[2] + len(orte)]
    print(f"{n[0]} entries, {n[1]} person forms, {n[2]} place forms")


if __name__ == "__main__":
    main()
