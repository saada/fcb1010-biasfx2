# /// script
# requires-python = ">=3.10"
# ///
"""Passive sampler of the LIVE rig (experiments D43): reads /proc only, plus `pw-top -b`.

  uv run live_probe.py GM_PID QTRACTOR_PID SECONDS OUT.csv [OUT_threads.csv]

Every second: GuitarMood's CPU % (utime+stime delta / wall, 100 % = one core), RSS, PSS
(smaps_rollup), thread count, and Qtractor's CPU %; per-thread CPU of GuitarMood over the
whole window goes to the threads CSV. A `pw-top -b` runs alongside for Qtractor's B/Q and ERR
and its driver's ERR. Nothing is sent to either process.
"""

import csv
import os
import subprocess
import sys
import threading
import time

TCK = os.sysconf("SC_CLK_TCK")


def cpu_ticks(path):
    with open(path) as f:
        s = f.read()
    rest = s[s.rindex(")") + 2:].split()
    return int(rest[11]) + int(rest[12])  # utime + stime


def status(pid, key):
    with open(f"/proc/{pid}/status") as f:
        for line in f:
            if line.startswith(key + ":"):
                return int(line.split()[1])
    return 0


def pss_kb(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except OSError:
        return 0
    return 0


def threads(pid):
    out = {}
    for tid in os.listdir(f"/proc/{pid}/task"):
        try:
            with open(f"/proc/{pid}/task/{tid}/comm") as f:
                name = f.read().strip()
            out[tid] = (name, cpu_ticks(f"/proc/{pid}/task/{tid}/stat"))
        except OSError:
            pass
    return out


def main():
    gm, qt, secs, out = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    tout = sys.argv[5] if len(sys.argv) > 5 else None
    pw = {"bq": None, "qt_err": None, "drv_err": None}
    proc = subprocess.Popen(["pw-top", "-b"], stdout=subprocess.PIPE, text=True)

    def read_pw():
        drv = None
        for line in proc.stdout:
            f = line.split()
            if len(f) < 9 or f[0] not in "RIS" or f[1] == "ID":
                continue
            if f[-1] == "Qtractor" and f[-2] == "+":
                pw["bq"], pw["qt_err"] = f[7], f[8]
                pw["drv_err"] = drv
            elif f[0] == "R" and not line.split("  ")[-1].strip().startswith("+"):
                drv = f[8]

    threading.Thread(target=read_pw, daemon=True).start()
    t0 = time.monotonic()
    th0 = threads(gm)
    g0, q0, w0 = cpu_ticks(f"/proc/{gm}/stat"), cpu_ticks(f"/proc/{qt}/stat"), t0
    rows = []
    try:
        while time.monotonic() - t0 < secs:
            time.sleep(1.0)
            now = time.monotonic()
            g1, q1 = cpu_ticks(f"/proc/{gm}/stat"), cpu_ticks(f"/proc/{qt}/stat")
            dt = now - w0
            rows.append({
                "t_s": round(now - t0, 2),
                "gm_cpu_pct": round(100 * (g1 - g0) / TCK / dt, 2),
                "gm_rss_mb": round(status(gm, "VmRSS") / 1024, 1),
                "gm_pss_mb": round(pss_kb(gm) / 1024, 1),
                "gm_threads": status(gm, "Threads"),
                "qtractor_cpu_pct": round(100 * (q1 - q0) / TCK / dt, 1),
                "qtractor_bq": pw["bq"], "qtractor_err": pw["qt_err"], "driver_err": pw["drv_err"],
            })
            g0, q0, w0 = g1, q1, now
    finally:
        proc.terminate()
        proc.wait(2)
    th1 = threads(gm)
    wall = time.monotonic() - t0
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    if tout:
        with open(tout, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["tid", "name", "cpu_pct"])
            for tid, (name, t1) in sorted(th1.items(), key=lambda kv: -(kv[1][1] - th0.get(kv[0], ("", kv[1][1]))[1])):
                base = th0.get(tid, (name, t1))[1]
                w.writerow([tid, name, round(100 * (t1 - base) / TCK / wall, 3)])
    cpu = [r["gm_cpu_pct"] for r in rows]
    print(f"GuitarMood {gm}: CPU mean {sum(cpu) / len(cpu):.2f} %  max {max(cpu):.2f} %  "
          f"RSS {rows[-1]['gm_rss_mb']} MB  PSS {rows[-1]['gm_pss_mb']} MB  threads {rows[-1]['gm_threads']}  "
          f"Qtractor B/Q {rows[-1]['qtractor_bq']} ERR {rows[0]['qtractor_err']}->{rows[-1]['qtractor_err']}  "
          f"driver ERR {rows[0]['driver_err']}->{rows[-1]['driver_err']}")


if __name__ == "__main__":
    main()
