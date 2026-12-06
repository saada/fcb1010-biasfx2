"""What the rig is doing right now, rebuilt from the FCB1010's MIDI.

The FCB only ever sends fixed messages (a toggle switch sends CC 127 on every press), so the
state follows the rig's own rules:
  - DAW toggles (wah, octaver, harmony, chorus, vibe) flip on every press and survive preset loads.
  - TONE3000 block toggles (boost, drive, delay, lead) flip too, but every Program Change on
    channel 1 reloads the preset and puts the block back to the preset's saved state.
  - The scene is decided by the CC 81 that ends every scene switch's burst
    (PC ch1, PC ch2, PC ch3, CC 80, CC 81): CC 81 > 63 = the clean instance, which plays
    whatever PC ch 2 loaded (clean or acoustic); otherwise CC 80 picks rhythm/solo/crunch.
  - SW10 (CC 28) toggles the tuner; GuitarMood runs the helper, so this is the real state.
The FCB's UP/DOWN pedals send nothing, so the bank shown is the one the last press came from.
"""

import re
import time

from . import covers, gear
from .board import TOGGLES, Board, fcb, key_name, qr, short, t3k

LINE = re.compile(r"(Program change|Control change)\s+(\d+), (?:program (\d+)|controller (\d+), value (\d+))")


def parse(line):
    """One aseqdump line -> ("pc", ch, program) | ("cc", ch, cc, value) | None."""
    m = LINE.search(line)
    if not m:
        return None
    if m.group(1) == "Program change":
        return ("pc", int(m.group(2)), int(m.group(3)))
    return ("cc", int(m.group(2)), int(m.group(4)), int(m.group(5)))


def short_label(text):
    """A block label for the chain strip: its first clause, at most 26 characters."""
    return short(text, 26)


def volume_readout(db):
    """EXP B's readout: the Volume stage's gain, e.g. "-6.0 dB" (None = mute)."""
    return "mute" if db is None else f"{db:+.1f} dB"


SCENE_BY_DRIVE = {drive: name for name, (drive, select, kind) in t3k.SCENES.items() if not select and name != "rhythm"}


