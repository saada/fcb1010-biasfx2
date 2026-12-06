import sys, json, numpy as np
sys.path.insert(0, '.')
import guitar_match as gm
def take(path, ch=None):
    if ch is None:
        x, sr = gm.read_wav(path); return x
    raw = open(path,'rb').read(); i = raw.index(b'data') + 8
    return np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)[:, ch].astype(np.float64)
ref = gm.reference_fingerprint()
takes = {"today (Octavarium/ToT minute)": take('/tmp/d52-after2.wav', 0),
         "earlier today": take('/tmp/d52-play.wav', 0),
         "yesterday (the calibration day)": take('/home/saada/Music/fcb-rig/audition/d45-boden-voice2-played.wav')}
for name, x in takes.items():
    fp = gm.fingerprint(x)
    r = gm.calibrate(fp, ref)
    w = 2400; n = len(x)//w
    db = 20*np.log10(np.sqrt((x[:n*w].reshape(n,w)**2).mean(1))+1e-12)
    print(f"{name:34} {fp['live_seconds']:5.1f} s played, attacks {fp['attacks']:3d}, notes paired {r['level_notes']:2d}, quality {r['quality']:5}: "
          f"level vs JP70 {r['level_db']:+.1f} dB -> match gain {r['matches']['level']['gain_db']:+.1f} dB; playing RMS p50/p95 {np.percentile(db[db>-45],50):.1f}/{np.percentile(db[db>-45],95):.1f}")
x, _ = gm.read_wav('/home/saada/Music/fcb-rig/di-ref.wav')
w = 2400; n = len(x)//w; db = 20*np.log10(np.sqrt((x[:n*w].reshape(n,w)**2).mean(1))+1e-12)
print(f"{'JP70 bench DI (di-ref)':34} playing RMS p50/p95 {np.percentile(db[db>-45],50):.1f}/{np.percentile(db[db>-45],95):.1f}")
