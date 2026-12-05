from pathlib import Path

import pytest

from guitarmood.board import Board, fcb, qr, t3k
from guitarmood.state import RigState, parse

LOG = Path(__file__).parent / "fixtures/fcb-live.log"  # the first live session on the old era-bank layout


@pytest.fixture(scope="module")
def board():
    return Board()


def replay(board, lines):
    st, actions = RigState(board), []
    for line in lines:
        if (ev := parse(line)) and (act := st.feed(ev)):
            actions.append(act)
    return st, actions


def burst(*events):
    out = []
    for e in events:
        if e[0] == "pc":
            out.append(f" 24:0   Program change          {e[1]}, program {e[2]}")
        else:
            out.append(f" 24:0   Control change          {e[1]}, controller {e[2]}, value {e[3]}")
    return out


def by_sw(snap):
    return {s["sw"]: s for s in snap["switches"]}


def test_parse():
    assert parse(" 24:0   Program change          1, program 16") == ("pc", 1, 16)
    assert parse(" 24:0   Control change          0, controller 81, value 127") == ("cc", 0, 81, 127)
    assert parse(" 24:0   Note on                 0, note 112, velocity 100") is None


def test_board_matches_rig(board):
    assert board.start_bank == 2  # the Maiden scene bank: the session starts on its presets
    assert sorted(board.banks) == [0, 1, 2, 3, 4, 5, 6, 7, 8]
    # Dream Theater in two banks at the front (D38): Images and Words, then Train of Thought, both
    # on the 80s toggle row. Images and Words leaves SW4/SW5 empty.
    assert board.banks[0].title == "Images and Words" and board.banks[0].kind == "songs"
    assert [board.banks[0].switches[sw].label for sw in range(1, 11)] == \
        ["I&W Clean", "I&W Rhythm", "I&W Lead", "—", "—", "Wah", "Chorus", "Boost", "Delay", "Tuner"]
    assert [board.banks[0].switches[sw].kind for sw in (4, 5)] == ["empty", "empty"]
    assert [board.messages(0, sw)[0] for sw in range(1, 4)] == [("pc", 0, pc) for pc in range(33, 36)]
    assert board.messages(0, 4) == board.messages(0, 5) == []
    assert board.banks[1].title == "Train of Thought" and board.banks[1].kind == "songs"
    assert [board.banks[1].switches[sw].label for sw in range(1, 11)] == \
        ["ToT Clean", "ToT Rhythm", "ToT Lead", "As I Am", "—", "Wah", "Chorus", "Boost", "Delay", "Tuner"]
    assert [board.messages(1, sw)[0] for sw in range(1, 5)] == [("pc", 0, pc) for pc in (36, 38, 39, 37)]
    assert board.banks[2].kind == "scenes" and board.banks[2].subtitle.endswith("The Evil That Men Do")
    assert [board.banks[2].switches[sw].label for sw in range(1, 11)] == \
        ["Rhythm", "Lead", "Clean", "Acoustic", "Crunch", "Wah", "Harmony", "Evil Delay",
         "Madness Delay", "Tuner"]
    assert [board.banks[n].title for n in (3, 4, 5)] == ["80s", "80s Clean", "Variety"]
    assert board.banks[3].switches[1].label == "Van Halen I"
    # The three 80s banks: SW7 is the DAW chorus (not the octaver), SW8/SW9 the preset's boost and delay.
    for bank in (3, 4, 7):
        assert [board.banks[bank].switches[sw].label for sw in (6, 7, 8, 9, 10)] == \
            ["Wah", "Chorus", "Boost", "Delay", "Tuner"], bank
    assert [board.banks[4].switches[sw].label for sw in range(1, 6)] == \
        ["Is This Love", "Rule the World", "Every Breath You Take", "Hysteria Clean", "This Charming Man"]
    assert board.banks[5].switches[1].label == "Comfortably Numb"
    assert [board.banks[5].switches[sw].label for sw in (7, 8)] == ["Octaver", "Lead"]
    assert board.banks[6].title == "Modern" and board.banks[6].kind == "songs"
    assert [board.banks[6].switches[sw].label for sw in (1, 5, 7, 8, 9)] == \
        ["Satan Full Rig", "Stormblade", "Octaver", "Lead", "Drive"]
    # 80s Leads: one UP from Modern, PCs 23-27.
    assert board.banks[7].title == "80s Leads" and board.banks[7].kind == "songs"
    assert [board.banks[7].switches[sw].label for sw in range(1, 6)] == \
        ["Who's Crying Now", "Sweet Child O' Mine", "Crazy Train", "Master of Puppets", "Eruption"]
    assert [board.messages(7, sw)[0] for sw in range(1, 6)] == [("pc", 0, pc) for pc in range(23, 28)]
    # Legends: the last bank (one UP from 80s Leads), PCs 28-32; SW7 is the vibe, the rest the 80s row.
    assert board.banks[8].title == "Legends" and board.banks[8].kind == "songs"
    assert [board.banks[8].switches[sw].label for sw in range(1, 11)] == \
        ["Pride and Joy", "Voodoo Child", "Bohemian Rhapsody", "Whole Lotta Love", "Back in Black",
         "Wah", "Vibe", "Boost", "Delay", "Tuner"]
    assert [board.messages(8, sw)[0] for sw in range(1, 6)] == [("pc", 0, pc) for pc in range(28, 33)]


