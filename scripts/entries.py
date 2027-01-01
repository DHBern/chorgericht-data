"""Entries of the Chorgerichtsmanuale: where they begin, and what each one is about (Claude Opus 5.6).

    python scripts/entries.py segment      # → entries/segments.jsonl
    python scripts/entries.py describe     # → entries/extract.jsonl
    python scripts/entries.py build        # → entries/entries.jsonl, readings/units.tsv, regests/drafts.jsonl

``segment``  About eight consecutive pages per call, lines numbered. The model names the lines at which an
             entry (one matter before the court) begins and the date in force there; the date stands at the
             head of a session and holds for the entries that follow. Also the kind of page.
``describe`` About twelve consecutive entries per call: subject (taxonomy/delikte.json), parties, procedure,
             outcome, places, a short regest.
``build``    Checks the years against the volume, makes the title from the fields.

An answer counts only while the text it was given is unchanged (``sha``); each step asks only what is open.
Nothing here is checked by a person.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import claude  # noqa: E402

READER = "claude-opus-5-6"
ENT = ROOT / "entries"
TAX = json.loads((ROOT / "taxonomy" / "delikte.json").read_text(encoding="utf-8"))
OFF, PROC, SANC = ({d["id"]: d for d in TAX[k]} for k in ("delikte", "verfahren", "sanktionen"))
ROLLEN = ("klagend", "beklagt", "zeuge", "amtsperson", "andere")
PAGES, CHARS, PER_CALL, ECHARS = 8, 22000, 12, 20000
MAX_ENTRY = 9000

SEG_SYSTEM = """Du gliederst Berner Chorgerichtsmanuale (Protokolle des Oberchorgerichts in Bern, 16.–18. Jahrhundert, frühneuhochdeutsch, maschinell gelesen) in Einträge.

Ein Eintrag ist EINE Sache, wie das Manual sie hintereinander protokolliert: ein Urteil oder eine Verhandlung zwischen Parteien, eine Vorladung (Citation), ein Schreiben an einen Amtmann oder ein Chorgericht, eine Verfügung zu einer Person. Ein neuer Eintrag beginnt, wo eine andere Sache anfängt, meist mit einem Absatz: «Ein Citatz …», «An den Vogt von …», «Zwüschen N. und N. …», «N. N. von X …», oft nach einer Datumszeile. Steht über mehreren Sachen eine Datumszeile, gehört sie zur ersten Sache, die folgt. Gehört zur Sache eine Randnotiz oder ein vorangestelltes Stichwort, beginnt der Eintrag dort.

KEIN neuer Eintrag: Klage, Antwort, Zeugenaussagen und Entscheid derselben Sache («Ist erkhennt …», «Dargegen …», «Uff söllichs …»), Seitenzahlen, Namen der anwesenden Richter («Praesentes …»: gehören zur folgenden Sache), Kustoden, Nachträge zur selben Sache.

Die Seiten folgen im Band aufeinander. Sachen laufen oft über das Seitenende: dann beginnt auf der neuen Seite nichts.

Antworte mit einer Zeile je Eintrag, Felder durch Tabulator getrennt, ohne weiteren Text:
E	Seitennummer	Zeilennummer, an der der Eintrag beginnt	Datum der Sitzung oder des Eintrags als JJJJ-MM-TT, soweit bekannt (JJJJ-MM oder JJJJ, wenn mehr nicht dasteht; das zuletzt genannte Datum gilt weiter; ein Jahr, das auf der Seite nicht steht, vom Früheren übernehmen, auch über den Jahreswechsel richtig; - wenn ganz unbekannt)
Dazu für jede Seite, die kein gewöhnliches Protokoll ist, eine Zeile:
S	Seitennummer	register | titel | leer | anderes"""

EXT_SYSTEM = """Du erschliesst Einträge aus den Berner Chorgerichtsmanualen (Protokolle des Oberchorgerichts in Bern, 16.–18. Jahrhundert, frühneuhochdeutsch). Das Oberchorgericht urteilte über Eheversprechen, Ehestreit, Scheidung, Vaterschaft, Unzucht und Lebenswandel und beriet Amtleute und lokale Chorgerichte. Der Text ist maschinell gelesen und kann einzelne Lesefehler enthalten; erfinde nichts. Was nicht dasteht, bleibt leer (null oder []).

