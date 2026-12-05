# /// script
# requires-python = ">=3.10"
# ///
"""UI cost per toolkit, no display (experiments D43). Results: data/ui-*.csv, data/ui-summary.jsonl.

  uv run ui_bench.py [VARIANT ...]

Each variant is spawned at nice 19, idle for IDLE_S, then animates a 100 Hz EXP stream for
STREAM_S. Sampled once a second from /proc over the whole process tree (Chrome's and WebKit's
helper processes count): CPU % (100 = one core), RSS and PSS, threads. Startup = spawn -> the
FIRST_FRAME line on its stdout/stderr (the first frame swapped / rendered / loaded).
  gm-pyside      GuitarMood itself, display only, offscreen QPA, EXP A replayed (exp_stream.py)
  min-pyside     Min.qml under PySide6, value set from Python   (Qt offscreen, software)
  min-qml-cpp    Min.qml under Qt's C++ qml runner              (stand-in for cxx-qt / Qt Bridge for Rust)
  min-slint      the same window in Slint, software renderer into memory (Rust)
  min-webkitgtk  min.html in WebKitGTK 4.1 under GTK's broadway backend (Bun webview-bun / Electrobun's engine)
  min-bun-webview  min.html in Bun.WebView (headless Chrome over CDP: Bun's own webview on Linux)
"""

import csv
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
REPO = HERE.parents[1]
PY = str(REPO / "guitarmood/.venv/bin/python")
TCK = os.sysconf("SC_CLK_TCK")
IDLE_S, STREAM_S = 15.0, 15.0
BROADWAY = ":9"


def variants():
    off = {"QT_QPA_PLATFORM": "offscreen"}
    return {
        "gm-pyside": ([PY, str(HERE / "ui/gm_probe.py"), str(IDLE_S + 5)],
                      {**off, "GUITARMOOD_NO_RIG": "1",
                       "GUITARMOOD_MIDI_SOURCE": f"{PY} {HERE / 'ui/exp_stream.py'} {IDLE_S + 5} {STREAM_S}"}, IDLE_S + 5),
        "min-pyside": ([PY, str(HERE / "ui/min_pyside.py"), str(IDLE_S), str(STREAM_S)], off, IDLE_S),
        "min-qml-cpp": (["/usr/lib/qt6/bin/qml", str(HERE / "ui/min_runner.qml"), "--", str(IDLE_S), str(STREAM_S)], off, IDLE_S),
        "min-slint": ([str(HERE / "rust/ui/target/release/lb_slint")], {"IDLE_S": str(IDLE_S), "STREAM_S": str(STREAM_S)}, IDLE_S),
        "min-webkitgtk": (["/usr/bin/python3", str(HERE / "ui/min_webkitgtk.py"), str(IDLE_S), str(STREAM_S)],
                          {"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": BROADWAY}, IDLE_S),
        "min-bun-webview": (["bun", str(HERE / "bun/src/min_webview.ts"), str(IDLE_S), str(STREAM_S)], {}, IDLE_S),
    }


def children_of(root):
    kids = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open(f"/proc/{p}/stat") as f:
                    s = f.read()
                ppid = int(s[s.rindex(")") + 2:].split()[1])
                kids.setdefault(ppid, []).append(int(p))
            except (OSError, ValueError):
                pass
    out, todo = [], [root]
    while todo:
        p = todo.pop()
        out.append(p)
        todo += kids.get(p, [])
    return out


