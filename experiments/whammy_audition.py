# /// script
# dependencies = ["numpy"]
# ///
"""D49 audition: the same whammy gestures through the old stage and the new one, as dived DI files
for `rigsim.py --exact --di` (which then plays them through a preset's real TONE3000 chain).

  uv run experiments/whammy_audition.py OUT_DIR

Writes OUT_DIR/before.wav and OUT_DIR/after.wav (15 s, 48 kHz, mono DI) and OUT_DIR/gestures.csv:
  1. 0.5 s: the Boden's held chord (its Voice 2 take, +8.7 dB = its Guitar Match): a dive bomb,
     toe to heel over 1.6 s, 0.6 s at the heel, back over 0.8 s.
  2. 6.0 s: the Boden's held B4: bar vibrato, a tenth of the travel at 5 Hz.
  3. 8.2 s: the JP70's held D2 (di-ref): a fast dive bomb, heel in 0.5 s, held.
The pedal sends a 7-bit value whenever it changes, at most every 10 ms, as the FCB does. Both
paths run the router's own state machine (whammy.Whammy: the 14-bit glide):
  before: gx_detune realtime, the old straight-line dive to -12 st, the dry/shifted fades (D39);
  after:  the splice shifter always in the path (Mix 100), the Floyd curve to -24 st (D49).
"""

import csv
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import guitar_match as gm  # noqa: E402
import whammy  # noqa: E402
import whammy_bench as wb  # noqa: E402

SR, BLOCK = wb.SR, wb.BLOCK
MUSIC = Path.home() / "Music/fcb-rig"
BODEN = MUSIC / "audition/d45-boden-voice2-played.wav"
BODEN_MATCH_DB = 8.7


def seg(path, start, length, gain_db=0.0):
    x, _ = gm.read_wav(path)
    return (x[int(start * SR): int((start + length) * SR)] * 10 ** (gain_db / 20)).astype(np.float32)


def dive_bomb(t, start, down, hold, up):
    if t < start:
        return 0.0
    t -= start
    if t < down:
        return t / down
    if t < down + hold:
        return 1.0
    if t < down + hold + up:
        return 1.0 - (t - down - hold) / up
    return 0.0


def phrases():
    """[(start s, DI segment, travel(t) 0..1 from the phrase's start)]."""
    return [
        (0.5, seg(BODEN, 3.89, 4.99, BODEN_MATCH_DB), lambda t: dive_bomb(t, 0.8, 1.6, 0.6, 0.8)),
        (6.0, seg(BODEN, 8.88, 1.75, BODEN_MATCH_DB), lambda t: 0.1 * (0.5 - 0.5 * np.cos(2 * np.pi * 5 * (t - 0.3))) if t > 0.3 else 0.0),
        (8.2, seg(MUSIC / "di-ref.wav", 7.48, 2.0), lambda t: dive_bomb(t, 0.2, 0.5, 1.2, 0.1)),
    ]


def build_di(length=15.0):
    x = np.zeros(int(length * SR), np.float32)
    travel = np.zeros(int(length * 1000))  # per ms
    for start, s, fn in phrases():
        i = int(start * SR)
        x[i:i + len(s)] = s
        for ms in range(int(len(s) / SR * 1000)):
            travel[int(start * 1000) + ms] = fn(ms / 1000)
    return x, travel


def pedal_messages(travel, rest=whammy.REST_RAW):
    """[(t, raw)]: a 7-bit value whenever it changes, at most every 10 ms."""
    out, last, last_t = [(0.0, 127)], 127, -1.0
    for ms, tr in enumerate(travel):
        raw = 127 if tr <= 0 else int(round(rest * (1 - tr)))
        t = ms / 1000
        if raw != last and t - last_t >= 0.01:
            out.append((t, raw))
            last, last_t = raw, t
    return out


def render_after(x, pedal):
    """The splice shifter in the path, its Pitch from the router's glide at each block (the 14-bit
    pitch bend over -24..+24 as Qtractor maps it)."""
    old = whammy.PORT_RANGE
    whammy.PORT_RANGE = (-24.0, 24.0)
    try:
        make, setst = wb.CANDIDATES["splice 20 ms"]
        p = make()
        w = whammy.Whammy(mode=True, dive=-24.0)
        w.rest()
        out, k, sts = np.zeros(len(x), np.float32), 0, []
        for i in range(0, len(x), BLOCK):
            now = i / SR
            while k < len(pedal) and pedal[k][0] <= now:
                w.pedal(pedal[k][1], pedal[k][0])
                k += 1
            for t in np.arange(max(now - BLOCK / SR, 0), now, whammy.TICK):
                w.tick(t)
            w.tick(now)
            st = whammy.st_from_pitchbend(whammy.pitchbend(w.cur))
            setst(p, st)
            sts.append(st)
            s = x[i:i + BLOCK]
            out[i:i + BLOCK] = p.run_block([np.pad(s, (0, BLOCK - len(s)))])[0][:len(s)]
        p.close()
        return out, np.array(sts)
    finally:
        whammy.PORT_RANGE = old


def render_before(x, pedal):
    """What the rig played before D49: gx_detune realtime, the straight line to -12, the fades."""
    floyd = whammy.shift_for
    whammy.shift_for = lambda raw, dive=-12.0: 0.0 if raw >= whammy.REST_RAW else dive * (whammy.REST_RAW - raw) / whammy.REST_RAW
    try:
        y, detune, _ = wb.simulate(x, pedal, smooth=True, dive=-12.0)
        return y, detune
    finally:
        whammy.shift_for = floyd


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    x, travel = build_di()
    pedal = pedal_messages(travel)
    before, st_b = render_before(x, pedal)
    after, st_a = render_after(x, pedal)
    gm.write_wav(out / "dry.wav", x)
    gm.write_wav(out / "before.wav", before)
    gm.write_wav(out / "after.wav", after)
    with open(out / "gestures.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["block_s", "before_st", "after_st"])
        for i, (a, b) in enumerate(zip(st_b, st_a)):
            w.writerow([round(i * BLOCK / SR, 4), round(float(a), 3), round(float(b), 3)])
    print(f"{out}: dry/before/after.wav, {len(pedal)} pedal messages; deepest before {st_b.min():.1f} st, after {st_a.min():.1f} st")


if __name__ == "__main__":
    main(sys.argv[1])
