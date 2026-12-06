import csv, glob, subprocess, shutil, numpy as np
from pathlib import Path
sr = 48000
res = {}
for k35 in ("4", "2", ""):
    for k8 in ("", "-2", "-4"):
        rows = list(csv.reader(open('rigs/tone.csv'))); head = rows[0]
        for r in rows:
            if r and r[0] == '36-train-of-thought': r[head.index('eq_3k5')], r[head.index('eq_8k')] = k35, k8
        s = Path(f'/tmp/verb/hot-{k35 or 0}-{k8 or 0}.csv'); csv.writer(open(s, 'w', newline='')).writerows(rows)
        d = Path(f'/tmp/verb/hot/{k35 or 0}_{k8 or 0}'); shutil.rmtree(d, ignore_errors=True)
        subprocess.run(["nice", "-n", "19", "uv", "run", "-q", "rigsim.py", "Train of Thought", "--exact", "--di", "/tmp/verb/di-gain3.1.wav",
                        "--wav", str(d), "--sheet", str(s), "--before", "none", "--jobs", "1", "--no-cache"], check=True, capture_output=True)
        raw = open(next(d.glob('*.wav')), 'rb').read(); j = raw.index(b'data') + 8
        y = np.frombuffer(raw[j:len(raw)-(len(raw)-j)%8], '<f4').reshape(-1,2).astype(np.float64)[sr:].mean(1)
        sp = np.abs(np.fft.rfft(y[:2**19]*np.hanning(2**19)))**2; f = np.fft.rfftfreq(2**19, 1/sr)
        tot = sp[(f>40)&(f<10000)].sum()
        b25 = 10*np.log10(sp[(f>2000)&(f<5000)].sum()/tot); fz = 10*np.log10(sp[(f>5000)&(f<10000)].sum()/sp[(f>100)&(f<8000)].sum())
        cen = (f[(f>40)&(f<10000)]*sp[(f>40)&(f<10000)]).sum()/tot
        print(f"eq_3k5 {k35 or 0:>2}  eq_8k {k8 or 0:>2}: 2-5k {b25:5.1f} dB, fizz {fz:5.1f} dB, centroid {cen:5.0f} Hz", flush=True)
