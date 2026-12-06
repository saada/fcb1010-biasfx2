import sys, glob, wave, subprocess, numpy as np
sys.path.insert(0, 'experiments'); sys.path.insert(0, '.'); sys.path.insert(0, '/tmp/verb')
import guitar_match as gm
from zita import load
sr = 48000
raw = open('/tmp/d52-after2.wav','rb').read(); i = raw.index(b'data') + 8
x = np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)[:,0].astype(np.float64)
dry = x[:16*sr]
# ungated DI (Voice 2 match), rendered through ToT
gm.write_wav('/tmp/verb/di-ungated.wav', np.concatenate([np.zeros(sr), dry * 10 ** (8.7/20)]))
subprocess.run(["nice", "-n", "19", "uv", "run", "-q", "rigsim.py", "Train of Thought", "--exact", "--di", "/tmp/verb/di-ungated.wav",
                "--wav", "/tmp/verb/ungated", "--before", "none", "--jobs", "1", "--no-cache"], check=True, capture_output=True)
amp, _ = load(glob.glob('/tmp/verb/ungated/*.wav')[0]); amp = amp.astype(np.float64)
key = np.concatenate([np.zeros(sr), dry])[:len(amp)]
def keyed_gate(sig, key, th_db=-54.3, hyst_db=5.0, hold_ms=20.0, release_ms=120.0, range_db=80.0):
    # TONE3000-style detector on the dry key (peak follower, fast rise, slow fall), hysteresis, hold,
    # and a one-pole gain ramp applied to the AMP OUTPUT, so the fade happens after the distortion.
    rise, fall = np.exp(-1/(0.0002*sr)), np.exp(-1/(0.03*sr))
    rel, att = np.exp(-1/(release_ms/1000*sr)), np.exp(-1/(0.0005*sr))
    th, th_close, floor = 10**(th_db/20), 10**((th_db-hyst_db)/20), 10**(-range_db/20)
    env, g, open_, below = 0.0, floor, False, 0
    hold = int(hold_ms/1000*sr); out = np.empty_like(sig)
    for n in range(len(key)):
        a = abs(key[n]); env = rise*env + (1-rise)*a if a > env else fall*env + (1-fall)*a
        if env >= th: open_, below = True, 0
        elif env < th_close:
            below += 1
            if below > hold: open_ = False
        target = 1.0 if open_ else floor
        g = att*g + (1-att)*target if target > g else rel*g + (1-rel)*target
        out[n] = sig[n] * g
    return out
post = keyed_gate(amp, key)
cur, _ = load(glob.glob('/tmp/verb/current/*.wav')[0])
versions = [("now: snappy gate before the amp", cur[sr:].astype(np.float64)), ("keyed gate after the amp, 120 ms fade", post[sr:])]
ref = np.sqrt(np.mean(versions[0][1]**2))
parts = []
for name, y in versions:
    y = y * ref / np.sqrt(np.mean(y**2)); parts += [y, np.zeros((int(1.2*sr), 2))]
y = np.concatenate(parts); y = y / np.abs(y).max() * 0.89
with wave.open('/home/saada/Music/fcb-rig/audition/d53-gate-before-vs-after-amp.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((y*32767).astype('<i2').tobytes())
e = lambda s: 20*np.log10(np.sqrt(np.convolve((s**2).mean(1), np.ones(480)/480, 'same'))[::480]+1e-9)
kd = 20*np.log10(np.sqrt(np.convolve(key**2, np.ones(480)/480, 'same'))[::480]+1e-9)
starts = [k for k in range(101, len(kd)-40) if kd[k] < -60 and kd[k-1] >= -60 and (kd[k:k+40] < -60).all()]
for name, y in versions:
    ey = e(np.concatenate([np.zeros((sr,2)), y]))
    falls = []
    for k in starts:
        seg = ey[k:k+40]; ref0 = seg[0]
        t20 = next((j for j,v in enumerate(seg) if v < ref0-20), 40); t40 = next((j for j,v in enumerate(seg) if v < ref0-40), 40)
        falls.append((t20*10, t40*10))
    print(f"{name:40} pauses {len(starts)}: -20 dB after {np.median([f[0] for f in falls]):.0f} ms, -40 dB after {np.median([f[1] for f in falls]):.0f} ms")
