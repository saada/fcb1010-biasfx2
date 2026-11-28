# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""Live and passive: is the rig's output really pitch shifted? (experiments D35)

  uv run experiments/pitch_probe.py [SECONDS] [OUT_DIR]

Records the dry guitar (the Scarlett's Input 2) and the rig's processed bus (Qtractor:Rig/out_1)
side by side while you play, then compares their pitch frame by frame. Nothing is played into
the rig. Two pw-record nodes, linked by hand and stopped at the end.
"""
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

DRY_PORT = "alsa_input.usb-Focusrite_Scarlett_2i2_USB_Y87FWJD9C87DEF-00.HiFi__Mic2__source:capture_MONO"
WET_PORT = "Qtractor:Rig/out_1"
RATE = 48000


def record(seconds, out):
    out.mkdir(parents=True, exist_ok=True)
    procs = {}
    for name, port in (("dry", DRY_PORT), ("wet", WET_PORT)):
        node = f"pitch-probe-{name}"
        procs[name] = subprocess.Popen(["pw-record", "--target", "0", "--rate", str(RATE), "--channels", "1",
                                        "-P", f"{{ node.name = \"{node}\" }}", str(out / f"{name}.wav")])
    time.sleep(1.0)
    for name, port in (("dry", DRY_PORT), ("wet", WET_PORT)):
        subprocess.run(["pw-link", port, f"pitch-probe-{name}:input_MONO"], check=True)
    print(f"recording {seconds:g} s: play single notes, let them ring", flush=True)
    time.sleep(seconds)
    for p in procs.values():
        p.terminate()
    for p in procs.values():
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:  # never leave a recorder linked to the rig
            p.kill()
            p.wait()


def f0(frame, lo=70.0, hi=1000.0):
    """Autocorrelation pitch of one frame, or None if it isn't clearly periodic."""
    frame = frame - frame.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(frame, 2 * len(frame))) ** 2)[:len(frame)]
    if ac[0] <= 0:
        return None
    a, b = int(RATE / hi), int(RATE / lo)
    lag = a + int(np.argmax(ac[a:b]))
    if ac[lag] / ac[0] < 0.5:
        return None
    y0, y1, y2 = ac[lag - 1], ac[lag], ac[lag + 1]  # parabolic peak, within one sample
    denom = y0 - 2 * y1 + y2
    shift = 0.5 * (y0 - y2) / denom if denom else 0.0
    return RATE / (lag + max(-0.5, min(0.5, shift)))


def compare(out):
    dry, _ = sf.read(out / "dry.wav")
    wet, _ = sf.read(out / "wet.wav")
    n = min(len(dry), len(wet))
    dry, wet = dry[:n], wet[:n]
    size, hop, diffs = 4096, 2048, []
    gate = 0.1 * max(np.abs(dry).max(), 1e-9)
    for i in range(0, n - size, hop):
        d, w = dry[i:i + size], wet[i:i + size]
        if np.abs(d).max() < gate:
            continue
        fd, fw = f0(d), f0(w)
        if fd and fw:
            st = 12 * math.log2(fw / fd)
            diffs.append(st - 12 * round(st / 12))  # an octave error in either is not a shift
    if not diffs:
        print("no frames where both the guitar and the rig were clearly pitched: play single notes")
        return None
    diffs = np.array(diffs)
    med = float(np.median(diffs))
    print(f"{len(diffs)} pitched frames: rig output vs dry guitar, median {med:+.2f} semitones "
          f"(25-75%: {np.percentile(diffs, 25):+.2f} .. {np.percentile(diffs, 75):+.2f})")
    return med


if __name__ == "__main__":
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 10
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.home() / "Music/fcb-rig/pitch-probe"
    record(seconds, out)
    compare(out)