class RigState:
    def __init__(self, board: Board):
        self.board = board
        self.bank = board.start_bank
        start = board.banks[self.bank]
        self.heavy_pc = start.presets.get("heavy", board.start_pc)
        self.clean_pc = start.presets.get("clean")
        self.harmony_pc = start.presets.get("harmony")
        self.drive, self.select = t3k.SCENES["rhythm"][0], 0
        self.scene = "rhythm" if start.kind == "scenes" else None
        self.song_sw = None
        self.daw = {"wah": False, "octaver": False, "harmony": False, "chorus": False, "vibe": False}
        self.flips = {}  # t3k toggle -> presses since the last preset load
        self.t3k_known = True
        self.tuning = False
        self.exp = {qr.CC_WAH_SWEEP: None, fcb.VOLUME_CC: None}  # EXP A, EXP B: unknown until moved
        self.volume_db = qr.fcb_router.volume_db(qr.fcb_router.VOLUME_NOMINAL_CC)  # the Volume stage, as the session starts
        self.last = "Session start: " + start.title
        self.last_sw = None
        self.synced = True
        self.presses = 0
        self.via = "pedal"  # or "screen": the FCB's own display doesn't follow screen presses
        self.last_at = time.monotonic()
        self.guitar = qr.guitars.active()  # the plugged-in guitar (the Bridge updates it on a pick)
        # the whammy (D39), as the router last reported it; on/off follows the guitar's EXP A job
        self.whammy = {"armed": True, "st": 0.0, "dive": None, "raw": None}

    # ---------------------------------------------------------------- input
    def feed(self, event):
        """Apply one MIDI event. Returns an action for the helper side, or None:
        ("song", heavy_pc) on a scene bank's heavy PC, ("tuner", on) on SW10."""
        if event[0] == "addr":  # the router's decoded address: the bank, exactly (UP/DOWN send nothing)
            _, bank, sw = event
            if bank in self.board.banks:
                self.bank = bank
            else:
                self.last, self.last_sw = f"Bank {bank} SW{sw}: nothing on it in the layout", None
            return None
        if event[0] == "volume":  # the router's volume status: (raw pedal, the stage's dB or None) (D51)
            _, raw, db = event
            self.exp[fcb.VOLUME_CC], self.volume_db = raw / 127, db
            return None
        if event[0] == "c14":  # the 14-bit gain itself: the status that comes with it is what's shown
            return None
        if event[0] == "whammy":  # the router's whammy status: (mode, armed, st, dive, raw)
            _, mode, armed, st, dive, raw = event
            if armed != self.whammy["armed"] and self.whammy_mode:
                self.presses += 1
                self.last_sw = self._switch_for("wah")
                self.last = f"Whammy {'armed' if armed else 'off'}"
            self.whammy.update(armed=armed, st=st, dive=dive, raw=raw)
            return None
        kind, ch, *rest = event
        self.last_at = time.monotonic()
        if kind == "pb":  # the whammy's pitch (14-bit), when no status came with it
            if ch == 0:
                self.whammy["st"] = round(qr.whammy.st_from_pitchbend(rest[0]), 2)
            return None
        if kind == "pc":
            (program,) = rest
            if ch == 0:
                return self._heavy_pc(program)
            if ch == 1:
                self.clean_pc = program
            elif ch == 2:
                self.harmony_pc = program
            return None
        cc, value = rest
        if ch != 0:
            return None
        if cc == fcb.VOLUME_CC:  # a tapered 7-bit CC (display-only logs): the pedal's travel and the dB
            self.volume_db = qr.fcb_router.volume_db(value)
            self.exp[cc] = qr.fcb_router.volume_travel(value)
            return None
        if cc in self.exp:
            self.exp[cc] = value / 127
            return None
        if cc == t3k.SCENE_DRIVE_CC:
            self.drive = value
            return None
        if cc == t3k.SCENE_SELECT_CC:
            self.select = value
            self._settle_scene()
            return None
        if cc == qr.CC_WAH and self.whammy_mode:  # SW6 arms the whammy: the router reports it
            return None
        if cc in TOGGLES and value >= 64:
            tid, where = TOGGLES[cc]
            self.presses += 1
            self.last_sw = self._switch_for(tid)
            if where == "daw":
                self.daw[tid] = not self.daw[tid]
                self.last = f"{self._label(tid)} {'on' if self.daw[tid] else 'off'}"
            elif where == "t3k":
                self.flips[tid] = self.flips.get(tid, 0) + 1
                self.last = f"{self._label(tid)} {'on' if self.toggle_on(tid) else 'off'}"
            else:
                self.tuning = not self.tuning
                self.last = "Tuner on: rig muted" if self.tuning else "Tuner off: playing"
                return ("tuner", self.tuning)
        return None

    def _heavy_pc(self, program):
        self.heavy_pc = program
        self.flips.clear()
        self.t3k_known = True
        self.synced = True
        self.presses += 1
        if program in self.board.song_pc:
            self.bank, self.song_sw = self.board.song_pc[program]
            self.scene = None
            self.last_sw = self.song_sw
            self.last = f"Song: {self.board.banks[self.bank].switches[self.song_sw].label}"
            # a song with per-song settings (Maiden since D41): its solo echo time and harmony scale
            return ("song", program) if program in self.board.settings else None
        if program in self.board.heavy_pc:
            self.bank = self.board.heavy_pc[program]
            self.song_sw = None
            return ("song", program)
        return None

    def _settle_scene(self):
        bank = self.board.banks[self.bank]
        if bank.kind != "scenes":
            return
        if self.select > 63:
            self.scene = "acoustic" if self.board.clean_kind(self.clean_pc) == "acoustic" else "clean"
        else:
            self.scene = SCENE_BY_DRIVE.get(self.drive, "rhythm")
        self.presses += 1
        self.synced = True
        self.last_sw = next(sw for sw, s in bank.switches.items() if s.key == self.scene)
        self.last = f"{bank.switches[self.last_sw].label}"

    SCENE_PRESET = {"rhythm": "heavy", "solo": "heavy", "crunch": "heavy", "clean": "clean", "acoustic": "acoustic"}

    def _cover_of(self, bank, s):
        """The album cover (file URI) of the preset a song or scene switch plays, or ""."""
        if s.kind == "song":
            pc = int(s.key)
        elif s.kind == "scene":
            pc = bank.presets.get(self.SCENE_PRESET.get(s.key, "heavy"))
        else:
            return ""
        rig = self.board.rigs.get(pc)
        return covers.uri_for(rig["name"]) if rig else ""

    def _bank_cover(self, bank):
        """A bank's cover for the setlist: its first switch that has one."""
        return next((c for sw in range(1, 6) if (s := bank.switches.get(sw)) and (c := self._cover_of(bank, s))), "")

    def _playing_cover(self):
        if not self.synced:
            return ""
        rig = self.board.rigs.get(self.clean_pc if self.select > 63 else self.heavy_pc)
        return covers.uri_for(rig["name"]) if rig else ""

    def _reference(self):
        """The record the playing preset is after: its `reference`, first clause."""
        pc = self.clean_pc if self.select > 63 else self.heavy_pc
        if not self.synced:
            return ""
        return short((self.board.rigs.get(pc) or {}).get("reference", ""), 90)

    # ---------------------------------------------------------------- queries
    @property
    def whammy_mode(self):
        """EXP A + SW6 are the whammy (the guitar has no tremolo), not the wah."""
        return qr.guitars.exp_a(self.guitar) == "whammy"

    def whammy_dive(self):
        """The heel's dive on the preset playing now (semitones)."""
        if self.whammy["dive"] is not None:
            return self.whammy["dive"]
        pc = self.clean_pc if self.select > 63 else self.heavy_pc
        rig = self.board.rigs.get(pc)
        return qr.whammy.dive_st(rig) if rig else qr.whammy.DIVE_ST

    def whammy_readout(self):
        st = self.whammy["st"] or 0.0
        return "rest" if abs(st) < 0.005 else f"{st:+.1f} st"

    def toggle_on(self, tid):
        """True/False, or None when the rig doesn't know (adopted session, empty block)."""
        if tid in self.daw:
            return self.daw[tid]
        if tid == "tuner":
            return self.tuning
        if not self.t3k_known:
            return None
        odd = self.flips.get(tid, 0) % 2 == 1
        if tid == "lead":  # boost + echo together: "on" = switched since the preset loaded
            return odd
        default = self.board.block_default(self.heavy_pc, tid)
        return None if default is None else default ^ odd

    def _switch_for(self, tid):
        bank = self.board.banks[self.bank]
        return next((sw for sw, s in bank.switches.items() if s.key == tid), None)

    def _label(self, tid):
        sw = self._switch_for(tid)
        return self.board.banks[self.bank].switches[sw].label if sw else tid.title()

    def adopt(self, daw):
        """A rig that was already running: take the DAW toggles from its saved session and
        mark what only a fresh press can tell (bank, scene, TONE3000 blocks) as unknown."""
        self.daw.update({k: v for k, v in daw.items() if k in self.daw})
        self.tuning = daw.get("tuner", False)
        self.t3k_known = False
        self.synced = False
        self.last = "Joined a running rig: press a scene switch to sync"

    # ---------------------------------------------------------------- the signal path
    # TONE3000 blocks (left chain index) each toggle switches; "lead" = boost + echo together.
    BLOCK_TOGGLES = {0: ("boost", "lead"), 1: ("drive",), 4: ("delay", "lead"), 5: ("delay2",)}
    ROLE_NAMES = {"boost": "Boost", "drive": "Drive", "amp": "Amp", "cab": "Cab", "echo": "Delay", "echo2": "Delay",
                  "ambience": "Room"}

    def chain(self):
        """What the guitar goes through right now, in order: the guitar match, the DAW stages
        this bank switches, the playing preset's blocks (both sides of a dual rig), each lit or
        not (None = unknown), with how it looks on the pedalboard (gear.describe)."""
        b = self.board
        bank = b.banks[self.bank]
        sw_of = {s.key: sw for sw, s in bank.switches.items() if s.kind == "toggle"}  # toggle id -> its footswitch
        toggles = set(sw_of)
        clean = self.select > 63
        pc = self.clean_pc if clean else self.heavy_pc
        rig = b.rigs.get(pc) or {}
        g = self.guitar
        out = []

        def add(entry, raw=None, daw=None, sw=None):
            # sw: the footswitch that toggles this piece of gear in this bank (the pedal is the switch)
            entry["gear"] = gear.describe(dict(entry, _block=raw or {}), rig, daw)
            entry["sw"] = sw or 0
            out.append(entry)

        add({"role": "guitar", "name": "Guitar", "label": g.get("name", "").replace("Strandberg ", "").replace("Sterling ", ""),
             "detail": "reference" if g["id"] == qr.guitars.REFERENCE else qr.guitars.summary(g), "on": True, "daw": True})
        out[-1]["gear"]["look"] = g.get("look") or {}
        img = qr.guitars.image_for(g)
        out[-1]["gear"]["image"] = img.as_uri() if img else ""
        if "tuner" in toggles:  # first on the board, like a real one: SW10 mutes the rig and tunes
            add({"role": "tuner", "name": "Tuner", "label": "mutes the rig", "detail": "", "on": self.tuning, "daw": True},
                sw=sw_of["tuner"])
        thr = qr.guitars.gate_threshold(g)  # the Guitar Gate: before every amp, always on (D45)
        add({"role": "gate", "name": "Gate", "label": "measured" if g.get("gate") else "default",
             "detail": f"{thr:g} dB", "on": True, "daw": True}, daw={"threshold_db": thr, "measured": bool(g.get("gate"))})
        if "wah" in toggles and self.whammy_mode:  # SW6 + EXP A are the whammy with this guitar (D39)
            add({"role": "whammy", "name": "Whammy", "label": "EXP A", "detail": "",  # its live pitch: pedals()
                 "on": self.whammy["armed"], "daw": True}, sw=sw_of["wah"])
        elif "wah" in toggles:
            add({"role": "wah", "name": "Wah", "label": "EXP A", "detail": "", "on": self.daw["wah"], "daw": True}, sw=sw_of["wah"])
        if "vibe" in toggles:
            add({"role": "vibe", "name": "Vibe", "label": "Uni-Vibe-style", "detail": "", "on": self.daw["vibe"], "daw": True},
                daw=b.vibe.get(self.heavy_pc), sw=sw_of["vibe"])
        sides = [("", rig.get("left", []))] + ([("R", rig["right"])] if rig.get("right") else [])
        for side, blocks in sides:
            for i, blk in enumerate(blocks):
                if blk.get("type") == "insert":
                    continue
                default = bool(blk.get("enabled", True))
                on = default
                hits = []
                if not clean and not side:
                    hits = [t for t in self.BLOCK_TOGGLES.get(i, ()) if t in toggles]
                    if hits and not self.t3k_known:
                        on = None
                    elif hits:
                        on = default ^ (sum(self.flips.get(t, 0) for t in hits) % 2 == 1)
                role = blk.get("role", blk.get("type", ""))
                if side and role not in ("amp", "cab"):
                    continue  # the right side's echo / room mirror the left's
                detail = f"{blk['delay_ms']} ms" if blk.get("type") == "echo" and blk.get("delay_ms") else ""
                add({"role": role, "name": ("R " if side else "") + self.ROLE_NAMES.get(role, role.title()),
                     "label": short_label(blk.get("label", "")), "detail": detail, "on": on, "daw": False, "side": side}, blk,
                    sw=sw_of[hits[0]] if hits else None)
        for tid, name in (("octaver", "Octaver"), ("chorus", "Chorus"), ("harmony", "Harmony")):
            if tid in toggles:
                add({"role": tid, "name": name, "label": "", "detail": "", "on": self.daw[tid], "daw": True},
                    daw=b.chorus.get(self.heavy_pc) if tid == "chorus" else None, sw=sw_of[tid])
        if clean and "chorus" in rig:
            add({"role": "chorus", "name": "Chorus", "label": "clean", "detail": "", "on": True, "daw": True},
                daw=qr.CHORUS_DEFAULT | rig["chorus"])
        return out

    def record(self):
        """The record's own rig for the playing preset (its `record` field), or None."""
        if not self.synced:
            return None
        pc = self.clean_pc if self.select > 63 else self.heavy_pc
        return (self.board.rigs.get(pc) or {}).get("record")

    # ---------------------------------------------------------------- output
    def pedals(self):
        """The expression pedals alone: they stream (EXP at ~100 Hz, the whammy's glide at 250 Hz), so
        GuitarMood sends them on their own small channel instead of rebuilding the whole board."""
        return {
            "expA": ({"cc": qr.CC_WAH_SWEEP, "label": "Whammy", "live": self.whammy["armed"],
                      "value": None if self.whammy["raw"] is None else self.whammy["raw"] / 127,
                      "readout": self.whammy_readout(), "whammy": True}
                     if self.whammy_mode else
                     {"cc": qr.CC_WAH_SWEEP, "label": "Wah sweep", "value": self.exp[qr.CC_WAH_SWEEP],
                      "live": self.daw["wah"]}),
            "expB": {"cc": fcb.VOLUME_CC, "label": "Volume", "value": self.exp[fcb.VOLUME_CC], "live": True,
                     "readout": volume_readout(self.volume_db)},
        }

    def snapshot(self):
        b = self.board
        bank = b.banks[self.bank]
        switches = []
        for sw in range(1, 11):
            s = bank.switches.get(sw)
            if s is None:
                switches.append({"sw": sw, "kind": "empty", "key": "", "label": "—", "detail": "", "on": False,
                                 "known": True, "last": False})
                continue
            detail = s.detail
            if s.kind == "scene":  # never light a guess: an adopted rig shows "?" until a press
                on, known = self.synced and s.key == self.scene, self.synced
            elif s.kind == "song":
                on, known = self.synced and self.song_sw == sw, self.synced
            elif s.kind == "toggle":
                state = self.toggle_on(s.key)
                on, known = bool(state), state is not None
                if s.key in ("boost", "drive", "delay", "delay2") and not detail:
                    detail = b.block_label(self.heavy_pc, s.key)
                    if b.block_default(self.heavy_pc, s.key) is None and self.t3k_known:
                        known = True  # an empty slot: the switch does nothing in this preset
                        detail = "empty slot in this preset"
            else:
                on, known = False, True
            key, label = s.key, s.label
            if s.key == "wah" and self.whammy_mode:  # this guitar has no tremolo: SW6 arms the whammy (D39)
                key, label, on, known = "whammy", "Whammy", self.whammy["armed"], True
                detail = f"EXP A dives {self.whammy_dive():+g} st"
            switches.append({"sw": sw, "kind": s.kind, "key": key, "label": label, "detail": detail,
                             "on": on, "known": known, "last": sw == self.last_sw, "cover": self._cover_of(bank, s)})
        song = bank.song
        ms = b.settings.get(bank.presets.get("heavy"), (None,))[0] if bank.kind == "scenes" else None
        facts = []
        if bank.kind == "scenes":
            facts = [f for f in (key_name(song) and f"Key {key_name(song)}",
                                 song.get("tempo_bpm") and f"{song['tempo_bpm']} BPM") if f]
        playing = ""
        if bank.kind == "scenes" and self.scene and self.synced:
            playing = bank.switches[next(sw for sw, s in bank.switches.items() if s.key == self.scene)].label
        elif self.song_sw:
            playing = bank.switches[self.song_sw].label
        numbers = sorted(b.banks)
        i = numbers.index(self.bank)
        nb = lambda n: {"number": n, "title": b.banks[n].title, "subtitle": b.banks[n].subtitle,
                        "name": b.banks[n].name, "tagline": b.banks[n].tagline} if n is not None else None
        return {
            "bank": self.bank, "bankKind": bank.kind, "title": bank.title, "subtitle": bank.subtitle,
            "name": bank.name, "tagline": bank.tagline,
            "facts": facts, "playing": playing, "synced": self.synced,
            "switches": switches,
            **self.pedals(),
            "tuning": self.tuning,
            "chain": self.chain(),
            "record": self.record(),
            "cover": self._playing_cover(),
            "reference": self._reference(),
            "presses": self.presses,
            "lastSw": self.last_sw or 0,
            "last": self.last + (" · on screen" if self.via == "screen" else ""),
            "via": self.via,
            "up": nb(numbers[i + 1] if i + 1 < len(numbers) else None),
            "down": nb(numbers[i - 1] if i > 0 else None),
            "banks": [dict(nb(n), current=n == self.bank, kind=b.banks[n].kind, cover=self._bank_cover(b.banks[n])) for n in numbers],
        }

