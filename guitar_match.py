# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""Calibrate a guitar against the reference guitar the rig is voiced for (experiments D37).

  uv run guitar_match.py fingerprint OUT.json WAV [WAV ...]   a guitar's fingerprint from DI takes
  uv run guitar_match.py compare REF.json WAV [WAV ...]       the match a DI take needs vs REF

The rig is levelled and voiced on the JP70's DI (guitars.py). A new guitar differs in two ways
that matter to an amp capture: how hard it hits (pickup output and the interface's gain knob)
and its pickup's frequency response (resonance, magnets, active electronics). Both are measured
from ordinary playing, so the owner doesn't need test tones or a set phrase:

- **Tone, note for note.** Each 170 ms frame is pitch-tracked (YIN). In a frame with one clear
  pitch, the harmonics k·f0 sample the pickup's response (the string's own spectrum varies with
  the note, so the comparison is made inside the same pitch range). Each harmonic's level,
  relative to its frame's level, goes into a cell: (register = the octave of f0, 1/3-octave
  band). Comparing the new guitar's cells with the reference's in the registers both played
  gives the response difference. Chords and noise don't count; a long-term spectrum covers
  bands where too few notes landed.
- **Level, by the attack.** The rig's gain stages react to how hard notes hit, so the level is
  the median peak of each picked note (10 ms RMS), not the average.
- **The match** is the inverse of the difference, fitted to the six bands of the Guitar Match
  stage (guitars.BANDS, ±6 dB each), plus the gain that puts the matched attacks where the
  reference's are.
