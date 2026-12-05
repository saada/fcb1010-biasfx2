# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Score renders against Train of Thought references (experiments D35, D38).

  uv run experiments/tot_score.py STEM.wav SOLO.wav DIR [DIR ...] [--csv OUT.csv] [--sides]

STEM = the AI-separated guitar stem of As I Am (the riff and verse, 0:40-1:40, are scored);
SOLO = the isolated solo (all of it). DIR = screen.py's `di/` folders (raw renders of the bench
DI, di-ref.wav; 4.0-14.5 s scored, as screen.py levels them).

Per render, from 1/3-octave long-term spectra, each normalised to its 100 Hz-8 kHz energy (D35):
  err_riff / err_solo   RMS deviation from the reference over 250 Hz-6.3 kHz after removing the
                        mean offset (the stem is "muddy" below and band-limited above, D35)
  d800 / d2k5_4k        the riff error's deviation at 800 Hz and over 2.5-4 kHz
  fizz_db               5-10 kHz share of the 100 Hz-8 kHz energy (dB): the hiss and sizzle on
                        top of a high-gain chord. Compared between renders of the same DI only.
  low_db                80-200 Hz share: the low end's weight
"""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

CENTERS = [80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000,
           5000, 6300, 8000, 10000]
BAND = np.array([250 <= c <= 6300 for c in CENTERS])


def power(path, a=None, b=None, n=8192, channel=None):
    x, r = sf.read(str(path), always_2d=True)
    x = x.mean(1) if channel is None else x[:, channel]
    if a is not None:
        x = x[int(a * r):int(b * r)]
    p = np.mean([np.abs(np.fft.rfft(x[i:i + n] * np.hanning(n))) ** 2 for i in range(0, len(x) - n, n // 2)], axis=0)
    return np.fft.rfftfreq(n, 1 / r), p


def ltas(f, p):
    ref = p[(f >= 100) & (f <= 8000)].sum()
    return np.array([10 * np.log10(p[(f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))].sum() / ref + 1e-20) for c in CENTERS])


def share(f, p, lo, hi):
    return float(10 * np.log10(p[(f >= lo) & (f < hi)].sum() / p[(f >= 100) & (f <= 8000)].sum() + 1e-20))


def err(curve, ref):
    d = curve - ref
    d -= d[BAND].mean()
    return float(np.sqrt(np.mean(d[BAND] ** 2))), d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stem")
    ap.add_argument("solo")
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--csv")
    ap.add_argument("--sides", action="store_true",
                    help="score each channel of a render on its own: a double's two takes, unsummed (a mono sum of "
                         "the align wobble comb-filters)")
    a = ap.parse_args()
    riff = ltas(*power(a.stem, 40.0, 100.0))
    solo = ltas(*power(a.solo))
    rows = []
    for d in a.dirs:
        for wav, channel in [(w, ch) for w in sorted(Path(d).glob("*.wav")) for ch in ((0, 1) if a.sides else (None,))]:
            f, p = power(wav, 4.0, 14.5, channel=channel)
            c = ltas(f, p)
            e_r, dr = err(c, riff)
            e_s, _ = err(c, solo)
            side = {None: "", 0: " L", 1: " R"}[channel]
            rows.append(dict(name=wav.stem.rsplit("-", 1)[0] + side, err_riff=round(e_r, 2), err_solo=round(e_s, 2),
                             d800=round(float(dr[CENTERS.index(800)]), 1),
                             d2k5_4k=round(float(np.mean([dr[CENTERS.index(c)] for c in (2500, 3150, 4000)])), 1),
                             fizz_db=round(share(f, p, 5000, 10000), 1), low_db=round(share(f, p, 80, 200), 1)))
    for ref_name, path, win in (("record riff", a.stem, (40.0, 100.0)), ("record solo", a.solo, (None, None))):
        f, p = power(path, *win)
        print(f"{ref_name}: fizz {share(f, p, 5000, 10000):.1f} dB, low {share(f, p, 80, 200):.1f} dB", file=sys.stderr)
    cols = list(rows[0])
    print("".join(f"{c:>12}" if i else f"{c:34}" for i, c in enumerate(cols)))
    for r in sorted(rows, key=lambda r: r["err_riff"]):
        print("".join(f"{r[c]!s:>12}" if i else f"{r[c][:33]:34}" for i, c in enumerate(cols)))
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
