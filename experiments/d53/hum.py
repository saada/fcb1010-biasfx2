import sys, glob, wave, subprocess, numpy as np
sys.path.insert(0, 'experiments'); sys.path.insert(0, '.')
import guitar_match as gm, qtractor_rig as qr, guitars
from gate_bench import run
sr = 48000
def notch(x, f0, q):
    w0 = 2*np.pi*f0/sr; a = np.sin(w0)/(2*q); c = np.cos(w0)
    b0, b1, b2, a0, a1, a2 = 1, -2*c, 1, 1+a, -2*c, 1-a
    b = np.array([b0, b1, b2])/a0; aa = np.array([1, a1/a0, a2/a0])
    y = np.zeros_like(x); x1 = x2 = y1 = y2 = 0.0
    for n in range(len(x)):
        v = b[0]*x[n] + b[1]*x1 + b[2]*x2 - aa[1]*y1 - aa[2]*y2
        x2, x1, y2, y1 = x1, x[n], y1, v; y[n] = v
    return y
raw = open('/tmp/d52-after2.wav','rb').read(); i = raw.index(b'data') + 8
dry = np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)[:,0].astype(np.float64)[:16*sr]
dehum = dry.copy()
for h in (60, 120, 180, 240, 300, 360):
    dehum = notch(dehum, h, 25.0)
gate = qr.gate_params(guitars.gate_from_cc(guitars.gate_cc(-54.3)))
outs = []
for name, d in (("as now", dry), ("hum notched", dehum)):
    g = run(d.astype(np.float32), gate) * 10 ** (8.7/20)
    p = f'/tmp/verb/di-{name.replace(" ", "-")}.wav'; gm.write_wav(p, np.concatenate([np.zeros(sr), g]))
    out = f'/tmp/verb/{name.replace(" ", "-")}'
    subprocess.run(["nice", "-n", "19", "uv", "run", "-q", "rigsim.py", "Train of Thought", "--exact", "--di", p, "--wav", out,
                    "--before", "none", "--jobs", "1", "--no-cache"], check=True, capture_output=True)
    r = open(glob.glob(out + '/*.wav')[0], 'rb').read(); j = r.index(b'data') + 8
    y = np.frombuffer(r[j:len(r)-(len(r)-j)%8], '<f4').reshape(-1,2).astype(np.float64)[sr:]
    outs.append(y)
    yy = y.mean(1); N = 2**19; P = np.abs(np.fft.rfft(yy[:N]*np.hanning(N)))**2; f = np.fft.rfftfreq(N, 1/sr)
    tot = P[(f>40)&(f<10000)].sum()
    humout = sum(P[(f>h-2)&(f<h+2)].sum() for h in range(60, 1200, 60))
    print(f"{name:12}: mains-harmonic lines in the amp's output {10*np.log10(humout/tot):.1f} dB of its energy")
# how much the notches touch the notes: level of the dry take, before/after
print("notes' level change from the notches:", round(20*np.log10(np.sqrt(np.mean(dehum**2))/np.sqrt(np.mean(dry**2))), 2), "dB")
ref = np.sqrt(np.mean(outs[0]**2)); parts = []
for y in outs: parts += [y * ref / np.sqrt(np.mean(y**2)), np.zeros((int(1.2*sr), 2))]
y = np.concatenate(parts); y = y / np.abs(y).max() * 0.89
with wave.open('/home/saada/Music/fcb-rig/audition/d53-tot-hum-notch.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((y*32767).astype('<i2').tobytes())
