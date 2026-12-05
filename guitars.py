"""Guitar profiles: which guitar is plugged in, and the input match that makes it reach the rig
the way the reference guitar does (experiments D37).

Every preset is voiced and levelled on one guitar, the owner's Sterling JP70 (AGENTS.md "The
owner's guitar", experiments D29): its DI WAVs are the bench input, and each `voicing` curve is
"what makes the JP70 sound like the record's pickup". So a different guitar doesn't need its
own copy of 40 presets. It needs one stage in front of the whole rig that makes it hit the amps
like the JP70: a level trim and a six-band EQ on the same bands as TONE3000's (100 Hz low shelf,
250 / 650 / 1600 / 3500 Hz bells, 8 kHz high shelf). That stage is "Guitar Match" in the Qtractor
session (qtractor_rig.GUITAR_MATCH, x42 fil4), before the tuner mute, the Selector and the
harmony tap, so the heavy, clean and harmony rigs all hear the matched guitar. The DI track
still records the raw guitar.

A profile is a JSON file:
  rigs/guitars/<id>.json                  shipped with the repo (the JP70 = the reference)
  ~/.config/guitarmood/guitars/<id>.json  saved from GuitarMood: calibrated copies and new guitars
A saved file with a shipped id overrides it, so calibrating a shipped guitar never edits the repo.
`~/.config/guitarmood/guitars/active` holds the id of the guitar that's plugged in.

GuitarMood's calibration (guitar_match.py) listens to the guitar input while the owner plays and
compares it with the reference guitar's fingerprint: note for note (harmonic levels of the same
pitch range), and picking level. Set GUITARMOOD_GUITARS to use another folder (tests).
"""

import json
import math
import os
import re
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
SHIPPED = REPO / "rigs" / "guitars"
REFERENCE = "jp70"
# The match stage's bands: TONE3000's EQ bands (tone3000.EQ_BANDS), so a match reads like a voicing.
BANDS = [("lowshelf", 100.0), ("bell", 250.0), ("bell", 650.0), ("bell", 1600.0), ("bell", 3500.0), ("highshelf", 8000.0)]
BAND_LABELS = ["100", "250", "650", "1.6k", "3.5k", "8k"]
EQ_LIMIT = 6.0     # dB per band, the voicing cap (D29): more is fizz and hiss after a 4x12
GAIN_LIMIT = 18.0  # dB, fil4's input gain range
# The stage's CCs (MIDI ch 1, Heavy track): gain, then one per band. Qtractor maps 0-127 linearly
# over each port's range (-18..+18 dB), so a step is 0.28 dB. Free numbers: 102-106 are the FCB
# router's addresses and 98-99 the clean chorus.
CC_GAIN = 108
CC_BANDS = [109, 110, 111, 112, 113, 114]
PORT_RANGE = (-18.0, 18.0)

# The Guitar Gate (qtractor_rig.GUITAR_GATE, experiments D45): a noise gate on the raw guitar,
# before Guitar Match, so its threshold is in the units the input meter reads (dBFS, 50 ms RMS)
# and a guitar's own hum and hiss never reach the amps' gain. Each guitar (each voice) keeps its
# `gate`: {"threshold_db", "floor_db", "at"}, measured from its idle noise (gate_for). Qtractor
# moves the threshold through CC 119 with its "logarithmic" mapping, which is cubic over the
# port's linear gain (value = (cc/127)^3, 2-3 dB a step around -60 dB). CC 0 = -96 dB = never closes.
CC_GATE = 119
GATE_PORT_RANGE = (0.000016, 1.0)  # LSP Gate's threshold port: linear gain, -96..0 dB
GATE_DEFAULT_DB = -66.0  # a guitar nobody measured: under any picked note, over a quiet humbucker's floor
GATE_MARGIN_DB = 10.0    # threshold = the idle noise's loud end + this (D45)
GATE_LIMITS = (-90.0, -36.0)


def user_dir():
    return Path(os.environ.get("GUITARMOOD_GUITARS") or Path.home() / ".config/guitarmood/guitars")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "guitar"


def flat_match():
    return {"gain_db": 0.0, "eq_db": [0.0] * len(BANDS)}


def clean_match(match):
    """A match with every number in range (gain ±18 dB, each band ±6 dB), rounded to 0.1 dB."""
    match = match or {}
    eq = list(match.get("eq_db") or [0.0] * len(BANDS))
    if len(eq) != len(BANDS):
        raise ValueError(f"eq_db needs {len(BANDS)} bands, got {len(eq)}")
    clamp = lambda v, lim: round(max(-lim, min(lim, float(v))), 1)
    return {"gain_db": clamp(match.get("gain_db", 0.0), GAIN_LIMIT), "eq_db": [clamp(g, EQ_LIMIT) for g in eq]}


