# /// script
# requires-python = ">=3.10"
# dependencies = ["pedalboard>=0.9.26", "numpy"]
# ///
"""The palm-mute bench (palm_boom.py) over screen.py candidates instead of rigs/ presets (D38).

  uv run experiments/palm_screen.py SPEC.json EVENTS.json OUT.csv [--di DI.wav] [--only NAME ...] [--jobs N]

SPEC is a screen.py spec (candidates replace the base preset's chains). EVENTS comes from
`palm_boom.py detect` on the DI (default: the owner's palm take, di-palm-b.wav). OUT.csv has
palm_boom.py's per-event rows with preset = the candidate's name, so palm_lowb.py summarises it.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import palm_boom as pb  # noqa: E402
import rigsim  # noqa: E402
import screen  # noqa: E402
import tone3000 as t3k  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("events")
    ap.add_argument("out")
    ap.add_argument("--di", default=str(Path.home() / "Music/fcb-rig/di-palm-b.wav"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text())
    rigs = rigsim.rigs_from([json.loads(f.read_text()) | {"_file": f.name} for f in sorted(t3k.RIGS.glob("*.json"))],
                            (t3k.RIGS / "tone.csv").read_text())
    base = next(r for r in rigs if r["name"] == spec["base"])
    cands = [screen.candidate(base, n, s) for n, s in spec["candidates"].items() if not a.only or n in a.only]
    events = json.loads(Path(a.events).read_text())
    rigsim.set_di(a.di)
    rigsim.limiter = lambda y: y  # pre-limiter, as palm_boom.py measures
    wavdir = Path(a.out).with_suffix("")
    wavdir.mkdir(parents=True, exist_ok=True)
    keys, results, _ = rigsim.simulate(cands, exact=True, use_cache=False, wav=str(wavdir), jobs=a.jobs)
    rows = []
    for r, k in zip(cands, keys):
        wav = wavdir / f"{r['name']}-{k[:8]}.wav"
        if not wav.exists():
            print(f"!! {r['name']}: {results[k].get('error')}")
            continue
        chans, _ = t3k.wav_read(wav.read_bytes())
        y = np.stack([np.asarray(c, float) for c in chans], 1)
        rows += [dict(pc=0, preset=r["name"], variant="as-is", **row) for row in pb.measure_events(y, events)]
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
