# /// script
# requires-python = ">=3.10"
# dependencies = ["python-rtmidi"]
# ///
"""FCB1010 rig — the board layout, and the one-time universal flash of the pedal.

The pedal holds a fixed address map (`syx --universal`, flashed once). The layout below is
software: fcb_router.py maps every (bank, switch) address to `build()`'s messages, live, so
a layout change here never needs a flash.

Usage:
  uv run rig.py show                Print the board layout
  uv run rig.py layout              The layout as JSON: every (bank, switch) -> its messages (the router reads it)
  uv run rig.py syx --universal [file]  Write the universal address map (default ~/Music/fcb-rig/fcb1010-universal.syx)
  uv run rig.py syx [file]          Write the old per-layout config (default rig.syx; history, not for flashing)
  uv run rig.py send [--port S]     Upload the universal address map to the FCB1010 (the one-time flash)
  uv run rig.py send --legacy       Upload the old per-layout config instead (pre-router fallback)
  uv run rig.py monitor [--port S]  Print incoming MIDI to verify each pedal press
  uv run rig.py pull [--port S]     Receive the device's current dump and check it
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
from fcb1010 import fcb1010

sys.path.insert(0, str(Path(__file__).parent))
from tone3000 import SCENE_DRIVE_CC, SCENE_SELECT_CC, SCENES, load_rigs
from fcb_router import ADDRESS_CC, ADDRESS_CHANNEL, address, decode

CHANNEL = 0  # MIDI channel 1 (0-based)
CLEAN_CHANNEL = 1  # PC 2 -> the DAW's clean TONE3000 (qtractor_rig.py) on MIDI channel 2
HARMONY_CHANNEL = 2  # PC 3 -> the DAW's harmony TONE3000 on MIDI channel 3

WAH_SWEEP_CC = 27
VOLUME_CC = 7

# Every bank is a song bank: one preset per switch. (Bank 1, MAIDEN, was a scene bank until D41;
# the scene machinery below stays for a bank listed in SCENE_BANK_NUMBERS.)
SONGS = [
    # (bank, switch, PC number, name). PCs follow the rigs/ files, not the banks: banks were
    # inserted and moved over time, so PCs don't run in bank order. Bank 0 is DREAM THEATER
    # (PCs 33-37, experiments D32, D38, D41, D42): one distorted preset per album, with the lead and
    # the solo delay as pedals (DT_TOGGLES), and each album's clean on the clean TONE3000
    # ("instance": "clean", CLEAN_SONGS) for the Clean Chorus. Bank 1 is MAIDEN, the same model
    # (D41): Maiden Heavy (with its harmony partner on ch 3), Maiden Clean, Maiden Acoustic.
    # Then 80s (3-7), 80s CLEAN (18-22, one UP from 80s), VARIETY (8-12), MODERN (13-17),
    # 80s LEADS (23-27) and LEGENDS (28-32). The generated Maiden Harmony always takes the PC
    # after the last rigs/ file (38).
    (0, 1, 34, "Images and Words"),
    (0, 2, 33, "I&W Clean"),
    (0, 3, 36, "Train of Thought"),
    (0, 4, 35, "ToT Clean"),
    (0, 5, 37, "Octavarium"),
    (1, 1, 0, "Maiden Heavy"),
    (1, 2, 1, "Maiden Clean"),
    (1, 3, 2, "Maiden Acoustic"),
    (2, 1, 3, "Van Halen I"),
    (2, 2, 4, "Van Halen 1984"),
    (2, 3, 5, "Def Leppard Pyromania"),
    (2, 4, 6, "Def Leppard Hysteria"),
    (2, 5, 7, "U2 Streets"),
    (3, 1, 18, "Is This Love"),
    (3, 2, 19, "Rule the World"),
    (3, 3, 20, "Every Breath You Take"),
    (3, 4, 21, "Hysteria Clean"),
    (3, 5, 22, "This Charming Man"),
    (4, 1, 8, "Comfortably Numb"),
    (4, 2, 9, "Radiohead"),
    (4, 3, 10, "Nirvana"),
    (4, 4, 11, "Djent"),
    (4, 5, 12, "Purple Rain"),
    (5, 1, 13, "Satan Full Rig"),
    (5, 2, 14, "Satan 50 Modern"),
    (5, 3, 15, "Satan 50 Low Tuned"),
    (5, 4, 16, "Satan 50 Lead"),
    (5, 5, 17, "Stormblade"),
    (6, 1, 23, "Who's Crying Now"),
    (6, 2, 24, "Sweet Child O' Mine"),
    (6, 3, 25, "Crazy Train"),
    (6, 4, 26, "Master of Puppets"),
    (6, 5, 27, "Eruption"),
    (7, 1, 28, "Pride and Joy"),
    (7, 2, 29, "Voodoo Child"),
    (7, 3, 30, "Bohemian Rhapsody"),
    (7, 4, 31, "Whole Lotta Love"),
    (7, 5, 32, "Back in Black"),
]
BANK_NAMES = {0: "Dream Theater", 1: "Maiden", 2: "80s", 3: "80s Clean", 4: "Variety", 5: "Modern", 6: "80s Leads", 7: "Legends"}

TOGGLES = [
    # (switch, CC number, name) — identical row in every song bank (scene banks: toggles())
    (6, 20, "Wah on/off"),
    (7, 21, "Octaver"),
    (8, 26, "Lead: boost + echo"),
    (9, 23, "Drive"),
    (10, 28, "Tuner (mutes the rig)"),
]

# A scene bank comes from rigs/*.json: a "heavy", a "clean" and an "acoustic" preset (plus a
# generated harmony one), with five scene switches that send both PCs and two absolute CCs
# (tone3000.SCENES), so a scene switch is instant and always lands in the same state. Maiden
# played this way until D41; now it is a song bank with LEAD and DELAY pedals like Dream Theater
# (the presets keep their `scene` kinds: they pick the TONE3000 instance and the generated
# harmony partner). A bank number here makes its scene presets a scene bank again.
SCENE_BANK_NUMBERS = set()
SCENE_SWITCHES = ["rhythm", "solo", "clean", "acoustic", "crunch"]  # SW1..SW5 ("solo" is labelled LEAD)


def scene_banks():
    banks = {}
    for rig in load_rigs():  # includes the generated harmony presets
        if rig.get("scene") and rig["bank"] in SCENE_BANK_NUMBERS:
            banks.setdefault(rig["bank"], {})[rig["scene"]] = (rig["pc"], rig["name"])
    for bank, presets in banks.items():
        if missing := {"heavy", "clean", "acoustic", "harmony"} - set(presets):
            print(f"warning: bank {bank} has no {', '.join(sorted(missing))} preset — skipped", file=sys.stderr)
    return {bank: p for bank, p in sorted(banks.items()) if len(p) == 4}


SCENE_BANKS = scene_banks()
# Song switches also reset the scene CCs: unity drive, Solo block off, heavy rig selected.
SONG_RESET = ((SCENE_DRIVE_CC, SCENES["rhythm"][0]), (SCENE_SELECT_CC, 0))
# A song preset with "instance": "clean" plays on the clean TONE3000, for the Clean Chorus that
# its preset switches on at load (qtractor_rig.CLEAN_CHORUS). Its switch sends the PC on both
# channels, so GuitarMood still knows the song by its channel-1 PC, and selects the clean rig.
CLEAN_SONG_RESET = ((SCENE_DRIVE_CC, SCENES["rhythm"][0]), (SCENE_SELECT_CC, 127))
CLEAN_SONGS = {r["pc"] for r in load_rigs()
               if r.get("instance") == "clean" or (r.get("scene") in ("clean", "acoustic") and r["pc"] in {p for *_, p, _ in SONGS})}
# A heavy song with a generated harmony partner (Maiden) also loads that partner on ch 3, so SW7
# HARMONY plays the partner guitarist's amp (tone3000.harmony_rig).
HARMONY_PARTNERS = {h["pc"]: next(r["pc"] for r in load_rigs() if r.get("scene") == "harmony" and r["bank"] == h["bank"])
                    for h in load_rigs() if h.get("scene") == "heavy"}

BANKS_IN_USE = sorted({bank for bank, *_ in SONGS} | set(SCENE_BANKS))
HARMONY_CC = 25  # scene banks: SW7 = twin-guitar harmony (qtractor_rig.py) instead of the octaver
CHORUS_CC = 31   # 80s banks: SW7 = the DAW's stereo chorus (qtractor_rig.py CHORUS) instead of the octaver
VIBE_CC = 92     # LEGENDS bank: SW7 = the DAW's Uni-Vibe-style phaser (qtractor_rig.py VIBE)


MAIDEN_TOGGLES = [  # bank 1 (D41): LEAD and DELAY pedals like Dream Theater, SW7 the twin-guitar harmony
    (6, 20, "Wah on/off"),
    (7, HARMONY_CC, "Harmony (twin lead)"),
    (8, 26, "Lead (Gers' GE-7 mid boost + a ~2.5 dB lift: slot 1 + slot 5 / R3)"),
    (9, 30, "Delay (The Evil That Men Do, 375 ms: slot 6 / R4)"),
    (10, 28, "Tuner (mutes the rig)"),
]
SCENE_TOGGLES = [  # a scene bank: LEAD/CRUNCH handle gain, so SW8/SW9 are the two signature echoes
    (6, 20, "Wah on/off"),
    (7, HARMONY_CC, "Harmony (twin lead)"),
    (8, 24, "Evil delay (The Evil That Men Do, 375 ms)"),   # heavy preset slot 5 / R3
    (9, 30, "Madness delay (Can I Play with Madness, 415 ms)"),  # heavy preset slot 6 / R4
    (10, 28, "Tuner (mutes the rig)"),
]


EIGHTIES_TOGGLES = [  # banks 2, 3 and 6: every 80s preset has a boost (slot 1) and a song delay (slot 5 / R3)
    (6, 20, "Wah on/off"),
    (7, CHORUS_CC, "Chorus (stereo, the song's rate/depth/mix)"),
    (8, 22, "Boost"),
    (9, 24, "Delay (the song's echo)"),
    (10, 28, "Tuner (mutes the rig)"),
]
LEGENDS_TOGGLES = [  # bank 7: the 80s row, but SW7 is the Uni-Vibe-style vibe (qtractor_rig.VIBE)
    (6, 20, "Wah on/off"),
    (7, VIBE_CC, "Vibe (Uni-Vibe-style phaser, the song's rate/depth/mix)"),
    (8, 22, "Boost"),
    (9, 24, "Delay (the song's echo)"),
    (10, 28, "Tuner (mutes the rig)"),
]
DT_TOGGLES = [  # bank 0, Dream Theater (D41): one preset per album; rhythm at load, the lead and the solo delay are pedals
    (6, 20, "Wah on/off"),
    (7, CHORUS_CC, "Chorus (stereo, the song's rate/depth/mix)"),
    (8, 26, "Lead (the album's lead pedal + a ~3 dB lift: slot 1 + slot 5 / R3)"),
    (9, 30, "Delay (the solo delay: slot 6 / R4)"),
    (10, 28, "Tuner (mutes the rig)"),
]
BANK_TOGGLES = {0: DT_TOGGLES, 1: MAIDEN_TOGGLES, 2: EIGHTIES_TOGGLES, 3: EIGHTIES_TOGGLES, 6: EIGHTIES_TOGGLES, 7: LEGENDS_TOGGLES}


def toggles(bank):
    return SCENE_TOGGLES if bank in SCENE_BANKS else BANK_TOGGLES.get(bank, TOGGLES)


def preset_index(bank, switch):
    return bank * 10 + switch - 1


def build():
    fcb = fcb1010()
    for name in ("pc1", "pc2", "pc3", "pc4", "pc5", "cc1", "cc2", "expA", "expB", "note"):
        setattr(fcb, f"{name}_midi_channel", CHANNEL)
    fcb.pc2_midi_channel = CLEAN_CHANNEL
    fcb.pc3_midi_channel = HARMONY_CHANNEL
    fcb.direct_select = False

    for preset in fcb.preset:
        preset.pc1_enabled = False
        preset.expA_enabled = True
        preset.expA_controller = WAH_SWEEP_CC
        preset.expA_min, preset.expA_max = 0, 127
        preset.expB_enabled = True
        preset.expB_controller = VOLUME_CC
        preset.expB_min, preset.expB_max = 0, 127

    for bank, switch, pc, _ in SONGS:
        preset = fcb.preset[preset_index(bank, switch)]
        preset.pc1_enabled = True
        preset.pc1_program = pc
        if pc in CLEAN_SONGS:
            preset.pc2_enabled, preset.pc2_program = True, pc
        if pc in HARMONY_PARTNERS:
            preset.pc3_enabled, preset.pc3_program = True, HARMONY_PARTNERS[pc]
        set_ccs(preset, CLEAN_SONG_RESET if pc in CLEAN_SONGS else SONG_RESET)

    for bank, presets in SCENE_BANKS.items():
        for switch, scene in enumerate(SCENE_SWITCHES, 1):
            drive, select, clean_kind = SCENES[scene]
            preset = fcb.preset[preset_index(bank, switch)]
            preset.pc1_enabled = False
            if clean_kind:  # loads the era; SOLO/CRUNCH send only CCs (a PC would reset CC 80)
                preset.pc1_enabled, preset.pc1_program = True, presets["heavy"][0]
                preset.pc2_enabled, preset.pc2_program = True, presets[clean_kind][0]
                preset.pc3_enabled, preset.pc3_program = True, presets["harmony"][0]
            set_ccs(preset, ((SCENE_DRIVE_CC, drive), (SCENE_SELECT_CC, select)))

    for bank in BANKS_IN_USE:
        for switch, cc, _ in toggles(bank):
            preset = fcb.preset[preset_index(bank, switch)]
            preset.cc1_enabled = True
            preset.cc1_controller = cc
            preset.cc1_value = 127

    return fcb


def set_ccs(preset, ccs):
    (preset.cc1_controller, preset.cc1_value), (preset.cc2_controller, preset.cc2_value) = ccs
    preset.cc1_enabled = preset.cc2_enabled = True


def messages(fcb, bank, switch):
    """What a preset sends when pressed, in the pedal's own order: PC 1-5, then CC 1-2.
    ("pc", ch, program) / ("cc", ch, cc, value), channels 0-based. Empty for a silent switch."""
    p = fcb.preset[preset_index(bank, switch)]
    out = [("pc", getattr(fcb, f"pc{n}_midi_channel"), getattr(p, f"pc{n}_program"))
           for n in range(1, 6) if getattr(p, f"pc{n}_enabled")]
    return out + [("cc", getattr(fcb, f"cc{n}_midi_channel"), getattr(p, f"cc{n}_controller"), getattr(p, f"cc{n}_value"))
                  for n in (1, 2) if getattr(p, f"cc{n}_enabled")]


def extras(pc, chorus, vibe=None):
    """Per-song messages the FCB never had room for, sent after a channel-1 PC: the DAW chorus's
    rate, depth and mix (qtractor_rig.chorus_ccs), so each song gets its own chorus, then the
    vibe's (qtractor_rig.vibe_ccs) for presets with a `vibe` block."""
    import qtractor_rig
    return [("cc", CHANNEL, cc, value) for cc, value in
            qtractor_rig.chorus_ccs(pc, chorus) + qtractor_rig.vibe_ccs(pc, vibe)]


