import sys, numpy as np
sys.path.insert(0, 'experiments'); sys.path.insert(0, '.')
import guitar_match as gm, qtractor_rig as qr, guitars
from gate_bench import run
raw = open('/tmp/d52-after2.wav','rb').read(); i = raw.index(b'data') + 8
x = np.frombuffer(raw[i:len(raw)-(len(raw)-i)%12], '<f4').reshape(-1,3)[:,0].astype(np.float32)
e = 20*np.log10(np.sqrt(np.convolve(x.astype(float)**2, np.ones(2400)/2400, 'same'))[::2400]+1e-9)
# the 16 s window with the most pause/phrase changes
best = max(range(0, len(e) - 320, 20), key=lambda k: np.sum(np.abs(np.diff((e[k:k+320] > -55).astype(int)))))
seg = x[best*2400: best*2400 + 16*48000]
y = run(seg, qr.gate_params(guitars.gate_from_cc(guitars.gate_cc(-54.3)))) * 10 ** (8.7/20)
gm.write_wav('/tmp/verb/di.wav', np.concatenate([np.zeros(48000, np.float32), y]))
print("window starts at", best*0.05, "s; transitions", np.sum(np.abs(np.diff((e[best:best+320] > -55).astype(int)))))
