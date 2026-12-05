# /// script
# requires-python = ">=3.10"
# ///
"""Replay a gen_trace.py trace through the real fcb_router.Translator (D43), no ALSA.

  uv run replay.py LAYOUT.json TRACE OUT.txt [REPEAT]

LAYOUT.json is `rig.py layout`'s output (the same file every port reads). Each action prints one
line: `bank,sw|ev;ev;...` (`-` for no address); events are the MIDI the router would send
(pc/cc/pb), the ("whammy", ...) display tuples left out. With REPEAT > 1 the trace runs again
on fresh translators and the per-action time is reported (pure translation cost).
"""

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
import fcb_router  # noqa: E402
import whammy as whammy_mod  # noqa: E402


def load(path):
    data = json.loads(Path(path).read_text())
    table = {(b, s): [tuple(e) for e in events] for b, s, events in data["layout"]}
    return table, {int(k): v for k, v in data.get("whammy", {}).items()}, data.get("exp_a", "wah")


def parse(trace):
    acts = []
    for line in Path(trace).read_text().splitlines():
        f = line.split()
        t = float(f[1])
        if f[0] == "E":
            acts.append(("E", t, (f[2], *map(int, f[3:]))))
        elif f[0] == "M":
            acts.append(("M", t, f[2]))
        else:
            acts.append((f[0], t, None))
    return acts


def run(table, ranges, exp_a, acts, record):
    tr = fcb_router.Translator(table=table, ranges=ranges, exp_a=exp_a)
    out = [] if record else None
    for kind, t, arg in acts:
        addr, evs = None, []
        if kind == "E":
            addr, evs = tr.translate(arg, t)
        elif kind == "T":
            evs = tr.tick(t)
        elif kind == "M":
            evs = tr.set_exp_a(arg, t)
        elif kind == "A" and tr.whammy.mode:
            evs = tr.whammy.toggle_arm(t) + [tr.whammy.status()]
        if record:
            a = "-" if addr is None else f"{addr[0]},{addr[1]}"
            out.append(a + "|" + ";".join(" ".join(map(str, e)) for e in evs if e[0] in ("pc", "cc", "pb")))
    return out


def main():
    layout, trace, out = sys.argv[1:4]
    repeat = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    table, ranges, exp_a = load(layout)
    acts = parse(trace)
    lines = run(table, ranges, exp_a, acts, True)
    Path(out).write_text("\n".join(lines) + "\n")
    if repeat > 1:
        times = []
        for _ in range(repeat):
            t0 = time.perf_counter_ns()
            run(table, ranges, exp_a, acts, False)
            times.append(time.perf_counter_ns() - t0)
        best = min(times)
        print(f"python replay: {len(acts)} actions, best of {repeat}: {best / 1e6:.1f} ms "
              f"= {best / len(acts):.0f} ns/action (median {sorted(times)[len(times) // 2] / len(acts):.0f})")


if __name__ == "__main__":
    _ = whammy_mod
    main()
