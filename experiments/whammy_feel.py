# /// script
# dependencies = ["numpy"]
# ///
"""D50: how the whammy's pitch moves for small pedal movements near rest (no audio: the router's
state machine only, sampled once per 10.7 ms block as Qtractor applies it).

A slow vibrato near the toe: the pedal rocks between rest and DEPTH of its travel at RATE Hz, and
the FCB sends a 7-bit value whenever it changes (at most every 10 ms). Reported per run:
  depth_cents   how deep the vibrato goes at that travel
  hold_pct      blocks where the pitch stood still while the pedal was still moving (a staircase)
  max_step      the largest pitch jump between two blocks (cents)
  steps_per_s   how many distinct pitch moves a second (a smooth slide moves every block)

  uv run experiments/whammy_feel.py [CSV]
"""

import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import whammy  # noqa: E402

BLOCK_S = 512 / 48000


def run(depth, rate, seconds=3.0):
    w = whammy.Whammy(mode=True)
    w.rest()
    t, last_raw, last_send, pitch, moving = 0.0, 127, -1.0, [], []
    next_block = 0.0
    while t < seconds:
        travel = depth * (0.5 - 0.5 * np.cos(2 * np.pi * rate * t))
        raw = 127 if travel <= 0 else int(round(whammy.REST_RAW * (1 - travel)))
        if raw != last_raw and t - last_send >= 0.01:
            w.pedal(raw, t)
            last_raw, last_send = raw, t
        w.tick(t)
        if t >= next_block:
            pitch.append(w.cur * 100)
            moving.append(abs(np.sin(2 * np.pi * rate * t)) > 0.2)  # the foot is moving, not turning round
            next_block += BLOCK_S
        t += whammy.TICK
    p, m = np.array(pitch), np.array(moving[1:])
    d = np.abs(np.diff(p))
    return {"depth_cents": round(float(-p.min()), 1), "hold_pct": round(float(100 * np.mean(d[m] < 0.05)), 1),
            "max_step": round(float(d.max()), 2), "steps_per_s": round(float(np.sum(d > 0.05) / seconds), 1)}


def main(out=None):
    rows = []
    for depth in (0.05, 0.1, 0.2):
        for rate in (2.0, 5.0):
            r = {"travel": depth, "rate_hz": rate, **run(depth, rate)}
            rows.append(r)
            print(r)
    if out:
        with open(out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
