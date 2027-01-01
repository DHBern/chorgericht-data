"""One call to Claude Opus 5.6 through Claude Code (plan quota, no tools), and a pool of them."""
import json
import subprocess
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

MODEL = "claude-opus-5-6"


def ask(system: str, message: str, effort: str = "low") -> tuple[str, float]:
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["claude", "-p", "--model", MODEL, "--effort", effort, "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                            "--setting-sources", "", "--no-session-persistence", "--system-prompt", system, "--output-format", "json"],
                           input=message, capture_output=True, text=True, cwd=tmp, timeout=1200)
    d = json.loads(r.stdout)
    if d.get("is_error") or set(d.get("modelUsage", {})) != {MODEL}:
        raise RuntimeError(f"{list(d.get('modelUsage', {}))} {str(d.get('result'))[:200]}")
    return d["result"], d.get("total_cost_usd") or 0.0


def pool(jobs: list, system: str, message, take, parallel: int = 8) -> Counter:
    """message(job) -> text; take(job, answer) -> (n written, n missing), called under a lock."""
    lock, st, usd, t0 = threading.Lock(), Counter(), [0.0], time.time()

    def work(job):
        if st["row"] >= 6:
            st["not asked"] += 1
            return
        try:
            ans, cost = ask(system, message(job))
        except Exception as e:  # noqa: BLE001
            with lock:
                st["failed"] += 1
                st["row"] += 1
            print("  FAILED", repr(e)[:220], flush=True)
            return
        with lock:
            st["row"] = 0
            st["calls"] += 1
            usd[0] += cost
            a, b = take(job, ans)
            st["written"] += a
            st["missing"] += b
            if st["calls"] % 20 == 0 or st["calls"] == len(jobs):
                print(f"{time.strftime('%H:%M:%S')} {st['calls']}/{len(jobs)} calls, {st['written']} written, {st['missing']} missing, "
                      f"{usd[0]:.2f} USD, {time.time() - t0:.0f} s", flush=True)

    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(work, jobs))
    print("end:", dict(st), f"{usd[0]:.2f} USD", flush=True)
    return st