def layout():
    """[(bank, switch, messages)] for every switch that sends something: what the router
    turns each universal address into. That is exactly what `build()` puts on the switch,
    then extras() after a channel-1 PC, then the DAW tail switches after every PC, then the
    clean instance's chorus after a clean-channel PC."""
    import qtractor_rig
    chorus, vibe = qtractor_rig.chorus_settings(), qtractor_rig.vibe_settings()
    clean_chorus = qtractor_rig.clean_chorus_settings()
    tail_map = qtractor_rig.load_tail_map()
    fcb, out = build(), []
    for b in range(10):
        for s in range(1, 11):
            if m := messages(fcb, b, s):
                pc = next((e[2] for e in m if e[0] == "pc" and e[1] == CHANNEL), None)
                # each instance's DAW tails follow its PC (qtractor_rig.tail_ccs, experiments D25)
                tails = [cc for e in m if e[0] == "pc" for cc in qtractor_rig.tail_ccs(e[1], e[2], tail_map)]
                clean_pc = next((e[2] for e in m if e[0] == "pc" and e[1] == CLEAN_CHANNEL), None)
                clean = ([] if clean_pc is None else
                         [("cc", CHANNEL, cc, v) for cc, v in qtractor_rig.clean_chorus_ccs(clean_pc, clean_chorus)])
                out.append((b, s, m + (extras(pc, chorus, vibe) if pc is not None else []) + tails + clean))
    return out


