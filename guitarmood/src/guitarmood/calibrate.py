"""Calibrating a guitar from GuitarMood: listen to the guitar input while the owner plays, then
measure it against the reference guitar (guitar_match.calibrate, experiments D37).

The capture is `pw-record` on the guitar's own PipeWire source, raw float32 mono at 48 kHz and
at the rig's quantum (qtractor_rig.QUANTUM): a stream at another latency is what made OBS's
capture distort the Scarlett (D36). It reads the dry input, before the Guitar Match stage, so
the result doesn't depend on the match that's on now. GUITARMOOD_CAPTURE_SOURCE runs another
command that writes the same raw samples (tests, or `cat take.f32`).
"""

import os
import shlex
import subprocess
import threading
import time

import numpy as np

from .board import qr  # also puts the rig repo on sys.path

import guitar_match as gm  # noqa: E402
import guitars  # noqa: E402

SR = gm.SR
PLAY_SECONDS = 30.0   # playing (not silence) the calibration waits for
MAX_SECONDS = 120.0   # and the most it will listen
PROGRESS_EVERY = 0.1  # s between progress reports
INSTRUCTIONS = ("Pick each open string 4 times, lowest to highest, in whatever tuning you are in, then play your usual riffs: "
                "palm mutes, open chords, a few single notes up the neck. Normal picking.")


def capture_command():
    if src := os.environ.get("GUITARMOOD_CAPTURE_SOURCE"):
        return shlex.split(src)
    try:
        node = qr.guitar_source()
    except SystemExit as e:  # qtractor_rig reports with sys.exit
        raise RuntimeError(str(e) or "guitar input not found") from None
    return ["pw-record", "--target", node, "--rate", str(SR), "--channels", "1", "--format", "f32",
            "--latency", str(qr.QUANTUM), "--raw", "-"]


