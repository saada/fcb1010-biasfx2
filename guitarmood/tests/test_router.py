"""The universal flash and the FCB router: every address the pedal can send becomes exactly
the messages rig.py's layout defines for that (bank, switch)."""

import math
import os
import subprocess
import threading
import time

import pytest

from guitarmood.board import Board, fcb, qr
from guitarmood.state import RigState

router = qr.fcb_router
LAYOUT = {(b, s): [tuple(e) for e in m] for b, s, m in fcb.layout()}


def test_universal_flash_verifies():
    data = fcb.verify(fcb.universal(), universal=True)
    assert len(data) == 2352
    # the old per-layout config still verifies too (send --legacy)
    fcb.verify(fcb.build())


def test_addresses_are_unique_and_decode():
    seen = {}
    for bank in range(10):
        for sw in range(1, 11):
            a = router.address(bank, sw)
            assert a[1] == 15  # MIDI channel 16
            assert router.decode(a) == (bank, sw)
            seen[a] = (bank, sw)
    assert len(seen) == 100


def test_every_address_sends_exactly_the_layout():
    """For every bank x switch: what build() puts on the switch, in the pedal's order and
    channels, then the per-song chorus CCs after a channel-1 PC, then each PC's DAW tail switches,
    then the clean instance's chorus after a clean-channel PC."""
    f = fcb.build()
    t = router.Translator(LAYOUT)
    chorus = qr.chorus_settings()
    tails = qr.load_tail_map()
    mapped = 0
    for bank in range(10):
        for sw in range(1, 11):
            want = fcb.messages(f, bank, sw)
            pc = next((e[2] for e in want if e[0] == "pc" and e[1] == 0), None)
            if pc is not None:
                want = want + fcb.extras(pc, chorus)
            want = want + [cc for e in want if e[0] == "pc" for cc in qr.tail_ccs(e[1], e[2], tails)]  # D25
            clean = next((e[2] for e in want if e[0] == "pc" and e[1] == fcb.CLEAN_CHANNEL), None)
            if clean is not None:  # D31
                want = want + [("cc", 0, cc, v) for cc, v in qr.clean_chorus_ccs(clean)]
            assert t.translate(router.address(bank, sw)) == ((bank, sw), want), (bank, sw)
            mapped += bool(want)
    assert mapped == len(LAYOUT) >= 50


def test_song_switch_carries_its_chorus():
    t = router.Translator(LAYOUT)
    _, events = t.translate(router.address(3, 1))  # 80s Clean SW1
    pc = events[0][2]
    assert events[0] == ("pc", 0, pc)
    chorus = [("cc", 0, cc, v) for cc, v in qr.chorus_ccs(pc)]
    assert events[-3 - len(qr.tail_ccs(0, pc)):len(events) - len(qr.tail_ccs(0, pc))] == chorus  # then the DAW tails (D25)


def test_bank_6_80s_leads_translates():
    """Bank 6 is software only: the pedal already sends its addresses (the universal flash),
    and the router turns them into the 80s Leads songs and the 80s toggle row."""
    t = router.Translator(LAYOUT)
    reset = [("cc", 0, 80, 63), ("cc", 0, 81, 0)]
    for sw, pc in zip(range(1, 6), range(23, 28)):  # Who's Crying Now .. Eruption
        addr = router.address(6, sw)
        assert addr == ("pc", 15, 60 + sw - 1)  # what the pedal sends: ch16 PC 60-64
        (bank_sw, events) = t.translate(addr)
        assert bank_sw == (6, sw)
        assert events == [("pc", 0, pc), *reset, *[("cc", 0, cc, v) for cc, v in qr.chorus_ccs(pc)],
                          *qr.tail_ccs(0, pc)]  # then the DAW tail switches (D25)
    assert [router.address(6, sw)[2:] for sw in range(6, 11)] == [(cc, 6) for cc in range(102, 107)]  # ch16 CC 102-106 = 6
    toggles = {sw: t.translate(router.address(6, sw))[1] for sw in range(6, 11)}
    assert toggles == {6: [("cc", 0, 20, 127)], 7: [("cc", 0, qr.CC_CHORUS, 127)], 8: [("cc", 0, 22, 127)],
                       9: [("cc", 0, 24, 127)], 10: [("cc", 0, 28, 127)]}
    # bank 8 is still empty: the router says so instead of sending anything
    assert t.translate(router.address(8, 1)) == ((8, 1), [])