def universal():
    """The one-time flash: every bank the same shape, every switch only its own address on
    channel 16 (fcb_router.py). SW1-5 send one PC, SW6-10 one CC with value = bank, encoded
    exactly like today's toggle presets (CC 1 only, no PC), so the LEDs behave as before.
    EXP A/B keep their CCs on the rig channel and pass through the router."""
    fcb = fcb1010()
    for name in ("pc1", "pc2", "pc3", "pc4", "pc5", "cc1", "cc2", "note"):
        setattr(fcb, f"{name}_midi_channel", ADDRESS_CHANNEL)
    fcb.expA_midi_channel = fcb.expB_midi_channel = CHANNEL
    fcb.direct_select = False
    for bank in range(10):
        for switch in range(1, 11):
            p = fcb.preset[preset_index(bank, switch)]
            p.pc1_enabled = p.pc2_enabled = p.pc3_enabled = p.pc4_enabled = p.pc5_enabled = False
            p.cc1_enabled = p.cc2_enabled = p.note_enabled = False
            p.expA_enabled, p.expA_controller, p.expA_min, p.expA_max = True, WAH_SWEEP_CC, 0, 127
            p.expB_enabled, p.expB_controller, p.expB_min, p.expB_max = True, VOLUME_CC, 0, 127
            kind, _, *value = address(bank, switch)
            if kind == "pc":
                p.pc1_enabled, p.pc1_program = True, value[0]
            else:
                p.cc1_enabled, (p.cc1_controller, p.cc1_value) = True, value
    return fcb