def sample(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            s = f.read()
        rest = s[s.rindex(")") + 2:].split()
        ticks = int(rest[11]) + int(rest[12])
        threads = int(rest[17])
        rss = pss = 0
        with open(f"/proc/{pid}/smaps_rollup") as f:
            for line in f:
                if line.startswith("Rss:"):
                    rss = int(line.split()[1])
                elif line.startswith("Pss:"):
                    pss = int(line.split()[1])
        return ticks, rss, pss, threads
    except (OSError, ValueError, IndexError):
        return None


def err_now():
    lines = (DATA / "err-log.csv").read_text().strip().splitlines()
    return lines[-1] if len(lines) > 1 else ""


def run(name, startup_only=False):
    argv, env, idle = variants()[name]
    total = idle + STREAM_S
    t0 = time.monotonic()
    p = subprocess.Popen(["nice", "-n", "19", *argv], env={**os.environ, **env}, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, cwd=HERE, start_new_session=True)
    first, lines = [None], []

    def reader():
        for line in p.stdout:
            lines.append(line.rstrip())
            if "FIRST_FRAME" in line and first[0] is None:
                first[0] = time.monotonic() - t0

    threading.Thread(target=reader, daemon=True).start()
    rows, prev, seen = [], {}, set()
    if startup_only:
        while first[0] is None and time.monotonic() - t0 < 60:
            time.sleep(0.005)
        time.sleep(1.0)
    else:
        last = t0
        while time.monotonic() - t0 < total + 1 and p.poll() is None:
            time.sleep(1.0)
            now = time.monotonic()
            pids = children_of(p.pid)
            seen.update(pids)
            cpu = rss = pss = thr = 0
            for q in pids:
                s = sample(q)
                if not s:
                    continue
                cpu += s[0] - prev.get(q, s[0] if q in prev else 0)
                prev[q] = s[0]
                rss, pss, thr = rss + s[1], pss + s[2], thr + s[3]
            rows.append({"t_s": round(now - t0, 2), "cpu_pct": round(100 * cpu / TCK / (now - last), 2),
                         "rss_mb": round(rss / 1024, 1), "pss_mb": round(pss / 1024, 1), "threads": thr, "procs": len(pids)})
            last = now
    seen.update(children_of(p.pid))
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        p.wait(8)
    except subprocess.TimeoutExpired:
        pass
    for q in seen:  # anything left of the tree, by PID
        try:
            os.kill(q, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        p.wait(3)
    except subprocess.TimeoutExpired:
        pass
    return first[0], rows, lines


def phase(rows, a, b, key):
    xs = [r[key] for r in rows if a <= r["t_s"] < b]
    return round(sum(xs) / len(xs), 2) if xs else None


def main():
    names = sys.argv[1:] or list(variants())
    broadway = None
    if "min-webkitgtk" in names:
        broadway = subprocess.Popen(["broadwayd", "--address", "127.0.0.1", "--port", "18099", BROADWAY],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)
    try:
        for name in names:
            _, _, idle = variants()[name]
            starts = []
            for _ in range(1):
                ff, _, _ = run(name, startup_only=True)
                starts.append(ff)
                time.sleep(2)
            e0 = err_now()
            ff, rows, lines = run(name)
            e1 = err_now()
            with open(DATA / f"ui-{name}.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["t_s"])
                w.writeheader()
                w.writerows(rows)
            rec = {"variant": name, "first_frame_s": [round(x, 3) if x else None for x in starts + [ff]],
                   "idle_cpu_pct": phase(rows, 6, idle, "cpu_pct"), "stream_cpu_pct": phase(rows, idle + 2, idle + STREAM_S, "cpu_pct"),
                   "idle_pss_mb": phase(rows, 6, idle, "pss_mb"), "idle_rss_mb": phase(rows, 6, idle, "rss_mb"),
                   "stream_pss_mb": phase(rows, idle + 2, idle + STREAM_S, "pss_mb"),
                   "threads": max((r["threads"] for r in rows), default=None), "procs": max((r["procs"] for r in rows), default=None),
                   "frames": [l for l in lines if l.startswith("FRAMES")], "err_before": e0, "err_after": e1,
                   "at": time.strftime("%H:%M:%S")}
            print(json.dumps(rec), flush=True)
            with open(DATA / "ui-summary.jsonl", "a") as f:
                f.write(json.dumps(rec) + "\n")
    finally:
        if broadway:
            broadway.terminate()
            broadway.wait(3)


if __name__ == "__main__":
    main()
