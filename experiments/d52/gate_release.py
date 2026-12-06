import sys, numpy as np
sys.path.insert(0, 'experiments'); sys.path.insert(0, '.')
import qtractor_rig as qr, guitars
from gate_bench import run
raw = open('/tmp/d52-play.wav','rb').read(); i = raw.index(b'data') + 8
x = np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)
dry = np.ascontiguousarray(x[:,0]).astype(np.float32)
e = lambda s: 20*np.log10(np.sqrt(np.convolve(s.astype(float)**2, np.ones(480)/480, 'same'))[::480]+1e-12)
ed = e(dry)
starts = [k for k in range(1, len(ed)-60) if ed[k] < -60 and ed[k-1] >= -60 and (ed[k:k+60] < -60).all()]
th = guitars.gate_from_cc(guitars.gate_cc(-54.3))
g = lambda db: 10 ** (db / 20)
variants = {}
for hold in (40, 20, 10):
    for rel in (100, 60, 30, 15):
        variants[f"hold {hold} ms, release {rel} ms"] = qr.gate_params(th) | {30: ("z", g(-1)), 32: ("hz", g(-1)), 34: ("rt", float(rel)), 35: ("h", float(hold))}
for name, p in variants.items():
    y = run(dry, p); ey = e(y)
    closes = []
    for k in starts:
        seg = ey[k:k+60]
        c = next((j for j, v in enumerate(seg) if v < -100), None)
        closes.append(c * 10 if c is not None else 600)
    leak = np.median([np.max(ey[k:k+30]) for k in starts])
    play = ed > -40
    print(f"{name:28} gate shut (< -100 dBFS) after a note stops: median {np.median(closes):4.0f} ms, max {max(closes):4.0f} ms; "
          f"playing changed by {np.median(ey[play]-ed[play]):+.2f} dB, p5 {np.percentile(ey[play]-ed[play],5):+.2f}")