def verify_universal(fcb):
    """Round-trip the universal map through the parser: every switch sends exactly its address."""
    data = fcb.get_raw_sysex()
    assert len(data) == 2352, f"dump is {len(data)} bytes, expected 2352"
    parsed = fcb1010()
    assert parsed.parse_sysex(data), "generated sysex failed to parse"
    assert not parsed.direct_select, "direct select would make UP/DOWN-free bank changes"
    assert (parsed.pc1_midi_channel, parsed.cc1_midi_channel) == (ADDRESS_CHANNEL, ADDRESS_CHANNEL), "address channel"
    assert (parsed.expA_midi_channel, parsed.expB_midi_channel) == (CHANNEL, CHANNEL), "EXP pedals on the rig channel"
    seen = set()
    for bank in range(10):
        for switch in range(1, 11):
            p = parsed.preset[preset_index(bank, switch)]
            sent = messages(parsed, bank, switch)
            assert sent == [address(bank, switch)], f"bank {bank} SW{switch}: sends {sent}"
            assert decode(sent[0]) == (bank, switch), f"bank {bank} SW{switch}: does not decode"
            assert not p.note_enabled, f"bank {bank} SW{switch}: stray note"
            assert (p.expA_enabled, p.expA_controller, p.expB_enabled, p.expB_controller) == \
                (True, WAH_SWEEP_CC, True, VOLUME_CC), f"bank {bank} SW{switch}: EXP A/B"
            seen.add(sent[0])
    assert len(seen) == 100, "addresses must be unique"
    assert set(ADDRESS_CC.values()).isdisjoint({WAH_SWEEP_CC, VOLUME_CC}), "address CCs clash with the EXP CCs"
    return data