Die Einträge folgen im Band aufeinander. Verweist ein Eintrag zurück («obgemelter», «die obgenannten») und ist die Person im vorangehenden Eintrag eindeutig, nenne sie mit dem Namen von dort. «m. h.» = meine Herren (das Gericht oder der Rat).

Antworte mit genau einer Zeile JSON je Eintrag, in der Reihenfolge der Einträge, ohne weiteren Text:
{"nr": Nummer des Eintrags,
 "art": "protokoll" | "citation" | "schreiben" | "register" | "anderes",
 "personen": [[Name in lesbarer, quellennaher Schreibung im Nominativ, Rolle: "klagend" | "beklagt" | "zeuge" | "amtsperson" | "andere", Herkunfts- oder Wohnort in heutiger Schreibung oder null, "m" | "w" | "u", Beruf, Amt oder Stand oder null], …] (namentlich genannte Menschen, jeder einmal; "klagend" und "beklagt" sind die Parteien der Sache: wer klagt oder etwas begehrt und wer sich verantworten muss, vorgeladen, ermahnt oder bestraft wird; Verstorbene, Verwandte, Kinder: "andere"; bei einem Register leer),
 "gegenstand": [Kennungen aus GEGENSTÄNDE, höchstens 3, der wichtigste zuerst],
 "wort": die bezeichnendste Wendung zum Gegenstand als wörtliches Zitat, höchstens 10 Wörter, oder null,
 "verfahren": [Kennungen aus VERFAHREN],
 "ausgang": [Kennungen aus AUSGANG; nur, was in diesem Eintrag entschieden wird, keine Drohungen; "unbekannt", wenn nichts entschieden wird],
 "orte": [weitere genannte Orte in heutiger Schreibung, wo sicher erkennbar, sonst wie in der Quelle; ohne die Herkunftsorte der Personen],
 "regest": ein bis drei knappe Sätze in heutigem Deutsch (Schweizer Rechtschreibung, ss statt ß): wer, worum es geht, was das Gericht verfügt. Namen wie in "personen". Unsicheres als unsicher kennzeichnen. Kein Kommentar zur Textqualität.}

GEGENSTÄNDE:
%s

VERFAHREN:
%s