"""

import json
import math
import struct
import sys
import time
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guitars  # noqa: E402

SR = 48000
N, HOP = 8192, 2048                        # 171 ms frames: B1's harmonics are 10 bins apart
F0_MIN, F0_MAX = 55.0, 1100.0              # A1 .. C#6
YIN_THRESHOLD = 0.15                       # cumulative-mean-normalised difference: one clear pitch
HARMONIC_MAX_HZ = 9000.0
BAND_CENTERS = [80 * 2 ** (i / 3) for i in range(21)]  # 1/3-octave, 80 Hz .. 8 kHz
REGISTERS = [55.0, 98.0, 165.0, 277.0, 466.0, 1100.0]  # A1-G2, G2-E3, E3-C#4, C#4-A#4, A#4-C#6
MAX_HARMONICS = 40
FLOOR_DB = 45.0                            # harmonics this far under a frame's strongest are noise
MIN_FRAMES = 3                             # frames a note needs on both guitars to be compared
GATE_DB = -55.0                            # frames quieter than this are silence
ENV_WIN = 480                              # 10 ms RMS for attacks
FIT_LO, FIT_HI = 80.0, 8000.0


# ------------------------------------------------------------------ audio in
def read_wav(path):
    """Mono float64 and its rate from a PCM 16/24/32-bit or float32 WAV (channels averaged)."""
    raw = Path(path).read_bytes()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError(f"{path}: not a WAV file")
    i, fmt, data = 12, None, None
    while i + 8 <= len(raw):
        cid, size = raw[i:i + 4], struct.unpack("<I", raw[i + 4:i + 8])[0]
        body = raw[i + 8:i + 8 + size]
        if cid == b"fmt ":
            fmt = struct.unpack("<HHIIHH", body[:16])
            if fmt[0] == 0xFFFE and len(body) >= 26:  # WAVE_FORMAT_EXTENSIBLE: the real tag is the subformat
                fmt = (struct.unpack("<H", body[24:26])[0],) + fmt[1:]
        elif cid == b"data":
            data = body if size != 0xFFFFFFFF and size else raw[i + 8:]  # a stream's header may say 0 / -1
        i += 8 + size + (size & 1)
    if fmt is None or data is None:
        raise ValueError(f"{path}: no fmt/data chunk")
    tag, ch, rate, _, _, bits = fmt
    if tag == 3 and bits == 32:
        x = np.frombuffer(data[: len(data) // 4 * 4], "<f4").astype(np.float64)
    elif tag == 1 and bits == 16:
        x = np.frombuffer(data[: len(data) // 2 * 2], "<i2") / 32768.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(data[: len(data) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) << 8 >> 8) / 8388608.0
    elif tag == 1 and bits == 32:
        x = np.frombuffer(data[: len(data) // 4 * 4], "<i4") / 2147483648.0
    else:
        raise ValueError(f"{path}: unsupported WAV format {tag}/{bits}-bit")
    x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return x, rate


def write_wav(path, x, rate=SR):
    """Mono float32 WAV."""
    x = np.asarray(x, "<f4")
    hdr = b"RIFF" + struct.pack("<I", 36 + x.nbytes) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 1, rate, rate * 4, 4, 32)
    Path(path).write_bytes(hdr + b"data" + struct.pack("<I", x.nbytes) + x.tobytes())


# ------------------------------------------------------------------ analysis
def _frames(x):
    if len(x) < N:
        x = np.pad(x, (0, N - len(x)))
    n = 1 + (len(x) - N) // HOP
    idx = np.arange(N)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx]


def yin(frames, sr=SR):
    """f0 per frame (0 = no single clear pitch), by YIN's cumulative-mean-normalised difference.
    Frames of any width (the tuner uses its own)."""
    width = frames.shape[1]
    W = width // 2
    tmax = min(int(sr / F0_MIN) + 2, W)
    tmin = int(sr / F0_MAX)
    a = frames[:, :W]
    size = 2 * width
    r = np.fft.irfft(np.fft.rfft(frames, size) * np.conj(np.fft.rfft(a, size)), size)[:, :tmax]
    sq = np.concatenate([np.zeros((len(frames), 1)), np.cumsum(frames ** 2, axis=1)], axis=1)
    taus = np.arange(tmax)
    e0 = sq[:, W][:, None]
    et = sq[:, taus + W] - sq[:, taus]
    d = np.maximum(e0 + et - 2 * r, 0)
    d[:, 0] = 0
    cm = np.cumsum(d[:, 1:], axis=1) / np.arange(1, tmax)
    dn = np.ones_like(d)
    dn[:, 1:] = d[:, 1:] / np.maximum(cm, 1e-20)
    f0 = np.zeros(len(frames))
    for i, row in enumerate(dn):
        seg = row[tmin:tmax - 1]
        below = np.flatnonzero(seg < YIN_THRESHOLD)
        if not len(below):
            continue
        t = below[0]
        while t + 1 < len(seg) and seg[t + 1] < seg[t]:  # walk down to the dip's floor
            t += 1
        tau = t + tmin
        y0, y1, y2 = row[tau - 1], row[tau], row[tau + 1]
        den = y0 - 2 * y1 + y2
        tau = tau + (0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0)
        f0[i] = sr / tau
    return f0


def _band_of(freqs):
    edges = np.array(BAND_CENTERS) * 2 ** (-1 / 6)
    edges = np.append(edges, BAND_CENTERS[-1] * 2 ** (1 / 6))
    return np.searchsorted(edges, freqs) - 1  # -1 / 21 = outside


def attacks(x, sr=SR, times=False):
    """Peak levels (dBFS, 10 ms RMS) of each picked note: a rise of 9 dB within 60 ms.
    times=True: also each peak's time (s)."""
    n = len(x) // (ENV_WIN // 2) - 1
    if n < 10:
        return (np.array([]), np.array([])) if times else np.array([])
    hop = ENV_WIN // 2
    idx = np.arange(ENV_WIN)[None, :] + hop * np.arange(n)[:, None]
    env = 10 * np.log10(np.mean(x[idx] ** 2, axis=1) + 1e-12)
    look, hold = 12, 8  # 60 ms back for the rise, +-40 ms for the peak
    peaks, at, last = [], [], -10 ** 9
    for i in range(look, n - hold):
        v = env[i]
        if v < GATE_DB + 15 or i - last < 12:
            continue
        if v - env[i - look:i].min() >= 9 and v >= env[i - hold:i + hold + 1].max():
            peaks.append(v)
            at.append((i * hop + ENV_WIN / 2) / sr)
            last = i
    return (np.array(peaks), np.array(at)) if times else np.array(peaks)