def verify(fcb, universal=False):
    """Round-trip the generated sysex through the library's parser. universal=True checks the
    one-time address map (universal()) instead of the per-layout config."""
    if universal:
        return verify_universal(fcb)
    data = fcb.get_raw_sysex()
    assert len(data) == 2352, f"dump is {len(data)} bytes, expected 2352"
    parsed = fcb1010()
    assert parsed.parse_sysex(data), "generated sysex failed to parse"
    for bank, switch, pc, name in SONGS:
        p = parsed.preset[preset_index(bank, switch)]
        assert p.pc1_enabled and p.pc1_program == pc, f"{name}: PC mismatch"
        reset, clean = (CLEAN_SONG_RESET, True) if pc in CLEAN_SONGS else (SONG_RESET, False)
        assert ((p.cc1_controller, p.cc1_value), (p.cc2_controller, p.cc2_value)) == reset \
            and p.cc1_enabled and p.cc2_enabled, f"{name}: scene reset CCs"
        assert p.pc2_enabled == clean and (not clean or p.pc2_program == pc), f"{name}: clean-instance PC"
        partner = HARMONY_PARTNERS.get(pc)
        assert p.pc3_enabled == (partner is not None) and (partner is None or p.pc3_program == partner), \
            f"{name}: harmony partner PC"
        assert not any((p.pc4_enabled, p.pc5_enabled, p.note_enabled)), f"{name}: stray messages"
        assert p.expA_enabled and p.expA_controller == WAH_SWEEP_CC, f"{name}: EXP A"
        assert p.expB_enabled and p.expB_controller == VOLUME_CC, f"{name}: EXP B"
    for bank in BANKS_IN_USE:
        for switch, cc, name in toggles(bank):
            p = parsed.preset[preset_index(bank, switch)]
            assert p.cc1_enabled and p.cc1_controller == cc and p.cc1_value == 127, \
                f"bank {bank} {name}: CC mismatch"
            assert not any((p.pc1_enabled, p.pc2_enabled, p.pc3_enabled,
                            p.pc4_enabled, p.pc5_enabled)), f"bank {bank} {name}: stray PC"
    assert parsed.pc2_midi_channel == CLEAN_CHANNEL, "PC 2 must go out on the clean channel"
    assert parsed.pc3_midi_channel == HARMONY_CHANNEL, "PC 3 must go out on the harmony channel"
    for bank, presets in SCENE_BANKS.items():
        for switch, scene in enumerate(SCENE_SWITCHES, 1):
            drive, select, clean_kind = SCENES[scene]
            p = parsed.preset[preset_index(bank, switch)]
            if clean_kind:
                assert (p.pc1_program, p.pc2_program, p.pc3_program) == \
                    (presets["heavy"][0], presets[clean_kind][0], presets["harmony"][0]) \
                    and p.pc1_enabled and p.pc2_enabled and p.pc3_enabled, f"bank {bank} {scene}: PCs"
                assert drive == SCENES["rhythm"][0], f"{scene}: a PC-sending scene must use the preset's drive"
            else:
                assert not (p.pc1_enabled or p.pc2_enabled or p.pc3_enabled), f"bank {bank} {scene}: must not send PCs"
            assert (p.cc1_controller, p.cc1_value, p.cc2_controller, p.cc2_value) == \
                (SCENE_DRIVE_CC, drive, SCENE_SELECT_CC, select), f"bank {bank} {scene}: CCs"
    return data