VOICE_KEYS = ("calibration", "gate")  # measured per voice: each voice hits the rig differently


def resolve(data):
    """A guitar with `voices` (one instrument, several sounds: a push/pull voice knob, a coil
    split) plays the selected voice: its match, setting, calibration and gate become the guitar's."""
    voices = data.get("voices") or []
    if voices:
        v = next((x for x in voices if x.get("id") == data.get("voice")), voices[0])
        data["voice"] = v["id"]
        data["match"] = v.get("match") or flat_match()
        data["setting"] = v.get("setting", v.get("name", ""))
        for key in VOICE_KEYS:
            if v.get(key):
                data[key] = v[key]
            else:
                data.pop(key, None)
    data["match"] = clean_match(data.get("match"))
    return data


def _read(path, origin):
    data = json.loads(path.read_text())
    data["id"] = data.get("id") or path.stem
    data["origin"] = origin
    return resolve(data)


def _raw(gid):
    """A guitar's file as stored (saved copy over shipped), voices unresolved; None if unknown."""
    for folder in (user_dir(), SHIPPED):
        path = folder / f"{gid}.json"
        if path.is_file():
            return json.loads(path.read_text())
    return None


def alias(gid):
    """(guitar id, voice id) for an old id a guitar replaced (e.g. boden-n27-voice2), else None."""
    for g in load_all():
        if gid in (g.get("aliases") or {}):
            return g["id"], g["aliases"][gid]
    return None


def load_all():
    """Every guitar: shipped ones, overridden or joined by saved ones; the reference first."""
    out = {}
    for folder, origin in ((SHIPPED, "shipped"), (user_dir(), "saved")):
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                if "." in path.stem:  # jp70.fingerprint.json, jp70.take.json: measurements, not guitars
                    continue
                try:
                    g = _read(path, origin)
                except (OSError, ValueError) as e:  # one broken file never hides the others
                    g = {"id": path.stem, "name": path.stem, "match": flat_match(), "origin": origin,
                         "error": f"{type(e).__name__}: {e}"}
                if g["id"] in out and origin == "saved":
                    g["shipped"] = True  # a calibrated copy of a shipped guitar
                out[g["id"]] = g
    return sorted(out.values(), key=lambda g: (g["id"] != REFERENCE, g.get("name", "").lower()))


IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp")


def image_for(guitar):
    """A photo of this guitar, if there is one: its `image` (a path, relative to the saved
    folder), or <saved folder>/<id>.png/.jpg/.jpeg/.webp. None = draw it (GuitarArt.qml)."""
    folder = user_dir()
    if img := guitar.get("image"):
        path = Path(img).expanduser()
        path = path if path.is_absolute() else folder / path
        return path if path.is_file() else None
    for gid in (guitar["id"], *(guitar.get("aliases") or {})):  # a merged profile keeps its old photo
        hit = next((folder / f"{gid}{ext}" for ext in IMAGE_TYPES if (folder / f"{gid}{ext}").is_file()), None)
        if hit:
            return hit
    return None


def get(gid):
    return next((g for g in load_all() if g["id"] == gid), None)


def active_id():
    path = user_dir() / "active"
    gid = path.read_text().strip() if path.exists() else ""
    if gid and not get(gid) and (hit := alias(gid)):  # a merged profile: carry the pick (and its voice) over
        set_voice(*hit)
        set_active(hit[0])
        gid = hit[0]
    return gid if gid and get(gid) else REFERENCE


def set_voice(gid, voice_id):
    """Pick the voice a guitar with `voices` plays (stored in its saved copy)."""
    raw = _raw(gid)
    if not raw or not any(v.get("id") == voice_id for v in raw.get("voices") or []):
        raise KeyError(f"'{gid}' has no voice '{voice_id}'")
    raw["voice"] = voice_id
    _write(user_dir() / f"{gid}.json", json.dumps(raw, indent=2) + "\n")


def active():
    return get(active_id()) or {"id": REFERENCE, "name": "Reference", "match": flat_match()}


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def set_active(gid):
    if not get(gid):
        raise KeyError(f"no guitar '{gid}'")
    _write(user_dir() / "active", gid + "\n")


