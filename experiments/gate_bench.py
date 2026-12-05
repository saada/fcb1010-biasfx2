# /// script
# dependencies = ["numpy"]
# ///
"""D45 bench: the Guitar Gate (LSP Gate Stereo) offline on a dry DI capture.

Runs the installed plugin through experiments/lv2host.py with the same port values
qtractor_rig.GUITAR_GATE gives the session, and reports per 50 ms window how much it takes off
the guitar's idle noise, its note decays and its playing. A threshold sweep shows where the gate
starts to eat decays. The capture is a WAV of the raw guitar input (pw-record of the interface).

  uv run experiments/gate_bench.py PLAYED.wav [--csv sweep.csv] [--idle IDLE.wav --margin-csv margin.csv]

--idle: the guitar's idle noise alone (strings muted). Each margin over its loud end is played
after the first second of PLAYED (a phrase, then silence), and the gate's reduction on the
noise from 300 ms after the phrase is reported: median, and the worst window (a reopening).
"""

import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lv2host import Plugin  # noqa: E402
from guitar_match import idle_floor, read_wav  # noqa: E402

TTL = Path("/usr/lib/lv2/lsp-plugins.lv2/gate_stereo.ttl")
SO = "/usr/lib/lv2/lsp-plugins.lv2/lsp-plugins-lv2.so"
WINDOW = 0.05


def ports(ttl=TTL):
    """{index: (kind, default)} for every port: kind is audio_in/audio_out/control_in/control_out/atom."""
    text = ttl.read_text().split("lv2:port", 1)[1]
    out = {}
    for block in re.split(r"\]\s*,\s*\[", text):
        m = re.search(r"lv2:index\s+(\d+)", block)
        if not m:
            continue
        i = int(m.group(1))
        is_in = "lv2:InputPort" in block
        if "AtomPort" in block:
            kind = "atom"
        elif "AudioPort" in block:
            kind = "audio_in" if is_in else "audio_out"
        else:
            kind = "control_in" if is_in else "control_out"
        d = re.search(r"lv2:default\s+(-?[\d.e]+)", block)
        out[i] = (kind, float(d.group(1)) if d else 0.0)
    return out


def gate(params):
    """An instance of the plugin with qtractor_rig's port values (index -> value) over the defaults."""
    p = ports()
    controls = {i: params.get(i, d) for i, (k, d) in p.items() if k == "control_in"}
    return Plugin(SO, "http://lsp-plug.in/plugins/lv2/gate_stereo", audio_in=[0, 1], audio_out=[2, 3],
                  controls=controls, control_out=[i for i, (k, _) in p.items() if k == "control_out"],
                  atom_in=[i for i, (k, _) in p.items() if k == "atom"], options=True)


def window_db(x, sr):
    w = int(WINDOW * sr)
    n = len(x) // w
    return 20 * np.log10(np.sqrt((x[: n * w].reshape(n, w).astype(np.float64) ** 2).mean(1)) + 1e-12)


def run(x, params, sr=48000):
    g = gate({i: v for i, (_, v) in params.items()})
    y = g.process(x)
    g.close()
    return y


def classes(rx, noise_db):
    """Window masks: idle noise (under the idle floor's loud end), decays (8 dB over it up to -45 dBFS),
    playing (over -40 dBFS)."""
    return {"noise": rx <= noise_db, "decay": (rx > noise_db + 8) & (rx < -45), "play": rx > -40}


def main():
    import qtractor_rig as qr
    import guitars

    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--csv")
    ap.add_argument("--idle")
    ap.add_argument("--margin-csv")
    a = ap.parse_args()
    x, sr = read_wav(a.wav)
    x = x.astype(np.float32)
    rx = window_db(x, sr)
    floor = idle_floor(rx)
    masks = classes(rx, floor)
    print(f"{a.wav}: {len(x) / sr:.1f} s, idle noise loud end {floor:.1f} dBFS, "
          f"windows noise/decay/play {[int(m.sum()) for m in masks.values()]}")
    rows = []
    for th in range(-72, -43, 3):
        y = run(x, qr.gate_params(th), sr)
        d = np.maximum(window_db(y, sr), -150) - rx
        row = {"threshold_db": th, **{f"{k}_db": round(float(np.median(d[m])), 1) if m.any() else "" for k, m in masks.items()},
               "play_min_db": round(float(d[masks["play"]].min()), 2) if masks["play"].any() else ""}
        rows.append(row)
        print(row)
    print("gate_for this floor:", guitars.gate_for(floor))
    write(a.csv, rows)
    if a.idle:
        idle, _ = read_wav(a.idle)
        idle_db = window_db(idle.astype(np.float32), sr)
        loud = idle_floor(idle_db)
        sig = np.concatenate([x[:sr], idle]).astype(np.float32)
        rs = window_db(sig, sr)
        start = int(1.3 / WINDOW)
        print(f"{a.idle}: {len(idle) / sr:.1f} s idle, loud end {loud:.1f} dBFS")
        rows = []
        for margin in (4, 6, 8, 10, 12, 14):
            th = guitars.gate_from_cc(guitars.gate_cc(loud + margin))
            d = (np.maximum(window_db(run(sig, qr.gate_params(th), sr), sr), -150) - rs)[start:]
            rows.append({"margin_db": margin, "threshold_db": round(th, 1), "idle_median_db": round(float(np.median(d)), 1),
                         "idle_worst_db": round(float(d.max()), 1)})
            print(rows[-1])
        write(a.margin_csv, rows)


def write(path, rows):
    if path:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