def show():
    print("MIDI channel 1 (PC 2: channel 2).  EXP A = wah sweep (CC 27), EXP B = volume (CC 7)\n")
    for bank in BANKS_IN_USE:
        print(f"BANK 0{bank}")
        for b, switch, pc, name in SONGS:
            if b == bank:
                print(f"  SW{switch:<2} -> PC {pc:<3} {name}")
        if bank in SCENE_BANKS:
            presets = SCENE_BANKS[bank]
            print(f"  {presets['heavy'][1]} / {presets['clean'][1]} / {presets['acoustic'][1]} / {presets['harmony'][1]}")
            for switch, scene in enumerate(SCENE_SWITCHES, 1):
                drive, select, clean_kind = SCENES[scene]
                pcs = (f"PC {presets['heavy'][0]} + {presets[clean_kind][0]} (ch2) + {presets['harmony'][0]} (ch3)"
                       if clean_kind else "no PC")
                print(f"  SW{switch:<2} -> {scene.upper():<9} {pcs:<32} CC {SCENE_DRIVE_CC}={drive} CC {SCENE_SELECT_CC}={select}")
        for switch, cc, name in toggles(bank):
            print(f"  SW{switch:<2} -> CC {cc} (127)  {name}")
        print()


def pick_port(ports, wanted):
    if wanted is not None:
        matches = [i for i, p in enumerate(ports) if wanted.lower() in p.lower()]
        if len(matches) != 1:
            sys.exit(f"--port {wanted!r} matched {len(matches)} of: {ports}")
        return matches[0]
    if len(ports) == 1:
        return 0
    print("Multiple MIDI ports — pick one with --port <name>:")
    for p in ports:
        print(f"  {p}")
    sys.exit(1)


