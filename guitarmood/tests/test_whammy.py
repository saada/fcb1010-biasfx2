"""The whammy (whammy.py, experiments D39, D49): EXP A as a Floyd Rose bar for a guitar with no tremolo."""

import xml.etree.ElementTree as ET

import pytest

from guitarmood import engine as engine_mod
from guitarmood.board import Board, fcb, qr, t3k
from guitarmood.state import RigState

whammy = qr.whammy
router = qr.fcb_router
LAYOUT = {(b, s): [tuple(e) for e in m] for b, s, m in fcb.layout()}
EXP_A = ("cc", 0, router.EXP_A_CC)


@pytest.fixture(autouse=True)
def saved(tmp_path, monkeypatch):
    monkeypatch.setenv("GUITARMOOD_GUITARS", str(tmp_path / "guitars"))


def sent(events):
    return [e for e in events if e[0] in ("pc", "cc", "pb")]


def statuses(events):
    return [e for e in events if e[0] == "whammy"]


# ------------------------------------------------------------------ the guitar decides
def test_the_hardtail_gets_the_whammy_and_the_jp70_keeps_its_wah():
    g = qr.guitars
    assert g.exp_a(g.get("jp70")) == "wah"
    assert g.exp_a(g.get("boden-n27")) == g.exp_a(g.get("boden-n27")) == "whammy"
    assert g.exp_a({}) == "wah"


def test_one_floyd_range_on_every_preset():
    """The whole treadle is the whole bar, on leads and cleans alike: no more and no less (D49)."""
    assert set(whammy.ranges().values()) == {whammy.DIVE_ST} and whammy.DIVE_ST == whammy.PORT_RANGE[0]


def test_the_pedal_follows_a_bars_tension():
    """pitch = sqrt(tension), tension falls with travel: slow near rest, racing to slack (D49)."""
    import math
    assert whammy.floyd_st(0.0, -24) == 0.0 and whammy.floyd_st(1.0, -24) == pytest.approx(-24.0)
    assert whammy.floyd_st(0.5, -24) == pytest.approx(6 * math.log2(1 - 0.9375 / 2))
    pts = [whammy.floyd_st(x / 10, -24) for x in range(11)]
    steps = [a - b for a, b in zip(pts, pts[1:])]
    assert all(s > 0 for s in steps) and steps == sorted(steps), "each tenth of travel dives further than the last"
    assert -1.0 < whammy.floyd_st(0.1, -24) < -0.5, "the first tenth is a wiggle"


def test_small_movements_near_the_note_are_a_gentle_wiggle():
    """D50: the treadle spends more of its travel near the note (travel**FEEL before the bar's curve):
    a few cents for a small rock, still slack at the heel."""
    assert -0.08 < whammy.pedal_st(0.05) < -0.02 and -0.25 < whammy.pedal_st(0.1) < -0.1
    assert whammy.pedal_st(1.0) == pytest.approx(whammy.DIVE_ST) and whammy.pedal_st(0.5) > -4.0


