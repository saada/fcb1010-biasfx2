"""The pedalboard's gear (gear.py) and the signal path it draws (RigState.chain)."""

import pytest

from guitarmood import gear
from guitarmood.board import Board
from guitarmood.state import RigState


def names(knobs):
    return [(k["name"], k["text"]) for k in knobs]


@pytest.mark.parametrize("label, amp, want", [
    ("Ibanez TS9 clean push, D0 T6 L10 (lead boost)", False, [("Drive", "0"), ("Tone", "6"), ("Level", "10")]),
    ("Ibanez TS9, drive 3 / tone 5 / level 5 (Smith's & Gers' TS9)", False, [("Drive", "3"), ("Tone", "5"), ("Level", "5")]),
    ("1971 Fender Twin Reverb, Big Clean, normal channel, V4 T6 M7 B5", True,
     [("Vol", "4"), ("Treble", "6"), ("Mid", "7"), ("Bass", "5")]),
    ("Fortin 33, 3 o'clock (capture by @elihis)", False, [("Drive", "3 o'clock")]),
    ("Marshall 1959RR Randy Rhoads Super Lead, CH1 gain at noon", True, [("Gain", "noon")]),
    ("Fortin 33 (Thordendal sig) boost, 50%", False, [("Drive", "50%")]),
    ("Marshall 1959HW Plexi on a Variac, 180 V, dimed 10", True, [("Vol", "dimed")]),
    ("Mesa Road King, Red channel High", True, []),
])
def test_knobs_from_labels(label, amp, want):
    assert names(gear.knobs_from_label(label, amp=amp)) == want


def test_clock_positions():
    assert (gear.clock(7), gear.clock(12), gear.clock(5)) == (0, 5, 10)


def test_real_pedals_get_their_colours():
    assert gear.describe({"role": "boost", "_block": {"label": "Ibanez TS9, drive 0"}})["body"] == "#3c8d4f"
    assert gear.describe({"role": "drive", "_block": {"label": "Boss DS-1, tone 4 dist 7"}})["brand"] == "Boss"
    amp = gear.describe({"role": "amp", "_block": {"label": "Mesa Road King, Red channel High"}},
                        {"tone_params": {"toneBass": 4.0}})
    assert (amp["type"], amp["brand"], amp["model"], amp["sub"]) == ("amp", "Mesa/Boogie", "Road King", "Red channel High")
    assert names(amp["knobs"]) == [("Bass", "4"), ("Mid", "5"), ("Treble", "5")]  # the TONE3000 tone stack
    cab = gear.describe({"role": "cab", "_block": {"label": "Roland JC-120 2x12, C414 cap edge close"}})
    assert cab["speakers"] == 2


def test_echo_and_room_knobs_follow_the_preset():
    e = gear.describe({"role": "echo", "_block": {"delay_ms": 462, "feedback": 0.25, "mix": 0.15}})
    assert names(e["knobs"]) == [("Time", "462ms"), ("Fdbk", "0.25"), ("Mix", "15%")]
    r = gear.describe({"role": "ambience", "_block": {"mix": 0.08, "trim_seconds": 1.0, "label": "Lexicon 480L Small Wood Room"}})
    assert names(r["knobs"]) == [("Mix", "8%"), ("Decay", "1s")]


def test_the_chain_draws_every_block_and_both_sides():
    board = Board()
    st = RigState(board)
    pc = next(pc for pc, r in board.rigs.items() if r["name"] == "Train of Thought")
    for ev in [("pc", 0, pc), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]:
        st.feed(ev)
    chain = st.chain()
    kinds = [(c["name"], c["gear"]["type"]) for c in chain]
    assert kinds[0] == ("Guitar", "jack")
    assert ("Amp", "amp") in kinds and ("R Amp", "amp") in kinds and ("R Cab", "cab") in kinds
    drive = next(c for c in chain if c["role"] == "drive")
    assert drive["on"] is True and drive["gear"]["model"] == "TS9"  # the tight push, always on
    lead = next(c for c in chain if c["role"] == "boost")
    assert lead["on"] is False and lead["sw"] == 8 and lead["gear"]["model"].startswith("TS808")  # the LEAD pedal
    lift = next(c for c in chain if c["role"] == "echo" and not c.get("side"))
    assert lift["sw"] == 8 and lift["gear"]["model"] == "Lift" and lift["gear"]["sub"] == "+3.0 dB"  # stomps with it
    delay = next(c for c in chain if c["role"] == "echo2" and not c.get("side"))
    assert delay["sw"] == 9 and delay["gear"]["model"] == "Delay"
    snap = st.snapshot()
    assert snap["chain"] == chain and "record" in snap


def test_every_gear_a_switch_toggles_carries_that_switch():
    """The pedalboard is the footswitch row: each toggled block or DAW stage knows its SW."""
    board = Board()
    st = RigState(board)
    pc = next(pc for pc, r in board.rigs.items() if r["name"] == "Eruption")
    for ev in [("pc", 0, pc), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]:
        st.feed(ev)
    by_role = {c["role"]: c["sw"] for c in st.chain() if not c.get("side")}
    bank = board.banks[st.bank]
    sw_of = {s.key: sw for sw, s in bank.switches.items() if s.kind == "toggle"}
    assert by_role["wah"] == sw_of["wah"] and by_role["chorus"] == sw_of["chorus"]
    assert by_role["boost"] == sw_of["boost"] and by_role["echo"] == sw_of["delay"]
    assert by_role["amp"] == 0 and by_role["guitar"] == 0  # not switchable
    assert st.snapshot()["lastSw"] == st.last_sw


def test_the_tuner_is_the_first_pedal_and_the_guitar_carries_its_look(tmp_path, monkeypatch):
    monkeypatch.setenv("GUITARMOOD_GUITARS", str(tmp_path))
    from guitarmood.board import qr
    board = Board()
    st = RigState(board)
    st.guitar = qr.guitars.get("boden-n27-voice2")
    chain = st.chain()
    assert [c["role"] for c in chain[:2]] == ["guitar", "tuner"]
    assert chain[1]["sw"] == 10 and chain[1]["gear"]["meter"]
    assert chain[0]["gear"]["look"]["shape"] == "headless" and chain[0]["gear"]["image"] == ""
    (tmp_path / "boden-n27-voice2.jpg").write_bytes(b"\xff\xd8")  # a photo dropped next to the profile
    assert st.chain()[0]["gear"]["image"].endswith("boden-n27-voice2.jpg")