def save(guitar):
    """Write a guitar to the saved folder (never the repo) and return it as load_all() will. A guitar
    with voices stores its match and calibration in the selected voice."""
    g = {k: v for k, v in guitar.items() if k not in ("origin", "shipped", "error")}
    g["id"] = g.get("id") or slug(g.get("name", "guitar"))
    g["match"] = clean_match(g.get("match"))
    if g.get("voices"):
        raw = _raw(g["id"]) or g
        voices = [dict(v) for v in raw.get("voices") or g["voices"]]
        for v in voices:
            if v.get("id") == g.get("voice"):
                v["match"] = g["match"]
                for key in VOICE_KEYS:
                    if g.get(key):
                        v[key] = g[key]
        g = {k: v for k, v in g.items() if k not in ("match", "setting", *VOICE_KEYS)}
        g["voices"] = voices
    g["saved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write(user_dir() / f"{g['id']}.json", json.dumps(g, indent=2) + "\n")
    return get(g["id"])


def new_id(name):
    """A fresh id for a new guitar named `name`."""
    base, taken = slug(name), {g["id"] for g in load_all()}
    gid, n = base, 2
    while gid in taken:
        gid, n = f"{base}-{n}", n + 1
    return gid


def delete(gid):
    """Delete a saved guitar. A shipped one goes back to its shipped profile; the reference stays."""
    path = user_dir() / f"{gid}.json"
    if not path.exists():
        raise KeyError(f"'{gid}' has no saved file to delete")
    path.unlink()
    if active_id() == gid and not get(gid):
        set_active(REFERENCE)


def to_cc(db):
    lo, hi = PORT_RANGE
    return max(0, min(127, round((db - lo) / (hi - lo) * 127)))


def from_cc(value):
    lo, hi = PORT_RANGE
    return lo + value / 127 * (hi - lo)


def match_ccs(guitar):
    """[(cc, value)] on MIDI ch 1 that set the Guitar Match stage to this guitar, live."""
    m = clean_match(guitar.get("match"))
    return [(CC_GAIN, to_cc(m["gain_db"]))] + [(cc, to_cc(g)) for cc, g in zip(CC_BANDS, m["eq_db"])]


def gate_threshold(guitar):
    """The Guitar Gate threshold (dBFS) this guitar plays with: its measured one, else the default."""
    t = ((guitar or {}).get("gate") or {}).get("threshold_db")
    return round(max(GATE_LIMITS[0], min(GATE_LIMITS[1], float(t))), 1) if t is not None else GATE_DEFAULT_DB


def gate_for(floor_db):
    """The threshold for a guitar whose idle noise reads `floor_db` at its loud end (p90 of 50 ms
    RMS windows, strings muted): far enough over it that the noise never opens the gate (D45)."""
    return round(max(GATE_LIMITS[0], min(GATE_LIMITS[1], floor_db + GATE_MARGIN_DB)), 1)


def gate_cc(db):
    """CC value that puts the gate's threshold nearest `db` under Qtractor's cubic mapping."""
    return min(range(128), key=lambda c: abs(gate_from_cc(c) - db))


def gate_from_cc(value):
    lo, hi = GATE_PORT_RANGE
    return 20 * math.log10(lo + (value / 127) ** 3 * (hi - lo))


def gate_ccs(guitar):
    """[(cc, value)] on MIDI ch 1 that set the Guitar Gate to this guitar's threshold, live."""
    return [(CC_GATE, gate_cc(gate_threshold(guitar)))]


def input_ccs(guitar):
    """Everything GuitarMood sends when the guitar (or its voice, match or gate) changes."""
    return match_ccs(guitar) + gate_ccs(guitar)


def quantized(match):
    """The match as the stage plays it after CC quantisation (0.28 dB steps)."""
    m = clean_match(match)
    return {"gain_db": round(from_cc(to_cc(m["gain_db"])), 2), "eq_db": [round(from_cc(to_cc(g)), 2) for g in m["eq_db"]]}


def exp_a(guitar):
    """What EXP A and SW6 do with this guitar: "wah" (default) or "whammy" (no tremolo: whammy.py, D39)."""
    return "whammy" if (guitar or {}).get("exp_a") == "whammy" else "wah"


def summary(guitar):
    """'+3.5 dB · 3.5k +2.0 · 8k -1.5' for the board, or 'flat'."""
    m = clean_match(guitar.get("match"))
    parts = [f"{m['gain_db']:+.1f} dB"] if abs(m["gain_db"]) >= 0.1 else []
    parts += [f"{lab} {g:+.1f}" for lab, g in zip(BAND_LABELS, m["eq_db"]) if abs(g) >= 0.1]
    return " · ".join(parts) or "flat"
