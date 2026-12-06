import sys, glob, wave, subprocess, numpy as np
sys.path.insert(0, 'experiments'); sys.path.insert(0, '.')
import guitar_match as gm, qtractor_rig as qr, guitars
from gate_bench import run
sr = 48000
raw = open('/tmp/d52-after2.wav','rb').read(); i = raw.index(b'data') + 8
dry = np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)[:,0].astype(np.float32)[:16*sr]
gated = run(dry, qr.gate_params(guitars.gate_from_cc(guitars.gate_cc(-54.3))))
outs = []
for gain in (8.7, 3.1):
    p = f'/tmp/verb/di-gain{gain}.wav'
    gm.write_wav(p, np.concatenate([np.zeros(sr), gated * 10 ** (gain/20)]))
    d = f'/tmp/verb/gain{gain}'
    subprocess.run(["nice", "-n", "19", "uv", "run", "-q", "rigsim.py", "Train of Thought", "--exact", "--di", p, "--wav", d,
                    "--before", "none", "--jobs", "1", "--no-cache"], check=True, capture_output=True)
    w = wave.open(glob.glob(d + '/*.wav')[0]) if False else None
    raw = open(glob.glob(d + '/*.wav')[0], 'rb').read(); j = raw.index(b'data') + 8
    y = np.frombuffer(raw[j:len(raw)-(len(raw)-j)%8], '<f4').reshape(-1,2).astype(np.float64)[sr:]
    outs.append((gain, y))
    e = 20*np.log10(np.sqrt(np.convolve((y**2).mean(1), np.ones(2400)/2400, 'same'))[::2400]+1e-9)
    sp = np.abs(np.fft.rfft(y.mean(1)[:2**19]*np.hanning(2**19)))**2; f = np.fft.rfftfreq(2**19, 1/sr)
    fizz = 10*np.log10(sp[(f>5000)&(f<10000)].sum()/sp[(f>100)&(f<8000)].sum())
    print(f"+{gain} dB: output RMS {20*np.log10(np.sqrt((y**2).mean())):.1f} dB, loud-window spread p10-p90 {np.percentile(e[e>-60],90)-np.percentile(e[e>-60],10):.1f} dB (more = more dynamic), fizz 5-10k share {fizz:.1f} dB")
ref = np.sqrt(np.mean(outs[0][1]**2)); parts = []
for g, y in outs:
    parts += [y * ref / np.sqrt(np.mean(y**2)), np.zeros((int(1.2*sr), 2))]
y = np.concatenate(parts); y = y / np.abs(y).max() * 0.89
with wave.open('/home/saada/Music/fcb-rig/audition/d53-boden-gain-8.7-vs-3.1.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((y*32767).astype('<i2').tobytes())