def test_vibe_is_a_daw_toggle_that_survives_song_changes(board):
    st = RigState(board)
    for ev in board.messages(8, 2) + board.messages(8, 7):  # Voodoo Child, then SW7 vibe on
        st.feed(ev)
    for ev in board.messages(8, 1):  # Pride and Joy: a PC, the vibe stays on (a Qtractor plugin)
        st.feed(ev)
    snap = st.snapshot()
    assert (snap["playing"], by_sw(snap)[7]["label"], by_sw(snap)[7]["on"]) == ("Pride and Joy", "Vibe", True)
    assert not st.daw["chorus"]


def test_chorus_is_a_daw_toggle_that_survives_song_changes(board):
    st = RigState(board)
    for ev in board.messages(4, 1):  # Is This Love
        st.feed(ev)
    for ev in board.messages(4, 7):  # SW7 chorus on
        st.feed(ev)
    assert board.messages(4, 7) == [("cc", 0, qr.CC_CHORUS, 127)]
    for ev in board.messages(4, 3):  # Every Breath You Take: a PC, the chorus stays on
        st.feed(ev)
    snap = st.snapshot()
    assert (snap["playing"], by_sw(snap)[7]["label"], by_sw(snap)[7]["on"]) == ("Every Breath You Take", "Chorus", True)
    # Per-song chorus CCs: Every Breath's 0.5 Hz / 3 ms / 50 % as CC 89-91.
    assert qr.chorus_ccs(20) == [(89, 3), (90, 19), (91, 64)]
    assert qr.chorus_ccs(13) == qr.chorus_ccs(-1)  # no `chorus` block: the default


def test_maiden_delays_are_the_heavy_presets_echo_blocks(board):
    heavy = board.rigs[board.banks[2].presets["heavy"]]
    evil, madness = heavy["left"][4], heavy["left"][5]
    assert (evil["delay_ms"], madness["delay_ms"]) == (375, 415)
    assert [b["delay_ms"] for b in heavy["right"][2:4]] == [375, 415], "both guitars echo"
    assert not evil["enabled"] and not madness["enabled"]
    assert board.messages(2, 8) == [("cc", 0, 24, 127)] and board.messages(2, 9) == [("cc", 0, 30, 127)]


def test_scene_burst(board):
    p = board.banks[2].presets
    st, actions = replay(board, burst(("pc", 0, p["heavy"]), ("pc", 1, p["acoustic"]), ("pc", 2, p["harmony"]),
                                      ("cc", 0, 80, 63), ("cc", 0, 81, 127)))
    snap = st.snapshot()
    assert (snap["bank"], snap["playing"]) == (2, "Acoustic")
    assert actions == [("song", p["heavy"])]  # the helper side sends the song's harmony key
    st2, _ = replay(board, burst(("pc", 0, p["heavy"]), ("pc", 1, p["clean"]), ("pc", 2, p["harmony"]),
                                 ("cc", 0, 80, 63), ("cc", 0, 81, 0), ("cc", 0, 80, 72), ("cc", 0, 81, 0)))
    assert st2.snapshot()["playing"] == "Lead"


