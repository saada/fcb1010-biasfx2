"""Write the D42 screen specs (Octavarium): rhythm pairs and the LEAD pedal into them.

  python3 experiments/d42/oct_spec.py   # writes oct-rhythm.json and oct-mono.json beside it

Octavarium was "mostly Road King, but I reintroduced the Mark 4" (Music Player 2007), so every
candidate keeps the Road King Red High on the left (the D41 album chain) and tries a Mark IV
family capture from the local cache on the right; the D41 Train of Thought pair is the control.
"""

import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

TS9 = {"role": "drive", "type": "nam", "tone_id": 86314, "model_id": 733129, "enabled": True, "label": "TS9 D0 T6 L10"}
NO_DRIVE = {"role": "drive", "type": "insert"}
TS808_LEAD = {"role": "boost", "type": "nam", "tone_id": 30104, "model_id": 493755, "enabled": True,
              "eq": [-2.0, 0.0, 3.0, 2.0, 0.0, -2.0], "label": "TS808 hot, mid push (LEAD)"}
NO_BOOST = {"role": "boost", "type": "insert"}
CAB_EQ = [0, 0, -2, -2, 4, 0]  # the D41 album cab EQ (tone.csv on Train of Thought)
V30 = {"role": "cab", "type": "ir", "tone_id": 45023, "model_id": 239354, "enabled": True, "label": "V30 SM57", "eq": CAB_EQ}
ROOM = {"role": "ambience", "type": "ir", "tone_id": 88464, "model_id": 745823, "enabled": True,
        "label": "Small Wood Room", "mix": 0.06, "trim_seconds": 1.0}
OFF_ECHO = {"role": "echo", "type": "insert"}
OFF_ECHO2 = {"role": "echo2", "type": "insert"}
PARAMS = {"chainPanLeft": 0.0, "chainPanRight": 1.0, "chainPanLinked": 1.0, "alignEnabled": 1.0,
          "alignWobbleEnabled": 0.0, "spreadEnabled": 0.0}  # wobble off: it is random per run


def amp(tone, model, label):
    return {"role": "amp", "type": "nam", "tone_id": tone, "model_id": model, "enabled": True, "label": label}


RK_RED = amp(81984, 703393, "Road King Red High")
RK_HOT = amp(81984, 703394, "Road King Red High hot-in")
RIGHTS = {
    "rkhot": (RK_HOT, V30),                                                    # D41 control
    "mk5iv-bal": (amp(57410, 384922, "Mark V Ch3 MK-IV HG bal"), V30),
    "mkiv-hg": (amp(28935, 380278, "Mark IV High Gain full rig"), {"role": "cab", "type": "insert"}),
    "mkiv-jpcrunch": (amp(6405, 412986, "Mark IV Petrucci IIC+ Crunch"), {"role": "cab", "type": "insert"}),
}


def chain(boost, drive, a, cab, eq_right=True):
    left = [boost, drive, RK_RED, V30, OFF_ECHO, OFF_ECHO2, ROOM]
    right = [a, cab, OFF_ECHO, OFF_ECHO2, ROOM]
    return {"left": copy.deepcopy(left), "split_after": 2, "right": copy.deepcopy(right),
            "params": dict(PARAMS), "voicing": {"left": "humbucker", "right": "humbucker"}}


def main():
    rhythm = {}
    for key, (a, cab) in RIGHTS.items():
        for dname, drive in (("ts9", TS9), ("none", NO_DRIVE)):
            rhythm[f"rk-{key}-{dname}"] = chain(NO_BOOST, drive, a, cab)
    mono = {}  # each amp alone, so its own THD and tone show (the stereo rows sum both sides)
    for key, (a, cab) in {"rkred": (RK_RED, V30), **RIGHTS}.items():
        for dname, drive in (("ts9", TS9), ("none", NO_DRIVE)):
            for bname, boost in (("rhy", NO_BOOST), ("lead", TS808_LEAD)):
                mono[f"mono-{key}-{dname}-{bname}"] = {
                    "left": copy.deepcopy([boost, drive, a, cab, OFF_ECHO, OFF_ECHO2, ROOM]),
                    "params": {"spreadEnabled": 0.0}, "voicing": "humbucker"}
    for name, cands in (("oct-rhythm", rhythm), ("oct-mono", mono)):
        spec = {"base": "Train of Thought", "target_lufs": -14, "candidates": cands}
        (HERE / f"{name}.json").write_text(json.dumps(spec, indent=1) + "\n")


if __name__ == "__main__":
    main()
