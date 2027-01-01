"""Reads all pages with Claude Opus 5.6 in batches, watching the plan quota (shared with other work).

    nohup .venv/bin/python scripts/run_opus.py > _ingest/run_opus.log 2>&1 &

Before each batch it asks Claude Code for the quota. At STOP % of the weekly quota of all models it
pauses and asks again every 15 minutes; the reset lets it go on. Ends when every page of pages.tsv
has been read.
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_ingest" / "opus_raw.jsonl"
STOP, BATCH, J = 85, 240, 8


QUOTA = ROOT / "_ingest" / "quota.json"      # {"at": unix time, "pct": n}


def ask() -> int:
    """Slow (minutes): Claude Code reads through all session files of the week for this answer."""
    p = subprocess.run(["nice", "claude", "-p", "/usage", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
                        "--output-format", "json"], capture_output=True, text=True, timeout=1500, stdin=subprocess.DEVNULL)
    t = json.loads(p.stdout)["result"]
    vals = [int(m) for line in t.splitlines() if "all models" in line.lower() or "session" in line.lower() for m in re.findall(r"(\d+)% used", line)]
    if not vals:
        raise ValueError(t[:300])
    return max(vals)


def watch() -> None:
    while True:
        try:
            QUOTA.write_text(json.dumps({"at": time.time(), "pct": ask()}))
            print(time.strftime("%d.%m. %H:%M"), QUOTA.read_text(), flush=True)
        except Exception as e:  # noqa: BLE001
            print("quota not readable:", str(e)[:200], flush=True)
        time.sleep(3000)


def usage() -> int:
    """The last value the watcher (run_opus.py --watch) wrote; older than four hours is an error."""
    q = json.loads(QUOTA.read_text())
    if time.time() - q["at"] > 4 * 3600:
        raise ValueError("quota value is old")
    return q["pct"]


def main() -> None:
    total = sum(1 for _ in (ROOT / "readings" / "pages.tsv").open()) - 1
    while True:
        n = sum(1 for _ in OUT.open()) if OUT.exists() else 0
        if n >= total:
            break
        try:
            u = usage()
        except Exception as e:  # noqa: BLE001
            print("quota not readable:", str(e)[:300], flush=True)
            time.sleep(300)
            continue
        print(f"== {time.strftime('%d.%m. %H:%M')} quota {u} %, {n}/{total} pages", flush=True)
        if u >= STOP:
            time.sleep(900)
            continue
        rc = subprocess.run([sys.executable, str(ROOT / "scripts" / "read_opus.py"), "--limit", str(BATCH), "-j", str(J)]).returncode
        got = (sum(1 for _ in OUT.open()) if OUT.exists() else 0) - n
        if rc or not got:
            time.sleep(900 if rc == 3 else 60)
    print("all pages read", flush=True)


if __name__ == "__main__":
    watch() if "--watch" in sys.argv else main()
