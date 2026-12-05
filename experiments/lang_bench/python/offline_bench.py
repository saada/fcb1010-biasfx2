"""Python's offline and DSP hot spots, timed, plus golden outputs for the ports (experiments D43).

  guitarmood/.venv/bin/python offline_bench.py WORKDIR OUT_DIR

Read-only on the rig: tone3000's build is called as functions with its caches pointed at WORKDIR
(T3K_BUILD_CACHE=0, ECHO_SCALE_CACHE moved), so ~/.config/TONE3000 and ~/.cache/tone3000-rig's
build files are never written. Catalog captures are read from ~/.cache/tone3000-rig.
Writes to WORKDIR: input.f32 (the tuner's input: di-ref.wav, then 7 synthetic open strings),
echo-K.wav (golden analog_echo IRs). Writes to OUT_DIR: offline-python.csv (timings),
tuner-python.csv (every hop's reading).
"""

import csv
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

os.environ["T3K_BUILD_CACHE"] = "0"
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "guitarmood/src"))
DI = Path.home() / "Music/fcb-rig/di-ref.wav"
ECHOS = [(320.0, 0.35, 8, 3500.0), (375.0, 0.3, 8, 5000.0), (440.0, 0.3, 8, 3200.0), (550.0, 0.5, 8, 2800.0),
         (300.0, 0.6, 8, 2800.0)]
SR = 48000


def string_tone(hz, seconds=2.0, inharmonic=2e-4, noise=1e-4, decay=1.5, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * seconds)) / SR
    x = np.zeros_like(t)
    for k in range(1, 30):
        fk = k * hz * math.sqrt(1 + inharmonic * k * k)
        if fk > 10000:
            break
        x += (abs(math.sin(math.pi * k * 0.13)) / k) * np.exp(-t * decay * (1 + 0.3 * k)) * np.sin(2 * np.pi * fk * t + rng.uniform(0, 6))
    return 0.3 * x / np.abs(x).max() + rng.normal(0, noise, len(t))


def timed(fn, repeat):
    times, result = [], None
    for _ in range(repeat):
        t0 = time.perf_counter_ns()
        result = fn()
        times.append((time.perf_counter_ns() - t0) / 1e6)
    return result, times


def main():
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    rows = []

    def row(component, op, times, n=1, unit="call", note=""):
        rows.append({"lang": "python", "component": component, "op": op, "n": n, "unit": unit,
                     "best_ms": round(min(times), 4), "median_ms": round(statistics.median(times), 4),
                     "repeats": len(times), "note": note})
        print(f"{component:10} {op:32} best {min(times):10.3f} ms  median {statistics.median(times):10.3f} ms  {note}")

    # ---- imports (cold-ish: second process start is what a user sees; measured in-process here)
    t0 = time.perf_counter_ns()
    import tone3000 as t3k
    t_imp = (time.perf_counter_ns() - t0) / 1e6
    t3k.ECHO_SCALE_CACHE = work / "echo-scale.json"
    t3k.BUILD_CACHE = work / "builds"
    t0 = time.perf_counter_ns()
    import guitar_match as gm
    from guitarmood import tuner
    t_imp2 = (time.perf_counter_ns() - t0) / 1e6
    row("startup", "import tone3000", [t_imp])
    row("startup", "import guitarmood tuner (board: load_rigs, 10 echo-scale renders)", [t_imp2])

    # ---- tuner input: the DI + synthetic stiff open strings B1..E4
    di, rate = gm.read_wav(DI)
    assert rate == SR
    synth = np.concatenate([string_tone(440 * 2 ** ((m - 69) / 12) * 2 ** (d / 1200), seed=i)
                            for i, (m, d) in enumerate([(35, 0.0), (40, -7.3), (45, 12.0), (50, 0.0), (55, 3.1), (59, -1.7), (64, 0.0)])])
    x = np.concatenate([di, synth]).astype("<f4")
    (work / "input.f32").write_bytes(x.tobytes())
    xs = x.astype(np.float64)

    # ---- tuner: Estimator.feed, one 1024-sample hop per call (as pw-record delivers it)
    est = tuner.Estimator()
    readings, per_hop = [], []
    for i in range(0, len(xs) - 1023, 1024):
        t0 = time.perf_counter_ns()
        r = est.feed(xs[i:i + 1024])
        per_hop.append((time.perf_counter_ns() - t0) / 1e6)
        readings += r
    with open(out / "tuner-python.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["hop", "hz", "level_db", "us"])
        for i, ((hz, lv), us) in enumerate(zip(readings, per_hop)):
            w.writerow([i, repr(hz), repr(lv), round(us * 1000, 1)])
    pitched = [t for (hz, _), t in zip(readings, per_hop) if hz > 0]
    row("tuner", "Estimator.feed per hop (all)", per_hop, len(per_hop), "hop",
        f"p99 {np.percentile(per_hop, 99):.3f} ms, max {max(per_hop):.3f} ms over {len(per_hop)} hops")
    row("tuner", "Estimator.feed per hop (pitched)", pitched, len(pitched), "hop",
        f"p99 {np.percentile(pitched, 99):.3f} ms")

    # ---- the build kernels
    for k, args in enumerate(ECHOS):
        wav, times = timed(lambda: t3k.analog_echo(*args), 5)
        (work / f"echo-{k}.wav").write_bytes(wav)
        row("echo", f"analog_echo{args}", times, note=f"{len(wav)} bytes")
    ir = (work / "echo-3.wav").read_bytes()
    _, times = timed(lambda: t3k.wav_read(ir), 5)
    row("build", "wav_read 24-bit (pure Python)", times, note=f"{(len(ir) - 44) // 3} samples")
    _, times = timed(lambda: gm.read_wav(work / "echo-3.wav"), 5)
    row("build", "read_wav 24-bit (numpy)", times, note="same file: the numpy reader guitar_match already has")
    spec = {"tone_id": 88464, "model_id": 745819, "trim_seconds": 2.0, "level_db": -8.0}
    _, times = timed(lambda: t3k.reverb_tail(spec), 3)
    row("build", "reverb_tail (480L Fat Plate, 2 s)", times)

    t0 = time.perf_counter_ns()
    rigs = t3k.load_rigs()
    row("build", "load_rigs (in-process lru cache warm)", [(time.perf_counter_ns() - t0) / 1e6], len(rigs), "rigs")
    t0 = time.perf_counter_ns()
    t3k._echo_scales.cache_clear()
    t3k._echo_scale.cache_clear()
    rigs = t3k.load_rigs()
    row("build", "load_rigs (cold: echo scales rendered)", [(time.perf_counter_ns() - t0) / 1e6], len(rigs), "rigs")
    per = []
    for rig in rigs:
        t0 = time.perf_counter_ns()
        t3k._build_preset_and_tails(rig)
        per.append((time.perf_counter_ns() - t0) / 1e6)
    row("build", "_build_preset_and_tails (each preset)", per, len(per), "preset", f"sum {sum(per) / 1000:.2f} s for {len(per)} presets")

    # ---- calibration
    _, times = timed(lambda: gm.fingerprint(di), 3)
    row("calibrate", "guitar_match.fingerprint(di-ref)", times, note=f"{len(di) / SR:.1f} s of DI")

    with open(out / "offline-python.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"hops": len(readings), "pitched": sum(1 for h, _ in readings if h > 0)}))


if __name__ == "__main__":
    main()
