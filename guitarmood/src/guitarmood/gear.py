"""How each block of the signal path looks on GuitarMood's pedalboard: a stompbox, a wah, an amp
head or a cab, with the knob settings the preset records.

The settings come from the labels the presets already carry (the capture's own knob positions,
e.g. "Ibanez TS9, drive 3 / tone 5 / level 5", "Fender Twin, V4 T6 M7 B5", "Fortin 33, 3
o'clock") and from the numbers the rig itself sets (an echo's time / feedback / mix, a room's mix
and length, the DAW chorus's rate / depth / mix). A knob nobody recorded is not drawn.
Colours are the real pedals' and amps' where the label names one, so a TS9 is green.
"""

import re

# Knob words (as the labels write them) -> the name printed under the knob.
WORDS = {
    "drive": "Drive", "tone": "Tone", "level": "Level", "vol": "Vol", "volume": "Vol", "gain": "Gain",
    "bass": "Bass", "mid": "Mid", "middle": "Mid", "treble": "Treble", "presence": "Pres",
    "contour": "Contour", "sustain": "Sustain", "fuzz": "Fuzz", "bias": "Bias", "comp": "Comp", "eq": "EQ",
    "dist": "Dist", "filter": "Filter", "balance": "Balance", "boost": "Boost", "cut": "Cut", "master": "Master",
    "mv": "Master",
}
PEDAL_LETTERS = {"d": "Drive", "t": "Tone", "l": "Level", "f": "Filter", "g": "Gain", "o": "Output", "v": "Vol"}
AMP_LETTERS = {"v": "Vol", "t": "Treble", "m": "Mid", "b": "Bass", "p": "Pres", "g": "Gain"}

NUM = r"(\d+(?:\.\d+)?)"
WORD_RE = re.compile(r"\b(" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")(?: i)?[ :=]*" + NUM + r"\b", re.I)
LETTER_RE = re.compile(r"(?<![\w-])([A-Za-z])-?" + NUM + r"(?![\w.])")
CLOCK_RE = re.compile(r"(?:@ ?)?\b(\d{1,2}) o'clock\b|\bnoon\b|\bat noon\b", re.I)
PCT_RE = re.compile(r"\b(\d{1,3}) ?%")


def clock(hour):
    """A knob's clock position -> 0..10 (7 o'clock = 0, noon = 5, 5 o'clock = 10)."""
    return round(((hour - 7) % 12) / 10 * 10, 1)


def knobs_from_label(label, amp=False):
    """[{name, value 0..10, text}] from a capture label; [] when it records no settings."""
    text = label or ""
    found, seen = [], set()

    def add(name, value, shown=None):
        if name in seen or value is None:
            return
        v = max(0.0, min(10.0, float(value)))
        seen.add(name)
        found.append({"name": name, "value": v, "text": shown or (f"{v:g}")})

    for m in WORD_RE.finditer(text):
        add(WORDS[m.group(1).lower()], m.group(2))
    letters = AMP_LETTERS if amp else PEDAL_LETTERS
    for m in LETTER_RE.finditer(text):
        name = letters.get(m.group(1).lower())
        if name and float(m.group(2)) <= 12:
            add(name, m.group(2))
    if not found:
        if c := CLOCK_RE.search(text):
            hour = 12 if c.group(1) is None else int(c.group(1))
            add("Gain" if amp else "Drive", clock(hour), "noon" if hour == 12 else f"{hour} o'clock")
        elif p := PCT_RE.search(text):
            add("Gain" if amp else "Drive", int(p.group(1)) / 10, f"{p.group(1)}%")
        elif re.search(r"\bdimed\b", text, re.I):
            add("Vol", 10, "dimed")
    return found[:5]


