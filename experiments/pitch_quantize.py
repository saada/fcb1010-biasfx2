# /// script
# requires-python = ">=3.10"
# dependencies = ["pedalboard>=0.9.26", "numpy"]
# ///
"""Offline: how TONE3000's pitch shifter quantizes pitchSemitones values a 7-bit CC can reach."""
import math
import os
import sys
from pathlib import Path

import numpy as np

sandbox = Path(sys.argv[1])
(sandbox / ".config").mkdir(parents=True, exist_ok=True)
vst3 = Path.home() / ".vst3/TONE3000.vst3"
os.environ["HOME"], os.environ["XDG_CONFIG_HOME"] = str(sandbox), str(sandbox / ".config")
import pedalboard  # noqa: E402

RATE, F0 = 48000, 220.0
plugin = pedalboard.load_plugin(str(vst3))
names = {k: v for k, v in plugin.parameters.items() if "pitch" in k}
print("pitch params:", {k: (v.raw_value, str(v)) for k, v in names.items()})
p_on, p_st, p_step = (next(v for k, v in names.items() if k.replace("_", "").lower() == n)
                      for n in ("pitchenabled", "pitchsemitones", "pitchstep"))
t = np.arange(int(RATE * 2.0)) / RATE
x = (0.3 * np.sin(2 * math.pi * F0 * t)).astype(np.float32)
x = np.stack([x, x])


def measure(raw):
    p_on.raw_value, p_step.raw_value, p_st.raw_value = 1.0, 1.0, raw
    plugin.process(np.zeros((2, 4800), np.float32), RATE, reset=False)
    y = plugin.process(x, RATE, reset=False)[0][RATE // 2:]
    w = np.hanning(len(y))
    spec = np.abs(np.fft.rfft(y * w, 8 * len(y)))
    f = np.fft.rfftfreq(8 * len(y), 1 / RATE)[np.argmax(spec)]
    return 12 * math.log2(f / F0) if f > 0 else float("nan")


for cc in (58, 60, 61, 62, 63, 64, 65, 66, 67, 69):
    raw = cc / 127
    print(f"cc {cc:3d} -> raw {raw:.4f} = {raw * 48 - 24:+.3f} st -> measured {measure(raw):+.2f} st")
for st in (-2, -1, 1, 2):
    print(f"exact {st:+d} st -> measured {measure((st + 24) / 48):+.2f} st")
