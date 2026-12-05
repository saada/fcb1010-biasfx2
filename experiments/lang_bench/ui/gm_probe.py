"""GuitarMood itself (display only), with a first-frame stamp and frame counts (experiments D43).

  GUITARMOOD_NO_RIG=1 QT_QPA_PLATFORM=offscreen GUITARMOOD_MIDI_SOURCE="..." \
    guitarmood/.venv/bin/python gm_probe.py IDLE_S
Runs guitarmood.app.run() unchanged; only QQmlApplicationEngine is wrapped to hook the window's
frameSwapped. Prints FIRST_FRAME <CLOCK_MONOTONIC s>, and FRAMES idle N stream N on SIGTERM
(which GuitarMood handles: display-only shutdown, app.exit(0)).
"""
import sys
import time

from PySide6.QtQml import QQmlApplicationEngine

from guitarmood import app as app_mod

idle_s = float(sys.argv[1])
t_start = time.monotonic()
state = {"first": False, "idle": 0, "stream": 0}


def frame():
    now = time.monotonic()
    if not state["first"]:
        state["first"] = True
        print(f"FIRST_FRAME {now:.6f}", flush=True)
    state["stream" if now - t_start >= idle_s else "idle"] += 1


class Engine(QQmlApplicationEngine):
    def load(self, url):
        super().load(url)
        if self.rootObjects():
            self.rootObjects()[0].frameSwapped.connect(frame)


app_mod.QQmlApplicationEngine = Engine
sys.argv = ["guitarmood"]
try:
    app_mod.run()
finally:
    print(f"FRAMES idle {state['idle']} stream {state['stream']}", flush=True)