def test_bank_7_legends_translates_with_its_vibe():
    """Bank 7 (LEGENDS) is software only too: the pedal's ch16 PC 70-74 become the five songs
    (PC 28-32), each followed by the scene reset, its chorus CCs, its own vibe CCs (93-95), then
    its DAW tail switches; SW7 is the vibe (CC 92), not the chorus."""
    t = router.Translator(LAYOUT)
    reset = [("cc", 0, 80, 63), ("cc", 0, 81, 0)]
    vibes = qr.vibe_settings()
    for sw, pc in zip(range(1, 6), range(28, 33)):  # Pride and Joy .. Back in Black
        addr = router.address(7, sw)
        assert addr == ("pc", 15, 70 + sw - 1)
        bank_sw, events = t.translate(addr)
        assert bank_sw == (7, sw)
        vibe = qr.vibe_ccs(pc)
        assert pc in vibes and [cc for cc, _ in vibe] == [qr.CC_VIBE_RATE, qr.CC_VIBE_DEPTH, qr.CC_VIBE_MIX]
        assert events == [("pc", 0, pc), *reset, *[("cc", 0, cc, v) for cc, v in qr.chorus_ccs(pc)],
                          *[("cc", 0, cc, v) for cc, v in vibe], *qr.tail_ccs(0, pc)]
    assert [router.address(7, sw)[2:] for sw in range(6, 11)] == [(cc, 7) for cc in range(102, 107)]
    toggles = {sw: t.translate(router.address(7, sw))[1] for sw in range(6, 11)}
    assert toggles == {6: [("cc", 0, 20, 127)], 7: [("cc", 0, qr.CC_VIBE, 127)], 8: [("cc", 0, 22, 127)],
                       9: [("cc", 0, 24, 127)], 10: [("cc", 0, 28, 127)]}
    # The vibe CCs land on the ports: Voodoo Child's rate in Hz back from its CC (linear, 0.01-20 Hz).
    rate_cc = dict(qr.vibe_ccs(29))[qr.CC_VIBE_RATE]
    lo, hi = qr.VIBE_RANGE["rate_hz"]
    assert abs(lo + rate_cc / 127 * (hi - lo) - vibes[29]["rate_hz"]) <= (hi - lo) / 254
    # Presets without a `vibe` block send no vibe CCs, so the other banks' bursts are unchanged.
    assert qr.vibe_ccs(23) == [] and all(r_pc in range(28, 33) for r_pc in vibes)


def test_non_addresses_pass_through_and_stray_ch16_drops():
    t = router.Translator(LAYOUT)
    assert t.translate(("cc", 0, 27, 90)) == (None, [("cc", 0, 27, 90)])  # EXP A
    assert t.translate(("cc", 0, 7, 10), now=0.0) == (None, [("volume", 10, 0.0)])  # EXP B: the volume's glide (D51)
    assert t.tick(0.03)[0][0] == "c14" and t.volume.gliding
    assert t.translate(("cc", 1, 7, 10)) == (None, [("cc", 1, 7, 10)])  # CC 7 on another channel isn't EXP B
    assert t.translate(("pc", 0, 3)) == (None, [("pc", 0, 3)])  # the old flash, before the one-time flash
    assert t.translate(("cc", 15, 50, 1)) == (None, [])
    assert t.translate(("pc", 15, 7)) == (None, [])  # x5-x9 are not switches