def test_t3k_toggles_reset_on_preset_load(board):
    p = board.banks[2].presets
    load = burst(("pc", 0, p["heavy"]), ("pc", 1, p["clean"]), ("pc", 2, p["harmony"]), ("cc", 0, 80, 63), ("cc", 0, 81, 0))
    st, _ = replay(board, load + burst(("cc", 0, 24, 127), ("cc", 0, 30, 127), ("cc", 0, 25, 127)))
    sw = by_sw(st.snapshot())
    assert sw[8]["on"] and sw[9]["on"] and sw[7]["on"]  # both delays (off in the preset) on; harmony on
    for line in load:
        st.feed(parse(line))
    sw = by_sw(st.snapshot())
    assert not sw[8]["on"] and not sw[9]["on"], "a preset load puts the delays back to the preset's state"
    assert sw[7]["on"], "harmony is a DAW plugin: it survives the preset load"


def test_tuner_action(board):
    st, actions = replay(board, burst(("cc", 0, 28, 127), ("cc", 0, 28, 127), ("cc", 0, 28, 127)))
    assert actions == [("tuner", True), ("tuner", False), ("tuner", True)]
    assert by_sw(st.snapshot())[10]["on"]


# The live log predates the bank redesign: re-address its Program Changes to the new layout
# (old Maiden era presets -> the Maiden bank, old song presets -> 80s / variety switches).
HARMONY_PC = Board().banks[2].presets["harmony"]  # generated after the last rigs/ file: PC 40 since D38
OLD_PC = {**{pc: 0 for pc in range(15, 36, 3)}, **{pc: 1 for pc in range(16, 36, 3)},
          **{pc: 2 for pc in range(17, 36, 3)}, **{pc: HARMONY_PC for pc in range(36, 43)},  # the generated Maiden Harmony
          0: 8, 6: 9, 8: 10, 5: 11, 14: 12, 1: 3, 2: 4, 3: 5, 4: 6, 7: 7, 9: 3, 10: 4, 11: 5, 12: 6, 13: 7}


def readdress(line):
    ev = parse(line)
    if ev and ev[0] == "pc":
        return burst(("pc", ev[1], OLD_PC[ev[2]]))[0]
    return line


def test_live_session_replay(board):
    st, actions = replay(board, [readdress(line) for line in LOG.read_text().splitlines()])
    snap = st.snapshot()
    # The session ended on a scene bank's RHYTHM burst: now the Maiden bank, PC 0 / 1 / harmony.
    assert (snap["bank"], snap["title"], snap["playing"]) == (2, board.banks[2].title, "Rhythm")
    assert snap["synced"]
    assert {a[0] for a in actions} == {"song", "tuner"}
    assert snap["tuning"] == (sum(a[0] == "tuner" for a in actions) % 2 == 1)
    assert snap["expA"]["value"] is not None and snap["expB"]["value"] is not None
    assert snap["up"]["number"] == 3 and snap["down"]["number"] == 1


def test_screen_press_equals_pedal_burst(board):
    """A click sends what a stomp reaches the rig as: the router's layout, the pedal's own
    messages first, then each preset's DAW chorus and tail CCs (D31)."""
    layout = {(b, s): list(m) for b, s, m in fcb.layout()}
    for bank in range(10):
        for sw in range(1, 11):
            assert board.messages(bank, sw) == layout.get((bank, sw), [])
    def own(bank, sw, n):
        return board.messages(bank, sw)[:n]
    harmony = fcb.SCENE_BANKS[2]["harmony"][0]  # generated, so it follows the last rigs/ file
    assert own(2, 1, 5) == [("pc", 0, 0), ("pc", 1, 1), ("pc", 2, harmony), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]
    assert board.messages(2, 2) == [("cc", 0, 80, 72), ("cc", 0, 81, 0)]  # LEAD: no PC, never wipes CC 80
    assert own(3, 1, 3) == [("pc", 0, 3), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]
    assert own(4, 1, 3) == [("pc", 0, 18), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]  # 80s Clean: Is This Love
    assert own(6, 1, 3) == [("pc", 0, 13), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]
    assert own(7, 1, 3) == [("pc", 0, 23), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]  # 80s Leads: Who's Crying Now
    assert board.messages(7, 7) == [("cc", 0, qr.CC_CHORUS, 127)]
    assert own(8, 1, 3) == [("pc", 0, 28), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]  # Legends: Pride and Joy
    assert board.messages(8, 7) == [("cc", 0, qr.CC_VIBE, 127)]
    assert ("cc", 0, qr.CC_CLEAN_CHORUS, 127) in board.messages(2, 3)
    assert ("cc", 0, qr.CC_CLEAN_CHORUS, 0) in board.messages(2, 4)
    assert board.messages(0, 7) == board.messages(1, 7) == [("cc", 0, qr.CC_CHORUS, 127)]  # Dream Theater: the 80s chorus row


