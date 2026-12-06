"""D48: watch the live rig for xruns and log what was happening each second (read-only).

Per second, to a CSV: Qtractor's and the interface's ERR counters and Qtractor's busy/quantum
(`pw-top -b`), the MIDI the router sent to Qtractor that second (pitch bends = the whammy gliding,
WET > 0 = its shifted path on; read from the router's output port with `aseqdump`, which only
listens), the CPU of Qtractor, GuitarMood and Plex (observed, never touched), and the load average.
Nothing is sent anywhere.

  uv run experiments/xrun_watch.py SECONDS OUT.csv
"""

import csv
import os
import re
import subprocess
import sys
import threading
import time

ROUTER_OUT = "130:1"  # FCB Router 'to rig' (aconnect -l)
TCK = os.sysconf("SC_CLK_TCK")


def pids(pattern):
    out = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out if int(p) != os.getpid()]


def cpu(pid_list):
    """{pid: CPU seconds so far}."""
    out = {}
    for p in pid_list:
        try:
            f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()
            out[p] = (int(f[11]) + int(f[12])) / TCK
        except OSError:
            pass
    return out


def delta(now, prev):
    """CPU seconds in the interval: per pid, a new process counting from 0."""
    return sum(v - prev.get(p, 0.0) for p, v in now.items())


def main():
    seconds, path = float(sys.argv[1]), sys.argv[2]
    state = {"qt_err": None, "sink_err": None, "bq": 0.0, "bq_max": 0.0, "pb": 0, "cc": 0, "wet": 0}
    lock = threading.Lock()
    top = subprocess.Popen(["pw-top", "-b"], stdout=subprocess.PIPE, text=True, stderr=subprocess.DEVNULL)
    dump = subprocess.Popen(["aseqdump", "-p", ROUTER_OUT], stdout=subprocess.PIPE, text=True, stderr=subprocess.DEVNULL)

    def read_top():
        for line in top.stdout:
            f = line.split()
            if len(f) >= 9 and f[-1] == "Qtractor":
                try:
                    with lock:
                        state["qt_err"] = int(f[8])
                        bq = float(f[7])
                        state["bq"] = bq
                        state["bq_max"] = max(state["bq_max"], bq)
                except ValueError:
                    pass
            elif "Line__sink" in line and len(f) >= 9:
                try:
                    with lock:
                        state["sink_err"] = int(f[8])
                except ValueError:
                    pass

    def read_dump():
        for line in dump.stdout:
            with lock:
                if "Pitch bend" in line:
                    state["pb"] += 1
                elif "Control change" in line:
                    state["cc"] += 1
                    m = re.search(r"controller (\d+), value (\d+)", line)
                    if m and int(m.group(1)) == 116:
                        state["wet"] = int(m.group(2))

    threading.Thread(target=read_top, daemon=True).start()
    threading.Thread(target=read_dump, daemon=True).start()
    qt, gm, plex = pids("^/usr/bin/qtractor"), pids("[.]venv/bin/guitarmood$"), pids("[P]lex")
    prev = (cpu(qt), cpu(gm), cpu(plex))
    t0 = time.monotonic()
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "qt_err", "sink_err", "qt_bq_max", "pitch_bends", "ccs", "wet", "qt_cpu", "gm_cpu", "plex_cpu", "load1"])
        try:
            while time.monotonic() - t0 < seconds:
                time.sleep(1)
                plex = pids("[P]lex")  # transcoders come and go
                now = (cpu(qt), cpu(gm), cpu(plex))
                with lock:
                    row = [round(time.monotonic() - t0), state["qt_err"], state["sink_err"], state["bq_max"], state["pb"],
                           state["cc"], state["wet"]]
                    state["bq_max"], state["pb"], state["cc"] = 0.0, 0, 0
                row += [round(100 * delta(n, p), 1) for n, p in zip(now, prev)]
                row.append(os.getloadavg()[0])
                prev = now
                w.writerow(row)
                fh.flush()
        finally:
            for proc in (top, dump):
                proc.terminate()
                try:
                    proc.wait(2)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    main()
