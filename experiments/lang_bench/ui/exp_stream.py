"""aseqdump-format EXP A lines for GUITARMOOD_MIDI_SOURCE (experiments D43).

  python exp_stream.py IDLE_S STREAM_S [RATE]   silent for IDLE_S, then CC 27 at RATE Hz (heel-toe sweeps)
"""
import sys
import time

idle_s, stream_s = float(sys.argv[1]), float(sys.argv[2])
rate = float(sys.argv[3]) if len(sys.argv) > 3 else 100.0
print("Waiting for data. Press Ctrl+C to end.\nSource  Event                  Ch  Data", flush=True)
time.sleep(idle_s)
t0 = time.monotonic()
i = 0
while time.monotonic() - t0 < stream_s:
    ph = (i % 200) / 200
    v = round(127 * abs(1 - 2 * ph))
    print(f" 24:0   Control change          0, controller 27, value {v}", flush=True)
    i += 1
    time.sleep(max(0.0, t0 + i / rate - time.monotonic()))
time.sleep(3600)