def test_parse_aseqdump():
    assert router.parse_aseqdump(" 24:0   Program change         15, program 41") == ("pc", 15, 41)
    assert router.parse_aseqdump(" 24:0   Control change         15, controller 104, value 3") == ("cc", 15, 104, 3)
    assert router.parse_aseqdump(" 24:0   Note on                 0, note 112, velocity 100") is None


def test_address_tells_the_board_its_bank():
    board = Board()
    st = RigState(board)
    st.feed(("addr", 3, 9))  # a toggle press in bank 3: CC values alone could not say which bank
    for ev in LAYOUT[(3, 9)]:
        st.feed(ev)
    assert st.bank == 3 and st.last_sw == 9
    st.feed(("addr", 8, 1))  # not in the layout: say so, keep the bank
    assert st.bank == 3 and "nothing on it" in st.last


@pytest.mark.skipif(not os.path.exists("/dev/snd/seq"), reason="no ALSA sequencer")
def test_router_on_test_ports_with_aseqsend():
    """A real router between two test ports: inject universal addresses with aseqsend, read
    what comes out, compare with the layout. Exercises the ALSA path and the connections."""
    from alsa_midi import PortCaps, SequencerClient

    sink = SequencerClient("FCB Router test sink")
    rx = sink.create_port("rx", PortCaps.WRITE | PortCaps.SUBS_WRITE)
    src = SequencerClient("FCB Router test source")
    src.create_port("tx", PortCaps.READ | PortCaps.SUBS_READ)
    got = []
    r = router.Router(on_events=lambda addr, events: got.append((addr, events)),
                      source=("FCB Router test source", "tx"), dest=("FCB Router test sink", "rx"),
                      name="FCB Router (test)", table=LAYOUT, watch=False, restore_direct=False)
    threading.Thread(target=r.run, daemon=True).start()
    assert r.ready.wait(5)
    port = f"{r.client.client_id}:{r.inp.port_id}"
    try:
        for (bank, sw), want in sorted(LAYOUT.items()):
            a = router.address(bank, sw)
            msg = ["CF", f"{a[2]:02X}"] if a[0] == "pc" else ["BF", f"{a[2]:02X}", f"{a[3]:02X}"]
            subprocess.run(["aseqsend", "-p", port, *msg], check=True)
            out = []
            deadline = time.monotonic() + 2
            while len(out) < len(want) and time.monotonic() < deadline:
                e = sink.event_input(timeout=0.5)
                if e is not None and e.type.name == "PGMCHANGE":
                    out.append(("pc", e.channel, e.value))
                elif e is not None and e.type.name == "CONTROLLER":
                    out.append(("cc", e.channel, e.param, e.value))
            assert out == want, (bank, sw)
        subprocess.run(["aseqsend", "-p", port, "B0", "1B", "40"], check=True)  # EXP A passes through
        e = None
        while e is None or e.type.name != "CONTROLLER":
            e = sink.event_input(timeout=2)
        assert (e.channel, e.param, e.value) == (0, 27, 64)
        assert [a for a, _ in got[:len(LAYOUT)]] == sorted(LAYOUT)
    finally:
        r.stop()
        r.closed.wait(2)
        sink.close()
        src.close()


# ---------------------------------------------------------------- EXP B volume (experiments D22)
def test_volume_taper():
    """Heel is silent, toe is exactly 0 dB (unity: the presets' YouTube-matched level), the curve
    never steps back down, and the session starts at 0 dB."""
    db = lambda raw: router.volume_db(router.volume_cc(raw))
    assert router.volume_cc(0) == 0 and db(0) is None
    assert router.volume_cc(127) == router.VOLUME_NOMINAL_CC == 127 and abs(db(127)) < 1e-9
    assert -43 < db(1) < -35  # just off the heel: the floor (CC 1, the stage's smallest step, is -42 dB)
    ccs = [router.volume_cc(raw) for raw in range(128)]
    assert ccs == sorted(ccs)  # monotonic
    for raw in range(1, 128):  # the board reads the travel back from the CC it got
        assert abs(router.volume_travel(router.volume_cc(raw)) - raw / 127) < 0.1