def arg_port(args):
    if "--port" in args:
        return args[args.index("--port") + 1]
    return None


def send(args):
    import rtmidi
    legacy = "--legacy" in args
    data = verify(build()) if legacy else verify(universal(), universal=True)
    out = rtmidi.MidiOut()
    ports = out.get_ports()
    if not ports:
        sys.exit("No MIDI output ports. Is the USB MIDI interface plugged in?")
    index = pick_port(ports, arg_port(args))
    print(f"Sending {len(data)} bytes ({'the old per-layout config' if legacy else 'the universal address map'}) to: {ports[index]}")
    print("Put the FCB1010 in receive mode first:")
    print("  1. Hold DOWN ~2.5s while powering on (global config)")
    print("  2. TAP UP repeatedly (short presses - holding does nothing) until the")
    print("     green CONFIGURATION LED by the display lights; keep tapping past")
    print("     the MIDI FUNCTION page")
    print("  3. Tap footswitch 7 (SYSEX RCV) - its LED stays lit, waiting")
    input("Press Enter to send...")
    out.open_port(index)
    out.send_message(data)
    out.close_port()
    print("Sent. The footswitch 7 LED should have flashed during transfer, then")
    print("gone out.")
    print("")
    print("NOW HOLD DOWN ~2.5s — this SAVES the received settings and exits")
    print("config mode. Skip it and the upload is lost.")
    print("")
    print("If the LED never flashed, the data didn't arrive (port or cable).")
    print("Verify in normal mode with: uv run rig.py monitor" +
          (" (expect PC 0/1/2...)" if legacy else " (expect ch16 PC 0-4, CC 102-106 = bank)"))
    print("\nNext: calibrate the expression pedals (power off, hold switches 1+5")
    print("while powering on, follow the heel/toe prompts) — do this AFTER every upload.")


