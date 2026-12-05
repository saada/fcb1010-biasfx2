"""GuitarMood's own tuner (SW10): the dry guitar input, read to a tenth of a cent.

It replaces the Fretwise bar panel while GuitarMood runs: SW10 still mutes the rig through
Qtractor's Tuner Mute, and the board turns into a tuner, with a needle, a strobe, the note and
each string of the guitar plugged in (its profile's `tuning`), at the A4 you set.

How it hears: the same capture as calibration (`pw-record` on the guitar's PipeWire source at
the rig's quantum: calibrate.capture_command). Every 1024 samples (21 ms) the last 8192 (171
ms, two periods of a low A1 and then some) go through YIN for the period, then a phase-vocoder
step refines it. The phase of the strongest of the first three harmonics, measured 1024 samples
apart, gives its frequency to well under a cent where the period alone gives about one
(tests/test_tuner.py). The display takes the median of the last five readings and holds the
last note for a moment after the string stops, as a hardware tuner does.
"""

import json
import math
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from . import calibrate

gm = calibrate.gm
SR = gm.SR
WINDOW, HOP = 8192, 1024
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
A4_RANGE = (425.0, 455.0)
GATE_DB = -60.0       # quieter than this is no string
IN_TUNE_CENTS = 2.0   # the green zone
HOLD_S = 1.2          # the last reading stays this long after the string stops
SETTINGS = Path.home() / ".config/guitarmood/tuner.json"


def note_of(hz, a4=440.0):
    """(name, octave, cents off the nearest equal-tempered note, its midi) of a frequency."""
    m = 69 + 12 * math.log2(hz / a4)
    n = round(m)
    return NOTES[n % 12], n // 12 - 1, (m - n) * 100, n


FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}


def string_targets(tuning, a4=440.0):
    """[{name, midi, hz}] for a tuning like "B E A D G B E" (low to high). The low string sits
    where that many strings put it (six: near E2, seven: B1, eight: F#1); each next string is
    the first note of its name above the one below."""
    names = tuning.split()
    pcs = [NOTES.index(FLATS.get(n, n)) for n in names]
    target = 40 - 5 * (len(names) - 6)
    low = min((o * 12 + pcs[0] for o in range(10)), key=lambda m: abs(m - target))
    out, prev = [], None
    for name, pc in zip(names, pcs):
        midi = low if prev is None else prev + ((pc - prev) % 12 or 12)
        out.append({"name": name, "midi": midi, "hz": a4 * 2 ** ((midi - 69) / 12)})
        prev = midi
    return out


def princarg(x):
    return (x + np.pi) % (2 * np.pi) - np.pi


class Estimator:
    """Feed blocks of samples; read pitch. Pure numpy, no threads (tests drive it directly)."""

    def __init__(self, sr=SR):
        self.sr = sr
        self.buf = np.zeros(WINDOW)
        self.win = np.hanning(WINDOW)
        self.prev_spec = None
        self.pending = np.zeros(0)

    def feed(self, x):
        """-> [(hz or 0, level dBFS)] one per hop completed by these samples."""
        out = []
        self.pending = np.concatenate([self.pending, np.asarray(x, np.float64)])
        while len(self.pending) >= HOP:
            block, self.pending = self.pending[:HOP], self.pending[HOP:]
            self.buf = np.concatenate([self.buf[HOP:], block])
            out.append(self._estimate())
        return out

    def _estimate(self):
        level = 10 * math.log10(np.mean(self.buf[-2048:] ** 2) + 1e-12)
        spec = np.fft.rfft(self.buf * self.win)
        prev, self.prev_spec = self.prev_spec, spec
        if level < GATE_DB:
            return 0.0, level
        f0 = gm.yin(self.buf[None, :], self.sr)[0]
        if not f0 or prev is None:
            return float(f0), level
        # refine: the strongest of harmonics 1-3, by its phase advance over one hop
        df = self.sr / WINDOW
        best, best_mag = None, 0.0
        for k in (1, 2, 3):
            b = int(round(k * f0 / df))
            if b <= 1 or b >= len(spec) - 1:
                continue
            b = b - 1 + int(np.argmax(np.abs(spec[b - 1:b + 2])))
            mag = abs(spec[b])
            if mag > best_mag * (1.0 if k == 1 else 1.6):  # prefer the low harmonics unless one is clearly stronger
                best, best_mag = (k, b), mag
        if best is None:
            return float(f0), level
        k, b = best
        omega = 2 * np.pi * b / WINDOW
        dphi = princarg(np.angle(spec[b]) - np.angle(prev[b]) - omega * HOP)
        fk = (omega + dphi / HOP) * self.sr / (2 * np.pi)
        refined = fk / k
        if abs(1200 * math.log2(refined / f0)) > 30:  # the phase step wrapped or the note changed: keep YIN's
            return float(f0), level
        return float(refined), level


