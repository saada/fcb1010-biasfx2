"""GuitarMood: open it and the rig starts; close it and the rig is saved and shut down.

  uv run guitarmood                 start (or join) the rig and show the board
  uv run guitarmood install         add GuitarMood to the Omarchy launcher (+ Hyprland rules)
  uv run guitarmood uninstall       take it out again
  uv run guitarmood covers          fetch the presets' album covers (Cover Art Archive; kept locally)

Environment, for testing without the rig:
  GUITARMOOD_NO_RIG=1               display only: never start or stop Qtractor
  GUITARMOOD_MIDI_SOURCE="cmd ..."  read aseqdump-format lines from a command (a replayed log)
  GUITARMOOD_CAPTURE_SOURCE="cmd"   calibrate from a command's raw float32 mono 48 kHz (not pw-record)
  GUITARMOOD_GUITARS=DIR            saved guitars and the active one here (not ~/.config/guitarmood/guitars)
  GUITARMOOD_PANEL=guitars          open the guitar panel;  GUITARMOOD_CALIBRATE=1  start calibrating
  GUITARMOOD_NOISE=1                measure the active guitar's noise for its gate (with the panel)
  GUITARMOOD_TUNER=1                press the tuner switch at start (the tuner reads GUITARMOOD_CAPTURE_SOURCE)
  GUITARMOOD_FRETWISE=1             SW10 opens the Fretwise bar panel instead of GuitarMood's own tuner
  GUITARMOOD_VIBE_INSTALL=<job id>  press a finished vibe's "Install & play it" once the rig is live
"""

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401 - root objects come back as QQuickWindow

from . import calibrate, covers, retune, theme, tuner, vibe
from .board import Board, qr
from .engine import Engine, pedal_event
from .state import RigState

APP_ID = "guitarmood"
HERE = Path(__file__).resolve().parent