# (pattern, brand, body colour, ink colour): the real thing's look, first match wins.
PEDALS = [
    (r"TS808|TS9|OD808|Tube ?Screamer", "Ibanez", "#3c8d4f", "#f2f2e6"),
    (r"\bSD-1\b", "Boss", "#e5c32f", "#1d1d1d"),
    (r"\bDS-1\b", "Boss", "#e46d2a", "#1d1d1d"),
    (r"\bGE-7\b", "Boss", "#e9e9e4", "#1d1d1d"),
    (r"\bRAT\b", "ProCo", "#262626", "#e8e8e8"),
    (r"Big Muff", "EHX", "#cfcfcf", "#b3262c"),
    (r"Fuzz Face", "Dallas", "#b8292d", "#f5f5f5"),
    (r"Distortion\+", "MXR", "#e2c93b", "#1d1d1d"),
    (r"Rangemaster|treble booster", "Dallas", "#8b8b86", "#1d1d1d"),
    (r"Fortin", "Fortin", "#1e1e1e", "#d9d9d9"),
    (r"CHUG", "Solar", "#34343e", "#e0e0e0"),
    (r"Compressor", "Diamond", "#2f4f7f", "#f0f0f0"),
    (r"Tube Driver", "BK Butler", "#2b2b2b", "#d8b25a"),
    (r"Spark", "TC", "#a8252a", "#f0f0f0"),
    (r"SDD-3000", "Korg", "#dcdcd6", "#1d1d1d"),
    (r"Schaffer", "SoloDallas", "#1f1f1f", "#d6d6d6"),
    (r"ShredMaster", "Marshall", "#1e1e1e", "#c9a04a"),
    (r"Rockman", "Rockman", "#3d3d3d", "#e0e0e0"),
]
AMPS = [  # (pattern, brand, tolex, panel, ink)
    (r"Marshall|JMP|JCM|Plexi|Super Lead|Super Bass|JTM", "Marshall", "#1b1b1b", "#c9a04a", "#1b1b1b"),
    (r"Mesa|Boogie|Mark I|Road King|TriAxis|Rectifier", "Mesa/Boogie", "#151515", "#2a2a2a", "#d0d0d0"),
    (r"Fender|Twin|Bassman|Vibroverb|Eighty-Five", "Fender", "#1c1c1c", "#c8c8c4", "#1c1c1c"),
    (r"Vox|AC30", "Vox", "#1d1d1d", "#7c3b22", "#e8d9b5"),
    (r"Roland|JC-120", "Roland", "#1a1a1a", "#bdbdbd", "#1a1a1a"),
    (r"Randall|Satan", "Randall", "#141414", "#262626", "#d8343a"),
    (r"Peavey|5150", "Peavey", "#141414", "#262626", "#e0e0e0"),
    (r"Hiwatt", "Hiwatt", "#141414", "#232323", "#f0f0f0"),
    (r"Dumble", "Dumble", "#141414", "#1f1f1f", "#d8c08a"),
    (r"Stormblade", "Stormblade", "#151515", "#2b2b2b", "#7ec0e8"),
]
CABS = [  # (pattern, grille, ink)
    (r"Marshall|1960|1982|G12", "#5d5a52", "#e6e0cc"),
    (r"Mesa|Rectifier|V30", "#111111", "#cfcfcf"),
    (r"Fender|Twin|Jensen", "#c9c2a8", "#2a2a2a"),
    (r"Vox|AC30|Alnico Blue|Alnico Silver", "#9a8a6a", "#2a2a2a"),
    (r"Roland|JC-120", "#1a1a1a", "#d0d0d0"),
]
DAW_LOOKS = {  # DAW stages and TONE3000's own echo / room
    "chorus": ("CE-2-style", "Chorus", "#4b9ec4", "#f2f2f2"),
    "vibe": ("Uni-Vibe-style", "Vibe", "#5f3a86", "#f0e0ff"),
    "octaver": ("Octave", "Octaver", "#2b6b5c", "#f0f0f0"),
    "harmony": ("Harmony", "3rd above", "#7a3f6f", "#f6e6f2"),
    "echo": ("Delay", "Delay", "#2c5b98", "#eef3ff"),
    "ambience": ("Room", "Reverb", "#3f3f6e", "#e8e8ff"),
    "whammy": ("Whammy", "Whammy", "#b3262c", "#f5f5f5"),
    "wah": ("Wah", "Wah", "#1c1c1c", "#d8d8d8"),
    "gate": ("Gate", "Noise Gate", "#2b2d31", "#f2f2f2"),
}
LIFT_IR_DB = -18.9  # a single-impulse echo block at out_db 0, as TONE3000 plays it (rigsim, experiments D41)
FALLBACK_PEDAL = {"boost": ("#c47f2e", "#1d1d1d"), "drive": ("#a63a3a", "#f2f2f2")}