class Tuner:
    """The live tuner in a thread: on_reading gets ~30 dicts a second (see reading())."""

    def __init__(self, on_reading, tuning="B E A D G B E", a4=None):
        self.on_reading = on_reading
        self.tuning = tuning
        self.a4 = a4 or load_a4()
        self.est = Estimator()
        self.history = []
        self.last = None  # (time, reading) of the last pitched reading
        self.in_tune_since = None
        self.tuned = set()  # strings that held in tune this session
        self._stop = threading.Event()
        self.proc = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="tuner")

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def set_a4(self, a4):
        self.a4 = max(A4_RANGE[0], min(A4_RANGE[1], float(a4)))
        save_a4(self.a4)

    def _run(self):
        try:
            self.proc = subprocess.Popen(calibrate.capture_command(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            last_emit = 0.0
            while not self._stop.is_set():
                raw = self.proc.stdout.read(HOP * 4)
                if not raw:
                    break
                for hz, level in self.est.feed(np.frombuffer(raw[: len(raw) // 4 * 4], "<f4")):
                    r = self.reading(hz, level, time.monotonic())
                    now = time.monotonic()
                    if now - last_emit >= 1 / 30:
                        last_emit = now
                        self.on_reading(r)
            if not self._stop.is_set():
                self.on_reading({"error": "the guitar input stopped"})
        except Exception as e:  # noqa: BLE001 - on screen, never silent
            self.on_reading({"error": f"{type(e).__name__}: {e}"})
        finally:
            self.stop()

    def reading(self, hz, level, now):
        """One display state: note, cents, the strings, and whether it's held in tune."""
        strings = string_targets(self.tuning, self.a4)
        if hz > 0:
            self.history = (self.history + [hz])[-5:]
            if len(self.history) >= 3 and abs(1200 * math.log2(hz / float(np.median(self.history)))) > 40:
                self.history = [hz]  # a new note: don't drag the old one along
            hz = float(np.median(self.history))
        else:
            self.history = []
        pitched = hz > 0
        if not pitched and self.last and now - self.last[0] < HOLD_S:
            r = dict(self.last[1], live=False, level_db=round(level, 1))
            return r
        if not pitched:
            self.in_tune_since = None
            return {"live": False, "pitched": False, "level_db": round(level, 1), "a4": self.a4,
                    "strings": [dict(s, cents=None, tuned=i in self.tuned, near=False) for i, s in enumerate(strings)]}
        name, octave, cents, midi = note_of(hz, self.a4)
        # the string it's nearest (within 1.5 semitones), and the cents against that string
        si = min(range(len(strings)), key=lambda i: abs(1200 * math.log2(hz / strings[i]["hz"])))
        s_cents = 1200 * math.log2(hz / strings[si]["hz"])
        near = abs(s_cents) <= 150
        held = False
        if abs(cents) <= IN_TUNE_CENTS:
            self.in_tune_since = self.in_tune_since or now
            held = now - self.in_tune_since >= 0.4
            if held and near and abs(s_cents) <= IN_TUNE_CENTS:
                self.tuned.add(si)
        else:
            self.in_tune_since = None
        r = {"live": True, "pitched": True, "hz": round(hz, 2), "note": name, "octave": octave,
             "cents": round(cents, 1), "inTune": abs(cents) <= IN_TUNE_CENTS, "held": held,
             "level_db": round(level, 1), "a4": self.a4, "string": si if near else -1,
             "stringCents": round(s_cents, 1) if near else None,
             "strings": [dict(s, cents=round(s_cents, 1) if i == si and near else None, tuned=i in self.tuned,
                              near=i == si and near) for i, s in enumerate(strings)]}
        self.last = (now, r)
        return r


def load_a4():
    try:
        return float(json.loads(SETTINGS.read_text()).get("a4", 440.0))
    except (OSError, ValueError):
        return 440.0


def save_a4(a4):
    try:
        data = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
    except (OSError, ValueError):
        data = {}
    data["a4"] = a4
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(data) + "\n")