def test_a_volume_swell_slides_in_fine_steps():
    """D51: EXP B's 7-bit values go out as a 14-bit gain that glides: a slow swell from the heel
    to the toe never jumps more than a fraction of a dB between two 10.7 ms blocks, where the
    7-bit CC jumped 2.5-3.5 dB near the heel."""
    v = router.Volume()
    v.pedal(0, 0.0)
    t = 0.0
    while t < 0.3:
        v.tick(t)
        t += router.VOLUME_TICK
    assert v.value == 0, "the heel is silence"
    blocks, raw, nxt, next_block, t = [], 0, 0.3, 0.3, 0.3
    while t < 4.6:
        if t >= nxt and raw < 127:  # one pedal step every 31 ms: a 4 s swell
            raw += 1
            v.pedal(raw, t)
            nxt = t + 4.0 / 127
        v.tick(t)
        if t >= next_block:
            blocks.append(router.volume14_db(v.value))
            next_block += 512 / 48000
        t += router.VOLUME_TICK
    db = [b for b in blocks if b is not None]
    steps = [b - a for a, b in zip(db, db[1:])]
    loud = [s for a, s in zip(db, steps) if a > -40]  # from the floor up (the first steps leave silence)
    assert abs(db[-1]) < 0.01, "back to 0 dB at the toe"
    assert max(loud) < 0.6 and min(steps) > -0.01, (max(loud), min(steps))
    old = [router.volume_db(router.volume_cc(r)) for r in range(1, 128)]
    assert max(b - a for a, b in zip(old, old[1:])) > 2.0, "the 7-bit CC's steps it replaces"


def test_volume_is_a_daw_stage_no_preset_touches():
    """CC 7 reaches no TONE3000 (its MIDI maps), only the Rig bus's Volume stage, which sits
    before the limiter and starts at the nominal level."""
    assert all(cc != 7 for _, cc in qr.t3k.MIDI_MAP + qr.HEAVY_MIDI_MAP + qr.TONE3000_MIDI_MAP)
    assert "outputLevel" not in {t for t, _ in qr.t3k.MIDI_MAP}
    labels = [spec[0] for spec in qr.BUS_CHAIN]
    assert labels.index("Volume") == labels.index("Limiter") - 1
    label, uri, active, params, ccs = qr.VOLUME
    assert active and ccs == {("CONTROL14", 7): (15, "hook")}  # 14-bit, glided (D51)
    gain = params[15][1] * params[21][1]
    assert abs(20 * math.log10(gain)) < 0.01  # starts at 0 dB
    bound = [spec for spec in qr.HEAVY_CHAIN + qr.CLEAN_CHAIN + qr.HARMONY_CHAIN + qr.BUS_CHAIN
             if spec[1] != "tone3000" and (7 in spec[4] or ("CONTROL14", 7) in spec[4])]
    assert bound == [qr.VOLUME]  # Qtractor allows one observer per CC


def test_pc_burst_does_not_change_volume():
    """No switch's burst (pedal or screen) carries CC 7, so a preset change or a GuitarMood
    click leaves the volume where EXP B put it."""
    t = router.Translator(LAYOUT)
    for (bank, sw) in LAYOUT:
        _, events = t.translate(router.address(bank, sw))
        # CC 7 on the rig channel only: DAW tail switches are CC 0..n on ch 9-11, and with 8+
        # convolvers on one instance one of them is CC 7 there (not the volume).
        assert not any(e[0] == "cc" and e[1] == 0 and e[2] == 7 for e in events), (bank, sw, events)
    board = Board()
    for bank in board.banks:
        for sw in range(1, 11):
            # CC 7 on channel 1 is the volume; a DAW tail switch can use CC 7 on its own channel (D25)
            assert not any(e[0] == "cc" and e[1] == 0 and e[2] == 7 for e in board.messages(bank, sw)), (bank, sw)
    st = RigState(board)
    st.feed(("cc", 0, 7, router.volume_cc(100)))
    level = st.snapshot()["expB"]["readout"]
    for e in board.messages(0, 1) + board.messages(1, 2):  # a scene burst, then a song's PC
        st.feed(e)
    assert st.snapshot()["expB"]["readout"] == level