T3K = ("boost", "drive", "delay", "delay2")


def test_every_switch_lights_itself(board):
    """For every bank and switch, the layout's own messages light that switch on screen."""
    for bank in board.banks:
        for sw in range(1, 11):
            events = board.messages(bank, sw)
            if not events:
                continue
            st = RigState(board)
            for ev in board.messages(bank, 1):  # land in the bank first, as the screen always is
                st.feed(ev)
            if sw == 1:
                st = RigState(board)
            for ev in events:
                st.feed(ev)
            snap = st.snapshot()
            assert snap["bank"] == bank, (bank, sw)
            s = by_sw(snap)[sw]
            if s["key"] in T3K and not s["known"]:
                continue
            if s["key"] in T3K and board.block_default(st.heavy_pc, s["key"]) is None:
                assert not s["on"] and s["detail"] == "empty slot in this preset", (bank, sw)  # e.g. a clean song's SW8
                continue
            if s["key"] in T3K and board.block_default(st.heavy_pc, s["key"]):
                assert not s["on"], (bank, sw)  # on in the preset: one press turns it off
            else:
                assert s["on"], (bank, sw, s)


def test_midi_hex():
    from guitarmood.engine import midi_hex
    assert midi_hex(("pc", 1, 22)) == ["C1", "16"]
    assert midi_hex(("cc", 0, 81, 127)) == ["B0", "51", "7F"]


def test_adopted_rig_never_guesses(board):
    st = RigState(board)
    st.adopt({"wah": True, "harmony": False, "tuner": False})
    sw = by_sw(st.snapshot())
    assert not any(s["on"] for s in sw.values() if s["kind"] == "scene"), "no scene lit before a press"
    assert not sw[1]["known"] and not sw[8]["known"], "scenes and TONE3000 blocks are unknown"
    assert sw[6]["on"] and sw[6]["known"], "wah comes from the saved Qtractor session"
    p = board.banks[2].presets
    for line in burst(("pc", 0, p["heavy"]), ("pc", 1, p["clean"]), ("pc", 2, p["harmony"]),
                      ("cc", 0, 80, 63), ("cc", 0, 81, 0)):
        st.feed(parse(line))
    snap = st.snapshot()
    assert snap["synced"] and snap["bank"] == 2 and snap["playing"] == "Rhythm" and by_sw(snap)[8]["known"]


def test_pcs_run_without_gaps():
    """TONE3000 loads presets by position, so rigs/ files plus the generated harmony presets must
    run 0..N with no gap (tone3000.py build refuses one; D32 shipped 34-38 with 33 empty)."""
    assert [r["pc"] for r in t3k.load_rigs()] == list(range(len(t3k.load_rigs())))


def test_banks_have_display_names_and_search_finds_presets_across_banks():
    from guitarmood.board import Board
    board = Board()
    names = {b.title: b.name for b in board.banks.values()}
    assert names.get("80s Leads") == "Guitar Heroes" and names.get("Maiden") == "Iron Maiden"
    assert all(b.tagline for b in board.banks.values())
    idx = board.index()
    hit = [e for e in idx if all(w in e["text"] for w in ("ozzy", "1980"))]
    assert [e["label"] for e in hit] == ["Crazy Train"] and hit[0]["bankName"] == "Guitar Heroes"
    assert {e["kind"] for e in idx} == {"song", "scene"}
    assert all(1 <= e["sw"] <= 5 for e in idx)
