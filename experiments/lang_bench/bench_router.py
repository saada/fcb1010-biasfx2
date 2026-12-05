# /// script
# requires-python = ">=3.10"
# ///
"""Run the router bench for every implementation (experiments D43).

  uv run bench_router.py [VARIANT ...]     default: all; results in data/router-*.csv, data/router-summary.jsonl

Per variant: startup x10 (exec -> its "to rig" port, via the probe's announce subscription),
then a wah-mode instance for idle 20 s, 10 000 presses, 10 000 EXP B CCs at 100 Hz and a
50 000-CC blast, then a whammy-mode instance for 6 000 EXP A CCs at 100 Hz. The probe
(Rust) is the same load generator and clock for all of them; routers and probe run at normal
priority (latency), everything else here is passive. Every process started is stopped by PID.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
LAYOUT = str(DATA / "layout.json")
PROBE = str(HERE / "rust/target/release/probe")
PY = str(HERE.parents[1] / "guitarmood/.venv/bin/python")
CANARY_NOTE = "bun 1.4.6-canary.1 --aot"


def cmd(variant, name, mode=None):
    m = [mode] if mode else []
    if variant == "python":
        return [PY, str(HERE / "python/py_router.py"), LAYOUT, name, *m]
    if variant == "python-fixpoll":
        return [PY, str(HERE / "python/py_router.py"), LAYOUT, name, *m, "--fix-poll"]
    if variant == "python-reallayout":
        return [PY, str(HERE / "python/py_router.py"), LAYOUT, name, *m, "--real-layout"]
    if variant == "rust":
        return [str(HERE / "rust/target/release/router"), LAYOUT, name, *m]
    if variant.startswith("bun-"):
        return [str(HERE / f"bun/dist/router-{variant[4:]}"), LAYOUT, name, *m]
    raise ValueError(variant)


def probe(*args):
    out = subprocess.run([PROBE, *map(str, args)], capture_output=True, text=True, timeout=900)
    line = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else "{}"
    try:
        res = json.loads(line)
    except ValueError:
        res = {"error": out.stdout[-300:] + out.stderr[-300:]}
    return res


def errcheck():
    return subprocess.run([str(HERE / "errcheck.sh")], capture_output=True, text=True).stdout.strip()


def log(rec):
    rec["at"] = time.strftime("%H:%M:%S")
    print(json.dumps(rec), flush=True)
    with open(DATA / "router-summary.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")


def run_instance(variant, mode, jobs):
    name = f"LB Router {variant}"
    p = subprocess.Popen(cmd(variant, name, mode), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3.0 if variant.startswith("python") else 1.0)
        for job, args in jobs:
            tag = f"-cc{args[2]}" if job == "stream" else ""
            res = probe(job, name, DATA / f"router-{variant}-{job}{tag}.csv", *args, LAYOUT, p.pid)
            res.update(variant=variant, exp_a=mode or "wah")
            log(res)
    finally:
        p.terminate()
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def main():
    variants = sys.argv[1:] or ["direct", "rust", "bun-aot", "bun-bytecode", "bun-jit", "python", "python-fixpoll"]
    log({"errcheck_before": errcheck()})
    for v in variants:
        if v == "direct":
            log({**probe("switch", "direct", DATA / "router-direct-switch.csv", 10000, LAYOUT, 0), "variant": v})
            continue
        name = f"LB Router {v}"
        if v != "python-reallayout":
            res = probe("startup", name, DATA / f"router-{v}-startup.csv", 10, "--", *cmd(v, name))
            res.update(variant=v)
            log(res)
            if v == "python":  # the live router's real layout load: rig.py layout in a subprocess
                res = probe("startup", name, DATA / "router-python-reallayout-startup.csv", 5, "--",
                            *cmd("python-reallayout", name))
                res.update(variant="python-reallayout")
                log(res)
        run_instance(v, None, [("idle", [20]), ("switch", [10000]), ("stream", [10000, 100, 7]), ("blast", [50000])])
        run_instance(v, "whammy", [("stream", [6000, 100, 27])])
        log({"variant": v, "errcheck_after": errcheck()})


if __name__ == "__main__":
    os.chdir(HERE)
    main()
