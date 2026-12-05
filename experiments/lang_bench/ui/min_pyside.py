"""min.qml under PySide6, the value set from Python at 100 Hz (experiments D43).

  guitarmood/.venv/bin/python min_pyside.py IDLE_S STREAM_S
Prints FIRST_FRAME <CLOCK_MONOTONIC s> and FRAMES idle N stream N.
"""
import sys
import time
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

idle_s, stream_s = float(sys.argv[1]), float(sys.argv[2])
app = QGuiApplication(sys.argv)
engine = QQmlApplicationEngine()
engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Min.qml"))))
win = engine.rootObjects()[0]
state = {"first": False, "idle": 0, "stream": 0, "streaming": False, "tick": 0}


def frame():
    if not state["first"]:
        state["first"] = True
        print(f"FIRST_FRAME {time.monotonic():.6f}", flush=True)
    state["stream" if state["streaming"] else "idle"] += 1


def pump():
    state["tick"] += 1
    ph = (state["tick"] % 200) / 200
    win.setProperty("value", round(127 * abs(1 - 2 * ph)))


def start_stream():
    state["streaming"] = True
    timer.start()


win.frameSwapped.connect(frame)
timer = QTimer(interval=10, timeout=pump)
QTimer.singleShot(int(idle_s * 1000), start_stream)
QTimer.singleShot(int((idle_s + stream_s) * 1000), lambda: app.exit(0))
app.exec()
print(f"FRAMES idle {state['idle']} stream {state['stream']}", flush=True)
