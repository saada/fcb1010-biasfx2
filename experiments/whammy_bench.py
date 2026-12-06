# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""Which pitch shifter can be the rig's whammy? (experiments D39)

  uv run experiments/whammy_bench.py [OUT.csv]            every candidate (d39-whammy-candidates.csv)
  uv run experiments/whammy_bench.py OUT.csv path         the chosen stage as the router drives it
                                                         (d39-whammy-path.csv)

Every candidate runs offline in experiments/lv2host.py (the installed .so, 512-frame blocks at
48 kHz, as at the rig's quantum), on:
- latency: a plucked note out of silence, the output onset (first 1 ms RMS within 20 dB of its
  peak) minus the input's, at 0, -2 and -12 semitones;
- pitch: YIN on every pitched frame of the owner's DI takes (di-ref.wav, di-palm-b.wav), the
  output's f0 against the input's (same frame, latency removed) times the ratio, in cents;
- a power chord (B1 F#2 B2, synthetic): how well the output spectrum matches the input's
  spectrum scaled by the ratio (correlation of log magnitudes, 60 Hz-4 kHz);
- warble: a held E3 at -5 st, the frame-to-frame f0 spread (cents) and the excess amplitude
  modulation (20 ms RMS, the output's relative spread minus the input's);
- glide: a held E3 swept 0 -> -12 st over 1.5 s, the param set every block, smooth (14-bit) and
  in 7-bit steps (one CC over 12 st = 9.4 cents a step): f0 error against the sweep, and
  roughness (RMS of the cents track's second difference: steps show up there);
- CPU: microseconds per 512-frame block (median, p99), at nice 19 on a busy laptop.
"""

import csv
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import guitar_match as gm  # noqa: E402
import lv2host  # noqa: E402
import whammy  # noqa: E402

SR, BLOCK = 48000, 512
DI = Path.home() / "Music/fcb-rig"
GX = ("/usr/lib/lv2/gx_detune.lv2/gx_detune.so", "http://guitarix.sourceforge.net/plugins/gx_detune_#_detune_")
RB = "/usr/lib/lv2/rubberband.lv2/lv2-rubberband.so"
FAT1 = ("/usr/lib/lv2/fat1.lv2/fat1.so", "http://gareus.org/oss/lv2/fat1")


def gx(mode):
    """gx_detune at LATENCY `mode`. The plugin only re-plans when the LATENCY port changes while it
    runs, and the plan reads the value its DSP last saw, so a value set before the first run is
    never applied (the plugin stays in high quality). Like the rig (qtractor_rig.WHAMMY, which
    nudges the port after start), switch it after a few blocks and check the reported latency."""
    def make():
        p = lv2host.Plugin(*GX, audio_in=[1], audio_out=[0], control_out=[12],
                           controls={2: -1.0, 3: 0, 4: 0, 5: 0, 6: 100.0, 7: 0.0, 8: 1, 9: 1, 10: 1, 11: 1, 13: 1})
        silence = np.zeros(BLOCK, np.float32)
        for _ in range(4):
            p.run_block([silence])
        if mode != 0:
            p.set(5, mode)
            for _ in range(8):
                p.run_block([silence])
        if mode == 2:
            assert p.get(12) == 0.0, f"gx_detune didn't switch to realtime: reports {p.get(12)} samples"
        p.block_us.clear()
        return p
    return make, (lambda p, st: p.set(2, st))


def rb(kind):
    ports = {"mono": dict(audio_in=[7], audio_out=[8], controls={1: 0, 2: 0, 3: 0, 4: 3, 5: 0, 6: 0}),
             "r3mono": dict(audio_in=[6], audio_out=[7], controls={1: 0, 2: 0, 3: 0, 4: 0, 5: 0}),
             "livemono": dict(audio_in=[6], audio_out=[7], controls={1: 0, 2: 0, 3: 0, 4: 0, 5: 0})}[kind]

    def make():
        return lv2host.Plugin(RB, "http://breakfastquay.com/rdf/lv2-rubberband#" + kind, control_out=[0], **ports)

    def setst(p, st):  # the plugin rounds each port to an integer: semitones + cents
        semis = int(np.trunc(st))
        p.set(2, semis)
        p.set(1, round((st - semis) * 100))
    return make, setst


def fat1():
    def make():  # correction off: a plain shifter by `offset` (-2..+2 st), no snapping to notes
        ctl = {3: 0, 4: 0, 5: 440.0, 6: 0.5, 7: 0.1, 8: 0.0, 9: 0.0, 10: 2.0, 11: 0}
        ctl |= {i: 1 for i in range(12, 24)}
        return lv2host.Plugin(*FAT1, audio_in=[1], audio_out=[2], atom_in=[0], controls=ctl, control_out=list(range(24, 29)))
    return make, (lambda p, st: p.set(9, max(-2.0, min(2.0, st))))


SPLICE = (str(Path.home() / ".lv2/mod-spliceshifter.lv2/mod-spliceshifter.so"), "http://moddevices.com/plugins/mod-devel/SpliceShifter")


def splice(buffer):
    """TONE3000's splice shifter (mod-splice-shifter, D49): continuous (Step 0), `buffer` 0-3 = 20/30/40/60 ms."""
    def make():
        return lv2host.Plugin(*SPLICE, audio_in=[0], audio_out=[1], control_out=[7],
                              controls={2: 0.0, 3: 0, 4: buffer, 5: 20000.0, 6: 100.0, 8: 1})
    return make, (lambda p, st: p.set(2, st))


CANDIDATES = {
    "splice 20 ms": splice(0),
    "splice 30 ms": splice(1),
    "gx_detune high quality": gx(0),
    "gx_detune realtime": gx(2),
    "Rubber Band Live": rb("livemono"),
    "Rubber Band R2": rb("mono"),
    "fat1 (offset only, ±2 st)": fat1(),
}


def pluck(f0, seconds=2.0, decay=1.5, level=0.3, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * seconds)) / SR
    x = np.zeros_like(t)
    for k in range(1, int(8000 / f0) + 1):
        x += abs(np.sin(np.pi * k * 0.13)) / k * np.exp(-t * (decay + 0.4 * k)) * np.sin(2 * np.pi * k * f0 * t + rng.uniform(0, 6))
    return (level * x / np.abs(x).max()).astype(np.float32)


def run(cand, x, st=0.0, schedule=None):
    make, setst = CANDIDATES[cand]
    p = make()
    setst(p, st)
    lead = np.zeros(SR // 2, np.float32)  # let it settle, as a running plugin would be
    p.process(lead)
    y = p.process(x, BLOCK, (lambda i, pl: setst(pl, schedule(i))) if schedule else None)
    us = np.array(p.block_us[len(lead) // BLOCK:])
    p.close()
    return y, us


def onset(x):
    e = np.sqrt(np.convolve(x.astype(float) ** 2, np.ones(48) / 48, "same"))
    return int(np.argmax(e > e.max() * 0.1))


def f0_track(x, n=4096, hop=512):
    old = gm.N
    gm.N = n
    try:
        idx = np.arange(n)[None, :] + hop * np.arange(1 + (len(x) - n) // hop)[:, None]
        fr = x[idx].astype(float)
        rms = np.sqrt(np.mean(fr ** 2, axis=1))
        f = gm.yin(fr)
        f[rms < rms.max() * 0.02] = 0
        return f
    finally:
        gm.N = old


def cents(a, b):
    return 1200 * np.log2(a / b)


def measure(cand, ref, palm):
    row = {"candidate": cand}
    x = np.concatenate([np.zeros(SR // 4, np.float32), pluck(110.0)])
    for st in (0, -2, -12):
        y, _ = run(cand, x, st)
        row[f"latency_ms_{abs(st)}"] = round((onset(y) - onset(x)) / SR * 1000, 1)
    lat = int(round(row["latency_ms_2"] / 1000 * SR))
    # pitch on the owner's DI, -2 and -12
    for st in (-2, -12):
        errs = []
        for take in (ref, palm):
            y, _ = run(cand, take, st)
            y = np.concatenate([y[lat:], np.zeros(lat, np.float32)]) if lat > 0 else y
            fi, fo = f0_track(take, 8192, 1024), f0_track(y, 8192, 1024)
            ok = (fi > 0) & (fo > 0)
            errs += list(cents(fo[ok], fi[ok] * 2 ** (st / 12)))
        e = np.abs(np.array(errs))
        row[f"pitch_med_cents_{abs(st)}"] = round(float(np.median(e)), 1) if len(e) else None
        row[f"pitch_within20_{abs(st)}"] = round(float(np.mean(e < 20)), 3) if len(e) else None
    # the high end: energy 6-12 kHz out vs in at -2 st (gx_detune shifts at a quarter rate: none above 6 kHz)
    y, _ = run(cand, ref, -2)
    def hf(s):
        s = s[: 2 ** 19]
        spec = np.abs(np.fft.rfft(s * np.hanning(len(s)))) ** 2
        f = np.fft.rfftfreq(len(s), 1 / SR)
        return np.sum(spec[(f > 6000) & (f < 12000)])
    row["hf_6_12k_db"] = round(float(10 * np.log10(hf(y) / hf(ref))), 1)
    # power chord
    chord = sum(pluck(f, 2.0, 0.8, 0.12, s) for s, f in enumerate((61.74, 92.5, 123.47)))
    for st in (-2, -12):
        y, _ = run(cand, chord, st)
        a = np.abs(np.fft.rfft(chord[SR // 4: SR // 4 + 32768] * np.hanning(32768)))
        b = np.abs(np.fft.rfft(y[SR // 4 + lat: SR // 4 + lat + 32768] * np.hanning(32768)))
        f = np.fft.rfftfreq(32768, 1 / SR)
        band = (f > 60) & (f < 4000)
        warped = np.interp(f[band], f * 2 ** (st / 12), a)  # the input's spectrum, shifted
        row[f"chord_match_{abs(st)}"] = round(float(np.corrcoef(np.log10(warped + 1e-6), np.log10(b[band] + 1e-6))[0, 1]), 3)
    # warble on a held note
    held = pluck(164.81, 3.0, 0.2, 0.3)
    y, us = run(cand, held, -5)
    f = f0_track(y[SR // 2: -SR // 4])
    f = f[f > 0]
    c = cents(f, np.median(f)) if len(f) else np.array([0.0])
    row["warble_cents_sd"] = round(float(np.std(c)), 2)
    env = lambda s: np.sqrt(np.convolve(s.astype(float) ** 2, np.ones(960) / 960, "valid"))[::480]
    ei, eo = env(held[SR // 2: -SR // 4]), env(y[SR // 2: -SR // 4])
    row["excess_am"] = round(float(np.std(eo / np.median(eo)) - np.std(ei / np.median(ei))), 3)
    row["cpu_us_median"] = round(float(np.median(us)), 1)
    row["cpu_us_p99"] = round(float(np.percentile(us, 99)), 1)
    # glide 0 -> -12 over 1.5 s, smooth and in 7-bit steps
    held = pluck(164.81, 3.0, 0.1, 0.3)
    start, length = SR // 4, int(SR * 1.5)
    target = lambda i: -12.0 * min(1.0, max(0.0, (i - start) / length))
    for name, sched in (("14bit", target), ("7bit", lambda i: np.round(target(i) / 12 * 127) * 12 / 127)):
        y, _ = run(cand, held, 0.0, sched)
        hop = 256
        f = f0_track(y, 2048, hop)
        t_mid = np.arange(len(f)) * hop + 1024 - lat
        want = 164.81 * 2 ** (np.array([target(max(0, int(t))) for t in t_mid]) / 12)
        ok = (f > 0) & (t_mid > start) & (t_mid < start + length)
        if ok.sum() < 10:
            row[f"glide_{name}_err_cents"] = row[f"glide_{name}_rough"] = None
            continue
        cc = cents(f[ok], want[ok])
        row[f"glide_{name}_err_cents"] = round(float(np.median(np.abs(cc))), 1)
        # roughness: the second difference of the cents track over consecutive voiced frames only
        track = np.where(ok, 1200 * np.log2(np.maximum(f, 1.0)), np.nan)
        d2 = track[2:] - 2 * track[1:-1] + track[:-2]
        d2 = d2[np.isfinite(d2)]
        row[f"glide_{name}_rough"] = round(float(np.sqrt(np.mean(d2 ** 2))), 2)
        row[f"glide_{name}_max_step"] = round(float(np.nanmax(np.abs(np.diff(track)))), 1)
    return row


def qtractor_sequence():
    """The rig's start: LATENCY 2 in the session (set before the first run), then the router's
    CC 118 0 -> 127. -> the reported latency (samples) after load and after the nudge."""
    p = lv2host.Plugin(*GX, audio_in=[1], audio_out=[0], control_out=[12],
                       controls={2: 0.0, 3: 0, 4: 0, 5: 2, 6: 0.0, 7: 100.0, 8: 1, 9: 1, 10: 1, 11: 1, 13: 1})
    z = np.zeros(BLOCK, np.float32)
    for _ in range(20):
        p.run_block([z])
    after_load = p.get(12)
    for v in (0, 2):  # CC 118 0, then 127 (= LATENCY 2)
        p.set(5, v)
        for _ in range(8):
            p.run_block([z])
    after_nudge = p.get(12)
    p.close()
    return after_load, after_nudge


def pedal_path(seconds, start, length, glide_raw):
    """The FCB's EXP A on a dive: raw 127 -> `glide_raw` over `length` s from `start`, sent only
    when the 7-bit value changes. -> [(t, raw)]."""
    out, last = [], None
    for t in np.arange(0, seconds, 0.001):
        frac = min(1.0, max(0.0, (t - start) / length))
        raw = int(round(127 + (glide_raw - 127) * frac))
        if raw != last:
            out.append((t, raw))
            last = raw
    return out


def simulate(x, pedal, smooth=True, dive=-12.0, fade=whammy.FADE):
    """The router + the Whammy stage, block by block: the whammy state machine (whammy.Whammy)
    driven by the pedal's messages, its pitch bend and WET/DRY CCs applied to gx_detune realtime
    at each block, as Qtractor would. smooth=False: the raw 7-bit value straight onto DETUNE.
    -> (output, DETUNE per block, engage/release block indices)."""
    make, _ = gx(2)
    p = make()
    p.set(2, 0.0)
    p.set(6, 0.0)
    p.set(7, 100.0)
    w = whammy.Whammy(mode=True, dive=dive)
    w.fade_s = fade
    w.rest()
    out = np.zeros(len(x), np.float32)
    detune, flips, k = [], [], 0
    for i in range(0, len(x), BLOCK):
        now = i / SR
        events = []
        while k < len(pedal) and pedal[k][0] <= now:
            t, raw = pedal[k]
            if smooth:
                events += w.pedal(raw, t)
            else:
                st = whammy.shift_for(raw, dive)
                events += [("pb", 0, whammy.pitchbend(round(st / 12 * 127) * 12 / 127))]
                if st != 0 and not w.engaged:
                    w.engaged = True
                    events += [("cc", 0, whammy.CC_WET, 127), ("cc", 0, whammy.CC_DRY, 0)]
                elif st == 0 and w.engaged:
                    w.engaged = False
                    events += [("cc", 0, whammy.CC_DRY, 127), ("cc", 0, whammy.CC_WET, 0)]
            k += 1
        if smooth:
            for t in np.arange(max(now - BLOCK / SR, 0), now, whammy.TICK):  # the router's ticks since the last block
                events += w.tick(t)
            events += w.tick(now)
        for e in events:
            if e[0] == "pb":
                p.set(2, whammy.st_from_pitchbend(e[2]))
            elif e[2] in (whammy.CC_WET, whammy.CC_DRY):
                p.set(6 if e[2] == whammy.CC_WET else 7, e[3] / 127 * 100)
                flips.append(i // BLOCK)
        seg = x[i:i + BLOCK]
        y = p.run_block([np.pad(seg, (0, BLOCK - len(seg)))])[0]
        out[i:i + BLOCK] = y[:len(seg)]
        detune.append(p.get(2))
    p.close()
    return out, np.array(detune), sorted(set(flips))


def path_rows():
    """The router's path end to end: a slow dive (staircase or not), and engaging / releasing."""
    rows = []
    load, nudged = qtractor_sequence()
    rows.append({"case": "Qtractor start: LATENCY 2 at load, then CC 118 0 -> 127",
                 "value": f"reported latency {load:.0f} samples after load, {nudged:.0f} after the nudge"})
    held = pluck(164.81, 6.0, 0.05, 0.3)
    for smooth in (False, True):
        pedal = pedal_path(6.0, 0.5, 4.0, 0)  # a slow 4 s dive to the heel
        y, det, _ = simulate(held, pedal, smooth)
        steps = np.abs(np.diff(det)) * 100  # cents per block
        f = f0_track(y, 2048, 256)
        t = np.arange(len(f)) * 256 + 1024
        ok = (f > 0) & (t > SR * 0.7) & (t < SR * 4.4)
        track = np.where(ok, 1200 * np.log2(np.maximum(f, 1.0)), np.nan)
        d2 = track[2:] - 2 * track[1:-1] + track[:-2]
        rows.append({"case": f"slow dive 0 -> -12 st over 4 s, {'router glide (14-bit)' if smooth else 'raw 7-bit CC'}",
                     "value": f"largest step {steps.max():.1f} cents a block, {np.mean(steps[steps > 0] > 5) * 100:.0f} % of changes over 5 cents, "
                              f"audio roughness {np.sqrt(np.nanmean(d2 ** 2)):.2f}"})
    # engage and release on a ringing note: a quick dip to -2 and back (a clean wiggle)
    held = pluck(110.0, 3.0, 0.3, 0.3)
    pedal = [(0.8, 100), (0.85, 90), (0.95, 100), (1.0, 127)]
    dx = np.abs(np.diff(held.astype(float)))
    typical = np.percentile(dx[int(0.7 * SR): int(1.2 * SR)], 99.9)
    for name, dive in (("clean wiggle (-2 st dive)", -2.0), ("dive bomb (-12 st)", -12.0)):
        for fade in (0.0, 0.05, 0.1, 0.2):
            y, det, flips = simulate(held, pedal, True, dive, fade)
            d = np.abs(np.diff(y.astype(float)))
            win = d[int(0.75 * SR): int(1.4 * SR)]  # engage at 0.8 s, release after 1.0 s
            rows.append({"case": f"engage + release, {name}, crossfade {fade * 1000:.0f} ms",
                         "value": f"{len(flips)} WET/DRY blocks; largest sample step {win.max():.4f} "
                                  f"({win.max() / typical:.1f}x the dry note's p99.9 {typical:.4f})"})
    return rows


def main(out=None):
    ref = gm.read_wav(DI / "di-ref.wav")[0].astype(np.float32)
    palm = gm.read_wav(DI / "di-palm-b.wav")[0].astype(np.float32)
    if len(sys.argv) > 2 and sys.argv[2] == "path":
        rows = path_rows()
        for r in rows:
            print(f"{r['case']}: {r['value']}", flush=True)
        if out:
            with open(out, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=["case", "value"])
                w.writeheader()
                w.writerows(rows)
        return
    rows = []
    only = sys.argv[2:] if len(sys.argv) > 2 else list(CANDIDATES)
    for cand in only:
        row = measure(cand, ref, palm)
        rows.append(row)
        print(row, flush=True)
    if out:
        with open(out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
