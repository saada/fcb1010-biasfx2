# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""D41: 1/3-octave error of screen.py renders against one of them (no record reference exists
for Images and Words, so the album preset's LEAD is scored against the old I&W Lead preset).

  uv run experiments/d41_vsref.py DIR REF_NAME [--csv OUT]
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tot_score as ts  # noqa: E402

d, ref_name = Path(sys.argv[1]), sys.argv[2]
out = sys.argv[sys.argv.index("--csv") + 1] if "--csv" in sys.argv else None
wavs = {w.stem.rsplit("-", 1)[0]: w for w in sorted(d.glob("*.wav"))}
ref = ts.ltas(*ts.power(wavs[ref_name], 4.0, 14.5))
rows = []
for name, w in wavs.items():
    f, p = ts.power(w, 4.0, 14.5)
    e, _ = ts.err(ts.ltas(f, p), ref)
    rows.append({"name": name, f"err_vs_{ref_name}": round(e, 2), "fizz_db": round(ts.share(f, p, 5000, 10000), 1),
                 "low_db": round(ts.share(f, p, 80, 200), 1)})
    print(f"{name:20} err {e:5.2f}  fizz {rows[-1]['fizz_db']:6.1f}  low {rows[-1]['low_db']:6.1f}")
if out:
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