class Bridge(QObject):
    stateChanged = Signal()
    statusChanged = Signal()
    themeChanged = Signal()
    finished = Signal()
    _event = Signal(object)
    _status = Signal(object)
    _adopt = Signal(object)
    guitarsChanged = Signal()
    pedalsChanged = Signal()
    tunerChanged = Signal()
    vibeChanged = Signal()
    _vibePatch = Signal(object)
    _restartNow = Signal()
    _calib = Signal(object)
    _noise = Signal(object)
    _tuned = Signal(object)

    def __init__(self):
        super().__init__()
        self.board = Board()
        self.rig = RigState(self.board)
        self._state = self.rig.snapshot()
        self._pedalsv = {k: self._state[k] for k in ("expA", "expB")}
        self._pedal_dirty = False
        self._statusv = {"engine": "starting", "detail": "", "fcb": None, "fcbDetail": "", "warning": "",
                         "pitch": self._pitch_at_start()}
        self._colors, self._stamp = theme.palette(), theme.stamp()
        self._font = theme.font_family()
        self._dirty = False
        self._restore = None  # (bank, switch) to press again after a retune restarts the rig
        self.closing = False
        self._event.connect(self._on_event)
        self._status.connect(self._on_status)
        self._adopt.connect(self._on_adopt)
        self._calib.connect(self._on_calib)
        self._noise.connect(self._on_noise)
        self._tuned.connect(self._on_tuned)
        self._vibePatch.connect(self._on_vibe_patch)
        self._restartNow.connect(self.shutdown)
        self._vibev = {"jobs": [], "selected": "", "log": [], "t3k": {"phase": "unknown"}, "busy": ""}
        self.restart_to = None  # (bank, switch): set by an install; run() re-executes GuitarMood there
        self._goto = os.environ.pop("GUITARMOOD_GOTO", "")  # after a restart: press this once live
        self._vibeTimer = QTimer(self, interval=1000, timeout=self._vibe_poll)
        self._vibeTimer.start()
        threading.Thread(target=self._t3k_check, daemon=True, name="t3k-check").start()
        self.tuner = None  # the running tuner.Tuner while SW10 is on
        self._tunerv = {"on": False}
        self.calibration = None  # the running / last calibrate.Calibration
        self.noise = None  # the running / last calibrate.NoiseMeasure
        self._noisev = None
        self._calibv = None  # what the panel shows about it
        self._guitarsv = {}
        self._refresh_guitars()
        self.engine = Engine(self._status.emit, self._event.emit, self._adopt.emit,
                             no_rig=bool(os.environ.get("GUITARMOOD_NO_RIG")),
                             source=os.environ.get("GUITARMOOD_MIDI_SOURCE"))
        # One timer: push at most 30 snapshots/s (EXP pedals stream fast; the rig needs the CPU),
        # and give Python a chance to run its signal handlers.
        self._tick = QTimer(self, interval=33, timeout=self._flush)
        self._tick.start()
        self._themer = QTimer(self, interval=2000, timeout=self._check_theme)
        self._themer.start()

    # ---------------------------------------------------------------- QML API
    @Property("QVariantMap", notify=stateChanged)
    def state(self):
        return self._state

    @Property("QVariantMap", notify=statusChanged)
    def status(self):
        return self._statusv

    @Property("QVariantMap", notify=themeChanged)
    def colors(self):
        return self._colors

    @Property(str, notify=themeChanged)
    def font(self):
        return self._font

    # ---------------------------------------------------------------- tuner (SW10)
    @Property("QVariantMap", notify=tunerChanged)
    def tunerState(self):
        return self._tunerv

    def _tuner(self, on):
        """SW10 went on or off: run GuitarMood's own tuner on the dry input while it's on."""
        if not self.engine.in_app_tuner:
            return
        if on and self.tuner is None and not self.closing:
            tuning = (calibrate.guitars.active().get("tuning") or "B E A D G B E")
            self._tunerv = {"on": True, "pitched": False, "a4": tuner.load_a4(),
                            "strings": [dict(s, cents=None, tuned=False, near=False) for s in tuner.string_targets(tuning, tuner.load_a4())],
                            "guitar": calibrate.guitars.active().get("name", "")}
            self.tuner = tuner.Tuner(self._tuned.emit, tuning=tuning).start()
        elif not on and self.tuner is not None:
            self.tuner.stop()
            self.tuner = None
            self._tunerv = {"on": False}
        self.tunerChanged.emit()

    def _on_tuned(self, reading):
        if self.tuner is None:
            return
        self._tunerv = {**self._tunerv, **reading, "on": True}
        self.tunerChanged.emit()

    @Slot(float)
    def setA4(self, a4):
        if self.tuner:
            self.tuner.set_a4(a4)
            self._tunerv = {**self._tunerv, "a4": self.tuner.a4}
        else:
            tuner.save_a4(max(tuner.A4_RANGE[0], min(tuner.A4_RANGE[1], a4)))
        self.tunerChanged.emit()

    @Slot()
    def toggleTuner(self):
        """T on the keyboard: press this bank's tuner switch (SW10 in every bank)."""
        sw = next((s["sw"] for s in self.rig.snapshot()["switches"] if s["key"] == "tuner"), None)
        if sw:
            self.press(self.rig.bank, sw)

    # ---------------------------------------------------------------- vibe (presets from a prompt)
    @Property("QVariantMap", notify=vibeChanged)
    def vibeState(self):
        return self._vibev

    def _on_vibe_patch(self, patch):
        if "t3k" in patch:
            patch = {**patch, "t3k": {**self._vibev.get("t3k", {}), **patch["t3k"]}}
        self._vibev = {**self._vibev, **patch}
        self.vibeChanged.emit()

    def _vibe_poll(self):
        """Once a second: the jobs and the selected job's log (jobs run detached, in their own process)."""
        try:
            jobs = vibe.jobs()[:12]
        except Exception as e:  # noqa: BLE001
            return self._on_vibe_patch({"error": f"{type(e).__name__}: {e}"})
        sel = self._vibev.get("selected") or (jobs[0]["id"] if jobs else "")
        rows = [{"id": j["id"], "prompt": j["prompt"], "kind": j["kind"], "state": j["state"],
                 "elapsed": round(j.get("elapsed") or 0), "cost": j.get("cost") or 0,
                 "result": j.get("result") or {}, "error": j.get("error", "")} for j in jobs]
        patch = {"jobs": rows, "selected": sel, "log": vibe.log(sel) if sel else []}
        if any(self._vibev.get(k) != v for k, v in patch.items()):  # unchanged: no redraw (D44)
            self._on_vibe_patch(patch)
        # every second while a job runs or the panel is open, else every 15 s (the top-bar badge)
        busy = self.vibe_open or any(r["state"] == "running" for r in rows)
        self._vibeTimer.setInterval(1000 if busy else 15000)

    @Slot(str, str)
    def vibeStart(self, prompt, kind):
        prompt = prompt.strip()
        if not prompt:
            return
        def run():
            self._vibePatch.emit({"busy": "starting…", "error": ""})
            try:
                job = vibe.start(prompt, kind)
                self._vibePatch.emit({"selected": job["id"], "busy": ""})
            except Exception as e:  # noqa: BLE001
                self._vibePatch.emit({"busy": "", "error": f"{type(e).__name__}: {e}"})
        threading.Thread(target=run, daemon=True, name="vibe-start").start()

    vibe_open = False

    @Slot(bool)
    def setVibeOpen(self, is_open):
        self.vibe_open = is_open
        if is_open:
            self._vibe_poll()

    @Slot(str)
    def vibeSelect(self, job_id):
        self._on_vibe_patch({"selected": job_id, "log": vibe.log(job_id)})

    @Slot(str)
    def vibeCancel(self, job_id):
        vibe.cancel(job_id)

    @Slot(str)
    def vibeDiscard(self, job_id):
        threading.Thread(target=lambda: (vibe.discard(job_id), self._vibePatch.emit({"busy": ""})), daemon=True).start()
        self._on_vibe_patch({"busy": "discarding…"})

    @Slot(str)
    def vibeInstall(self, job_id):
        """Merge the job's PR, then close the rig, update this checkout and come back on the new
        preset: run() re-executes GuitarMood, whose fresh start rebuilds presets and session."""
        def run():
            self._vibePatch.emit({"busy": "merging the PR…", "error": ""})
            try:
                bank, sw = vibe.install_steps(job_id)
            except Exception as e:  # noqa: BLE001
                return self._vibePatch.emit({"busy": "", "error": f"{type(e).__name__}: {e}"})
            self.restart_to = (bank, sw)
            self._vibePatch.emit({"busy": "restarting the rig on the new preset…"})
            self._restartNow.emit()
        threading.Thread(target=run, daemon=True, name="vibe-install").start()

    # TONE3000 sign-in (device flow): downloads of new captures need it (tone3000.api_download)
    def _t3k_check(self):
        try:
            ok = qr.t3k.access_token() is not None
        except Exception:  # noqa: BLE001 - offline
            ok = False
        self._vibePatch.emit({"t3k": {"phase": "connected" if ok else "disconnected"}})

    @Slot(str)
    def t3kConnect(self, client_id):
        client_id = client_id.strip()
        if not client_id:
            return
        def run():
            t3k = qr.t3k
            try:
                dev = t3k.device_start(client_id)
            except Exception as e:  # noqa: BLE001
                return self._vibePatch.emit({"t3k": {"phase": "error", "detail": str(e)}})
            self._vibePatch.emit({"t3k": {"phase": "code", "code": dev["user_code"], "uri": dev["verification_uri"],
                                          "uriComplete": dev.get("verification_uri_complete") or dev["verification_uri"]}})
            subprocess.Popen(["xdg-open", dev.get("verification_uri_complete") or dev["verification_uri"]],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            interval, deadline = float(dev.get("interval", 5)), time.time() + float(dev.get("expires_in", 600))
            while time.time() < deadline:
                time.sleep(interval)
                r = t3k.device_poll(client_id, dev["device_code"])
                if r == "ok":
                    return self._vibePatch.emit({"t3k": {"phase": "connected"}})
                if r == "slow_down":
                    interval += 5
                elif r != "pending":
                    return self._vibePatch.emit({"t3k": {"phase": "error", "detail": r}})
            self._vibePatch.emit({"t3k": {"phase": "error", "detail": "the code expired: connect again"}})
        threading.Thread(target=run, daemon=True, name="t3k-connect").start()

    # ---------------------------------------------------------------- guitars
    @Property("QVariantMap", notify=guitarsChanged)
    def guitars(self):
        return self._guitarsv

    def _refresh_guitars(self):
        g = calibrate.guitars
        try:
            items, active, error = g.load_all(), g.active_id(), ""
        except Exception as e:  # noqa: BLE001 - a broken folder: say so, never fail to open
            items, active, error = [g.active()], g.REFERENCE, f"{type(e).__name__}: {e}"
        tone_ref = calibrate.gm.tone_reference() is not None
        rows = []
        for it in items:
            cal = it.get("calibration") or {}
            rows.append({"id": it["id"], "name": it.get("name", it["id"]), "setting": it.get("setting", ""),
                         "summary": g.summary(it), "reference": it["id"] == g.REFERENCE,
                         "calibrated": bool(cal) or it["id"] == g.REFERENCE, "quality": cal.get("quality", ""),
                         "at": (cal.get("at") or "").replace("T", " ")[:16], "mode": cal.get("mode", ""),
                         "saved": it.get("origin") == "saved", "shipped": bool(it.get("shipped")),
                         "eq": it["match"]["eq_db"], "gain": it["match"]["gain_db"], "error": it.get("error", ""),
                         "look": it.get("look") or {},
                         "voices": [{"id": v["id"], "name": v.get("name", v["id"])} for v in it.get("voices") or []],
                         "voice": it.get("voice", ""),
                         "gate": g.gate_threshold(it), "gateMeasured": bool(it.get("gate")),
                         "gateFloor": (it.get("gate") or {}).get("floor_db"),
                         "image": (lambda img: img.as_uri() if img else "")(g.image_for(it) if not it.get("error") else None)})
        cur = next((r for r in rows if r["id"] == active), rows[0] if rows else {})
        if hasattr(self, "rig"):
            self.rig.guitar = g.active()
            self._dirty = True
        self._guitarsv = {"active": active, "current": cur, "items": rows, "toneReference": tone_ref,
                          "calibration": self._calibv, "instructions": calibrate.INSTRUCTIONS, "error": error,
                          "noise": self._noisev, "noiseInstructions": calibrate.NOISE_INSTRUCTIONS,
                          "bands": calibrate.guitars.BAND_LABELS}
        self.guitarsChanged.emit()

    @Slot(str)
    def selectGuitar(self, gid):
        """A guitar in the list: it's the one plugged in now. The match stage follows live."""
        try:
            calibrate.guitars.set_active(gid)
        except KeyError as e:
            return self._on_status({"warning": str(e)})
        self.engine.set_guitar(calibrate.guitars.active())
        self._refresh_guitars()

    @Slot(str, str)
    def selectVoice(self, gid, voice_id):
        """The guitar's voice knob (one instrument, several sounds): its own match follows live."""
        try:
            calibrate.guitars.set_voice(gid, voice_id)
        except KeyError as e:
            return self._on_status({"warning": str(e)})
        if calibrate.guitars.active_id() == gid:
            self.engine.set_guitar(calibrate.guitars.active())
        self._refresh_guitars()

    @Slot(str)
    def deleteGuitar(self, gid):
        try:
            calibrate.guitars.delete(gid)
        except KeyError as e:
            return self._on_status({"warning": str(e)})
        self.engine.set_guitar(calibrate.guitars.active())
        self._refresh_guitars()

    @Slot(str)
    def startCalibration(self, gid):
        """Listen to the guitar input and measure `gid` (the guitar plugged in) against the JP70."""
        if self.closing or (self.calibration and self.calibration.thread.is_alive()):
            return
        gid = gid or calibrate.guitars.active_id()
        self._calibv = {"phase": "listening", "guitar": gid, "played": 0, "target": calibrate.PLAY_SECONDS,
                        "level_db": -120, "peak_db": -120, "note": ""}
        self.calibration = calibrate.Calibration(gid, self._calib.emit).start()
        self._refresh_guitars()

    @Slot()
    def finishCalibration(self):
        if self.calibration:
            self.calibration.finish()

    @Slot()
    def cancelCalibration(self):
        if self.calibration and self.calibration.thread.is_alive():
            self.calibration.cancel()
        else:
            self._calibv = None
            self._refresh_guitars()

    @Slot(str, str)
    def applyCalibration(self, mode, name):
        """Keep the result: "level" or "tone" into the calibrated guitar, or a new guitar `name`."""
        cal = self.calibration
        if not cal or not self._calibv or self._calibv.get("phase") != "done":
            return
        guitar = calibrate.guitars.get(cal.guitar_id) or calibrate.guitars.active()
        try:
            saved = calibrate.apply(self._calibv["result"], guitar, mode, name.strip() or None)
            calibrate.guitars.set_active(saved["id"])
        except Exception as e:  # noqa: BLE001
            return self._on_status({"warning": f"saving the guitar: {e}"})
        self.engine.set_guitar(saved)
        self._calibv = None
        self._refresh_guitars()

    @Slot(str)
    def measureNoise(self, gid):
        """Listen to `gid` (the guitar plugged in, its selected voice) with the strings muted and
        set its Guitar Gate from that noise (D45). Saved and applied live when it worked."""
        if self.closing or (self.noise and self.noise.thread.is_alive()) or \
                (self.calibration and self.calibration.thread.is_alive()):
            return
        gid = gid or calibrate.guitars.active_id()
        self._noisev = {"phase": "listening", "guitar": gid, "elapsed": 0, "target": calibrate.NOISE_SECONDS,
                        "level_db": -120}
        self.noise = calibrate.NoiseMeasure(gid, self._noise.emit).start()
        self._refresh_guitars()

    @Slot()
    def cancelNoise(self):
        if self.noise and self.noise.thread.is_alive():
            self.noise.cancel()
        else:
            self._noisev = None
            self._refresh_guitars()

    def _on_noise(self, patch):
        if self._noisev is None:
            return
        if patch.get("phase") == "cancelled":
            self._noisev = None
            return self._refresh_guitars()
        self._noisev = {**self._noisev, **patch}
        if patch.get("phase") == "done":
            r = patch["result"]
            if r.get("ok"):
                g = calibrate.guitars
                try:
                    saved = calibrate.apply_gate(r, g.get(self._noisev["guitar"]) or g.active())
                except Exception as e:  # noqa: BLE001
                    self._noisev = {**self._noisev, "phase": "error", "detail": f"saving the gate: {e}"}
                    return self._refresh_guitars()
                if g.active_id() == saved["id"]:
                    self.engine.set_guitar(g.active())
                self._noisev = {**self._noisev, "phase": "saved"}
            else:
                self._noisev = {**self._noisev, "phase": "error", "detail": r.get("warning", "")}
            return self._refresh_guitars()
        self._guitarsv = {**self._guitarsv, "noise": self._noisev}
        self.guitarsChanged.emit()

    @Slot()
    def saveToneReference(self):
        """The reference guitar's take becomes the phrase other guitars' tone is matched against."""
        cal = self.calibration
        if cal and cal.fingerprint and cal.guitar_id == calibrate.guitars.REFERENCE:
            calibrate.gm.save_tone_reference(cal.fingerprint)
            self._calibv = {**self._calibv, "toneSaved": True}
            self._refresh_guitars()

    def _on_calib(self, patch):
        if self._calibv is None:
            return
        if patch.get("phase") == "done":
            r = patch["result"]
            g = calibrate.guitars
            patch = {**patch, "summaryLevel": g.summary({"match": r["matches"]["level"]}),
                     "summaryTone": g.summary({"match": r["matches"]["tone"]}) if "tone" in r["matches"] else "",
                     "toneEq": r["matches"]["tone"]["eq_db"] if "tone" in r["matches"] else [],
                     "isReference": self.calibration.guitar_id == g.REFERENCE}
        elif patch.get("phase") == "cancelled":
            self._calibv = None
            return self._refresh_guitars()
        self._calibv = {**self._calibv, **patch}
        self._refresh_guitars()

    @Slot(result="QVariantList")
    def searchIndex(self):
        """Every scene and song across the banks (Board.index), for the search panel."""
        return self.board.index()

    @Slot(int, int)
    def pressAt(self, bank, sw):
        """Search: load that bank and press that switch (the same messages as the pedal)."""
        self.press(bank, sw)

    @Slot(int)
    def pressSwitch(self, sw):
        """Click or key: press that switch in the bank on screen."""
        self.press(self.rig.bank, sw)

    @Slot(int)
    def loadBank(self, bank):
        """Setlist, UP/DOWN tile or arrow key: press that bank's first switch (RHYTHM / first song)."""
        self.press(bank, 1)

    @Slot(int)
    def setTuning(self, st):
        """A tuning button (or [ / ]): shift the whole rig st semitones from the guitar's own tuning."""
        pitch = self._statusv["pitch"]
        if self.closing or pitch["phase"] == "applying" or not retune.LOWEST <= st <= retune.HIGHEST:
            return
        if st == pitch["st"] and pitch["phase"] == "live":
            return
        self._restore = self.where()  # the restart starts the session over: come back here after
        self._on_status({"pitch": {**pitch, "st": st, "name": retune.name(st), "phase": "applying",
                                   "detail": f"retuning to {retune.name(st)}…"}})
        self.engine.retune(st)

    def where(self):
        """(bank, switch) of the scene or song playing now, or None if the board doesn't know."""
        rig = self.rig
        if not rig.synced:
            return None
        bank = self.board.banks[rig.bank]
        if bank.kind == "scenes" and rig.scene:
            return rig.bank, next(sw for sw, s in bank.switches.items() if s.key == rig.scene)
        return (rig.bank, rig.song_sw) if rig.song_sw else None

    def press(self, bank, sw):
        events = self.board.messages(bank, sw)
        if not events or self.closing:
            return
        self.engine.send(events)  # queued before the helper's reaction to them
        for ev in events:
            self._on_event(ev)
        self.rig.via = "screen"
        self._flush()

    @Slot()
    def shutdown(self):
        """Window closed, SIGTERM or SIGINT: stop the rig off the UI thread, then quit."""
        if self.closing:
            return
        self.closing = True
        if self.calibration and self.calibration.thread.is_alive():
            self.calibration.cancel()  # stops its pw-record
        if self.noise and self.noise.thread.is_alive():
            self.noise.cancel()
        if self.tuner:
            self.tuner.stop()

        def run():
            self.engine.stop()
            self.finished.emit()

        threading.Thread(target=run, daemon=True, name="rig-stop").start()

    # ---------------------------------------------------------------- internals
    def _on_event(self, ev, via="pedal"):
        # the pedals' stream (EXP A/B, the whammy's pitch bend, WET/DRY and status) only moves the
        # pedal readouts; WET/DRY used to rebuild the whole board at 30 Hz while it glided (D47)
        pedal = pedal_event(ev) or (ev[0] == "cc" and ev[2] in self.rig.exp)
        if not pedal:  # rocking a pedal isn't a press
            self.rig.via = via
        armed = self.rig.whammy["armed"]
        if action := self.rig.feed(ev):
            self.engine.act(action)
            if action[0] == "tuner":
                self._tuner(action[1])
        if pedal and self.rig.whammy["armed"] == armed:
            self._pedal_dirty = True  # only the pedal readouts move: no board rebuild (D44)
        else:
            self._dirty = True

    @staticmethod
    def _pitch_at_start():
        try:
            st, phase, detail = retune.current(), "live", ""
        except Exception as e:  # noqa: BLE001 - a broken tone.csv: say so, never fail to open
            st, phase, detail = 0, "error", f"tone.csv: {e}"
        return {"st": st, "name": retune.name(st), "phase": phase, "detail": detail, "choices": retune.choices()}

    def _on_status(self, patch):
        self._statusv = {**self._statusv, **patch}
        self.statusChanged.emit()
        if self._goto and patch.get("engine") in ("live", "demo"):  # back from an install: land on the new preset
            bank, _, sw = self._goto.partition(",")
            self._goto = ""
            if bank.isdigit() and sw.isdigit():
                QTimer.singleShot(1500, lambda: self.press(int(bank), int(sw)))
        if "rigRestarted" in patch:  # a fresh session: fresh board state, then back to where we were
            self.rig = RigState(self.board)
            self._dirty = True
            if back := getattr(self, "_restore", None):
                self._restore = None
                self.press(*back)

    def _on_adopt(self, daw):
        self.rig.adopt(daw)
        self._tuner(self.rig.tuning)  # a rig that was left in tuner mode
        self._dirty = True

    def _flush(self):
        for ev in self.engine.take_pedals():  # the pedals' newest values, at this timer's rate (D47)
            self._on_event(ev)
        if self._dirty:
            self._dirty = self._pedal_dirty = False
            self._state = self.rig.snapshot()
            self._pedalsv = {k: self._state[k] for k in ("expA", "expB")}
            self.stateChanged.emit()
            self.pedalsChanged.emit()
        elif self._pedal_dirty:
            self._pedal_dirty = False
            pedals = self.rig.pedals()
            if pedals != self._pedalsv:
                self._pedalsv = pedals
                self.pedalsChanged.emit()

    @Property("QVariantMap", notify=pedalsChanged)
    def pedals(self):
        """EXP A / EXP B (and the whammy's live pitch): the fast channel."""
        return self._pedalsv

    def _check_theme(self):
        if (s := theme.stamp()) != self._stamp:
            self._stamp, self._colors = s, theme.palette()
            self.themeChanged.emit()


def run():
    QGuiApplication.setDesktopFileName(APP_ID)  # Wayland app_id = Hyprland class "guitarmood"
    app = QGuiApplication(sys.argv)
    app.setApplicationName("GuitarMood")
    app.setWindowIcon(QIcon(str(HERE / "guitarmood.svg")))
    bridge = Bridge()
    app.setFont(QFont(bridge.font))
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("rig", bridge)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml/Main.qml")))
    if not engine.rootObjects():
        sys.exit("GuitarMood: the window failed to load")
    bridge.finished.connect(lambda: app.exit(0))  # not quit(): it asks the window, which refuses until the rig is down
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: bridge.shutdown())
    if os.environ.get("GUITARMOOD_PANEL") == "guitars":  # tests / snapshots: open the guitar panel
        engine.rootObjects()[0].setProperty("guitarsOpen", True)
    if job := os.environ.pop("GUITARMOOD_VIBE_INSTALL", ""):  # scripted: press "Install & play it" for this job once live
        def install_when_live():
            if bridge.status.get("engine") in ("live", "demo"):
                bridge.vibeInstall(job)
            else:
                QTimer.singleShot(1000, install_when_live)
        QTimer.singleShot(1000, install_when_live)
    if os.environ.get("GUITARMOOD_PANEL") == "vibe":  # tests / snapshots
        engine.rootObjects()[0].setProperty("vibeOpen", True)
    if os.environ.get("GUITARMOOD_SEARCH") is not None:  # tests / snapshots: open search with this query
        def search():
            win = engine.rootObjects()[0]
            win.openSearch()
            field = win.findChild(QObject, "searchField")
            if field is not None:
                field.setProperty("text", os.environ["GUITARMOOD_SEARCH"])
        QTimer.singleShot(400, search)
    if os.environ.get("GUITARMOOD_TUNER"):  # tests / snapshots: press the tuner switch
        QTimer.singleShot(300, bridge.toggleTuner)
    if os.environ.get("GUITARMOOD_NOISE"):  # tests / snapshots: measure the active guitar's noise
        QTimer.singleShot(0, lambda: bridge.measureNoise(""))
    if os.environ.get("GUITARMOOD_CALIBRATE"):  # tests / snapshots: start calibrating the active guitar
        QTimer.singleShot(0, lambda: bridge.startCalibration(""))
    if shot := os.environ.get("GUITARMOOD_SNAPSHOT"):  # tests: render offscreen at WxH, save a PNG, quit
        path, _, size = shot.partition(",")
        win = engine.rootObjects()[0]
        if size:
            w, h = map(int, size.lower().split("x"))
            win.setWidth(w)
            win.setHeight(h)

        def grab():
            try:
                win.grabWindow().save(path)
            finally:
                app.exit(0)

        QTimer.singleShot(int(os.environ.get("GUITARMOOD_SNAPSHOT_MS", "1500")), grab)
    bridge.engine.start()
    if not os.environ.get("GUITARMOOD_NO_COVERS") and covers.missing():  # fetch any missing album art, quietly
        def fetch():
            covers.fetch_missing(log=lambda *_: None)
            bridge._dirty = True
        threading.Thread(target=fetch, daemon=True, name="covers").start()
    code = app.exec()
    if bridge.restart_to is not None:  # an installed vibe: update this checkout and start again on it
        try:
            vibe.update_launcher()
        except Exception as e:  # noqa: BLE001 - start anyway, on what's here
            print(f"GuitarMood: {e}", file=sys.stderr)
        bank, sw = bridge.restart_to
        if bank is not None and sw is not None:
            os.environ["GUITARMOOD_GOTO"] = f"{bank},{sw}"
        os.execv(sys.executable, [sys.executable, *sys.argv])
    for job in (bridge.calibration, bridge.noise):  # never leave a pw-record behind (a snapshot exits without shutdown())
        if job:
            job.cancel()
            job._stop_proc()
    if bridge.tuner:
        bridge.tuner.stop()
    sys.exit(code)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "covers":  # fetch the presets' album covers into ~/.config/guitarmood/covers
        return covers.main()
    if cmd in ("install", "uninstall"):
        from . import install
        return getattr(install, cmd)()
    if cmd in ("-h", "--help", "help"):
        return print(__doc__)
    run()


if __name__ == "__main__":
    main()