AUSGANG:
%s""" % ("\n".join(f"- {d['id']}: {d['label']} ({d['hinweis']})" for d in TAX["delikte"]),
         "\n".join(f"- {d['id']}: {d['label']}" for d in TAX["verfahren"]),
         "\n".join(f"- {d['id']}: {d['label']}" + (f" ({d['hinweis']})" if d.get("hinweis") else "") for d in TAX["sanktionen"]))


def jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()[:12]


def pages() -> list[dict]:
    with (ROOT / "readings" / "pages.tsv").open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def texts() -> dict[str, list[str]]:
    return {r["key"]: r["text"].split("\n") for r in jsonl(ROOT / "readings" / f"{READER}.jsonl") if r["text"].strip()}


def add(path: Path, rec: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------- segment ----------
def segment(a) -> None:
    T, out = texts(), ENT / "segments.jsonl"
    done = {(r["key"], r["sha"]) for r in jsonl(out)}
    P = [p for p in pages() if p["key"] in T and (not a.volumes or p["volume"] in a.volumes)]
    by = defaultdict(list)
    for p in P:
        by[p["volume"]].append(p["key"])
    last = {r["key"]: r.get("date", "") for r in jsonl(out)}
    jobs = []
    for v, keys in by.items():
        cur, n = [], 0
        for i, k in enumerate(keys):
            if (k, sha("\n".join(T[k]))) in done:
                if cur:
                    jobs.append((v, cur))
                cur, n = [], 0
                continue
            c = sum(map(len, T[k]))
            if cur and (len(cur) >= PAGES or n + c > CHARS):
                jobs.append((v, cur))
                cur, n = [], 0
            cur.append((k, keys[i - 1] if i else None))
            n += c
        if cur:
            jobs.append((v, cur))
    print(f"segment: {sum(len(j[1]) for j in jobs)} pages in {len(jobs)} calls", flush=True)

    def message(job):
        v, ks = job
        before = ks[0][1]
        hint = ""
        if before:
            # dates may stand far back: the lines with a year or month on the pages before
            keys = by[v]
            i = keys.index(before)
            dl = [x for k in keys[max(0, i - 11):i + 1] for x in T[k] if re.search(r"\b1[5-8]\d\d\b", x)][-4:]
            hint = ("ZULETZT GENANNTE DATEN MIT JAHR auf den Seiten davor: " + " / ".join(dl) + "\n" if dl else "") + \
                "ENDE DER VORIGEN SEITE (nicht gliedern):\n" + "\n".join(T[before][-14:]) + "\n\n"
        else:
            hint = "(Bandanfang)\n\n"
        return f"Band {v}\n\n{hint}" + "\n\n".join(f"## Seite {i}\n" + "\n".join(f"{j} {x}" for j, x in enumerate(T[k], 1)) for i, (k, _) in enumerate(ks, 1))

    def take(job, ans):
        ks = [k for k, _ in job[1]]
        starts, kind, bad = defaultdict(list), {}, 0
        for ln in ans.splitlines():
            w = [x.strip() for x in ln.split("\t")]
            if len(w) >= 3 and w[1].isdigit() and 1 <= int(w[1]) <= len(ks):
                k = ks[int(w[1]) - 1]
                if w[0] == "E" and w[2].isdigit() and 1 <= int(w[2]) <= len(T[k]):
                    d = w[3] if len(w) > 3 and re.fullmatch(r"1[5-8]\d\d(-\d\d(-\d\d)?)?", w[3]) else ""
                    starts[k].append([int(w[2]), d])
                    continue
                if w[0] == "S" and w[2] in ("register", "titel", "leer", "anderes"):
                    kind[k] = w[2]
                    continue
            bad += bool(ln.strip())
        if not starts and not kind and len(ks) > 2:
            return 0, len(ks)
        for k in ks:
            s = {x[0]: x[1] for x in starts[k]}
            add(out, {"key": k, "sha": sha("\n".join(T[k])), "starts": sorted([[a, b] for a, b in s.items()]), "art": kind.get(k, "protokoll"), "model": claude.MODEL})
        return len(ks), bad

    claude.pool(jobs, SEG_SYSTEM, message, take, a.parallel)


# ---------- the entries the cuts make ----------
def entry_list() -> list[dict]:
    T = texts()
    segs = {(r["key"], r["sha"]): r for r in jsonl(ENT / "segments.jsonl")}
    out, cur, vol, n = [], None, None, 0
    for p in pages():
        k = p["key"]
        s = segs.get((k, sha("\n".join(T[k])))) if k in T else None
        if p["volume"] != vol:
            vol, n, cur = p["volume"], 0, None
        if not s:
            continue
        if s["art"] in ("register", "titel", "leer") and (cur is None or cur["art"] != s["art"]):
            s = {**s, "starts": [[1, ""]]}          # a register or title page is a unit of its own
        cuts = {a - 1: d for a, d in s["starts"]}
        # a page number or a date line above the first cut belongs to it, not to the entry before
        first = min(cuts, default=None)
        if first and first <= 3 and all(re.fullmatch(r"[\W\d]*", x) for x in T[k][:first]):
            cuts[0] = cuts.pop(first)
        b = sorted({0, *cuts}) + [len(T[k])]
        for x, y in zip(b, b[1:]):
            if x in cuts or cur is None:
                cur = {"id": f"{k.rsplit('_p', 1)[0]}_e{n:04d}", "volume": vol, "nr": n, "spans": [], "date": cuts.get(x, ""),
                       "art": s["art"]}
                n += 1
                out.append(cur)
            cur["spans"].append([k, x, y - 1])
    for e in out:
        e["text"] = "\n".join(t for k, x, y in e["spans"] for t in T[k][x:y + 1])
        e["sha"] = sha(e["text"])
    return out


# ---------- describe ----------
def describe(a) -> None:
    out = ENT / "extract.jsonl"
    old = jsonl(out)
    done = {(r["id"], r["sha"]) for r in old}
    # a page read again can shift the numbers of the entries after it: the same text keeps its description
    vol = lambda i: i.rsplit("_e", 1)[0]  # noqa: E731
    known, moved = {(vol(r["id"]), r["sha"]): r for r in old}, 0
    for e in entry_list():
        r = known.get((vol(e["id"]), e["sha"]))
        if r and (e["id"], e["sha"]) not in done:
            add(out, {**r, "id": e["id"]})
            done.add((e["id"], e["sha"]))
            moved += 1
    if moved:
        print(f"{moved} descriptions moved to a new number")
    todo = [e for e in entry_list() if (e["id"], e["sha"]) not in done and e["art"] not in ("titel", "leer")
            and len(re.sub(r"\W", "", e["text"])) >= 25 and (not a.volumes or e["volume"] in a.volumes)]
    jobs, cur, n = [], [], 0
    for e in todo:
        c = min(len(e["text"]), MAX_ENTRY)
        if cur and (len(cur) >= (PER_CALL if len(todo) > 60 else 4) or n + c > ECHARS or cur[-1]["volume"] != e["volume"]):
            jobs.append(cur)
            cur, n = [], 0
        cur.append(e)
        n += c
    if cur:
        jobs.append(cur)
    print(f"describe: {len(todo)} entries in {len(jobs)} calls", flush=True)

    def text(e):
        t = e["text"]
        return t if len(t) <= MAX_ENTRY else t[:MAX_ENTRY - 2000] + "\n[…]\n" + t[-2000:]

    def message(job):
        return f"Band {job[0]['volume']}\n\n" + "\n\n".join(f"### EINTRAG {i} ({e['date'] or 'ohne Datum'})\n{text(e)}" for i, e in enumerate(job, 1))

    def take(job, ans):
        rows = []
        for ln in ans.splitlines():
            ln = ln.strip().rstrip(",")
            if ln.startswith("{"):
                try:
                    x = json.loads(ln)
                    rows.append((int(x.pop("nr")), x))
                except (ValueError, KeyError, TypeError):
                    pass
        # case numbers of the manuscript instead of ours (601, 602 …): the order decides if nothing is missing
        if sorted(i for i, _ in rows) != list(range(1, len(job) + 1)):
            rows = [(k, x) for k, (_, x) in enumerate(rows, 1)] if len(rows) == len(job) else []
        got = {i: x for i, x in rows if x.get("regest") or x.get("art") == "register"}
        for i, x in got.items():
            e = job[i - 1]
            add(out, {"id": e["id"], "sha": e["sha"], "model": claude.MODEL, "tax": TAX["version"], "x": x})
        return len(got), len(job) - len(got)

    claude.pool(jobs, EXT_SYSTEM, message, take, a.parallel)


# ---------- build ----------
def clean(x: dict) -> dict:
    def codes(v, allowed):
        return [c for c in dict.fromkeys(v if isinstance(v, list) else []) if isinstance(c, str) and c in allowed]
    pers = []
    for p in x.get("personen") if isinstance(x.get("personen"), list) else []:
        if isinstance(p, list) and p and str(p[0] or "").strip():
            p = [*p, None, None, None, None, None][:5]
            pers.append({"name": str(p[0]).strip(), "rolle": p[1] if p[1] in ROLLEN else "andere", "herkunft": str(p[2] or "").strip(),
                         "geschlecht": p[3] if p[3] in ("m", "w") else "u", **({"beruf": str(p[4]).strip()} if p[4] else {})})
    off = codes(x.get("gegenstand"), OFF)[:3]
    if len(off) > 1:
        off = [o for o in off if o != "unklar"]
    san = codes(x.get("ausgang"), SANC)
    if len(san) > 1:
        san = [s for s in san if s != "unbekannt"]
    return {"personen": pers, "delikte": off or ["unklar"], "delikt_woertlich": str(x.get("wort") or "").strip(),
            "verfahren": codes(x.get("verfahren"), PROC), "sanktionen": san or ["unbekannt"],
            "orte": [str(o).strip() for o in (x.get("orte") or []) if str(o or "").strip()], "regest": str(x.get("regest") or "").strip()}


def title(c: dict) -> str:
    what = " / ".join(OFF[o]["label"] for o in c["delikte"][:2] if o != "unklar") or "Gegenstand unklar"
    par = [p for p in c["personen"] if p["rolle"] in ("klagend", "beklagt")]
    if not par:
        return what
    who = par[0]["name"] + (f" ({par[0]['herkunft']})" if par[0]["herkunft"] else "")
    if len(par) == 2:
        who += f" und {par[1]['name']}"
    elif len(par) > 2:
        who += f" und {len(par) - 1} weitere"
    return f"{what}: {who}"


def years(es: list[dict]) -> tuple[int, int] | None:
    """The span of the volume: the densest stretch of its years, carried on while the years follow closely."""
    c = Counter(int(e["date"][:4]) for e in es if e["date"])
    if not c:
        return None
    mid = max(c, key=lambda y: (sum(c[z] for z in range(y - 2, y + 3)), c[y]))
    need = max(2, round(.01 * sum(c.values())))
    lo = hi = mid
    while any(c[z] >= need for z in (lo - 1, lo - 2)):
        lo = next(z for z in (lo - 1, lo - 2) if c[z] >= need)
    while any(c[z] >= need for z in (hi + 1, hi + 2)):
        hi = next(z for z in (hi + 1, hi + 2) if c[z] >= need)
    return lo, hi


def build(a) -> None:
    es = entry_list()
    ext = {(r["id"], r["sha"]): r for r in jsonl(ENT / "extract.jsonl")}
    by, spans, st = defaultdict(list), {}, Counter()
    for e in es:
        by[e["volume"]].append(e)
    for v, x in by.items():
        spans[v] = years(x)
        prev = None
        for e in x:
            y = int(e["date"][:4]) if e["date"] else None
            if y and spans[v] and spans[v][0] <= y <= spans[v][1]:
                e["year"], e["year_source"], prev = y, "laut Datumszeile", e["date"]
            else:
                if y:
                    st["date outside the volume's span"] += 1
                e["year_note"] = (f"Gelesen «{e['date']}», ausserhalb der Laufzeit des Bandes ({spans[v][0]}–{spans[v][1]}); Jahr vom vorangehenden Eintrag." if y and spans[v] else "")
                e["date"] = ""
                e["year"], e["year_source"] = (int(prev[:4]), "vom vorangehenden Eintrag") if prev else (None, "")
    rec, units, drafts = [], [], []
    for e in es:
        r = ext.get((e["id"], e["sha"]))
        c = clean(r["x"]) if r else None
        kind = (r["x"].get("art") if r else None) or e["art"]
        if e["art"] == "register":
            kind = "register"
        t = title(c) if c and kind != "register" else ""
        st["entries"] += 1
        st["described"] += bool(c)
        rec.append({"id": e["id"], "volume": e["volume"], "nr": e["nr"], "kind": kind, "spans": e["spans"], "date": e["date"], "year": e["year"],
                    "year_source": e["year_source"], "year_note": e.get("year_note", ""), "title": t, "reader": READER, "model": r["model"] if r else "", **(c or {})})
        keys = list(dict.fromkeys(k for k, _, _ in e["spans"]))
        units.append({"id": e["id"], "shelf": e["volume"], "nr": e["nr"], "title": "", "pages": ";".join(keys), "spans": json.dumps(e["spans"], separators=(",", ":"))})
        if c and c["regest"]:
            drafts.append({"id": e["id"], "heading": t, "reader": READER, "model": r["model"],
                           "draft": {"regest": c["regest"], "year": e["year"], "year_source": e["year_source"], "year_note": e.get("year_note", ""),
                                     "date_text": e["date"], "persons": c["personen"], "offences": c["delikte"], "place": ""}})
    (ROOT / "regests").mkdir(exist_ok=True)
    for p, rows in ((ENT / "entries.jsonl", rec), (ROOT / "regests" / "drafts.jsonl", drafts)):
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    with (ROOT / "readings" / "units.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(units[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(units)
    (ROOT / "taxonomy" / "bandjahre.json").write_text(json.dumps({"_": "Laufzeit der Bände, aus den gelesenen Datumszeilen erschlossen (scripts/entries.py build), nicht aus dem Archivkatalog.",
                                                                  **{v: {"von": s[0], "bis": s[1]} for v, s in spans.items() if s}}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(dict(st))
    for v, x in by.items():
        print(f"  {v}: {len(x)} entries, {spans[v]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["segment", "describe", "build"])
    ap.add_argument("--volumes", type=lambda s: [x.strip() for x in s.split(",")], default=[])
    ap.add_argument("--parallel", type=int, default=6)
    a = ap.parse_args()
    {"segment": segment, "describe": describe, "build": build}[a.step](a)