def model_name(label, brand=""):
    """'Ibanez TS9 clean push, D0 T6 L10 (...)' -> 'TS9 clean push'; 'Mesa Road King, Red ...' -> 'Road King'."""
    first = re.split(r",| \(| — | - |;", label or "", maxsplit=1)[0].strip()
    for b in (brand, "Mesa/Boogie", "Mesa", "Ibanez", "Boss", "Maxon", "ProCo", "MXR", "Marshall", "Fender", "Vox",
              "Roland", "Randall", "Peavey", "Dumble", "Solar", "Korg", "TC", "BK Butler", "Vick Audio", "Diamond",
              "SoloDallas", "Germanium", "Dallas", "Hiwatt"):
        if b and first.lower().startswith(b.lower() + " "):
            first = first[len(b) + 1:]
            break
    first = re.sub(r"^(19|20)\d\d |^'\d\d ", "", first)
    return first[:22]


def sub_name(label):
    """The setting part of a label: 'Mesa Road King, Red channel High' -> 'Red channel High'."""
    parts = re.split(r", ", re.sub(r"\s*\(.*?\)", "", label or ""), maxsplit=1)
    return parts[1][:26] if len(parts) > 1 else ""


def pedal_look(label, role):
    for pat, brand, body, ink in PEDALS:
        if re.search(pat, label or "", re.I):
            return brand, body, ink
    body, ink = FALLBACK_PEDAL.get(role, ("#555555", "#f0f0f0"))
    return "", body, ink


