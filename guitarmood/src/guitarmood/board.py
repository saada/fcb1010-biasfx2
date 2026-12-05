"""The board as the rig defines it: what every FCB1010 switch does in every bank.

Everything comes from the rig repo (rig.py, tone3000.py, qtractor_rig.py, rigs/*.json), so
GuitarMood never disagrees with the sysex on the pedal or the Qtractor session.
"""

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(os.environ.get("GUITARMOOD_RIG", Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(REPO))

import qtractor_rig as qr  # noqa: E402
import rig as fcb  # noqa: E402
import tone3000 as t3k  # noqa: E402

# Toggle ids by CC. "daw" toggles are Qtractor plugins and survive a preset load; "t3k"
# toggles are TONE3000 block switches, reset to the preset's own state by every PC on ch 1.
TOGGLES = {
    qr.CC_WAH: ("wah", "daw"),
    qr.CC_OCTAVER: ("octaver", "daw"),
    qr.CC_HARMONY: ("harmony", "daw"),
    qr.CC_CHORUS: ("chorus", "daw"),
    qr.CC_VIBE: ("vibe", "daw"),
    22: ("boost", "t3k"),
    23: ("drive", "t3k"),
    24: ("delay", "t3k"),
    30: ("delay2", "t3k"),
    26: ("lead", "t3k"),
    qr.CC_TUNER: ("tuner", "helper"),
}
# Which TONE3000 chain block each t3k toggle switches (left chain, 0-based).
TOGGLE_BLOCK = {"boost": 0, "drive": 1, "delay": 4, "delay2": 5, "lead": 4}
SCENE_LABELS = {"rhythm": "Rhythm", "solo": "Lead", "clean": "Clean", "acoustic": "Acoustic", "crunch": "Crunch"}


@dataclass
class Switch:
    sw: int
    kind: str  # scene | song | toggle | empty
    key: str  # scene name, song PC, or toggle id
    label: str
    detail: str = ""


NAMES = Path(__file__).with_name("bank_names.json")


def display_name(title):
    """(name, tagline) GuitarMood shows for a bank titled `title` in rig.py (bank_names.json)."""
    import json
    try:
        entry = json.loads(NAMES.read_text()).get(title) or {}
    except (OSError, ValueError):
        entry = {}
    return entry.get("name", title), entry.get("tagline", "")


@dataclass
class Bank:
    number: int
    kind: str  # scenes | songs
    title: str
    subtitle: str
    switches: dict = field(default_factory=dict)  # sw -> Switch
    song: dict = field(default_factory=dict)  # scene banks: the heavy rig's `song` block
    presets: dict = field(default_factory=dict)  # scene kind -> PC

    @property
    def name(self):
        return display_name(self.title)[0]

    @property
    def tagline(self):
        return display_name(self.title)[1] or self.subtitle


def short(text, limit=48):
    """First clause of a rig label: 'MXR Micro Amp, low gain (clean solo lift)' -> 'MXR Micro Amp'."""
    text = re.split(r" \(|, | — | - ", text or "", maxsplit=1)[0].strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
NOT_ARTIST = re.compile(r"BPM|\bmajor\b|\bminor\b|^~?\d")


def song_detail(name, reference):
    """What a song tile says under its name: who and when, from the preset's `reference`.
    'Crazy Train (138 BPM): Ozzy Osbourne, Blizzard of Ozz (1980, ...)' -> 'Ozzy Osbourne · 1980';
    'The rhythm tone of Images and Words (Dream Theater, 1992, ...)' -> 'Dream Theater · 1992'."""
    ref = (reference or "").strip()
    head, colon, tail = ref.partition(": ")
    paren = re.search(r"\(([^)]*)\)", head)
    if paren and not NOT_ARTIST.search(paren.group(1)):
        source = paren.group(1)
    elif colon and head.lower().startswith(name.split(" ")[0].lower()):
        source = tail
    else:
        source = head
    artist = re.split(r", | \(| / ", source, maxsplit=1)[0].strip()
    if not artist or YEAR.fullmatch(artist) or NOT_ARTIST.search(artist):
        artist = re.split(r", | \(| / ", head, maxsplit=1)[0].strip()
    year = YEAR.search(ref)
    return short(f"{artist} · {year.group(1)}" if year and year.group(1) not in artist else artist, 40)


def key_name(song):
    """'E natural minor (Rime ...)' -> 'E minor'; falls back to the harmony scale."""
    note = song.get("harmony_scale_note", "")
    m = re.match(r"([A-G][#b]?) (?:natural )?(major|minor|dorian|mixolydian|phrygian)", note, re.I)
    if m:
        return f"{m.group(1)} {m.group(2).lower()}"
    return song.get("harmony_scale", "").replace("Major", "major").replace("Minor", "minor")


class Board:
    def __init__(self):
        self.rigs = {r["pc"]: r for r in t3k.load_rigs()}
        self.settings = qr.song_settings()  # heavy PC -> (solo echo ms, harmony scale)
        self.chorus, self.vibe = qr.chorus_settings(), qr.vibe_settings()  # per-song DAW settings (the pedalboard's knobs)
        self.banks = {}
        self.song_pc = {}  # song PC -> (bank, sw)
        self.heavy_pc = {}  # scene bank heavy PC -> bank
        for bank in fcb.BANKS_IN_USE:
            self.banks[bank] = self._scene_bank(bank) if bank in fcb.SCENE_BANKS else self._song_bank(bank)
        # The session starts on the heavy instance's first preset (qtractor_rig.tone3000_state):
        # Maiden Heavy, in a scene bank or (since D41) a song bank.
        start_pc = next((r["pc"] for r in t3k.load_rigs() if r.get("scene") == "heavy"), None)
        self.start_pc = start_pc
        self.start_bank = (min(fcb.SCENE_BANKS) if fcb.SCENE_BANKS
                           else self.song_pc.get(start_pc, (min(self.banks), None))[0])
        self._layout = None  # the FCB layout, built on first use

    def _toggle_switches(self, bank, song=None):
        out = {}
        for sw, cc, name in fcb.toggles(bank):
            tid, _ = TOGGLES[cc]
            label = {"wah": "Wah", "octaver": "Octaver", "harmony": "Harmony", "chorus": "Chorus", "vibe": "Vibe", "boost": "Boost",
                     "drive": "Drive", "delay": "Delay", "delay2": "Delay 2", "lead": "Lead", "tuner": "Tuner"}[tid]
            if tid in ("delay", "delay2") and bank in fcb.SCENE_BANKS:  # "Evil That Men Do delay (375 ms)"
                label = short(name, 40).replace(" delay", "") + " Delay"
            detail = {"wah": "EXP A sweeps it", "octaver": "an octave down", "chorus": "stereo · the song's rate", "vibe": "Uni-Vibe · the song's rate", "lead": "boost + echo",
                      "tuner": "mutes the rig"}.get(tid, "")
            if tid == "delay2" and bank not in fcb.SCENE_BANKS:  # Dream Theater's solo delay (D41): its only delay pedal
                label = "Delay"
            if tid == "lead" and "lift" in name:  # Dream Theater's LEAD: the album's lead pedal + a level lift (D41)
                detail = "lead pedal + lift"
            if tid == "harmony" and song:
                detail = f"a 3rd above · {key_name(song)}"
            out[sw] = Switch(sw, "toggle", tid, label, detail)
        return out

    def _scene_bank(self, bank):
        p = fcb.SCENE_BANKS[bank]
        heavy = self.rigs[p["heavy"][0]]
        song = heavy.get("song", {})
        title = fcb.BANK_NAMES.get(bank, short(heavy["name"]))
        subtitle = f"Brave New World tone · {song.get('reference', '')}".strip(" ·")
        b = Bank(bank, "scenes", title, subtitle, song=song, presets={k: v[0] for k, v in p.items()})
        details = {"rhythm": "both guitars · unity", "solo": "amps pushed · +2 dB",
                   "clean": short(self.rigs[p["clean"][0]]["name"]), "acoustic": short(self.rigs[p["acoustic"][0]]["name"]),
                   "crunch": "volume rolled back"}
        for sw, scene in enumerate(fcb.SCENE_SWITCHES, 1):
            b.switches[sw] = Switch(sw, "scene", scene, SCENE_LABELS[scene], details[scene])
        b.switches.update(self._toggle_switches(bank, song))
        self.heavy_pc[p["heavy"][0]] = bank
        return b

    def _song_bank(self, bank):
        songs = [(sw, pc, name) for b, sw, pc, name in fcb.SONGS if b == bank]
        b = Bank(bank, "songs", fcb.BANK_NAMES.get(bank, f"Songs {bank}"), " · ".join(n for _, _, n in songs))
        for sw in range(1, 6):
            hit = next(((pc, name) for s, pc, name in songs if s == sw), None)
            if hit:
                pc, name = hit
                b.switches[sw] = Switch(sw, "song", str(pc), name, song_detail(name, self.rigs[pc].get("reference", "")))
                self.song_pc[pc] = (bank, sw)
            else:
                b.switches[sw] = Switch(sw, "empty", "", "—")
        song = next((self.rigs[pc]["song"] for _, pc, _ in songs if "song" in self.rigs.get(pc, {})), None)
        b.switches.update(self._toggle_switches(bank, song))  # a song with a `song` block: SW7 HARMONY's key
        return b

    def index(self):
        """Every scene and song on the board, for GuitarMood's search: where it is and what it is."""
        from . import covers
        out = []
        for n, bank in sorted(self.banks.items()):
            for sw in range(1, 6):
                s = bank.switches.get(sw)
                if s is None or s.kind not in ("song", "scene"):
                    continue
                if s.kind == "song":
                    rig = self.rigs.get(int(s.key), {})
                else:
                    kind = {"clean": "clean", "acoustic": "acoustic"}.get(s.key, "heavy")
                    rig = self.rigs.get(bank.presets.get(kind), {})
                rec = covers.albums().get(rig.get("name", ""), {})
                out.append({"bank": n, "sw": sw, "label": s.label, "detail": s.detail, "kind": s.kind,
                            "bankName": bank.name, "preset": rig.get("name", ""),
                            "artist": rec.get("artist", ""), "album": rec.get("album", ""), "year": rec.get("year", ""),
                            "cover": covers.uri_for(rig.get("name", "")),
                            "text": " ".join(str(x) for x in (s.label, s.detail, bank.name, bank.title, rig.get("name", ""),
                                                              rec.get("artist", ""), rec.get("album", ""), rec.get("year", ""),
                                                              rig.get("reference", ""))).lower()})
        return out

    def messages(self, bank, sw):
        """What a stomp on that switch reaches the rig as, from the same layout the router maps
        (rig.layout): the pedal's own messages, then each preset's DAW chorus and tail CCs.
        Empty for an unused switch."""
        if self._layout is None:
            self._layout = {(b, s): list(m) for b, s, m in fcb.layout()}
        return list(self._layout.get((bank, sw), []))

    def block_default(self, pc, toggle):
        """The preset's own on/off state for the block a t3k toggle switches (None = empty slot)."""
        rig = self.rigs.get(pc)
        if rig is None or toggle not in TOGGLE_BLOCK:
            return None
        left = rig.get("left", [])
        i = TOGGLE_BLOCK[toggle]
        if i >= len(left) or left[i].get("type") == "insert":
            return None
        return bool(left[i].get("enabled", True))

    def block_label(self, pc, toggle):
        rig = self.rigs.get(pc)
        if rig is None or toggle not in TOGGLE_BLOCK:
            return ""
        left = rig.get("left", [])
        i = TOGGLE_BLOCK[toggle]
        return short(left[i].get("label", ""), 40) if i < len(left) and left[i].get("type") != "insert" else "empty slot"

    def clean_kind(self, pc):
        return self.rigs.get(pc, {}).get("scene")
