"""D47 bench: GuitarMood's cost while the whammy streams, with the router's bursts sent to the UI
thread one by one (--old) or coalesced (engine.take_pedals, the default).

The app runs offscreen with no rig (QT_QPA_PLATFORM=offscreen, GUITARMOOD_NO_RIG=1) on the active
guitar from GUITARMOOD_GUITARS (use a copy whose active guitar plays EXP A as a whammy). A thread
stands in for the router: whammy.Whammy armed, EXP A sweeping heel-toe at RATE Hz, and its glide
ticked every whammy.TICK, each burst handed to Engine._routed exactly as fcb_router does. Process
CPU (all threads) and the UI thread's queued calls are counted over SECONDS.

  cd guitarmood && QT_QPA_PLATFORM=offscreen GUITARMOOD_NO_RIG=1 GUITARMOOD_GUITARS=... \\
    GUITARMOOD_MIDI_SOURCE="sleep 40" uv run python ../experiments/pedal_bench.py [--old] [--seconds 10] [--rate 100]
"""

import argparse
import json
import os
import resource
import sys
import threading
import time

from PySide6.QtCore import QTimer

from guitarmood import app as gm_app
from guitarmood import engine as gm_engine
from guitarmood.board import qr

ap = argparse.ArgumentParser()
ap.add_argument("--old", action="store_true", help="every router event as its own queued call (before D47)")
ap.add_argument("--seconds", type=float, default=10.0)
ap.add_argument("--rate", type=float, default=100.0)
ap.add_argument("--warmup", type=float, default=3.0)
ap.add_argument("--no-router", action="store_true", help="idle: no pedal at all")
ap.add_argument("--frozen", action="store_true", help="the pedals stream but their readouts never change (no redraws)")
a = ap.parse_args()

if a.old:
    def routed_old(self, addr, events):
        if addr is not None:
            self.on_event(("addr", *addr))
        for ev in events:
            self.on_event(ev)
    gm_engine.Engine._routed = routed_old

bridges, calls = [], [0]
orig_init, orig_on_event = gm_app.Bridge.__init__, gm_app.Bridge._on_event


def init(self, *args, **kw):
    orig_init(self, *args, **kw)
    bridges.append(self)
    QTimer.singleShot(2000, start)  # the app and its event loop exist from here


def on_event(self, ev, *args, **kw):
    calls[0] += 1
    return orig_on_event(self, ev, *args, **kw)


gm_app.Bridge.__init__ = init
gm_app.Bridge._on_event = on_event
stop = threading.Event()


def fake_router(engine):
    w = qr.whammy.Whammy(mode=True)  # armed from the start, as the router's is
    i, t0, next_cc = 0, time.monotonic(), time.monotonic()
    while not stop.is_set():
        now = time.monotonic()
        if now >= next_cc:
            v = round(122 * abs(1 - 2 * ((i % 200) / 200)))  # heel <-> just short of the toe's rest
            events = [("cc", 0, qr.CC_WAH_SWEEP, v)] + w.pedal(v, now) + [w.status()]
            engine._routed(None, events)
            i += 1
            next_cc = t0 + i / a.rate
        out = w.tick(now)
        if out:
            engine._routed(None, out + [w.status()])
        time.sleep(qr.whammy.TICK)


result = {}


def start():
    b = bridges[0]
    if a.frozen:
        frozen = b.rig.pedals()
        b.rig.pedals = lambda: frozen
    if not a.no_router:
        threading.Thread(target=fake_router, args=(b.engine,), daemon=True, name="fake-router").start()

    def threads():
        out, names = {}, {t.native_id: t.name for t in threading.enumerate()}
        for tid in os.listdir("/proc/self/task"):
            try:
                name = names.get(int(tid)) or open(f"/proc/self/task/{tid}/comm").read().strip()
                f = open(f"/proc/self/task/{tid}/stat").read().rsplit(")", 1)[1].split()
            except OSError:
                continue
            out[(tid, name)] = (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
        return out

    def measure():
        r0, c0, t0 = resource.getrusage(resource.RUSAGE_SELF), calls[0], time.monotonic()
        th0 = threads()

        def done():
            r1, t1 = resource.getrusage(resource.RUSAGE_SELF), time.monotonic()
            cpu = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
            th1, per = threads(), {}
            for k, v in th1.items():
                per[k[1]] = per.get(k[1], 0) + v - th0.get(k, 0)
            result["threads_pct"] = {n: round(100 * v / (t1 - t0), 1) for n, v in sorted(per.items(), key=lambda kv: -kv[1]) if v > 0}
            result.update(mode=("old" if a.old else "coalesced") + (" idle" if a.no_router else "") + (" frozen" if a.frozen else ""), seconds=round(t1 - t0, 2),
                          cpu_pct=round(100 * cpu / (t1 - t0), 2),
                          ui_calls_per_s=round((calls[0] - c0) / (t1 - t0), 1),
                          ctx_switches_per_s=round(((r1.ru_nvcsw + r1.ru_nivcsw) - (r0.ru_nvcsw + r0.ru_nivcsw)) / (t1 - t0), 1),
                          whammy=b.rig.whammy)
            stop.set()
            print(json.dumps(result, default=str), flush=True)
            os._exit(0)
        QTimer.singleShot(int(a.seconds * 1000), done)
    QTimer.singleShot(int(a.warmup * 1000), measure)


gm_app.run()
