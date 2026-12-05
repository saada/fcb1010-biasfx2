# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""Does GuitarMood's calibration (guitar_match.py) find a guitar's match from ordinary playing?
(experiments D37)

  uv run experiments/guitar_calibration.py [OUT.csv]

Only the owner's JP70 DI exists (di-ref.wav, di-palm-b.wav), so other guitars are made from it:
each "guitar" is a JP70 take passed through a known response and a known level. A calibration
that works finds the inverse of that response, as the six-band stage can play it, and the
inverse of the level. Two things can fool it, and each case below isolates one:

- the playing: the reference and the new take never share content (different halves of
  di-ref, or the palm-muted take against the open one), so a "match" between two JP70 takes
  measures how much the content alone moves the result (it should stay near flat);
- the guitar: a transform of the other half, so the content error and the guitar are both there.

Transforms: the LCR pickup model of pickup_voicing.py (an active, low-impedance pickup with no
resonance and a Strat single coil, each against the JP70 bridge), and a six-band curve the stage
can play exactly. Columns: the stage's ideal match (the transform's inverse fitted to the six
bands, like the calibration does), what the calibration found, and the deviation left after
playing the take through the found match (1/3-octave, 100 Hz-6.3 kHz RMS, offset removed).
"""

import csv
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import guitar_match as gm  # noqa: E402
import pickup_voicing as pv  # noqa: E402

DI = Path.home() / "Music/fcb-rig"


def transform(x, curve_db, gain_db):
    """A take through `curve_db(freqs)` (zero-phase) and a level change."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / gm.SR)
    f[0] = 1.0
    return np.fft.irfft(spec * 10 ** ((curve_db(f) + gain_db) / 20), len(x))


def pickup_ratio(name):
    """H_name / H_jp70-bridge in dB, re-referenced at 650 Hz (an active pickup = no resonance, H = 1)."""
    def curve(f):
        f = np.maximum(f, 1.0)
        target = np.zeros_like(f) if name == "active" else pv.pickup_db(name, f)
        r = target - pv.pickup_db("jp70-bridge", f)
        at650 = (0.0 if name == "active" else pv.pickup_db(name, np.array([650.0]))[0]) - pv.pickup_db("jp70-bridge", np.array([650.0]))[0]
        return r - at650
    return curve


def bands_curve(gains):
    return lambda f: gm.response_db(gains, np.maximum(f, 1.0))


def ideal_match(curve, gain_db):
    fc = np.array(gm.BAND_CENTERS)
    target = -curve(fc)
    target -= target[(fc >= 200) & (fc <= 4000)].mean()
    w = np.where((fc < 100) | (fc > 6300), 0.5, 1.0)
    return gm.fit_bands(target, w), -gain_db


def left_over(new_x, match, ref_x):
    """RMS (dB) of the 1/3-octave long-term difference after the match, 100 Hz-6.3 kHz, offset removed:
    the take vs the reference. Only meaningful when both are the same content."""
    a = gm.fingerprint(gm.apply_match(new_x, match))["ltas"]
    b = gm.fingerprint(ref_x)["ltas"]
    fc = np.array(gm.BAND_CENTERS)
    d = (np.array(a) - np.array(b))[(fc >= 100) & (fc <= 6300)]
    return float(np.sqrt(np.mean((d - d.mean()) ** 2)))


def level_gap(x, take):
    """Median attack (dB) of x minus the untransformed take's: how far off the rig's input level is."""
    return float(np.median(gm.attacks(x)) - np.median(gm.attacks(take)))


def main(out=None):
    ref, _ = gm.read_wav(DI / "di-ref.wav")
    palm, _ = gm.read_wav(DI / "di-palm-b.wav")
    half = len(ref) // 2
    a, b = ref[:half], ref[half:]
    fp = {"ref": gm.fingerprint(ref), "half A": gm.fingerprint(a), "palm": gm.fingerprint(palm),
          "ref+palm": gm.fingerprint(np.concatenate([ref, palm]))}
    guitars_ = {
        "JP70 itself": (lambda f: np.zeros_like(f), 0.0),
        "active pickup (no resonance), -4 dB": (pickup_ratio("active"), -4.0),
        "Strat single coil, -6 dB": (pickup_ratio("single-coil"), -6.0),
        "six-band curve -2 +1.5 0 -1 +4 +3, +5 dB": (bands_curve([-2, 1.5, 0, -1, 4, 3]), 5.0),
    }
    cases = [  # (reference fingerprint, played take, what it isolates)
        ("ref", "ref take", ref, "the same take on both guitars: the guitar alone (the best a same-phrase calibration can do)"),
        ("palm", "palm take", palm, "the same palm-muted take on both guitars"),
        ("half A", "half B", b, "same guitar's other half (content differs a little)"),
        ("ref", "palm take", palm, "palm-muted low notes against open playing (content differs a lot)"),
        ("palm", "ref take", ref, "open playing against the palm-muted take"),
        ("ref+palm", "ref take", ref, "the shipped fingerprint (both takes) against open playing"),
        ("ref+palm", "palm take", palm, "the shipped fingerprint against palm mutes"),
    ]
    rows = []
    for gname, (curve, gain) in guitars_.items():
        ideal_eq, ideal_gain = ideal_match(curve, gain)
        for ref_name, take_name, take, why in cases:
            x = transform(take, curve, gain)
            res = gm.compare(gm.fingerprint(x), fp[ref_name])
            m = res["match"]
            err = np.array(m["eq_db"]) - np.clip(ideal_eq, -6, 6)
            # same-content leftover: the matched take against the untransformed take itself
            row = {
                "guitar": gname, "reference": ref_name, "take": take_name, "isolates": why,
                "ideal_gain": round(ideal_gain, 1), "found_gain": m["gain_db"], "gain_err": round(m["gain_db"] - ideal_gain, 1),
                "ideal_eq": " ".join(f"{v:+.1f}" for v in np.clip(ideal_eq, -6, 6)),
                "found_eq": " ".join(f"{v:+.1f}" for v in m["eq_db"]),
                "eq_err_rms": round(float(np.sqrt(np.mean(err ** 2))), 2), "eq_err_max": round(float(np.abs(err).max()), 2),
                "before_rms": round(left_over(x, {"gain_db": 0, "eq_db": [0] * 6}, take), 2),
                "after_rms": round(left_over(x, m, take), 2),
                "level_before": round(level_gap(x, take), 2), "level_after": round(level_gap(gm.apply_match(x, m), take), 2),
                "quality": res["quality"], "warnings": " | ".join(res["warnings"]),
            }
            rows.append(row)
            print(f"{gname:42} {ref_name:>8} <- {take_name:9}  gain {row['found_gain']:+6.1f} (ideal {ideal_gain:+5.1f})  "
                  f"eq [{row['found_eq']}] vs [{row['ideal_eq']}]  err rms {row['eq_err_rms']:.2f} max {row['eq_err_max']:.2f}  "
                  f"tone {row['before_rms']:.2f} -> {row['after_rms']:.2f}  level {row['level_before']:+.1f} -> {row['level_after']:+.1f} dB  {res['quality']}")
    if out:
        with open(out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