def monitor(args):
    import rtmidi
    inp = rtmidi.MidiIn()
    ports = inp.get_ports()
    if not ports:
        sys.exit("No MIDI input ports. Connect FCB1010 MIDI OUT -> interface MIDI IN.")
    index = pick_port(ports, arg_port(args))
    inp.open_port(index)
    print(f"Monitoring {ports[index]} — press pedals, Ctrl-C to stop.\n")

    def describe(msg):
        status, *rest = msg
        kind, channel = status & 0xF0, (status & 0x0F) + 1
        if kind == 0xC0:
            addr = decode(("pc", channel - 1, rest[0]))
            return f"ch{channel}  Program Change {rest[0]}" + (f"   = bank {addr[0]} SW{addr[1]}" if addr else "")
        if kind == 0xB0:
            addr = decode(("cc", channel - 1, rest[0], rest[1]))
            return f"ch{channel}  CC {rest[0]} = {rest[1]}" + (f"   = bank {addr[0]} SW{addr[1]}" if addr else "")
        return f"raw {[hex(b) for b in msg]}"

    inp.set_callback(lambda event, _: print(describe(event[0])))
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def pull(args):
    import rtmidi
    inp = rtmidi.MidiIn()
    ports = inp.get_ports()
    if not ports:
        sys.exit("No MIDI input ports. Connect FCB1010 MIDI OUT -> interface MIDI IN.")
    index = pick_port(ports, arg_port(args))
    inp.ignore_types(sysex=False)
    inp.open_port(index)
    received = []
    inp.set_callback(lambda event, _: received.append(event[0]))
    print(f"Listening on {ports[index]}.")
    print("On the FCB1010:")
    print("  1. Hold DOWN ~2.5s while powering on (global config)")
    print("  2. TAP UP repeatedly (short presses - holding does nothing) until the")
    print("     green CONFIGURATION LED by the display lights; keep tapping past")
    print("     the MIDI FUNCTION page")
    print("  3. Tap footswitch 6 (SYSEX SND) - the dump transmits immediately...")
    try:
        while not any(m and m[0] == 0xF0 for m in received):
            time.sleep(0.2)
    except KeyboardInterrupt:
        sys.exit("\nNothing received.")
    time.sleep(1)
    dump = next(m for m in received if m[0] == 0xF0)
    print(f"\nReceived {len(dump)} bytes (expected 2352).")
    device = fcb1010()
    if not device.parse_sysex(dump):
        sys.exit("Not a valid FCB1010 dump — transfer truncated? Try a different interface.")
    Path(__file__).parent.joinpath("device-backup.syx").write_bytes(bytes(dump))
    print("Saved to device-backup.syx\n")
    wrong = [(b, s, messages(device, b, s)) for b in range(10) for s in range(1, 11)
             if messages(device, b, s) != [address(b, s)]]
    if not wrong:
        return print("Device holds the universal address map: every layout change is software now.")
    print(f"Not the universal map ({len(wrong)} of 100 switches differ, e.g. bank {wrong[0][0]} "
          f"SW{wrong[0][1]} sends {wrong[0][2]}). Comparing with the old per-layout config:\n")
    expected = {(b, s): ("PC", pc, n) for b, s, pc, n in SONGS} | \
               {(b, s): ("CC", cc, n) for b in BANKS_IN_USE for s, cc, n in toggles(b)}
    mismatches = 0
    for bank in BANKS_IN_USE:
        for switch in range(1, 11):
            p = device.preset[preset_index(bank, switch)]
            actual = f"PC {p.pc1_program}" if p.pc1_enabled else \
                     f"CC {p.cc1_controller}={p.cc1_value}" if p.cc1_enabled else "silent"
            kind, num, name = expected.get((bank, switch), (None, None, "unused"))
            want = f"{kind} {num}" if kind else "silent"
            if kind == "PC":
                ok = p.pc1_enabled and p.pc1_program == num and not p.cc1_enabled
            elif kind == "CC":
                ok = p.cc1_enabled and p.cc1_controller == num and not p.pc1_enabled
            else:
                ok = not p.pc1_enabled and not p.cc1_enabled
            mark = "ok " if ok else "MISMATCH"
            if not ok:
                mismatches += 1
            print(f"  bank {bank} SW{switch:<2} device: {actual:<12} rig: {want:<8} {mark}  ({name})")
    print("\nDevice matches this rig." if mismatches == 0 else
          f"\n{mismatches} mismatches — device still has a different config; re-run send.")


def main():
    args = sys.argv[1:]
    command = args[0] if args else "show"
    if command == "show":
        show()
    elif command == "layout":  # + the whammy's dive per PC and the active guitar's EXP A job (D39)
        import guitars
        import whammy
        print(json.dumps({"layout": layout(), "whammy": whammy.ranges(),
                          "exp_a": guitars.exp_a(guitars.active())}))
    elif command == "syx" and "--universal" in args:
        rest = [a for a in args[1:] if a != "--universal"]
        out = Path(rest[0]) if rest else Path.home() / "Music/fcb-rig/fcb1010-universal.syx"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(bytes(verify(universal(), universal=True)))
        print(f"Wrote {out} (2352 bytes, universal address map, verified)")
    elif command == "syx":
        out = Path(args[1]) if len(args) > 1 else Path(__file__).parent / "rig.syx"
        out.write_bytes(bytes(verify(build())))
        print(f"Wrote {out} (2352 bytes, verified)")
    elif command == "send":
        send(args)
    elif command == "monitor":
        monitor(args)
    elif command == "pull":
        pull(args)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
