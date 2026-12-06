import sys, glob, wave, numpy as np
sys.path.insert(0, 'experiments')
sys.path.insert(0, '/tmp/mud')
from lv2host import Plugin
from ltas import rd
SO = "/usr/lib/lv2/gx_zita_rev1.lv2/gx_zita_rev1.so"
URI = "http://guitarix.sourceforge.net/plugins/gx_zita_rev1_stereo#_zita_rev1_stereo"
def load(p):
    import struct
    raw = open(p,'rb').read(); i=12
    while i < len(raw):
        cid, size = raw[i:i+4], struct.unpack('<I', raw[i+4:i+8])[0]
        if cid == b'fmt ': fmt = struct.unpack('<HHIIHH', raw[i+8:i+24])
        if cid == b'data': data = raw[i+8:i+8+size]; break
        i += 8 + size + (size & 1)
    x = np.frombuffer(data, '<f4' if fmt[5] == 32 else '<i2').astype(np.float32)
    if fmt[5] == 16: x = x / 32768
    return x.reshape(-1, fmt[1]), fmt[2]
def zita(x, ctl):
    p = Plugin(SO, URI, audio_in=[13, 14], audio_out=[11, 12], controls=ctl)
    out = np.zeros_like(x)
    for i in range(0, len(x), 512):
        seg = x[i:i+512]; n = len(seg)
        pad = lambda c: np.pad(seg[:, c], (0, 512 - n))
        y = p.run_block([pad(0), pad(1)])
        out[i:i+n, 0], out[i:i+n, 1] = y[0][:n], y[1][:n]
    p.close()
    return out
dry, sr = load(glob.glob('/tmp/verb/dry/*.wav')[0])
cur, _ = load(glob.glob('/tmp/verb/current/*.wav')[0])
base = {0: 0.0, 1: 4000.0, 2: -8.0, 3: 300.0, 6: 200.0, 10: -4.0}   # level, EQ2 4 kHz -4, EQ1 300 Hz -8: no mud, no fizz in the tail
small = base | {4: 20.0, 5: 1.2, 7: 5000.0, 8: 1.0, 9: -0.6}
hall = base | {4: 45.0, 5: 2.2, 7: 3500.0, 8: 1.8, 9: -0.75}
versions = [("1 current room IR", cur), ("2 dry", dry), ("3 Zita small room", zita(dry, small)), ("4 Zita dark hall", zita(dry, hall))]
ref = np.sqrt(np.mean(dry[sr:]**2))
parts = []
for name, y in versions:
    y = y[sr:] * ref / np.sqrt(np.mean(y[sr:]**2))
    parts += [y, np.zeros((int(1.2*sr), 2), np.float32)]
    print(name)
y = np.concatenate(parts); y = y / np.abs(y).max() * 0.89
with wave.open('/home/saada/Music/fcb-rig/audition/d53-tot-reverbs.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((y*32767).astype('<i2').tobytes())
print("wrote", round(len(y)/sr, 1), "s, each version", round(len(versions[0][1][sr:])/sr, 1), "s")