def test_board_shows_volume_db():
    st = RigState(Board())
    snap = st.snapshot()["expB"]
    assert snap["value"] is None and snap["readout"] == "+0.0 dB"  # unmoved: 0 dB, as at the toe
    st.feed(("cc", 0, 7, 0))
    assert st.snapshot()["expB"]["readout"] == "mute" and st.snapshot()["expB"]["value"] == 0
    st.feed(("cc", 0, 7, router.volume_cc(127)))
    assert st.snapshot()["expB"]["readout"] == "+0.0 dB"
    assert st.snapshot()["expB"]["value"] > 0.95


def test_maiden_clean_and_acoustic_set_the_clean_chorus():
    """D31: the clean preset turns the clean instance's chorus on with its own settings, and the
    acoustic turns it off, with no footswitch involved (Maiden SW2 / SW3 since D41)."""
    t = router.Translator(LAYOUT)
    _, clean = t.translate(router.address(1, 2))
    _, acoustic = t.translate(router.address(1, 3))
    assert ("cc", 0, qr.CC_CLEAN_CHORUS, 127) in clean
    assert ("cc", 0, qr.CC_CLEAN_CHORUS_RATE, qr.clean_chorus_ccs(1)[0][1]) in clean
    assert ("cc", 0, qr.CC_CLEAN_CHORUS, 0) in acoustic
    assert not any(e[0] == "cc" and e[2] == qr.CC_CLEAN_CHORUS_RATE for e in acoustic)


def test_clean_songs_play_on_the_clean_instance():
    """D32: a song with "instance": "clean" sends its PC on both channels, selects the clean rig,
    and sets the Clean Chorus; the next heavy song selects the heavy rig again."""
    t = router.Translator(LAYOUT)
    for pc in sorted(fcb.CLEAN_SONGS):
        bank, sw = next((b, s) for b, s, p, _ in fcb.SONGS if p == pc)
        _, events = t.translate(router.address(bank, sw))
        assert events[:4] == [("pc", 0, pc), ("pc", 1, pc), ("cc", 0, 80, 63), ("cc", 0, 81, 127)]
        chorus = 127 if qr.clean_chorus_settings().get(pc) else 0  # Maiden Acoustic plays dry
        assert ("cc", 0, qr.CC_CLEAN_CHORUS, chorus) in events
    _, heavy = t.translate(router.address(0, 1))  # Images and Words
    assert ("cc", 0, 81, 0) in heavy and not any(e[0] == "pc" and e[1] == 1 for e in heavy)
    assert fcb.CLEAN_SONGS >= {33, 35, 1, 2}  # the Dream Theater cleans, Maiden Clean and Acoustic


def test_alsa_midi_poll_waits_in_milliseconds():
    """D43: alsa-midi 1.0.4 polled with seconds as milliseconds (a busy loop). The router patches it."""
    from alsa_midi import client
    import fcb_router
    assert getattr(client.SequencerClient, "_ms_poll", False)

    class FakePoll:
        def __init__(self):
            self.calls = []

        def poll(self, ms):
            self.calls.append(ms)

    class Fake:
        _read_poll = FakePoll()
        n = 0

        def _event_input(self, prefer_bytes=False):
            Fake.n += 1
            return (-11, None) if Fake.n < 3 else (0, "event")  # EAGAIN twice, then an event

    assert client.SequencerClient.event_input(Fake(), timeout=0.25) == "event"
    assert all(ms is not None and 1 <= ms <= 250 for ms in Fake._read_poll.calls)
    assert Fake._read_poll.calls[0] >= 200, "a 0.25 s wait polls ~250 ms, not 0"