def describe(block, rig=None, daw_settings=None):
    """The pedalboard's view of one chain entry (RigState.chain's dicts, plus the raw block):
    {type: jack|stomp|wah|amp|cab|stomp, brand, model, sub, body, ink, panel, knobs}."""
    role, label = block.get("role", ""), block.get("label", "")
    raw = block.get("_block") or {}
    rig = rig or {}
    if role == "guitar":
        return {"type": "jack", "brand": "", "model": label, "sub": block.get("detail", ""), "knobs": []}
    if role == "tuner":  # a chromatic tuner pedal: its LED meter, no knobs
        return {"type": "stomp", "brand": "mutes the rig", "model": "TUNER", "sub": "", "body": "#2a2b30",
                "ink": "#e6e6e6", "knobs": [], "meter": True}
    if role in ("amp", "stereo"):
        text = raw.get("label") or label
        for pat, brand, tolex, panel, ink in AMPS:
            if re.search(pat, text, re.I):
                break
        else:
            brand, tolex, panel, ink = "", "#1a1a1a", "#3a3a3a", "#e0e0e0"
        knobs = knobs_from_label(text, amp=True)
        if not knobs:  # TONE3000's own tone stack on the capture (tone.csv bass/mid/treble)
            tp = rig.get("tone_params", {})
            knobs = [{"name": n, "value": float(tp.get(k, 5.0)), "text": f"{float(tp.get(k, 5.0)):g}"}
                     for n, k in (("Bass", "toneBass"), ("Mid", "toneMid"), ("Treble", "toneTreble"))]
        logo = "#e9e3cf" if brand == "Marshall" else ink if ink.lower() > "#888888" else "#e0e0e0"
        return {"type": "amp", "brand": brand, "model": model_name(text, brand), "sub": sub_name(text),
                "body": tolex, "panel": panel, "ink": ink, "logo": logo, "knobs": knobs, "fullRig": "full rig" in text.lower()}
    if role == "cab":
        text = raw.get("label") or label
        grille, ink = next(((g, i) for pat, g, i in CABS if re.search(pat, text, re.I)), ("#2a2a2a", "#d0d0d0"))
        speakers = 2 if re.search(r"2x12|1x12|Twin|AC30|JC-120", text, re.I) else 4
        eq = raw.get("eq") if not raw.get("eq_pre") else None
        return {"type": "cab", "brand": "", "model": model_name(text), "sub": sub_name(text), "body": grille, "ink": ink,
                "speakers": speakers, "eq": list(eq) if eq and any(eq) else [], "knobs": []}
    if role in ("boost", "drive"):
        text = raw.get("label") or label
        brand, body, ink = pedal_look(text, role)
        return {"type": "stomp", "brand": brand, "model": model_name(text, brand), "sub": "", "body": body, "ink": ink,
                "knobs": knobs_from_label(text)[:4]}
    if role in ("echo", "echo2") and raw.get("wet_db") is not None and raw["wet_db"] <= -60:
        # a dry impulse at mix 1 is no echo: it's a level lift (Dream Theater's LEAD, D41)
        lift = float(raw.get("out_db", 0.0)) + LIFT_IR_DB  # what it really adds: TONE3000 plays the bare impulse ~19 dB down
        return {"type": "stomp", "brand": "", "model": "Lift", "sub": f"{lift:+.1f} dB", "body": "#8a6d2b", "ink": "#fff4d6",
                "knobs": [{"name": "Level", "value": min(10.0, 5 + lift), "text": f"{lift:+.1f}dB"}]}
    if role == "echo2":
        role = "echo"
    if role in DAW_LOOKS:
        model, sub, body, ink = DAW_LOOKS[role]
        knobs = []
        if role == "echo" and raw:
            knobs = [{"name": "Time", "value": min(10, raw.get("delay_ms", 0) / 100), "text": f"{raw.get('delay_ms', 0):g}ms"},
                     {"name": "Fdbk", "value": raw.get("feedback", 0) * 12.5, "text": f"{raw.get('feedback', 0):.2f}"},
                     {"name": "Mix", "value": raw.get("mix", 0) * 10, "text": f"{round(raw.get('mix', 0) * 100)}%"}]
            if raw.get("wet_db") is not None and raw.get("mix", 0) >= 1:
                knobs[2] = {"name": "Wet", "value": max(0, 10 + raw["wet_db"] / 3), "text": f"{raw['wet_db']:g}dB"}
        elif role == "ambience" and raw:
            knobs = [{"name": "Mix", "value": raw.get("mix", 0) * 25, "text": f"{round(raw.get('mix', 0) * 100)}%"},
                     {"name": "Decay", "value": min(10, raw.get("trim_seconds", 0) * 2.5), "text": f"{raw.get('trim_seconds', 0):g}s"}]
            sub = model_name(raw.get("label", ""))
        elif role in ("chorus", "vibe") and daw_settings:
            s = daw_settings
            knobs = [{"name": "Rate", "value": min(10, s.get("rate_hz", 0) * 2), "text": f"{s.get('rate_hz', 0):g}Hz"},
                     {"name": "Depth", "value": min(10, s.get("depth_ms", s.get("depth", 0) * 5) * (2 if "depth_ms" in s else 1)),
                      "text": f"{s['depth_ms']:g}ms" if "depth_ms" in s else f"{s.get('depth', 0):g}"},
                     {"name": "Mix", "value": s.get("mix", 0) * 10, "text": f"{round(s.get('mix', 0) * 100)}%"}]
        elif role == "gate" and daw_settings:  # the Guitar Gate's threshold: -90 dB = 0 .. -30 dB = 10 (D45)
            t = daw_settings["threshold_db"]
            knobs = [{"name": "Thresh", "value": max(0.0, min(10.0, (t + 90) / 6)), "text": f"{t:g}dB"}]
            sub = "measured" if daw_settings.get("measured") else "default"
        elif role == "wah":
            return {"type": "wah", "brand": "", "model": "Wah", "sub": "EXP A", "body": body, "ink": ink, "knobs": []}
        elif role == "whammy":  # a treadle too: EXP A, the pitch it's at now (D39)
            return {"type": "wah", "brand": "", "model": "Whammy", "sub": block.get("detail") or "EXP A",
                    "body": body, "ink": ink, "knobs": []}
        return {"type": "stomp", "brand": "", "model": model, "sub": sub, "body": body, "ink": ink, "knobs": knobs}
    return {"type": "stomp", "brand": "", "model": role.title(), "sub": "", "body": "#555555", "ink": "#f0f0f0", "knobs": []}