class Calibration:
    """One calibration run in a thread. on_progress gets dicts:
      {"phase": "listening", "played", "target", "elapsed", "level_db", "peak_db", "note"}
      {"phase": "analysing"} / {"phase": "done", "result"} / {"phase": "error", "detail"} / {"phase": "cancelled"}
    """

    def __init__(self, guitar_id, on_progress, play_seconds=PLAY_SECONDS, max_seconds=MAX_SECONDS):
        self.guitar_id = guitar_id
        self.on_progress = on_progress
        self.play_seconds, self.max_seconds = play_seconds, max_seconds
        self._finish = threading.Event()
        self._cancel = threading.Event()
        self.proc = None
        self.samples = None
        self.fingerprint = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="calibrate")

    def start(self):
        self.thread.start()
        return self

    def finish(self):
        """Stop listening now and analyse what was played."""
        self._finish.set()

    def cancel(self):
        self._cancel.set()
        self._finish.set()

    def _stop_proc(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def _run(self):
        try:
            x = self._listen()
            if self._cancel.is_set():
                return self.on_progress({"phase": "cancelled"})
            self.on_progress({"phase": "analysing"})
            self.samples = x
            self.fingerprint = gm.fingerprint(x)
            result = gm.calibrate(self.fingerprint, gm.reference_fingerprint(),
                                  None if self.guitar_id == guitars.REFERENCE else gm.tone_reference())
            result["guitar"] = self.guitar_id
            result["peak_dbfs"] = self.fingerprint["peak_dbfs"]
            self.on_progress({"phase": "done", "result": result})
        except Exception as e:  # noqa: BLE001 - show it on screen, never die silently
            self.on_progress({"phase": "error", "detail": f"{type(e).__name__}: {e}"})
        finally:
            self._stop_proc()

    def _listen(self):
        cmd = capture_command()
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        chunks, played, started, last = [], 0.0, time.monotonic(), 0.0
        block = int(SR * PROGRESS_EVERY) * 4
        peak_hold, note, report = -120.0, "", None
        while not self._finish.is_set():
            raw = self.proc.stdout.read(block)
            if not raw:
                break
            x = np.frombuffer(raw[: len(raw) // 4 * 4], "<f4").astype(np.float64)
            chunks.append(x)
            rms = 10 * np.log10(np.mean(x ** 2) + 1e-12)
            peak = 20 * np.log10(np.abs(x).max() + 1e-12)
            peak_hold = max(peak, peak_hold - 1.5)
            if rms > gm.GATE_DB + 10:
                played += len(x) / SR
                if len(chunks) % 3 == 0:  # the note under the fingers, now and then (one YIN frame)
                    tail = np.concatenate(chunks[-25:])[-gm.N:]
                    if len(tail) == gm.N:
                        f0 = gm.yin(tail[None, :])[0]
                        note = gm.note_name(gm.midi(f0)) if f0 > 0 else ""
            elapsed = time.monotonic() - started
            report = {"phase": "listening", "played": round(played, 1), "target": self.play_seconds,
                      "elapsed": round(elapsed, 1), "level_db": round(float(rms), 1),
                      "peak_db": round(float(peak_hold), 1), "note": note}
            if elapsed - last >= PROGRESS_EVERY or played >= self.play_seconds:
                last = elapsed
                self.on_progress(report)
                report = None
            if played >= self.play_seconds or elapsed >= self.max_seconds:
                break
        if chunks and report:  # the last block's state, even if it came in faster than a report
            self.on_progress(report)
        self._stop_proc()
        if not chunks:
            raise RuntimeError("no audio came in from the guitar input")
        return np.concatenate(chunks)


NOISE_SECONDS = 3.0
NOISE_INSTRUCTIONS = "Rest your hand on the strings so nothing rings, volume up, and keep still."


class NoiseMeasure(Calibration):
    """Measure a guitar's idle noise for the Guitar Gate (guitar_match.noise_gate, D45): listen
    NOISE_SECONDS with the strings muted. on_progress gets {"phase": "listening", "elapsed",
    "target", "level_db"}, then {"phase": "done", "result"} / "error" / "cancelled"."""

    def __init__(self, guitar_id, on_progress, seconds=NOISE_SECONDS):
        super().__init__(guitar_id, on_progress)
        self.seconds = seconds
        self.thread.name = "noise"

    def _run(self):
        try:
            x = self._listen_for(self.seconds)
            if self._cancel.is_set():
                return self.on_progress({"phase": "cancelled"})
            result = gm.noise_gate(x) | {"guitar": self.guitar_id, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            self.on_progress({"phase": "done", "result": result})
        except Exception as e:  # noqa: BLE001
            self.on_progress({"phase": "error", "detail": f"{type(e).__name__}: {e}"})
        finally:
            self._stop_proc()

    def _listen_for(self, seconds):
        self.proc = subprocess.Popen(capture_command(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        chunks, got = [], 0
        block = int(SR * PROGRESS_EVERY) * 4
        while not self._finish.is_set() and got < seconds * SR:
            raw = self.proc.stdout.read(block)
            if not raw:
                break
            x = np.frombuffer(raw[: len(raw) // 4 * 4], "<f4").astype(np.float64)
            chunks.append(x)
            got += len(x)
            self.on_progress({"phase": "listening", "elapsed": round(got / SR, 1), "target": seconds,
                              "level_db": round(float(10 * np.log10(np.mean(x ** 2) + 1e-12)), 1)})
        self._stop_proc()
        if not chunks:
            raise RuntimeError("no audio came in from the guitar input")
        return np.concatenate(chunks)[: int(seconds * SR)]


def apply_gate(result, guitar):
    """Save a noise measurement as the guitar's (its selected voice's) gate and return the guitar."""
    if not result.get("ok"):
        raise ValueError(result.get("warning") or "the measurement didn't work")
    g = dict(guitar)
    g["gate"] = {k: result[k] for k in ("threshold_db", "floor_db", "at")}
    return guitars.save(g)


def apply(result, guitar, mode="level", name=None):
    """Save a calibration into a guitar profile and return it. mode: "level" (the guitar keeps its
    own tone, only its level is matched) or "tone" (level + the same-phrase tone match).
    `name` makes a new guitar instead of updating `guitar`."""
    match = result["matches"].get(mode) or result["matches"]["level"]
    g = dict(guitar)
    if name:
        g = {k: v for k, v in g.items() if k in ("strings", "tuning", "scale")}
        g |= {"id": guitars.new_id(name), "name": name, "setting": "", "notes": "Made in GuitarMood."}
    g["match"] = match
    g["calibration"] = {k: result.get(k) for k in ("at", "level_db", "level_notes", "quality", "seconds", "attacks",
                                                     "peak_dbfs", "warnings")} | {"mode": mode if mode in result["matches"] else "level"}
    if result.get("tone"):
        g["calibration"]["tone"] = result["tone"]
    return guitars.save(g)