def midi(f):
    return int(round(69 + 12 * math.log2(f / 440.0)))


def note_name(n):
    return "C C# D D# E F F# G G# A A# B".split()[n % 12] + str(n // 12 - 1)


def _harmonics(mag, f0, df):
    """Peak magnitude (dB) of harmonics 1..K of a frame's spectrum. Wound strings are stiff, so
    high harmonics run sharp (the low B's 40th is ~3 f0 above 40·f0): each search starts where
    the last two harmonics' spacing points, not at k·f0."""
    kmax = min(MAX_HARMONICS, int(HARMONIC_MAX_HZ / f0))
    out = np.full(kmax, np.nan)
    half = max(1, int(0.25 * f0 / df))
    prev, step = 0.0, f0
    for k in range(1, kmax + 1):
        guess = prev + step
        if guess > HARMONIC_MAX_HZ:
            break
        c = int(round(guess / df))
        a, b = max(c - half, 1), min(c + half + 1, len(mag))
        if a >= b:
            break
        j = a + int(np.argmax(mag[a:b]))
        out[k - 1] = 20 * np.log10(mag[j] + 1e-20)
        found = j * df
        if 0 < j < len(mag) - 1:  # parabolic peak for the frequency
            y0, y1, y2 = mag[j - 1], mag[j], mag[j + 1]
            den = y0 - 2 * y1 + y2
            found = (j + (0.5 * (y0 - y2) / den if den else 0.0)) * df
        if mag[j] > 4 * np.median(mag[a:b]):  # a real peak: follow it
            if k >= 2:
                step = min(max(found - prev, 0.98 * f0), 1.15 * f0)
            prev = found
        else:  # a null (the pick or the pickup sits on its node): keep the predicted spacing
            prev = guess
    return out


def fingerprint(x, sr=SR):
    """A guitar's fingerprint from a mono DI take (dict, JSON-able): per note played, the median
    level of each harmonic (dB, relative to its frame), plus the picking level and a long-term
    spectrum for display."""
    if sr != SR:
        raise ValueError(f"rate {sr}: the rig runs at {SR} Hz")
    x = np.asarray(x, np.float64)
    fr = _frames(x)
    rms = 10 * np.log10(np.mean(fr ** 2, axis=1) + 1e-20)
    loudest = np.percentile(rms, 95) if len(rms) else GATE_DB
    live = rms > max(GATE_DB, loudest - 35)
    spec = np.abs(np.fft.rfft(fr * np.hanning(N), axis=1))
    df = sr / N
    f0 = np.where(live, yin(fr, sr), 0)
    frame_db = 10 * np.log10(np.sum(spec ** 2, axis=1) + 1e-20)
    per_note = {}
    att, att_t = attacks(x, sr, times=True)
    note_attacks = {}  # the note each attack starts: the pitch 40-200 ms after its peak
    for v, t in zip(att, att_t):
        j0, j1 = int((t + 0.04) * sr / HOP), int((t + 0.2) * sr / HOP)
        f = f0[j0:j1 + 1] if j0 < len(f0) else np.array([])
        f = f[f > 0]
        if len(f):
            note_attacks.setdefault(midi(float(np.median(f))), []).append(float(v))
    for i in np.flatnonzero(f0 > 0):
        per_note.setdefault(midi(f0[i]), []).append(_harmonics(spec[i], f0[i], df) - frame_db[i])
    notes = {}
    for n, rows in sorted(per_note.items()):
        width = max(len(r) for r in rows)
        m = np.full((len(rows), width), np.nan)
        for j, r in enumerate(rows):
            m[j, :len(r)] = r
        cnt = np.sum(np.isfinite(m), axis=0)
        with warnings.catch_warnings():  # a harmonic no frame could read: NaN, on purpose
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(m, axis=0)
        # a harmonic whose median sits this far under the note's strongest is mostly noise.
        # Judged on the medians, so both guitars drop the same ones when they play the same thing.
        med[med < np.nanmax(med) - FLOOR_DB] = np.nan
        cnt[~np.isfinite(med)] = 0
        hits = note_attacks.get(n, [])
        notes[note_name(n)] = {"midi": n, "frames": len(rows), "attacks": len(hits),
                               "attack_db": round(float(np.median(hits)), 2) if hits else None,
                               "h": [None if c < 2 else round(float(v), 2) for v, c in zip(med, cnt)],
                               "n": [int(c) for c in cnt]}
    freqs = np.arange(spec.shape[1]) * df
    pb = _band_of(freqs)
    power = np.mean(spec[live] ** 2, axis=0) if live.any() else np.zeros(spec.shape[1])
    ltas = np.array([10 * np.log10(power[pb == b].mean() + 1e-20) for b in range(len(BAND_CENTERS))])
    fc = np.array(BAND_CENTERS)
    ltas -= ltas[(fc >= 200) & (fc <= 4000)].mean()
    return {
        "version": 2, "rate": sr,
        "seconds": round(len(x) / sr, 1), "live_seconds": round(live.sum() * HOP / sr, 1),
        "pitched_frames": int((f0 > 0).sum()),
        "register_frames": [int(((f0 >= a) & (f0 < b)).sum()) for a, b in zip(REGISTERS, REGISTERS[1:])],
        "notes": notes,
        "ltas": [round(float(v), 2) for v in ltas],
        "attacks": int(len(att)),
        "attack_db": round(float(np.median(att)), 2) if len(att) else None,
        "attack_spread_db": round(float(np.percentile(att, 75) - np.percentile(att, 25)), 2) if len(att) > 3 else None,
        "loud_db": round(float(np.percentile(rms[live], 95)) if live.any() else GATE_DB, 2),
        "peak_dbfs": round(float(20 * np.log10(np.abs(x).max() + 1e-12)), 2),
    }


# ------------------------------------------------------------------ the stage's filters
def _biquad_db(kind, f0, gain_db, q, freqs, sr=SR):
    """|H| in dB of an RBJ cookbook biquad at `freqs`."""
    A = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / sr
    cw, sw = np.cos(w0), np.sin(w0)
    alpha = sw / (2 * q)
    if kind == "bell":
        b = [1 + alpha * A, -2 * cw, 1 - alpha * A]
        a = [1 + alpha / A, -2 * cw, 1 - alpha / A]
    else:
        sa = 2 * np.sqrt(A) * alpha
        if kind == "lowshelf":
            b = [A * ((A + 1) - (A - 1) * cw + sa), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - sa)]
            a = [(A + 1) + (A - 1) * cw + sa, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - sa]
        else:
            b = [A * ((A + 1) + (A - 1) * cw + sa), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - sa)]
            a = [(A + 1) - (A - 1) * cw + sa, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - sa]
    z = np.exp(-1j * 2 * np.pi * np.asarray(freqs, float) / sr)
    h = (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return 20 * np.log10(np.abs(h))


BAND_Q = [0.71, 1.0, 1.0, 1.0, 1.4, 0.71]  # tone3000.EQ_BANDS' Q, so the stage reads like a voicing


def octaves(q):
    """A bell's Q as a bandwidth in octaves (fil4's bandwidth ports)."""
    return 2 / math.log(2) * math.asinh(1 / (2 * q))


def response_db(eq_db, freqs):
    """The stage's EQ (six bands, `eq_db` gains) in dB at `freqs`."""
    out = np.zeros(len(freqs))
    for (kind, f0), q, g in zip(guitars.BANDS, BAND_Q, eq_db):
        if g:
            out += _biquad_db(kind, f0, g, q, freqs)
    return out


def apply_match(x, match, sr=SR):
    """The match applied to a take (zero-phase, by FFT): what the stage does to its magnitude."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    f[0] = 1.0
    gain = 10 ** ((response_db(match["eq_db"], f) + match["gain_db"]) / 20)
    return np.fft.irfft(spec * gain, len(x))


def fit_bands(target, weights, limit=guitars.EQ_LIMIT):
    """Six band gains whose summed response best follows `target` (dB at BAND_CENTERS)."""
    fc = np.array(BAND_CENTERS)
    basis = np.stack([_biquad_db(k, f0, 3.0, q, fc) / 3.0 for (k, f0), q in zip(guitars.BANDS, BAND_Q)], axis=1)
    w = np.sqrt(np.asarray(weights, float))
    free = np.ones(len(guitars.BANDS), bool)
    g = np.zeros(len(guitars.BANDS))
    for _ in range(len(guitars.BANDS)):  # clamp the band that overshoots most, refit the others
        resid = np.asarray(target, float) - basis[:, ~free] @ g[~free]
        A = basis[:, free] * w[:, None]
        lam = 0.05 * np.eye(free.sum())
        g[free] = np.linalg.solve(A.T @ A + lam, A.T @ (resid * w))
        over = np.flatnonzero(free & (np.abs(g) > limit))
        if not len(over):
            break
        j = over[np.argmax(np.abs(g[over]))]
        g[j], free[j] = math.copysign(limit, g[j]), False
    return g


# ------------------------------------------------------------------ compare
def pairs(new, ref):
    """Harmonic-level differences of the notes both guitars played (exact note, or a semitone
    off at half weight): [(group, freq, new - ref dB, weight)]. A group is one note pair."""
    out, group = [], 0
    by_midi = {v["midi"]: v for v in ref["notes"].values() if v["frames"] >= MIN_FRAMES}
    for v in new["notes"].values():
        if v["frames"] < MIN_FRAMES:
            continue
        for off, wt in ((0, 1.0), (-1, 0.5), (1, 0.5)):
            r = by_midi.get(v["midi"] + off)
            if r is None:
                continue
            f0 = 440 * 2 ** ((v["midi"] + off / 2 - 69) / 12)
            rows = []
            for k, (a, na, b, nb) in enumerate(zip(v["h"], v["n"], r["h"], r["n"]), 1):
                if a is None or b is None:
                    continue
                f = k * f0
                fw = 0.5 if f < 70 or f > 7000 else 1.0
                rows.append((group, f, a - b, wt * fw * math.sqrt(min(na, nb))))
            if len(rows) >= 4:
                out += rows
                group += 1
            if off == 0 and rows:
                break  # the exact note is there: no need for its neighbours
    return out


def _basis(freqs):
    return np.stack([_biquad_db(k, f0, 3.0, q, freqs) / 3.0 for (k, f0), q in zip(guitars.BANDS, BAND_Q)], axis=1)


def fit_pairs(rows, limit=guitars.EQ_LIMIT, ridge=1.0):
    """The six band gains R (new relative to ref) and one level per note pair that best explain
    the differences: d = c_note + R(f). Each note's own level drops out (the frames were picked
    differently), so only the shape is left. Returns (R, residual dB, centred differences)."""
    g_ids = np.array([r[0] for r in rows])
    f = np.array([r[1] for r in rows])
    d = np.array([r[2] for r in rows])
    w = np.array([r[3] for r in rows])
    B = _basis(f)
    # centre every group (its weighted mean) = solve the per-note levels exactly
    dc, Bc = d.copy(), B.copy()
    for g in np.unique(g_ids):
        m = g_ids == g
        ww = w[m] / w[m].sum()
        dc[m] -= ww @ d[m]
        Bc[m] -= ww @ B[m]
    sw = np.sqrt(w)
    free = np.ones(B.shape[1], bool)
    R = np.zeros(B.shape[1])
    for _ in range(B.shape[1]):
        resid = dc - Bc[:, ~free] @ R[~free]
        A = Bc[:, free] * sw[:, None]
        R[free] = np.linalg.solve(A.T @ A + ridge * np.eye(free.sum()), A.T @ (resid * sw))
        over = np.flatnonzero(free & (np.abs(R) > limit))
        if not len(over):
            break
        j = over[np.argmax(np.abs(R[over]))]
        R[j], free[j] = math.copysign(limit, R[j]), False
    res = dc - Bc @ R
    return R, float(np.sqrt(np.average(res ** 2, weights=w))), (f, dc, w)


def binned(f, d, w):
    """Weighted mean of centred differences per 1/3-octave band (None where nothing landed)."""
    b = _band_of(f)
    out = []
    for i in range(len(BAND_CENTERS)):
        m = b == i
        out.append(round(float(np.average(d[m], weights=w[m])), 2) if m.sum() >= 3 else None)
    return out


LEVEL_NEIGHBOURS = ((0, 1.0), (1, 0.5), (2, 0.25))  # semitones away, weight


def note_level(new, ref):
    """How much harder the new guitar hits (dB), from the attacks of notes both guitars picked:
    the weighted median of the per-note differences. (None, n) if fewer than 2 notes pair up.
    A note pairs with the same note on the reference, else with its neighbours a semitone away
    (half weight), else two (quarter weight): a guitar in another tuning (C standard against the
    JP70's B standard) shares few exact notes, and a note's attack barely changes a semitone or
    two along the same string."""
    by_midi = {r["midi"]: r for r in ref["notes"].values() if r.get("attack_db") is not None and r["attacks"] >= 2}
    diffs, weights, paired = [], [], 0
    for v in new["notes"].values():
        if v.get("attack_db") is None or v["attacks"] < 2:
            continue
        for dist, wt in LEVEL_NEIGHBOURS:
            hits = [by_midi[m] for m in {v["midi"] - dist, v["midi"] + dist} if m in by_midi]
            if hits:
                for r in hits:
                    diffs.append(v["attack_db"] - r["attack_db"])
                    weights.append(wt * min(v["attacks"], r["attacks"]))
                paired += 1
                break
    if paired < 2:
        return None, paired
    order = np.argsort(diffs)
    cum = np.cumsum(np.array(weights)[order])
    return float(np.array(diffs)[order][np.searchsorted(cum, cum[-1] / 2)]), paired


def compare(new, ref):
    """The match that makes `new` reach the rig like `ref` (fingerprints), plus how sure we are."""
    rows = pairs(new, ref)
    groups = len({r[0] for r in rows})
    warnings = []
    fc = np.array(BAND_CENTERS)
    if groups:
        R, resid, (f, dc, w) = fit_pairs(rows)
        measured = binned(f, dc, w)
    else:
        R, resid, measured = np.zeros(len(guitars.BANDS)), None, [None] * len(BAND_CENTERS)
        warnings.append("no note was played on both guitars: the tone is left flat, only the level is matched")
    eq = -R
    # level: the matched attacks where the reference's are. The EQ moves the level too: weigh its
    # response by the new guitar's own spectrum to get that.
    p = 10 ** (np.array(new["ltas"]) / 10)
    eq_level = 10 * np.log10(np.sum(p * 10 ** (response_db(eq, fc) / 10)) / np.sum(p))
    level, level_notes = note_level(new, ref)
    if level is not None:
        gain = -level - eq_level
    elif new.get("attack_db") is not None and ref.get("attack_db") is not None:
        level = new["attack_db"] - ref["attack_db"]
        gain = -level - eq_level
        warnings.append("no note was picked on both guitars: the level compares all attacks, so it depends on what was played")
    else:
        level = new["loud_db"] - ref["loud_db"]
        gain = -level - eq_level
        warnings.append("no picked notes found: level matched on the loudest frames instead")
    if new["peak_dbfs"] > -1.0:
        warnings.append(f"the input clipped ({new['peak_dbfs']:+.1f} dBFS): turn the interface's gain down and calibrate again")
    if new["live_seconds"] < 15:
        warnings.append(f"only {new['live_seconds']:.0f} s of playing: 30 s or more is steadier")
    if abs(gain) > guitars.GAIN_LIMIT:
        warnings.append(f"the level is {gain:+.1f} dB off, past the stage's ±{guitars.GAIN_LIMIT:.0f} dB: set the interface's gain")
    if int(np.sum(np.abs(eq) >= guitars.EQ_LIMIT - 1e-6)):
        warnings.append(f"a band sits at the ±{guitars.EQ_LIMIT:.0f} dB cap: the guitar is further from the reference than the stage closes")
    shared = sorted({n for n, v in new["notes"].items() if v["frames"] >= MIN_FRAMES and n in ref["notes"]
                     and ref["notes"][n]["frames"] >= MIN_FRAMES}, key=lambda n: new["notes"][n]["midi"])
    quality = "good" if groups >= 6 else "fair" if groups >= 3 else "low"  # 7 open strings = good
    if quality != "good":
        warnings.append(f"only {groups} note(s) in common with the reference take: play open strings and a few frets on every string")
    return {
        "match": guitars.clean_match({"gain_db": gain, "eq_db": list(eq)}),
        "measured_db": measured,
        "residual_db": None if resid is None else round(resid, 2),
        "notes_shared": shared, "note_pairs": groups,
        "level_db": None if level is None else round(float(level), 2), "level_notes": level_notes,
        "eq_level_db": round(float(eq_level), 2),
        "quality": quality,
        "warnings": warnings,
        "reference": ref.get("guitar", guitars.REFERENCE),
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "seconds": new["live_seconds"], "attacks": new["attacks"], "pitched_frames": new["pitched_frames"],
    }


def match_for(new, level_db, eq_db=None):
    """The stage's match: `eq_db` (or flat) and the gain that puts the new guitar's attacks, after
    that EQ, where the reference's are (`level_db` = how much harder the new guitar hits)."""
    eq = list(eq_db) if eq_db is not None else [0.0] * len(guitars.BANDS)
    p = 10 ** (np.array(new["ltas"]) / 10)
    fc = np.array(BAND_CENTERS)
    eq_level = 10 * np.log10(np.sum(p * 10 ** (response_db(eq, fc) / 10)) / np.sum(p))
    return guitars.clean_match({"gain_db": -level_db - eq_level, "eq_db": eq})


def calibrate(new, ref, tone_ref=None):
    """GuitarMood's calibration. `ref` = the reference guitar's shipped fingerprint (the level every
    preset was set at); `tone_ref` = a take of the reference guitar playing the same phrase, if the
    owner recorded one (tone is only trusted from the same phrase, experiments D37)."""
    level = compare(new, ref)
    out = {k: level[k] for k in ("level_db", "level_notes", "seconds", "attacks", "pitched_frames", "at")}
    out["warnings"] = [w for w in level["warnings"] if not w.startswith(("a band sits", "only ", "no note was played on both"))
                       or w.startswith("only ") and " s of playing" in w]
    out["quality"] = "good" if level["level_notes"] >= 4 else "fair" if level["level_notes"] >= 2 else "low"
    if out["quality"] == "low":
        out["warnings"].append("few notes in common with the reference: pick the open strings and play some low riffs too")
    lv = level["level_db"] if level["level_db"] is not None else 0.0
    out["matches"] = {"level": match_for(new, lv)}
    out["tone"] = None
    if tone_ref is not None:
        tone = compare(new, tone_ref)
        out["tone"] = {k: tone[k] for k in ("measured_db", "residual_db", "notes_shared", "note_pairs", "quality")}
        if tone["note_pairs"] >= 3:
            out["matches"]["tone"] = match_for(new, lv, tone["match"]["eq_db"])
        else:
            out["warnings"].append("the tone reference shares too few notes with this take: play the same phrase on both")
    out["level_db"] = None if level["level_db"] is None else round(lv, 2)
    return out


# ------------------------------------------------------------------ noise (the Guitar Gate, D45)
NOISE_WINDOW = 0.05     # s: the input meter's 50 ms RMS
NOISE_RANG_DB = 12.0    # a window this far over the capture's quiet end = a string rang
NOISE_MIN_SECONDS = 1.5


def noise_windows(x, sr=SR):
    w = int(NOISE_WINDOW * sr)
    n = len(x) // w
    return 20 * np.log10(np.sqrt((np.asarray(x[: n * w], np.float64).reshape(n, w) ** 2).mean(1)) + 1e-12)


def idle_floor(db):
    """The idle noise's loud end (dBFS): p90 of the windows within 10 dB of the quietest 5 %.
    Strings muted, that is the noise's top; in played audio, the gaps' (plus some decays)."""
    quiet = db[db < np.percentile(db, 5) + 10]
    return float(np.percentile(quiet, 90))


def noise_gate(x, sr=SR):
    """The Guitar Gate threshold from a capture of the guitar with its strings muted (D45):
    {floor_db, threshold_db, quiet_db, max_db, seconds, ok, warning}. Not ok = a string rang or
    the capture is too short: measure again rather than gate notes."""
    db = noise_windows(x, sr)
    seconds = len(x) / sr
    if len(db) == 0:
        return {"ok": False, "warning": "no audio came in", "seconds": round(seconds, 1)}
    floor = idle_floor(db)
    out = {"floor_db": round(floor, 1), "threshold_db": guitars.gate_for(floor),
           "quiet_db": round(float(np.percentile(db, 5)), 1), "max_db": round(float(db.max()), 1),
           "seconds": round(seconds, 1), "ok": True, "warning": ""}
    rang = float((db > floor + NOISE_RANG_DB).mean())
    if seconds < NOISE_MIN_SECONDS:
        out |= {"ok": False, "warning": f"only {seconds:.1f} s: hold the strings quiet a little longer"}
    elif rang > 0.1:
        out |= {"ok": False, "warning": f"a string rang ({rang:.0%} of the time, up to {db.max():.0f} dBFS): "
                                        "rest your hand on the strings and measure again"}
    return out


def reference_fingerprint(gid=guitars.REFERENCE):
    """The reference guitar's fingerprint: the DI takes every preset was levelled on."""
    return json.loads((guitars.SHIPPED / f"{gid}.fingerprint.json").read_text())


def tone_reference(gid=guitars.REFERENCE):
    """A same-phrase take of the reference guitar, recorded from GuitarMood (None if there isn't one)."""
    path = guitars.user_dir() / f"{gid}.take.json"
    return json.loads(path.read_text()) if path.exists() else None


def save_tone_reference(fp, gid=guitars.REFERENCE):
    guitars._write(guitars.user_dir() / f"{gid}.take.json", json.dumps(fp) + "\n")


def main(argv):
    if len(argv) >= 3 and argv[0] == "fingerprint":
        x = np.concatenate([read_wav(p)[0] for p in argv[2:]])
        fp = fingerprint(x)
        fp["sources"] = [Path(p).name for p in argv[2:]]
        Path(argv[1]).write_text(json.dumps(fp, indent=1) + "\n")
        print(f"{argv[1]}: {fp['live_seconds']} s playing, {fp['pitched_frames']} pitched frames "
              f"{fp['register_frames']}, {len(fp['notes'])} notes, {fp['attacks']} attacks at {fp['attack_db']} dBFS (median)")
    elif len(argv) >= 3 and argv[0] == "compare":
        ref = json.loads(Path(argv[1]).read_text())
        x = np.concatenate([read_wav(p)[0] for p in argv[2:]])
        print(json.dumps(compare(fingerprint(x), ref), indent=1))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