def test_a_slow_wiggle_slides_instead_of_stepping():
    """D50: the pitch follows the pedal through a lag, like a bar on springs: no block jumps more
    than a few cents during a slow vibrato (it was 5-17 cents, a staircase, before)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("whammy_feel", qr.Path(whammy.__file__).parent / "experiments/whammy_feel.py")
    feel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(feel)
    for depth in (0.05, 0.1, 0.2):
        r = feel.run(depth, 2.0)
        assert r["max_step"] < 5.0 + 1, (depth, r)


def test_pitch_bend_resolution_and_toe_rest():
    assert whammy.pitchbend(-24) == 0 and whammy.pitchbend(24) == whammy.PB_MAX
    assert abs(whammy.st_from_pitchbend(whammy.pitchbend(0.0))) < 0.002
    step = (whammy.PORT_RANGE[1] - whammy.PORT_RANGE[0]) / whammy.PB_MAX * 100
    assert step < 0.3  # cents per pitch-bend step over -24..+24 (a 7-bit CC would be 38)
    assert whammy.shift_for(127) == whammy.shift_for(whammy.REST_RAW) == 0.0
    assert whammy.shift_for(0) == pytest.approx(whammy.DIVE_ST)
    assert -0.15 < whammy.shift_for(whammy.REST_RAW - 1) < 0


# ------------------------------------------------------------------ the state machine
def run(w, t0, t1, step=whammy.TICK):
    out, t = [], t0
    while t <= t1:
        out += w.tick(t)
        t += step
    return out


def test_a_dive_glides_down_and_comes_home_with_nothing_else_sent():
    """The splice shifter stays in the path: a dive is pitch bends only, no crossfade (D49)."""
    w = whammy.Whammy(mode=True)
    w.rest()
    assert w.pedal(126, 0.0) == [] and not w.gliding  # resting at the toe: nothing
    ev = w.pedal(0, 0.1) + run(w, 0.1, 0.4)  # heel
    pbs = [e[2] for e in ev]
    assert all(e[0] == "pb" for e in ev), "pitch bends only"
    assert pbs[-1] == whammy.pitchbend(whammy.DIVE_ST) and pbs == sorted(pbs, reverse=True), "a glide, down only"
    ev = w.pedal(127, 1.0) + run(w, 1.0, 1.4)  # back to the toe
    assert ev[-1] == ("pb", 0, whammy.pitchbend(0.0)) and not w.gliding


def test_disarmed_the_pedal_does_nothing():
    w = whammy.Whammy(mode=True)
    w.pedal(40, 0.0)
    run(w, 0.0, 0.2)
    ev = w.toggle_arm(0.3) + run(w, 0.3, 0.3 + whammy.RELEASE + 10 * whammy.TAU)
    assert not w.armed and ("cc", 0, whammy.CC_ARMED, 0) in ev
    pbs = [e[2] for e in ev if e[0] == "pb"]
    assert len(pbs) > 2 and pbs[-1] == whammy.pitchbend(0.0), "the bar let go: a quick glide home, not a jump"
    assert w.pedal(0, 0.5) == [] and run(w, 0.5, 0.8) == []


def test_slow_dive_has_no_staircase():
    """The FCB's 7-bit steps are coarse (on the bar's curve, biggest near slack); the glide spreads
    each over the gap between messages, so no 10.7 ms block takes a whole step at once (D39, D49)."""
    w = whammy.Whammy(mode=True)
    block = 512 / 48000  # what Qtractor applies: one value per block
    t, raw, nxt, next_block, per_block = 0.0, 127, 0.0, 0.0, []
    while t < 4.5:
        if t >= nxt and raw > 0:  # one 7-bit step every 31 ms: a 4 s dive
            raw -= 1
            w.pedal(raw, t)
            nxt = t + 4.0 / 127
        w.tick(t)
        if t >= next_block:
            per_block.append(w.pb)
            next_block += block
        t += whammy.TICK
    span = (whammy.PORT_RANGE[1] - whammy.PORT_RANGE[0]) * 100
    cents = [abs(a - b) * span / whammy.PB_MAX for a, b in zip(per_block, per_block[1:])]
    biggest = max(abs(whammy.shift_for(r) - whammy.shift_for(r - 1)) * 100 for r in range(1, 128))
    assert max(cents) < 0.5 * biggest, (max(cents), biggest)  # a block is a third of the 31 ms gap


# ------------------------------------------------------------------ the router
def test_wah_mode_is_untouched():
    t = router.Translator(LAYOUT, ranges=whammy.ranges(), exp_a="wah")
    assert t.translate(EXP_A + (64,)) == (None, [EXP_A + (64,)])
    assert t.translate(router.address(3, 6))[1] == LAYOUT[(3, 6)]


def test_whammy_mode_takes_exp_a_and_sw6_in_every_bank():
    t = router.Translator(LAYOUT, ranges=whammy.ranges(), exp_a="whammy")
    _, ev = t.translate(EXP_A + (0,), now=1.0)
    assert EXP_A + (0,) not in ev and statuses(ev), "EXP A is the bar now, not a CC to the rig"
    assert sent(t.tick(1.03))[0][0] == "pb", "and the glide follows"
    for bank in sorted({b for b, _ in LAYOUT}):
        if (bank, 6) not in LAYOUT:
            continue
        addr, ev = t.translate(router.address(bank, 6), now=2.0 + bank)
        assert addr == (bank, 6)
        assert ("cc", 0, whammy.WAH_TOGGLE_CC, 127) not in ev, f"bank {bank}: SW6 still toggles the wah"
        assert statuses(ev) and any(e[2] == whammy.CC_ARMED for e in sent(ev) if e[0] == "cc")


def test_the_dive_is_the_same_bar_on_leads_and_cleans():
    t = router.Translator(LAYOUT, ranges=whammy.ranges(), exp_a="whammy")
    rigs = {r["name"]: r for r in t3k.load_rigs()}
    for i, name in enumerate(("Train of Thought", "Rule the World")):
        song = next((b, s) for (b, s), m in LAYOUT.items() if ("pc", 0, rigs[name]["pc"]) in m)
        t.translate(router.address(*song), now=float(i))
        assert t.whammy.dive == whammy.DIVE_ST
    t.translate(router.address(1, 2), now=3.0)  # Maiden Clean: the clean instance plays
    assert t.whammy.dive == whammy.DIVE_ST


def test_switching_guitars_puts_the_stage_at_rest():
    t = router.Translator(LAYOUT, ranges={}, exp_a="wah")
    ev = t.set_exp_a("whammy")
    assert ("cc", 0, whammy.CC_ACTIVE, 127) in ev and ("pb", 0, whammy.pitchbend(0)) in ev, "on, at rest"
    assert t.whammy.mode and t.set_exp_a("whammy") == []
    ev = t.set_exp_a("wah")
    assert ("cc", 0, whammy.CC_ACTIVE, 0) in ev and not ev[-1][1], "bypassed for the wah"


def test_the_ccs_are_free():
    taken = {cc for _, cc in t3k.MIDI_MAP} | set(router.ADDRESS_CC.values()) | {
        v for k, v in vars(qr).items() if k.startswith("CC_") and isinstance(v, int)} | {
        qr.guitars.CC_GAIN, *qr.guitars.CC_BANDS, fcb.VOLUME_CC, fcb.WAH_SWEEP_CC, t3k.SCENE_DRIVE_CC, t3k.SCENE_SELECT_CC}
    for cc in (whammy.CC_ARMED, whammy.CC_ACTIVE):
        assert cc not in taken
        assert cc not in (qr.CC_HARMONY_SCALE + 1, qr.CC_HARMONY_SCALE + 2)


# ------------------------------------------------------------------ the session
def test_the_session_has_the_splice_shifter_after_guitar_match():
    def stage():
        root = ET.fromstring(qr.session_xml(tails={}).split("\n", 2)[2])
        heavy = next(t for t in root.iter("track") if t.get("name") == "Heavy")
        plugins = heavy.find("plugins").findall("plugin")
        assert [p.findtext("label") for p in plugins][:5] == ["Guitar", "Guitar Gate", "Guitar Match", "Whammy", "Tuner Mute"]
        return plugins[3]
    qr.guitars.set_active("boden-n27")
    w = stage()
    assert w.findtext("filename") == qr.WHAMMY_URI and w.findtext("activated") == "1"
    params = {int(p.get("index")): float(p.text) for p in w.find("params")}
    assert params[2] == 0 and params[3] == 0 and params[4] == 0 and params[6] == 100  # 0 st, continuous, 20 ms, all wet
    ctl = {(c.get("type"), int(c.findtext("param"))): c.get("name") for c in w.find("controllers")}
    assert ctl == {("PITCHBEND", 0): "Pitch", ("CONTROLLER", whammy.CC_ACTIVE): "Activate"}
    qr.guitars.set_active("jp70")
    assert stage().findtext("activated") == "0", "the JP70 plays the wah: the shifter is bypassed"


def test_layout_json_carries_the_dives_and_the_guitar(monkeypatch):
    import json
    import subprocess
    import sys
    out = subprocess.run([sys.executable, str(qr.Path(fcb.__file__)), "layout"], capture_output=True, text=True, check=True)
    data = json.loads(out.stdout)
    assert data["exp_a"] == "wah" and len(data["whammy"]) == len(t3k.load_rigs())


# ------------------------------------------------------------------ GuitarMood
def boden_state():
    rig = RigState(Board())
    rig.guitar = qr.guitars.get("boden-n27")
    return rig


def test_the_board_shows_the_whammy_for_the_hardtail():
    rig = boden_state()
    snap = rig.snapshot()
    sw6 = snap["switches"][5]
    assert (sw6["key"], sw6["label"], sw6["on"]) == ("whammy", "Whammy", True)
    assert sw6["detail"].startswith("EXP A dives")
    assert snap["expA"]["label"] == "Whammy" and snap["expA"]["readout"] == "rest"
    rig.feed(("whammy", True, True, -7.0, -12.0, 52))
    snap = rig.snapshot()
    assert snap["expA"]["readout"] == "-7.0 st" and snap["expA"]["value"] == pytest.approx(52 / 127)
    stage = next(s for s in rig.chain() if s["role"] == "whammy")
    assert stage["on"] is True and stage["detail"] == ""  # the live pitch rides the fast pedal channel (D44)
    assert rig.pedals()["expA"]["readout"] == "-7.0 st"
    assert (stage["gear"]["type"], stage["gear"]["model"]) == ("wah", "Whammy")  # the treadle reads its pitch from rig.pedals
    assert not any(s["role"] == "wah" for s in rig.chain())
    rig.feed(("cc", 0, qr.CC_WAH, 127))  # an on-screen SW6: the router reports the arm, never the wah
    assert rig.daw["wah"] is False
    rig.feed(("whammy", True, False, 0.0, -12.0, 127))
    assert rig.snapshot()["switches"][5]["on"] is False and rig.last == "Whammy off"


def test_the_jp70_board_is_unchanged():
    rig = RigState(Board())
    snap = rig.snapshot()
    assert snap["switches"][5]["key"] == "wah" and snap["expA"]["label"] == "Wah sweep"
    assert any(s["role"] == "wah" for s in rig.chain())


def test_an_on_screen_sw6_goes_to_the_router_in_whammy_mode():
    class FakeRouter:
        def __init__(self):
            self.translator = router.Translator(LAYOUT, ranges={}, exp_a="whammy")
            self.injected = []

        def inject(self, item):
            self.injected.append(item)

    eng = engine_mod.Engine(lambda s: None, lambda ev: None, lambda daw: None, no_rig=True)
    eng.router = FakeRouter()
    eng.send([("cc", 0, whammy.WAH_TOGGLE_CC, 127)])
    assert eng.router.injected == [("arm",)] and eng.actions.empty()
    eng.set_guitar(qr.guitars.get("jp70"))
    assert eng.router.injected[-1] == ("exp_a", "wah")


def test_router_glides_pitch_bends_out_on_test_ports():
    """A real router in whammy mode between two test ports: EXP A to the heel comes out as a
    burst of 14-bit pitch bends that glide down (not one jump), and nothing else."""
    import subprocess
    import threading
    import time

    from alsa_midi import PortCaps, SequencerClient

    sink = SequencerClient("FCB Router whammy sink")
    rx = sink.create_port("rx", PortCaps.WRITE | PortCaps.SUBS_WRITE)  # noqa: F841 - a dropped port is deleted
    src = SequencerClient("FCB Router whammy source")
    tx = src.create_port("tx", PortCaps.READ | PortCaps.SUBS_READ)  # noqa: F841
    got = []
    r = router.Router(on_events=lambda addr, events: got.append(events),
                      source=("FCB Router whammy source", "tx"), dest=("FCB Router whammy sink", "rx"),
                      name="FCB Router (whammy test)", table=LAYOUT, watch=False, restore_direct=False)
    r.translator = router.Translator(LAYOUT, ranges={}, exp_a="whammy")
    threading.Thread(target=r.run, daemon=True).start()
    assert r.ready.wait(5)
    port = f"{r.client.client_id}:{r.inp.port_id}"
    try:
        time.sleep(0.3)
        subprocess.run(["aseqsend", "-p", port, "B0", "1B", "00"], check=True)  # EXP A to the heel
        bends, ccs, deadline = [], [], time.monotonic() + 1.0
        while time.monotonic() < deadline:
            e = sink.event_input(timeout=0.1)
            if e is not None and e.type.name == "PITCHBEND":
                bends.append(e.value + 0x2000)
            elif e is not None and e.type.name == "CONTROLLER":
                ccs.append((e.param, e.value))
        assert len(bends) > 3 and bends == sorted(bends, reverse=True) and bends[-1] == whammy.pitchbend(whammy.DIVE_ST)
        assert ccs == [], ccs
        assert ("cc", 0, router.EXP_A_CC, 0) not in [e for events in got for e in events]
    finally:
        r.stop()
        r.closed.wait(2)
        sink.close()
        src.close()


# ------------------------------------------------------------------ the pedals' stream (D47)
def make_engine(events):
    eng = engine_mod.Engine.__new__(engine_mod.Engine)
    eng.on_event = events.append
    eng._pedal_lock = __import__("threading").Lock()
    eng._pedal_latest = {}
    return eng


def test_a_gliding_whammy_reaches_the_board_as_its_newest_values_only():
    sent = []
    eng = make_engine(sent)
    w = qr.whammy.Whammy(mode=True)
    for i, v in enumerate((100, 80, 60, 40)):
        eng._routed(None, [("cc", 0, qr.CC_WAH_SWEEP, v)] + w.pedal(v, i * 0.01) + [w.status()])
        eng._routed(None, w.tick(i * 0.01 + 0.004) + [w.status()])
    assert sent == [], "pedal-only bursts wait for the board's timer"
    held = eng.take_pedals()
    kinds = [e[:3] if e[0] == "cc" else e[:1] for e in held]
    assert len(held) == len(set(map(engine_mod.pedal_key, held))), "one value per pedal"
    assert ("cc", 0, qr.CC_WAH_SWEEP) in kinds and ("whammy",) in kinds and ("pb",) in kinds
    assert held[-1] == w.status() and ("cc", 0, qr.CC_WAH_SWEEP, 40) in held
    assert eng.take_pedals() == []


def test_a_press_sends_the_held_pedal_values_first():
    sent = []
    eng = make_engine(sent)
    eng._routed(None, [("cc", 0, qr.CC_WAH_SWEEP, 64)])
    eng._routed((3, 1), [("pc", 0, 5)])
    assert sent == [("cc", 0, qr.CC_WAH_SWEEP, 64), ("addr", 3, 1), ("pc", 0, 5)]
    eng._routed(None, [("cc", 0, qr.CC_WAH_SWEEP, 10), ("cc", 0, qr.whammy.CC_ARMED, 127)])  # not only pedals
    assert sent[-2:] == [("cc", 0, qr.CC_WAH_SWEEP, 10), ("cc", 0, qr.whammy.CC_ARMED, 127)]


def test_the_whammys_stream_only_moves_the_pedal_readouts():
    """Its pitch bends and status never rebuild the whole board (D47)."""
    from types import SimpleNamespace

    from guitarmood import app as gm_app

    class Rig:
        exp = {qr.CC_WAH_SWEEP: None, fcb.VOLUME_CC: None}
        whammy = {"armed": True}
        via = ""

        def feed(self, ev):
            return None

    for ev in [("pb", 0, 4000),
               ("whammy", True, True, -3.0, -12.0, 80), ("cc", 0, qr.CC_WAH_SWEEP, 70)]:
        b = SimpleNamespace(rig=Rig(), _pedal_dirty=False, _dirty=False)
        gm_app.Bridge._on_event(b, ev)
        assert b._pedal_dirty and not b._dirty, ev
    b = SimpleNamespace(rig=Rig(), _pedal_dirty=False, _dirty=False)
    gm_app.Bridge._on_event(b, ("pc", 0, 3))
    assert b._dirty
