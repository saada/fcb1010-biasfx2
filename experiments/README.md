# Experiments log

Everything we measured while building the TONE3000 rig, written up as
question → hypothesis → method → result → conclusion. Raw data sits next to this file.

**Test bench:** ThinkPad X1 Yoga Gen 8 (i7-1365U, 12 threads, performance power
profile, on AC), Omarchy/Arch, PipeWire 1.6 with pipewire-jack, Focusrite Scarlett
2i2 3rd Gen (guitar on Input 2), FCB1010 over a USB-MIDI cable. TONE3000 v0.0.9
standalone, JACK, 48 kHz.

**Metrics** come from `pw-top` sampled once per second on the TONE3000 node:
- **B/Q** — busy time ÷ quantum period, i.e. the share of each audio cycle spent processing.
- **ERR** — xruns: cycles where the node missed its deadline. Each one is an audible click or dropout.

Program changes and CCs were injected with `aseqsend` into TONE3000's ALSA
sequencer port, so every run is repeatable without touching the pedal.

---

## L1 — Buffer size and oversampling (v1 single-rig presets)

*Data:* `latency-xruns.csv`, phase A (runs 1–9).

- **Question:** how small a buffer and how much oversampling can this laptop run cleanly?
- **Hypothesis:** at ~11% DSP load there's headroom for a 64-sample buffer and 4×/8× oversampling.
- **Method:** heaviest v1 preset (Slipknot: 3 A2-Full NAM blocks). Sweep oversampling (off/2×/4×/8×) at 128 samples, and buffer size (64/128) at off/2×. 15–60 s per run.
- **Result:**

| Buffer | OS | B/Q max | Xruns/min |
|---|---|---|---|
| 128 | 2× | 0.30 | **0** |
| 128 | 4× | 0.20 | 6 |
| 128 | 8× | 0.30 | 12 |
| 64 | 2× | 0.19 | 24 |
| 64 | off | 0.30 | 4 |

- **Conclusion:** *hypothesis rejected.* Xruns don't follow average load: 4× oversampling ran at *lower* average B/Q than 2× and still dropped out. What matters is bursty per-cycle work and scheduling jitter, not the mean. v1 ran at 128 / 2×.

## L2 — Why the researched v2 rigs started crackling

*Data:* `latency-xruns.csv`, phase B (runs 10–30).

The v2 presets added dual stereo rigs, generated echo IRs of 3–5 s and reverb IRs of 2–5 s. The user heard clipping and cutting. We changed one variable at a time:

| Variable changed (128 samples) | Xruns/min (PC 0 / 12 / 10) | Verdict |
|---|---|---|
| v2 presets, 2×, multi-core, nice 5 | 8 / 6–14 / 6 | regression |
| launched at nice 0 (systemd) | 14 / 32 / 32 | not the cause |
| multi-core **off** | 104 / 284 / 352 | multi-core is essential |
| oversampling off | 16 / 16 / 18 | helps a little |
| long IRs removed (diagnostic build) | 6 / 6 / 8 | IRs add load, not the root cause |
| output 0 dB, gate −60 dB, echo tails trimmed | 40 / 40 / 42 | no DSP effect (these fixed *audible* clipping and cutting) |

- **Conclusion:** at 128 samples the graph now misses deadlines even with light chains. B/Q max stays ≤ 0.66, so this is scheduling headroom rather than CPU. Two contributing factors: the session doesn't have the `realtime` group yet (log out/in), and another app was streaming 44.1 kHz audio into the 48 kHz graph, which has to be resampled.

## L3 — Buffer sweep for the v2 rigs

*Data:* `latency-xruns.csv`, phase C (runs 31–39).

| Buffer | OS | Xruns/min (worst preset) |
|---|---|---|
| 192 (4.0 ms) | off | 26 |
| **256 (5.3 ms)** | **off** | **0** (60 s on the two heaviest dual rigs) |
| 256 | 2× | 2 |

- **Conclusion:** **256 samples, oversampling off**, multi-core on: zero xruns, with 11–29% peak DSP load. 192 is worse than 256 even though it's smaller than 256 and bigger than 128. Non-power-of-two quanta don't line up with the USB transfer size.

## L4 — Output level and gate (audible clipping and cutting)

- **Observation:** the user reported "clipping / cutting" after setting output to +24 dB and the gate to −35 dB in every preset.
- **Analysis:** TONE3000 normalizes each capture to roughly −18 dB loudness, so +24 dB puts peaks well above 0 dBFS and the interface hard-clips. A −35 dB gate threshold closes on note decays and quiet passages.
- **Fix:** gate −60 dB (hiss only); output reset, then re-balanced in L5.

## L5 — Balancing the guitar against Spotify

*Data:* `levels.csv`.

- **Goal:** guitar level with the music, or slightly above, for playing along.
- **Method:** capture TONE3000's output and the Spotify stream at the same time (separate `pw-record` nodes linked by port id) while the user plays. Compare active RMS (400 ms windows) and peaks.
- **Result:** at 0 dB the guitar sat ~15 dB under the music (−30.6 vs −16.0 dBFS RMS). Putting all 15 dB on the guitar would leave < 2 dB of headroom, so it's split: **guitar +14 dB** (all presets) and **Spotify stream −3 dB**.
- **After:** guitar −18.3 dBFS RMS, peaks −7 dBFS; the music's loud passages sit around −19 dBFS. The guitar is about 1 dB on top with 7 dB of headroom.

## L6 — Gain staging from the top (the hidden −24 dB)

- **Symptom:** after L5 everything still felt quiet, and the monitors had to sit at 50%.
- **Audit, top down:**
  - *Hardware:* Scarlett Monitor knob at 50%.
  - *Linux:* the PipeWire Scarlett sink was at **40%**. That's a cubic scale, so 0.064 linear, i.e. **−24 dB** of software attenuation on *everything*, TONE3000 included.
  - *Interface:* Input 2 Inst ✓, Direct Monitor off ✓, but **Air on** (an analog presence boost before NAM).
  - *Apps:* Spotify's stream was still at −3 dB from L5. The Spotify backend hardcodes librespot's player config, so there's no loudness normalization to turn on.
- **Fix:** turn the knob fully down first (+24 dB is coming), then sink → 100%, Air off. Apps stay at 100%. The hardware knob is the only volume control. `tone3000.py configure` now enforces the Linux side.
- **Measurement** (`levels.csv`, step 3): guitar −16.3 dBFS RMS / −5.4 peak vs a YouTube video (normalized ~−14 LUFS) at −18.9 RMS / −14.3 loudest. With unity staging, TONE3000's +14 dB output already puts the guitar **~2.5 dB over the music with 5 dB of headroom**. The L5 "fix" had been compensating for the sink.

## L7 — Leveling 15 presets (and two measurement traps)

*Data:* `preset-loudness.csv`.

- **Symptom:** "Slipknot way louder than Nirvana." Toggling pedals also jumped the volume.
- **Trap 1: replaying a DI.** I recorded a 15 s reference DI from Input 2 and injected it into `TONE3000:in_1` with `pw-play`, recording each preset's output. All 15 presets measured **−12.7 LUFS ±0.1**, and a 41 dB swing of the output level moved the reading only 12 dB. *Conclusion:* injecting into the JACK input doesn't exercise the chain the way the live device input does, so the method was abandoned. Measure live instead.
- **Method (live):** the user plays one steady riff while a script steps PC 0–14, recording 5–10 s of TONE3000's output per preset. Metric: BS.1770 K-weighted, gated integrated loudness (LUFS), per preset and per output channel, plus sample peaks.
- **Result, untrimmed:** a **39 dB spread**, from Oasis +0.9 LUFS to Acoustic −38.6 LUFS. 10/15 presets peaked above 0 dBFS (up to +10 dBFS, clipping the DAC). Some dual rigs had 15–18 dB between sides (Slipknot, Tornado). Some captures have no loudness metadata, so TONE3000 can't normalize them.
- **Fix:** a per-chain `out_db` trim on the **last NAM block** of each chain, since only linear IRs follow it. Target −14 LUFS (≈ normalized music), lowered where a preset's crest factor would push peaks over −1 dBFS: cleans go to −15.5 to −19. Dual rigs: each side at target −3 dB, so the hard-panned sides sum to target.
- **Trap 2: random channel order.** The first trims made four dual rigs *worse*. The recorder's FL/FR ports came up in random id order, so left and right were swapped in some takes. Fixed by wiring by name (`TONE3000:out_1 → input_FL`), then re-measuring and correcting.
- **Result, trimmed:** distorted presets land within ±1 dB of −14 LUFS with balanced sides and peaks ≤ −2.5 dBFS. Cleans sit a few dB lower by design.

## B1 — BIAS FX 2 under Wine: latency never felt right

- **Observation:** BIAS FX 2 (Windows build under Wine 11 staging) *reported* ~10 ms in its own UI, but playing through it felt noticeably laggy.
- **What we tried:** PipeWire quantum 1024 → 128 via `PIPEWIRE_QUANTUM`; a WineASIO build (Wine 11 has no `wine64`, so it had to be registered by hand) at a fixed 128-sample buffer; BIAS's "Low" latency mode; realtime-privileges.
- **Result:** still not tight enough to play comfortably. The app's number only covers its own buffer, not Wine's audio layers (WASAPI/ASIO shim → PulseAudio/JACK bridge → PipeWire) stacked on top.
- **Conclusion:** the native Linux TONE3000 plugin at 256 samples feels better than BIAS FX under Wine at a nominal 128. We moved the rig to TONE3000.

---

## I1 — IRs that aren't 48 kHz load as silence

*Data:* `ir-loading.csv` (E1).

- **Observation:** the Lexicon 480L plate (44.1 kHz) logged `IR prepared: 1 ch, 0.00 s`.
- **Test:** resample it to 48 kHz and reload. It then logged `IR prepared: 3.13 s`.
- **Conclusion:** TONE3000 v0.0.9 silently drops IRs that aren't 48 kHz. The builder now resamples every IR to 48 kHz.

## I2 — IRs with an odd-length data chunk load as silence

*Data:* `ir-loading.csv` (E2).

- **Observation:** even after resampling, 9 of 53 IR instances across 5 presets still logged `0.00 s`.
- **Hypothesis:** RIFF word alignment. 24-bit mono with an odd frame count gives an odd-length `data` chunk, and the plugin's "repair missing pad byte" path isn't enough.
- **Test:** tabulate data-chunk parity for all 53 instances. All 9 failures were odd, and all 44 successes were even. That includes a catalog IR used as-is (6 KB Mesa 4x12 IR, 2271-byte data chunk).
- **Fix:** always write an even frame count, and re-encode any catalog IR with an odd chunk.
- **Result:** 15/15 presets, 53/53 IRs load, 0 silent.

## M1 — How TONE3000 handles MIDI toggles (disassembly)

- **Question:** the stock FCB1010 sends CC value 127 on *every* press. Will TONE3000 toggle, or just latch on?
- **Method:** disassembled `MidiMapper::applyEvent` in the TONE3000 binary.
- **Result:** for toggle targets, any value ≥ 64 flips the state and values ≤ 63 are ignored, so repeated 127s toggle. Continuous targets map `value / 127` straight onto the parameter.
- **Verified live:** CC 23 flipped the Slipknot TS808 block off, and the release (0) was ignored.

## M2 — One CC, two targets

- **Question:** can one footswitch toggle the echo on both sides of a dual rig (`block5Power` + `rightBlock3Power`)?
- **Method:** mapped CC 24 to two targets (gate + spread), sent one CC 24, and read back the saved state.
- **Result:** both flipped, and the app kept both mappings when it saved.
- **Conclusion:** SW10 drives the left and right echoes together.

## M3 — Program Change → preset order

- **Method:** sent PC 0–14 and read `Loaded preset:` from the log.
- **Result:** 15/15 correct. PC N = the Nth entry of `Presets/order.json`.

---

# The DAW rig (Qtractor)

Levelling presets by hand (L7) kept fighting the same thing: nothing sat after the
amp to catch peaks and even out loudness. So the rig moved into a DAW, with a real
compressor and limiter after TONE3000, real wah/octaver pedals, and recording.
`qtractor_rig.py` generates the whole session. Nothing is clicked.

**Bench:** same laptop and interface. Qtractor 1.6.4 on pipewire-jack at quantum 256 / 48 kHz,
running the TONE3000 **CLAP** plugin. Test input is the dry DI loop `di-ref.wav`, played
into the rig's insert with `pw-play`; the Scarlett is unplugged from the insert for the run.
Program changes and CCs go into Qtractor's `FCB` ALSA port with `aseqsend`. Output is
recorded from bus `Rig` and measured as BS.1770 integrated loudness. Unlike the old
DI replay into the standalone (L7), this goes through the same plugin instance as the
live guitar. PC switching was verified by reading `activePresetName` back from the
saved plugin state.

## D0 — Picking a DAW that a script can drive

- **Requirement:** light, Linux-native, no Wine, free, and fully scriptable, so the user never clicks.
- **Maolan 0.3.0 (AppImage):** it has an OSC API that covers tracks, plugins and routing, and the chain built fine over OSC. It was rejected because:
  - its GUI panicked twice in `f32::clamp` (min > max) when the window was small;
  - on JACK, `track add` always fails ("Engine needs to open audio device"), because it only checks the non-JACK driver. That's still the case in engine HEAD;
  - it has no OSC command to save a session;
  - MIDI learn can't target plugin parameters.
- **Qtractor 1.6.4:** sessions are plain XML, so the generator writes the entire rig:
  - buses and exact JACK connections;
  - a MIDI track holding the plugin chain;
  - per-plugin CC bindings;
  - the TONE3000 state blob (a qCompress'd T3KB).

  Transport and recording run over MMC. Save/quit is `SIGUSR1` then `SIGTERM`.
- **Two constraints found in Qtractor's source:**
  - Plugins only receive MIDI on MIDI tracks and buses. So the guitar comes in through an Audio Insert on a MIDI track.
  - Only CLAP gets raw Program Change; the VST3 path drops it.

## D1 — Does a compressor + limiter tame preset loudness?

*Data:* `daw-dynamics.csv` (pedal_state = as loaded).

- **Hypothesis:** LSP Compressor (−18 dB threshold, 3:1, 10/120 ms, +3 dB makeup) plus the x42 true-peak limiter at −1 dBTP shrink the loudness spread across presets and remove overs.
- **Method:** full 15-preset DI sweep, once with both plugins deactivated and once with both active. Otherwise the session is identical.
- **Result:**

| | Dynamics off | Dynamics on |
|---|---|---|
| Spread, all 15 presets | 9.2 dB (−18.0 … −8.8 LUFS) | 4.6 dB (−15.5 … −10.9) |
| Spread, 10 distorted presets | 3.0 dB | 1.5 dB |
| Worst peak | **+3.0 dBFS** (Acoustic, Petrucci Clean) | −1.0 dBFS |

- **Conclusion:** yes. Two presets were clipping the output outright; now nothing passes −1 dBFS, and the distorted presets sit within a 1.5 dB window. The cleans stay lower on purpose (Purple Rain −15.5).

## D2 — Pedal on/off jumps

*Data:* `daw-dynamics.csv` (pedal_state = drive toggled; SW9 / CC 23 sent after each PC).

| | Dynamics off | Dynamics on |
|---|---|---|
| Mean jump when drive is toggled | 1.47 dB | 1.13 dB |
| Largest jump | 5.9 dB (Acoustic) | 3.7 dB (Nirvana DS-1 off) |
| Worst peak with drive toggled | +3.9 dBFS | −1.0 dBFS |

- **Conclusion:** the compressor shaves the jumps. What's left is mostly musical: Purple Rain's solo drive (+3.3 dB) and dropping Nirvana's DS-1 (−3.7 dB).

## D3 — Load and xruns with every pedal on

- **Method:** wah and octaver switched on over CC 20/21 on top of Nirvana (PC 8), 12 s of DI, `pw-top` sampled 30×.
- **Result:** Qtractor used B/Q 0.19–0.30, about 1.0–1.6 ms of the 5.3 ms cycle. ERR stayed at 1 throughout; that one xrun predates the test (probably startup), and none were added.
- **Octaver check:** with the octaver on, the 40–120 Hz band rose +2.9 dB relative to 120–1000 Hz (−10.0 → −7.1 dB) at the same LUFS, so the octave-down voice is there.

## D4 — Recording by script

- **Method:** `qtractor_rig.py record` (MMC record + play), 6 s of DI, then `qtractor_rig.py stop`.
- **Result:** `rig-Rig_Print-1.wav` (stereo, processed, peak −1.0 dBFS) and `rig-DI-1.wav` (mono dry DI, peak −1.4 dBFS), both 320,512 frames and sample-aligned.
- **Controls:** SW6 → wah on, SW7 → octaver on, EXP A 32/127 → wah position 0.252. All read back from the saved session.

## D5 — What a Program Change costs mid-song

- **Question:** can scenes within a song (rhythm → solo → clean) just be separate presets?
- **Method:** the DI loop plays continuously; `aseqsend` fires a PC every 2 s. Bus `Rig` is recorded and the 10 ms RMS envelope around each switch is inspected. `pc_gap.py`, 4 switches per pair.
- **Result:**

| Switch | Time > 20 dB below the running level | Floor |
|---|---|---|
| Iron Maiden (dual rig) ↔ My Clean | 130–160 ms | digital silence (−140 dB) |
| Iron Maiden ↔ Slipknot | 60–170 ms | digital silence |
| Re-sending the PC already loaded | ≤ 10 ms | −37 … −48 dB, the DI's own dynamics |

- **Conclusion:** a PC mutes the plugin while it rebuilds the chain, for longer on heavier rigs. That's fine between songs, but mid-song it swallows the first chord. Re-sending the current PC doesn't reload, so scene switches can carry the song's PC harmlessly.

## D6 — Instant scenes: two TONE3000s and absolute CCs

- **Design:**
  - Qtractor runs a *heavy* TONE3000 (MIDI ch 1) and a *clean* one (ch 2).
  - A **Selector** Audio Insert sits at the top of the heavy chain. CC 81 activates it (latch at 64).
    - Bypassed, it passes the guitar on to the heavy chain.
    - Active, it sends the guitar to the clean rig's insert and mutes the heavy one.

    That is one parameter, so the choice is exclusive by construction.
  - CC 80 does two jobs:
    - the heavy TONE3000 reads it through its own MIDI map as `inputLevel` = value/127;
    - Qtractor switches a lead delay on above 63 (later the Solo block, D8).
  - Every FCB scene switch sends absolute values: both PCs plus CC 80 and CC 81. So a scene always lands in the same state, whatever came before.
- **Constraint found:** Qtractor allows one observer per (type, channel, CC). And a PC reaches controllers as a trigger with value 127 (key = program number), so a PC can only switch a parameter one way. Hence the Selector trick instead of binding CC 81 to two parameters.
- **Checks** (stand-ins: heavy = Iron Maiden, clean = My Clean):
  - Selector send with CC 81 = 0: −180 dBFS, so the clean rig hears nothing. With 127: −21.6 dBFS, the DI level.
  - CC 80 = 72 set heavy `inputLevel` to 0.567 and turned the lead delay on; the clean instance was untouched. Both read back from the saved session.
  - Scene walk rhythm → solo → clean → rhythm → crunch → clean: sound throughout. The minimum 10 ms level within 300 ms of each switch was −17 … −29 dB, against −16 … −19 dB for the same DI with no switch. No PC-style hole anywhere.

## D7 — Cost of the second instance

- `pw-top` during the scene walk: Qtractor B/Q 0.43–0.58 with both instances loaded (Iron Maiden dual rig + My Clean), against 0.19–0.30 with one. Zero xruns at quantum 256.
- The clean rig's input goes through a JACK self-connection (Selector send → Clean In). That should add one period (5.3 ms) on the clean and acoustic scenes only; this is expected from how JACK handles feedback connections, not measured.

# The Maiden banks

Seven research agents, one per album era (1982, 1983, 1984, 1986, 1988, 1992, 2000s), each
wrote a heavy, a clean and an acoustic preset from sourced gear and TONE3000 captures (rigs
15–35, with sources in each file). Everything below was measured on the DI loop through the DAW rig,
using the exact messages the FCB sends. *Data:* `maiden-levels.csv`.

## D8 — Two traps in scene switching

- **A Program Change wipes CC 80.**
  - Method: send the loaded preset's PC and CC 80 = 72 in one burst, then read the heavy `inputLevel` back from the saved session.
  - Result: 0.496, the preset's value. CC 80 on its own gives 0.567, and it also works when sent 100 ms after the PC.
  - Cause: TONE3000 re-applies a preset's parameters asynchronously after a PC, even for the preset already loaded.
  - Fix: SOLO and CRUNCH send only CCs. RHYTHM, CLEAN and ACOUSTIC send PCs, but at CC 80 = 63, which is exactly the preset's own drive, so the race can't change anything. `verify()` in rig.py, run by `rig.py syx` and `send`, enforces this.
- **Pushing a cranked amp's input barely raises the level.**
  - With dynamics bypassed, SOLO's input push (0.496 → 0.567, about +3.4 dB if the parameter spans ±24 dB like the block gains) gave only +0.4 … +1.1 LUFS.
  - Raising the Guitarix delay's GAIN from 0 to 120 moved the level by ≤ 0.2 dB, because it only scales the echoes.
  - Fix: the **Solo** block, an LSP Slap-back Delay with dry amount +2 dB and one 380 ms tap (feedback 0.3, 250 Hz – 4.5 kHz, −10 dB). It is switched on above CC 80 = 63 and is unity when bypassed.
  - Result: solo now sits +2.9 … +3.1 dB above rhythm before dynamics, and +1.4 … +2.1 dB after them.

## D9 — Leveling 21 presets and balancing the two guitarists

- **As delivered** (dynamics bypassed, where trims are linear):
  - Heavy rhythm ranged −9.1 … −13.7 LUFS.
  - Acoustic ranged from −15.5 up to **+10.9 LUFS with +25.9 dBFS peaks**.
  - Measured per side from the second pass onwards, the Murray | Smith sides differed by up to **13.1 dB** (83 Heavy: −9.3 / −22.4) and 11.3 dB (86 Heavy). With dynamics on, the limiter had hidden all of this.
- **Gain-staging audit:**
  - Two presets drove the Boss AC-3 capture far hotter than the validated Acoustic preset (PC 13) does: 92 Acoustic by +20 dB from a compressor, 86 Acoustic by +9 dB on the input. Both were set back to unity.
  - The trim script now skips partial-mix blocks, where a gain change only scales the wet part.
- **Trims:**
  - Each chain gets its trim on the last level-setting block before the echo and ambience, so the reverbs follow.
  - Each chain is shifted to the average of the two sides, balancing them.
  - Two linear passes toward heavy −14 and clean/acoustic −15.5 LUFS, dynamics bypassed.
- **Result:**

| | Before | After (no dynamics) | Final (with dynamics) |
|---|---|---|---|
| Heavy rhythm | −9.1 … −13.7 | −13.9 … −14.1 | −11.5 … −12.5 |
| Clean | −12.6 … −15.9 | −15.3 … −15.6 | −12.8 … −13.7 |
| Acoustic | −15.5 … +10.9 | −15.4 … −15.5 | −13.2 … −14.0 |
| L/R side mismatch, heavy | up to 13.1 dB | ≤ 0.1 dB | ≤ 0.1 dB |
| Solo over rhythm | +0.4 … +1.1 dB | +2.9 … +3.1 dB | +1.4 … +2.1 dB |
| Crunch under rhythm | | | 0.1 … 1.1 dB |

## D10 — Xruns: scenes vs. song changes

- **Method:** one continuous 3-minute DI stream, so no audio nodes are added or wired during the run. Count Qtractor's ERR from `pw-top`.
  - Phase A: 30 scene switches in 60 s, with PCs exactly as the FCB sends them.
  - Phase B: 10 bank changes in 60 s, each loading two presets.
- **Result:** A, 0 xruns. B, 1 xrun, so about 1 in 20 preset loads glitches, and only at a song change. The DSP median was 38 % of the cycle, with a peak of 87 %, reached during preset loads.
- **Correction (D11):** this run's loop was a headerless `.raw` file. `pw-play` can't read those, so the rig was processing silence. Re-measured with real audio, the two-instance rig at steady state gave B/Q 0.32 median and 0 xruns in 30 s. D11 has the scene and bank numbers for the final rig.
- **Side note:** an earlier sweep counted 9 xruns because its recorder and player joined the audio graph for every reading. Graph churn causes xruns too, so measure with persistent nodes.

## D11 — Twin-guitar harmony, and what it cost

The Maiden signature is two guitars a third apart. HARMONY (SW7 in the scene banks) adds the
second guitarist live: a diatonic third above whatever you play, in the song's key, through
his own amp.

- **Objective test:** a synthetic plucked melody runs up the scale an octave (E4 … E5 for E minor). The harmony voice is recorded on its own and pitch-tracked with YIN, 10 ms hops.
- **v1: Rubber Band +3.5 semitones, then x42 autotune snapping to the scale, all after the amp.** Right on 63.4 % of frames.
  - Isolated on a clean tone:
    - the autotune alone pulled every out-of-key note down onto G major;
    - Rubber Band alone shifted exactly +3.50;
    - together they gave 8/8 thirds, each within 0.02 semitones.
  - So the failure was pitch tracking on a distorted signal.
- **v2: harmonise the clean DI, then a third TONE3000** on its own track, loaded with the same era's rig. 8/8 notes, 100 % of frames, through the distorted Maiden 83 rig.
  - Cost, steady state with real audio: B/Q 0.53 median against 0.32 for two instances, and **80–85 xruns in 30 s**. Removing parts one at a time showed no single culprit; it was the sum:

| Parts running | Median | Max | Xruns / 30 s |
|---|---|---|---|
| heavy + clean (two instances) | 0.32 | 0.44 | 0 |
| + the input loop only | 0.33 | 0.50 | 0 |
| + Rubber Band and autotune only | 0.38 | 0.71 | 1 |
| + the third TONE3000 only | 0.45 | 0.68 | 0 |
| all of it | 0.52 | 0.70 | 85 |

- **v3: three autotune stages instead of Rubber Band.**
  - The autotune resolves a tie between two scale notes downward. So "shift +2 semitones, then snap" is always one scale step: a whole step that leaves the scale is pulled back to the half step.
  - Two steps plus a final snap make a diatonic third. The harmony TONE3000 loads a generated one-chain preset: the partner guitarist's amp and cab, without reverb IRs.
  - Result: **8/8 notes, 100 % of frames**. Steady state B/Q 0.48 median, 0.60 max, **0 xruns** in the first 30 s run.
- **Reverb tails:** with three instances, bank changes gave 71 xruns over 7 changes.
  - Without the long echo and reverb IRs: 0, and B/Q 0.40.
  - Capping every reverb tail at 2.0 s (`IR_TAIL_MAX_S`): **0 xruns over 7 bank changes**, 3 over 20 scene switches.
- **The real cause of the remaining randomness is scheduling.** Repeat steady runs gave 31, 4 and 12 xruns at a median of only 0.43–0.55, so the load itself isn't the limit.
  - No audio thread runs real-time: Qtractor's and PipeWire's data loops are `SCHED_OTHER`, `ulimit -r` = 0, and PipeWire logs "RTKit error: ServiceUnknown".
  - The user is in the `realtime` group (`realtime-privileges` is installed), but the group was added after this login, so no running process has it.
  - Fix: log out and back in, or install `rtkit`. Then re-measure.
- **Level:** the harmony voice is trimmed per era to 3 dB under the main pair, i.e. the same as one guitarist. Before trimming it measured −1.3 … −2.7 dB.

## D12 — Per-song settings from a helper

The FCB can send two CCs per switch, and both are taken. So `qtractor_rig.py helper`, a user
service started by `up`, watches the FCB. When a scene bank's heavy Program Change arrives, it
sends two values to Qtractor:
- the song's solo echo time, on CC 85, to the Solo block's `Delay 1 time`;
- its harmony scale, on CC 86 to 88, to the three autotune stages.

- **Settings** (the `song` block in rigs 15/18/…/33). The key and tempo of each era's signature harmony song were researched from Musicnotes official transcriptions and from note data extracted from Songsterr:

| Bank | Song | Scale | Solo echo |
|---|---|---|---|
| 03 | Hallowed Be Thy Name | E natural minor | 571 ms (105 BPM) |
| 04 | The Trooper | E natural minor | 375 ms (160) |
| 05 | Rime of the Ancient Mariner | E natural minor | 536 ms (112) |
| 06 | Wasted Years | E natural minor | 390 ms (154) |
| 07 | The Evil That Men Do | E natural minor | 375 ms (160) |
| 08 | Fear of the Dark | D Dorian | 750 ms (80, the intro melody) |
| 09 | Blood Brothers | E natural minor | 339 ms (177) |

- **Test:** a replayed FCB Program Change 30 set the Solo delay to 748 ms (one CC step is 7.9 ms) and all three autotune stages to scale 1 (C major, the note set of D Dorian). Both were read back from the saved session.

## D13 — A tuner on SW10, and muting in Qtractor

- **Tuner:** Chromatic (GTK4, Flathub `io.github.nate_xyz.Chromatic`).
  - On a CC 28 press the helper runs it with `PIPEWIRE_NODE` set to the guitar source. Its ALSA-on-PipeWire capture then hears only Input 2; by default it took Input 1. On the next press `flatpak kill` closes it; the sandboxed app outlives `flatpak run`.
  - A Hyprland rule makes it float, centred, 1100×760 and opaque. At the default tile (466×508) the gauge was clipped, and Omarchy's default opacity let the desktop show through.
  - Replay test, two presses: after the first, Tuner Mute = 1 and one window is open; after the second, Tuner Mute = 0 and no windows are left.
  - How it got there:
    - A hand-rolled Python tuner was dropped in favour of existing software.
    - x42 Tuna via `jalv` needed XWayland: x42 UIs embed as X11 and jalv's GtkPlug crashes under Wayland. Rejected: "ugly".
    - FMIT (Qt) had fixed layouts that tiling crushed; its note readout was cut off. Rejected.
    - TONE3000's own tuner is a click-only UI button (`setTunerEnabled` from its web UI, with no MIDI target), so no footswitch can reach it.
- **Muting while tuning:** four ways, tested with the DI loop, measuring bus `Rig`:

| Mute | Engaged | Released |
|---|---|---|
| Insert on bus `Rig`, toggle mode | −240 dBFS | **stays silent** |
| Insert at the head of the heavy track, toggle mode | −66.7 dBFS | **stays silent**, and the Guitar insert's input links are gone |
| `wpctl set-mute` on Qtractor's node | "does not support mute" (JACK node) | — |
| Insert at the head of the heavy track, latch mode (like the Selector), CC 29 = 127/0 from the helper | −42.5 dBFS within 0.5 s, reverb tails fading | −16.4 dBFS, input links intact |

- **Conclusion:** the helper turns each SW10 press into an absolute CC 29 value, and the mute copies the Selector exactly. It sits before the Selector and the harmony tap, so it silences all three rigs. Unplugging the guitar from the rig doesn't work either: Qtractor re-patches its saved insert connections within seconds.
- **Real-time audio:** `rtkit` gave PipeWire RR priority 20, but PipeWire's rtkit path also caps a real-time process at 200 ms of CPU. Qtractor, even with an empty session, was killed at 0.47 s every time.
  - Fix: `~/.config/pipewire/jack.conf` sets `rtkit.enabled` / `rtportal.enabled = false`. JACK clients then take real-time only from the `realtime` group's rlimits, with no cap, once that group is active in the login session.
  - TONE3000's multiCore stays on: steady xruns in 30 s were 56 with it off, 9 and 7 with it on.

## D14 — The tuner that listened to the mic, and the dropouts it caused

- **Symptom:** during a practice session the sound kept cutting up, and the tuner read the user's voice.
- **Measured:** Qtractor ERR went up about 250 in 12 s (6620 → 6870). Two Chromatic instances were running at about 96 % CPU combined, and both were recording from **Scarlett Input 1** (the mic), not Input 2 (the guitar).
- **Cause:**
  - Chromatic records through ALSA-on-PipeWire and takes the default source. `flatpak run --env=PIPEWIRE_NODE=…` didn't stick when the helper launched it.
  - A second instance had been left open by an earlier toggle.
- **Fix:**
  - The helper kills any running instance before opening one.
  - Once Chromatic's `ALSA plug-in [chromatic]:input_MONO` port appears, the helper replaces whatever is connected to it with the guitar source.
- **Result:** one window, fed only from Input 2, and closed cleanly by the second press. With the tuner closed, ERR went up by 1 in about 15 s at B/Q 0.43–0.58.
- **Still open:** Qtractor's audio thread runs `SCHED_OTHER` until the `realtime` group is active in the login session (see D13), which needs a re-login.

## D15 — TONE3000 v0.0.9 → v0.0.12: acoustic glitches and compatibility

- **Symptom:** acoustic presets hiccup, worse with delay on.
- **Cause:** Qtractor promises the CLAP a 2048-frame maximum block (`prepareToPlay … samplesPerBlock=2048`
  in TONE3000.log) while running 256-frame cycles. v0.0.9 prepared every IR convolver at that
  maximum, so each 256-frame callback ran a 2048-partition FFT per IR (upstream issue #146).
  v0.0.12 caps the convolver block at 256 (PR #223, `kIrConvolverMaxBlockSize`, ChainBlock.h).
- **Method:** DAW rig, dynamics bypassed, clean instance (PC ch 2, CC 81 = 127), continuous DI loop,
  Qtractor ERR from `pw-top -b` once a second; delay = CC 24 on ch 2 (slot 5 + R3).

| Preset | v0.0.9 delay on | v0.0.9 delay off | v0.0.12 delay on | v0.0.12 delay off |
|---|---|---|---|---|
| 13 Acoustic | 360/min | 64/min | 0 | 0 |
| 17 Maiden 82 Acoustic | 1401/min | 162/min | — | — |
| 20 Maiden 83 Acoustic | 0 | 0 | — | — |
| 23 Maiden 84 Acoustic | 62/min | 875/min | 5/min (1 in 12 s) | 0 |
| 26 Maiden 86 Acoustic | 4/min | 0 | — | — |
| 29 Maiden 88 Acoustic | 4/min | 80/min | — | — |
| 32 Maiden 92 Acoustic | 67/min | 381/min | — | — |
| 35 Maiden 2000s Acoustic | 2/min | 2611/min | 400/min right after the PC, **0** re-measured | 0 |

v0.0.9 runs were 30 s (B/Q up to 1.24), v0.0.12 runs 15 s. On v0.0.12 the only xruns left came in
the first seconds after a Program Change, while the new chain's convolvers were still loading; the
same preset settled read 0 with delay on and off. Generated echo IR lengths on these presets:
1.77–2.95 s (echo + reverb tail, `ir_lengths`), ambience 1.0–2.0 s.
- **Compatibility (v0.0.12):** all 43 presets loaded in PC order on the heavy instance (log
  `Loaded preset:` = expected name, 43/43, v0.0.9 sweep); the new builder's presets are identical
  to v0.0.9's in params and chains (only `id`, the `T3KH` header and the 0.0.11 gate/pitch params
  are added). Not yet re-run on v0.0.12: the full 43-preset level sweep and the CC 22/23/24
  audio toggle test.

## D16 — Palm mutes "too muffled": gate or compressor?

- **Symptom (owner):** "palm muting sounds too muffled like almost nothing gets through."
- **Gate:** cleared. An offline port of the v0.0.12 gate at the rig's settings (−60 dB threshold,
  hold 50 ms, release 100 ms, range 80 dB) passes 80 ms plucked bursts at −30, −40 and −50 dBFS peak
  with 0.0 dB change; only a −60 dBFS burst loses 4.9 dB of its pick. Simulation, not a rig run.
- **Compressor:** the bus compressor (−18 dB, 3:1, 10 ms attack, +3 dB makeup) sits on every heavy
  preset at the rig's +14 dB output, so it clamps each chug's pick transient. During the D15 runs
  (dynamics bypassed) the owner said the rig "sounds way better".
- **Change:** the compressor is bypassed by default; the −1 dBTP limiter stays. Not yet measured:
  a palm-mute level/transient A/B with the compressor on vs off on the rig.

## D17 — Bank 3 (Modern) levels, and does TONE3000 play A1 `.nam` files?

- **Question:** where do the five new Randall Satan presets (PC 13–17) sit against the −14 LUFS
  target, and can a local A1 `.nam` (the format of Ola Englund's 2023 free models) replace a
  catalog A2 model?
- **Hypothesis:** the full-rig capture runs hot like Djent's (−9.8 dB trim). TONE3000 is built on
  NAM A2, so A1 might not load.
- **Method:** bench, owner not playing. The DI loop (`pw-play`, persistent node) went into
  `Qtractor:Guitar/in_*` and each PC went into the FCB port with `aseqsend` (CC 80 = 63,
  CC 81 = 0 first). After 3 s to load, 5.2 s of `Qtractor:Rig/out_*` was recorded on a persistent
  `pw-record` node. Speakers and the live guitar input were unlinked during the run and relinked
  after. Measured with BS.1770 integrated loudness and sample peak (ffmpeg ebur128), per side
  too. Compressor bypassed (default since D16), limiter on. The A1 test was a temporary PC 18:
  PC 14 with its amp replaced by `"file"` = Jacovino's A1 Satan 50 Modern (model 81534).
- **Result** (`bank3-levels.csv`, four passes):

| PC | Preset | untrimmed | `out_db` | final LUFS | peak dBFS |
|---|---|---|---|---|---|
| 13 | Satan Full Rig | −6.0 | −12.5 | −14.1 | −3.3 |
| 14 | Satan 50 Modern | −15.0 | +1.0 | −14.1 | −4.4 |
| 15 | Satan 50 Low Tuned | −13.8 | −0.2 | −14.0 | −8.1 |
| 16 | Satan 50 Lead | −14.0 | 0 | −14.1 | −1.0 (limiter) |
| 17 | Satan Wall (L/R) | −13.4 (−15.3 / −17.9) | −1.7 / +0.9 | −13.5 (−16.3 / −16.7) | −1.0 (limiter) |

  - The full rig's trim isn't linear: −8 dB of `out_db` bought only 3.8 dB, because the limiter
    was holding its untrimmed −1 dBFS peaks. The second step was linear.
  - **A1:** TONE3000 0.0.12 loaded the A1 file (log: `Preparing NAM model … (407762 bytes)`,
    `NAM model reports -1 Hz; the chain runs at 48000 Hz regardless`, `Loaded preset: A1 Test`)
    and played it: −20.7 LUFS untrimmed, 5.7 dB under its A2 twin. Peak-to-loudness was 8.0 dB
    against the A2's 9.6 dB, so it was distorting rather than passing the DI through.
  - All five presets logged `Loaded preset:` with their own names and produced sound. Qtractor
    ran with B/Q 0.44 and 0 ERR in a closing `pw-top` sample.
- **Conclusion:** bank 3 sits at −14 ± 0.5 LUFS. A1 `.nam` files play, so a block's local
  `file` can take Ola's own free models once they're downloaded. Re-level with `out_db` after a
  swap, because an A1 file may carry no loudness metadata.
- **Not measured:** a live riff from the owner (L7: the DI bench can read differently), the CC 23
  and CC 26 toggles on these presets, and xruns over a long run. "Sounds best" among the
  @nillmtd models was not judged by ear: SW1 uses the author's "My EQ" model.

## D18 — Distinct cabs for bank 3, and Glenn Fricker's Stormblade A2 on SW5

- **Question:** (1) do local 96 kHz IRs load through a block's `"file"`? (2) Which of three free
  Lancaster Audio PLAP cab IRs (Cameron Webb Ubershall SM57, Warren Huart Marshall 4x12 V25,
  Ulrich Wild Albion 4x12 Audix D4) gives each Satan 50 preset its own voice, measured against the
  Res New Old Dude IR they all shared? (3) Does TONE3000 0.0.12 play the free Stormblade A2
  (`SlimmableContainer`, trainer 0.7.0) as a dual rig with its two UK V30 IRs?
- **Hypothesis:** Ubershall tightens Low Tuned, Marsh V25 smooths Lead's upper mids, and Albion
  suits Modern. Stormblade loads like any A2 file.
- **Method:** offline, each IR went through `build_block` and its embedded WAV was read back.
  Then the D17 bench, with one change: one persistent `pw-record` on `Qtractor:Rig/out_*` and one
  persistent `pw-play` of the DI repeated every 15 s, with each PC sent (CC 80 = 63, CC 81 = 0
  first) at a loop boundary and 4.0–14.5 s of each loop measured. Every preset hears the same
  10.5 s of DI. Measures: BS.1770 loudness and sample peak (ffmpeg ebur128), per side too; the
  energy share per band relative to 40 Hz–10 kHz; the spectral centroid; and a low-end tightness
  figure: the p90 − p10 spread of the 20 ms RMS envelope of the 60–150 Hz band (bigger = the low
  end stops between hits). Twelve temporary presets (PC 18–29: Modern, Low Tuned and Lead amps ×
  four cabs, otherwise identical) and a temporary single-chain Stormblade (PC 18) were removed
  after. Speakers and the live guitar input were unlinked during the runs. Compressor bypassed,
  limiter on.
- **Result** (`bank3-cabs.csv`, `bank3-levels.csv` passes 5–6):
  - **Local IR path:** no fix needed. `build_block` sends local files through the same
    `wav_loads_in_tone3000` gate as catalog files, so the 96 kHz files (odd 72003-byte data
    chunks) became 48 kHz mono 24-bit with even data chunks (36000 bytes). Band shares matched the
    96 kHz originals within 0.1 dB, and the sources hold only −42 dB above 24 kHz, so the linear
    resampler aliases nothing audible. TONE3000 logged `Preparing IR model: …` for each, and the
    presets measured −14 LUFS with cab-shaped spectra.
  - **A2 detection bug:** `local_tone` looked for `"SlimmableContainer"` in the file's first
    200 bytes. Trainer 0.7.0 writes `metadata` first (the key sits at byte 727 in Stormblade), so
    an A2 file was tagged A1. It now parses the JSON's `architecture`.
  - **Cabs** (band shares in dB; same amp, same DI; New Old Dude → chosen):

| Preset | Cab | 40–100 | 100–250 | 250–800 | 5–10 k | centroid | low spread |
|---|---|---|---|---|---|---|---|
| Modern | New Old Dude → **Marsh V25** | −13.4 → −18.3 | −6.6 → −9.2 | −6.8 → −5.3 | −15.2 → −12.4 | 1473 → 1755 Hz | 19.2 → 18.5 |
| Low Tuned | New Old Dude → **Ubershall** | −17.3 → −22.0 | −9.0 → −10.2 | −9.8 → −9.2 | −13.0 → −12.7 | 2456 → 2423 Hz | 18.9 → 19.3 |
| Lead | New Old Dude → **Albion** | −16.5 → −29.3 | −6.5 → −6.2 | −8.1 → −6.1 | −15.6 → −18.8 | 1828 → 1685 Hz | 19.7 → 20.9 |

  - The Marsh V25 was the *brightest* IR on every amp (+2.7 to +3.0 dB at 5–10 kHz against New Old
    Dude), so the "smoother upper mid" hypothesis for Lead is refuted. The Albion was the
    smoothest top (−3.1 to −3.2 dB at 5–10 kHz), the most midrange (+2 dB at 250–800 Hz) and the
    leanest bottom (−11.9 to −12.9 dB under 100 Hz). Its lean bottom suits a lead, not drop-tuned
    rhythm, where it also lowered the tightness figure (18.7). The Ubershall cut 4.7 dB of boom
    under 100 Hz while leaving the top within 0.3 dB, the closest to New Old Dude and the tightest
    on Low Tuned. The Albion was also the darkest on Modern (centroid 1303 Hz), so Modern took the
    Marsh: it cuts 4.9 dB under 100 Hz and 2.6 dB at 100–250 Hz, for a brighter, more aggressive
    rhythm, at a 0.7 dB lower tightness figure.
  - **Stormblade:** TONE3000 logged `Preparing NAM model: Stormblade A2 … (310620 bytes)` and
    `Loaded preset: Stormblade`. Against the dry DI it was distorted and cab-filtered:
    peak-to-loudness 10.5 dB against the DI's 18.1, and 2.5–5 kHz at −7.8 dB against −25.3. Dual
    against single SM57 chain: equal tightness (22.0 vs 22.2), more body (40–100 Hz −19.6 vs
    −23.2), and stereo width. Untrimmed it played −16.6 LUFS, with the SM57 side 3.4 dB under the
    MD 440 side (−21.6 / −18.2).
  - **Levels, final pass:**

| PC | Preset | `out_db` | LUFS | peak dBFS | L / R LUFS |
|---|---|---|---|---|---|
| 13 | Satan Full Rig (unchanged) | −12.5 | −14.3 | −1.0 | −17.3 / −17.3 |
| 14 | Satan 50 Modern (Marsh V25) | +2.4 | −14.2 | −5.2 | −17.2 / −17.2 |
| 15 | Satan 50 Low Tuned (Ubershall) | −0.9 | −14.0 | −3.8 | −17.0 / −17.0 |
| 16 | Satan 50 Lead (Albion) | 0 | −13.9 | −5.0 | −17.0 / −16.9 |
| 17 | Stormblade (57 L / 440 R) | +4.6 / +1.2 | −14.0 | −5.4 | −16.9 / −17.0 |

  - All five logged `Loaded preset:` with their own names. Closing `pw-top`: Qtractor B/Q
    0.43–0.45, and ERR held at 169 across the idle samples. That count accumulated over three
    launches' worth of PC loads and bench graph changes, not while playing.
- **Conclusion:** bank 3 now has five cab voices: the Full Rig's baked-in New Old Dude, Marsh V25
  (Modern), Ubershall (Low Tuned), Albion (Lead), and the Stormblade's own UK V30 pair. All sit at
  −14 ± 0.3 LUFS. Local 96 kHz IRs need no special handling. A2 files from newer trainers load
  once the architecture is read from the JSON.
- **Not measured / caveats:** nothing was judged by ear. The 10.5 s window read the unchanged
  New Old Dude Modern 1 dB quieter than D17's 5.2 s window (−15.1 vs −14.1), so these levels are
  internally consistent but not directly comparable with D17. Sample peaks moved by up to 4.6 dB
  between passes of the same preset (PC 15: −8.4 / −3.8). Lancaster's description of the Albion
  cab wasn't found online, so its identity comes from the file name only. The CC 23 and CC 26
  toggles on Stormblade (Fortin and CHUG into an unknown amp) were not measured.

## D19 — An offline simulator: the real TONE3000 engine, faster than real time

- **Question:** can presets be measured without the live rig, fast enough for a tune loop
  ("make the cleans fatter" in about 2 s, edit plus verify), and does it agree with the DI bench?
- **Hypothesis:** the native TONE3000 VST3, hosted offline by Spotify's pedalboard and handed the
  same state blob `qtractor_rig.py` gives the live instance, renders the same audio as the rig.
- **Method:** `rigsim.py` builds each preset in memory (`tone3000.build_preset`, so tone.csv
  applies), loads it into a fresh TONE3000 per process (sandbox HOME; ~/.config/TONE3000 only
  read), waits until the plugin's log shows every queued model prepared and its load mute lifts,
  renders the bench DI (`di-ref.wav`) on both inputs at a 256-sample block, applies a -1 dBFS
  lookahead limiter, and measures BS.1770 loudness and bands. `rigsim_validate.py` rebuilt every
  bank-3 sound the bench measured (D17 passes 1-4, D18 passes 5-6, the 12 cab candidates and both
  Stormblade variants) from git at 71e630c / fb43aed and compared (`sim-validation.csv`).
  Owner's Qtractor rig was running throughout; renders ran at nice 19, no audio device.
- **Result:**

| Set | n | Δ LUFS sim − live: mean | sd | range |
|---|---|---|---|---|
| D18 levels (passes 5-6), same 4.0-14.5 s window | 10 | +0.01 | 0.08 | -0.1 … +0.2 |
| D18 cab candidates + Stormblade, same window | 14 | +0.02 | 0.05 | -0.0 … +0.2 |
| D17 levels (passes 1-4), 5.2 s window at an unrecorded loop phase | 20 | -0.16 | 0.60 | -1.1 … +0.8 |

  - D18 rows match to the tenth in loudness. Sample peak matches in 17 of 24; live peaks of the
    same preset moved by up to 4.6 dB between passes (D18). Band shares match within 0.1 dB and
    the centroid within 13 Hz for PC 18-24 and Stormblade single.
  - PC 25-29 (Low Tuned/Albion and the four Lead cabs) match in loudness but read 135-270 Hz
    darker than the bench. Re-measuring the simulated audio with the window shifted reproduces
    the bench at +0.7 s (PC 25) and +1.0 to +1.2 s (PC 26-29), loudness within 0.1 dB. So the
    bench's window drifted about 1 s late over the second half of that 12-preset run. A
    distorted amp's loudness barely depends on which bar of the riff is measured, its spectrum
    does. The cab conclusions compare cabs on the same amp, which were measured in the same
    run, so they stand. The absolute Lead centroids (1828 → 1685 Hz) are about 250 Hz high.
  - D17's scatter is per preset and constant across passes (Modern -1.0 to -1.1 every pass, Lead
    -0.5, Low Tuned +0.2): the unknown window, as D18 already noted for Modern. The sim tracks the
    trims: Modern +1 dB of out_db = +1.0 dB live and simulated. The only within-preset miss is
    the untrimmed Full Rig (pass 1, limiter holding peaks): +0.8 dB, as the stand-in limiter is
    gentler than x42's true-peak one.
  - **Speed** (i7-1365U, rig live, nice 19): whole rig (19 presets) on the full 15 s DI in
    11.1-11.6 s wall (16-26 s under other load); on the 2.5 s clip, 3.9 s. Five presets on the
    clip, nothing cached: 1.3-1.5 s end to end with `uv run`; an `@clean` A/B (3 presets,
    before and after, 6 renders): 1.6 s cold, 0.3 s cached. Per preset: plugin load 0.09 s,
    state 0.32 s, models land 0.05-0.15 s, render 0.25-0.6 s.
  - **Clip vs exact:** the 2.5 s clip reads +0.2 ± 0.6 dB LUFS and bands within about ±1 dB of
    the 10.5 s window across all 19 presets, a per-preset offset. Deltas track: an `@clean`
    eq_100 +3 / eq_250 +2 what-if moved LUFS +1.2/+1.0/+0.3 (clip) vs +1.0/+1.0/+0.1 (exact) and
    2-5 kHz -1.4/-1.1/-0.4 vs -1.1/-1.1/-0.2.
- **Pitfalls found:** (1) the plugin lifts its load mute after 2 s with no model landing, so on a
  busy machine output can start with blocks still dry; output alone isn't proof that a preset
  loaded, and the sim reads each process's TONE3000.log. (2) Stereo rigs with spread/align
  wobble give a different mono-sum spectrum on every run (±0.6 dB, ±40 Hz), so bands are
  measured on L+R power.
- **Conclusion:** the offline engine is the rig, to 0.1 dB. Tune with `rigsim.py` and confirm
  on the bench only what the sim can't do.
- **Not simulated:** wah, octaver, Solo slap-delay and harmony tracks, the bypassed compressor,
  true-peak limiting, Program Change gaps, and CC moves after load. The older banks (0-2) were
  levelled live with a riff and the compressor on, so their sim levels (e.g. Hysteria -6.6 LUFS)
  are not comparable with those notes yet. That needs a bench pass.

## D20 — Bank 2 (80s Clean) levels, and a real chorus in the DAW

*Data:* `80s-clean-levels.csv` (rigsim `--exact`, after the trims).

- **Question:** what `out_db` puts the five new cleans (PC 18-22) at the rig's clean level, and
  can the rig get a real chorus, which TONE3000 can't do?
- **Hypothesis:** every capture carries loudness metadata (-10.9 to -24.8), so TONE3000
  normalizes them and the trims should be small. The DI captures into a cab IR would sit lower.
- **Method:** `uv run rigsim.py @80s-clean --exact --before none` (D19's DI bench, offline),
  untrimmed, then with tone.csv `out_db` trims, aiming at -16 LUFS: the cleans sit 2 dB under the
  -14 heavies, so the crest (19 dB) keeps pick peaks near the -1 dBFS limiter.
- **Result, untrimmed:** a 19 dB spread. Is This Love -23.2, Rule the World -25.8, This Charming
  Man -27.0 LUFS (all DI + cab IR), Every Breath -14.8 (JC-120 amp+cab capture), Hysteria Clean
  -7.9 (the Rockman's cab-simulated output, limited at -1 dBFS). Normalization doesn't cover the
  cab IR's loss.
- **Trims:** +7.2, +9.8, -1, -11.3, +11 dB. Hysteria needed -11.3, not -8, because the limiter
  had been hiding 3 dB.
- **Result, trimmed:** -15.7 to -16.2 LUFS, peaks -1.0 to -1.9 dBFS.
- **Chorus:** LSP Chorus Stereo (installed; Guitarix's `gx_chorus_stereo` is the alternative),
  after the heavy TONE3000, bypassed, toggled by CC 31 (SW7 in the 80s banks), with each preset's
  rate/depth/mix as CC 89-91 (`qtractor_rig.chorus_ccs`).
- **Not measured:** the chorus. Qtractor was running the owner's session, so there was no live
  `build` or smoke test, and rigsim has no DAW plugins. The CC-to-port mapping is assumed linear
  (`logarithmic=0` in the session, as for the Solo time). The rate port is marked logarithmic in
  its TTL, so check it on the first live run. Until whatever reads the FCB sends `chorus_ccs`,
  the session default plays: 0.6 Hz, 4 ms, 50 %.

## D21 — A universal flash and a software router: what the extra hop costs

- **Question:** if the FCB1010 only sends fixed addresses (channel 16) and a Python ALSA client
  (`fcb_router.py`) maps them to the layout, how much latency does the hop add?
- **Hypothesis:** well under 1 ms; Python dispatch is tens of µs, kernel sequencer hops are cheap.
- **Method:** `uv run fcb_router.py bench 2000` on test ports (no FCB, no Qtractor). A bench
  client sends each mapped address (50 switches, round robin) from its own port and stamps it,
  and receives the router's output on another of its ports (same process, same monotonic clock).
  Baseline: the same send with a direct link (bench out → bench in), no router. Laptop busy
  (Steam, desktop); router unprivileged, no RT priority. Raw data: router-latency.csv.
- **Result (µs):** direct link median 66, p99 254, max 554. Via the router, first message:
  median 114, p99 385, max 575; whole burst (up to 8 messages): median 153, p99 433, max 661.
  Added by the router: about 0.05 ms median, under 0.2 ms at p99. Earlier runs on the same
  machine gave a 0.05–0.09 ms median and a rare max of 0.8–1.3 ms (scheduler wake-up).
- **Conclusion:** the router is free in practice. It also shortens the wire: the FCB now sends
  one 2–3 byte message per press instead of a burst of up to 12 bytes over 31.25 kbaud DIN
  (320 µs per byte), so a scene switch's last message reaches the rig about 3 ms sooner
  (computed, not measured on the pedal).
- **Not measured:** the FCB's own DIN/USB path (it is not changed by the router), and RT priority.
- **Live smoke (same day, rig up through `qtractor_rig.py up`, router in the helper unit):**
  the wiring came up as USB Midi → FCB Router → Qtractor:FCB, with no direct link. Addresses
  injected with `aseqsend` into the router loaded the right presets (TONE3000 log: Van Halen I
  Brown, Rule the World, Satan Full Rig, then Maiden Clean/Heavy/Harmony), and the helper sent
  the Maiden song CCs. Bank 1 SW7 (CC 103 = 1) switched the Chorus on. The saved session showed
  Rate 0.6396 Hz, Depth 4.017 ms and Mix 50.39 % after the song's CC 89/90/91. So Qtractor maps
  CC 89 linearly (logarithmic=0), and `chorus_ccs` is right. Touching rig.py reloaded the layout
  within a second. A separate probe process timed 300 round trips through the live router,
  probe → router → probe (bank 0 SW2, two CCs): first message median 0.28 ms, p99 0.60 ms,
  max 0.64 ms; whole burst max 0.67 ms. That is two sequencer hops plus the probe, under audio load.

## D22 — EXP B: from a preset param to a DAW volume stage with a taper

- **Question:** the owner reported three things: toe is "super loud", a sound change resets the
  volume, and the default is too quiet next to what the pedal can reach. Why, and what fixes all three?
- **Hypothesis:** EXP B sent CC 7 straight into TONE3000's `outputLevel` (±24 dB span), so
  toe = +24 dB, 12 dB over the presets' own +12 dB and deep into the limiter. Every Program
  Change re-applies the preset's params (D8), outputLevel included, which resets the pedal. A
  gain stage in the DAW that no preset owns, with a taper and a toe only a little above the
  default, fixes all three.
- **Method:** CC 7 leaves TONE3000's MIDI map. A new "Volume" stage sits on Qtractor's Rig bus
  right before the x42 dpl limiter, so it covers heavy, clean and harmony and the limiter still
  guards it. dpl's own Input Gain only reaches −10 dB, so the stage is an LSP Slap-back Delay,
  dry only (proven here as the Solo block): "Dry amount" (0–10, linear) bound to CC 7 (hook,
  `logarithmic=0`, which D21 measured as linear), and a fixed "Output gain" of 0.25, so CC 127 =
  +8 dB, CC 1 ≈ −34 dB and CC 0 = silence. The router maps EXP B's raw 0–127 onto the CC that
  gives a dB-linear (audio) taper: −40 dB just off the heel, `VOLUME_NOMINAL_DB` = +3 dB at 78 %
  of the travel, `VOLUME_TOE_DB` = +6 dB at the toe (constants at the top of `fcb_router.py`;
  `uv run fcb_router.py volume` prints the curve). The session starts the stage at CC 72
  (+3.0 dB). Headroom: `uv run rigsim.py all --exact --before none --volume`, which now also keeps
  the pre-limiter render and runs the limiter at 0, +3 and +6 dB of stage gain.
  Raw data: volume-taper.csv, volume-headroom.csv.
- **Result, the curve (dB over the presets' own level):**

  | pedal | 0 % | 10 % | 20 % | 30 % | 40 % | 50 % | 60 % | 70 % | 75 % | 80 % | 90 % | 100 % |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | CC 7 | 0 | 1 | 2 | 3 | 6 | 12 | 23 | 43 | 59 | 74 | 86 | 101 |
  | dB | silent | −34.1 | −28.1 | −24.6 | −18.6 | −12.5 | −6.9 | −1.4 | +1.3 | +3.3 | +4.6 | +6.0 |

  Steps are 0.1–0.2 dB around nominal; the bottom fifth of the travel only has CC 1–2 to work
  with (≈ −34 / −28 dB), which a linear 0–10 port can't refine.
- **Result, headroom (sim, 24 presets, % of time the limiter holds > 0.5 dB / its deepest dB):**
  - Pre-limiter peaks at 0 dB: heavy presets −3.7 to −8.4 dBFS (Satan Full Rig −0.3); the cleans
    and 80s/Variety presets −2.6 to +4.1 dBFS; Def Leppard Hysteria +11.0 (it is −6.6 LUFS, 8 dB
    over the target).
  - At +3 (nominal): 15 presets limit < 1 % of the time (Maiden Heavy, Acoustic and Harmony, both Van Halens,
    Pyromania, Nirvana, Djent, the four Satans, Stormblade, Is This Love, Hysteria Clean);
    4 limit 3–6 % (Maiden Clean 5.0, Every Breath 6.4, Rule the World 3.8, Charming Man 3.0);
    4 limit 10–38 % (U2 Streets 38.4, Radiohead 35.0, Comfortably Numb 10.8, Purple Rain 10.3);
    Hysteria 98 %.
  - At +6 (toe): heavy presets 0–6 % (Nirvana 5.8), cleans 9–28 %, U2 Streets 85 %, Radiohead 63 %,
    Comfortably Numb 66 %. Old toe (+12 dB over default) was 6 dB beyond this.
- **Conclusion:** the pedal no longer resets on a preset change (CC 7 reaches only the DAW, and no
  switch burst carries CC 7: router tests), toe is +6 dB instead of +24, and the default is 3 dB
  louder. +3 is the right nominal for the heavy banks. The presets that over-limit at +3 already
  limit at 0 dB: their trims are too hot for their crest factor (17–19 dB), so the fix is per
  preset in tone.csv (Hysteria about −10 dB, U2 Streets and Radiohead −4 to −5, Comfortably Numb
  and Purple Rain −2 to −3), not a lower global nominal: even at 0 dB, Radiohead limits 10 % and
  Hysteria 98 %.
- **Not measured:** live. The owner's rig was running, so the stage hasn't been heard or
  metered in Qtractor; the sim's limiter is a sample-peak stand-in for dpl's true peak. The
  LSP stage's response to a fast sweep (zipper) is unmeasured. The FCB's EXP B may not reach
  raw 0 or 127; if heel isn't silent or toe isn't +6 dB, recalibrate it (README).

- **Revised the same day.** The owner asked "how do i quickly reset the pedal to 0db? and why is
  max at +6db?", then "whatever we should set for youtube play along". Full toe is now exactly
  0 dB (the stage's CC 127 = unity) and the rig starts there; heel is silent; the curve is
  dB-linear from -40 dB just off the heel to 0 dB at the toe. Like a real volume pedal it only
  turns down, so rocking it fully forward resets it. 0 dB is the presets' own level, which every
  preset is levelled to offline (rigsim --exact): -14 LUFS heavies, -15 cleans, matching YouTube's
  -14 LUFS normalization, so a YouTube backing track and the rig play balanced and the monitor
  knob sets both. The +3 dB baseline and the +6 dB toe are gone.

## D23 — "Palm-muted B is wildly louder": rig or room?

*Data:* `palm-boom.csv` (one row per note event: preset, variant, DI, loudness, peak, bands,
limiter), made by `palm_boom.py`.

- **Symptom (owner):** "the sound seems wildly louder when i play specific palm muted notes vs
  the rest of the sound … seems like the B note … im on maiden switch 1" (bank 0 RHYTHM =
  Maiden Heavy: JMP-1 → 1960BV V30 IR left, JCM2000 DSL → 1960A G12T-75 IR right).
- **Question:** which presets put out a louder palm mute on which pitches, and is it the amp
  capture, the cab IR or the bus? The owner's guitar turns out to be B-tuned on its low string
  (the recording runs B1 C#2 D#2 E2 F#2 G#2 A2 B2 C#3 on one string), so "the B" is B1
  (61.7 Hz) or B2 (123.5 Hz).
- **Hypothesis:** a cab IR's low resonance (the 4x12 bump at 120-180 Hz) lifts the B2
  fundamental, and the D16 bypass of the bus compressor left nothing to even it out.
- **Method:** all offline, in rigsim's engine (D19), rendered pre-limiter, with the −1 dBFS
  limiter applied per event to read its gain reduction. Two DIs:
  1. `~/Music/fcb-rig/di-palm-b.wav`, the owner's own recording of the problem (30 s, Scarlett
     Input 2, peak −3.2 dBFS; not committed). `palm_boom.py detect` finds 76 onsets with a pitch
     each (harmonic sum, within ±25 cents of a semitone on all real notes) and splits palm vs
     ringing by decay. Ghost notes under −25 dBFS input are left out of the summary.
  2. A synthetic sweep (`palm_boom.py di`): every semitone B1-B3 as a damped palm-mute burst
     (70-100 ms decay, pick click) at −6 dBFS peak, the bench DI's typical attack, then ringing
     notes and power chords at the same peak. Equal input per note, so it isolates the pitch.
  Per note: momentary loudness (BS.1770, 400 ms from the onset, L+R and per side), peak,
  60-200 Hz and fundamental-band energy, limiter GR. Attribution: the same render with both cab
  IRs disabled (`--variant no-cab`), and each cab IR's magnitude response (`palm_boom.py ir`).
  Presets: every heavy, crunch, lead and bank 4 Modern one (14).
- **Result, Maiden Heavy on the owner's DI (dB over the median palm note; n = events):**

  | note | n | input peak | out LUFS (400 ms) | over median | L (Murray) | R (Smith) | limiter GR |
  |---|---|---|---|---|---|---|---|
  | B1 61.7 Hz | 15 | −9.6 | −8.3 | −0.3 | −0.2 | +0.3 | 1.5 |
  | C#2 | 7 | −6.1 | −6.7 | +1.4 | +1.7 | +0.5 | 1.9 |
  | D#2 | 6 | −8.0 | −7.8 | +0.3 | +0.4 | +0.2 | 1.5 |
  | E2 | 7 | −11.6 | −9.5 | −1.4 | −1.7 | −0.4 | 0.8 |
  | F#2 | 6 | −12.4 | −10.2 | −2.1 | −2.3 | −1.0 | 0.0 |
  | G#2 | 5 | −10.8 | −7.4 | +0.7 | +0.2 | +2.2 | 2.1 |
  | A2 | 6 | −14.2 | −10.0 | −1.9 | −2.1 | −0.8 | 0.6 |
  | B2 123.5 Hz | 9 | −13.3 | −7.0 | +1.0 | +1.2 | +0.4 | 0.7 |
  | C#3 | 6 | −14.1 | −7.0 | +1.1 | +1.5 | −0.2 | 1.2 |

  Every note lands within −2.1 … +1.4 dB of the median; the B notes sit at −0.3 and +1.0, and
  unweighted RMS agrees (−0.2, +1.2). The limiter never holds more than 2.1 dB, and not on a B.
  Palm mutes are not louder than ringing notes here either (median palm −8.1 LUFS, ringing B1
  −8.8). On the synthetic sweep (equal input), Maiden's largest neighbour-relative bump is E3
  +1.5 dB; B1 and B2 are not outliers. The V30 IR (left) does carry the classic 4x12 bump,
  +10.3 dB at 123 Hz and +11.6 dB at its 149 Hz peak against 500-1500 Hz, so B2's fundamental
  comes out 12 dB stronger than E2's (fundamental band 33.2 vs 21.1 dB), but G#2, A2 and C#3
  get the same lift, so no note stands alone. With both cabs removed the span stays −2.6 … +1.7.
- **Result, other presets, owner's DI (notes > +2 dB over their median):**

  | preset | worst notes (dB over median) | cause | attribution (no-cab render) |
  |---|---|---|---|
  | Van Halen 1984 | B2 +5.4 (R +6.1), B1 +2.8 | ~120 Hz | amp capture: B2 still +4.5 with no cab |
  | Satan 50 Lead | B2 +4.0, C#2 +2.3 | 104-123 Hz edge of the Albion IR (−2.3 dB at 98 Hz → +11.7 at 123) | cab IR: B2 +0.3 with no cab |
  | Comfortably Numb | B1 +3.2, B2 +2.4 | ~62/123 Hz | amp (a full-rig capture, no IR) |
  | Radiohead | G#2 +4.9 (R +7.6), C#2 +3.7, B1 +3.0 | ~104 Hz, right chain | not split |
  | Stormblade | G#2 +4.7 | ~104 Hz | not split |
  | Satan 50 Modern / Low Tuned | G#2 +3.6 / C#2 +3.1 | 70-104 Hz | not split |

  Input levels vary per note in a real take (C#2 picked 7 dB harder than B2), so the synthetic
  sweep is the equal-input check: it agrees on Van Halen 1984 B2 (+3.3 dB over its neighbours)
  and Comfortably Numb B2 (+2.7). The synthetic sweep also shows Satan Full Rig and Satan 50
  Lead palm mutes 6.2-6.6 dB louder than ringing chords at the same peak (Maiden: 1.3 dB).
- **A narrow cut is possible, but needs a new column.** No tone.csv band fits a single
  semitone: eq_100 is a Q 0.71 shelf that cuts B1 and E2 harder than B2, and the eq_250 bell
  (Q 1) moves 123 Hz by about a quarter of its gain. A what-if that moved the end block's 250 Hz
  bell to 123.5 Hz at Q 4, −5 dB (`--variant notch:123.5:4:-5`) showed TONE3000 honours a
  band's freqHz and q: B2's fundamental band fell 5 dB and B2 went from +5.4 to +2.4 dB
  (Van Halen 1984) and +4.0 to +1.2 dB (Satan 50 Lead), with E2 within 0.9 dB. Band types are
  positional, though: the same move on band 0 (the low shelf) made a resonant shelf that cut
  G#2/A2 by 5-6 dB and lifted C#2 4 dB. So a notch belongs on the bell, as its own
  `notch_hz`/`notch_q`/`notch_db` columns rather than a reused eq_250.
- **Conclusion:** the rig does not make palm-muted B louder on Maiden Heavy. On the owner's
  own take, through the real engine, B1 and B2 sit within 1 dB of the other notes on both
  chains. So the jump the owner hears is downstream of the rig: the speakers or the room. A
  room dimension of about 2.8 m (a typical ceiling height) has axial modes at 61.7 and
  123.4 Hz, which are exactly B1 and B2. Neither the PC nor PipeWire adds any EQ between the
  rig and the Scarlett's outputs. No preset changed. The owner tests it in
  `~/Music/fcb-rig/d23/`:
  `maiden-heavy-render-of-di-palm-b.wav` (their own take through Maiden Heavy, limiter on) on
  headphones vs the speakers, and `sine-bursts-A1-to-D3.wav` (equal-level sine bursts, one per
  semitone 55-147 Hz; the 3rd and 15th are B1 and B2). A burst that jumps out on the speakers
  but not on headphones is the room or the speakers. The remedy then goes on the monitor path
  (speaker placement, or a notch on the master output), not in the presets. Van Halen 1984 and
  Satan 50 Lead do have a real B2 bump in the rig, which a notch column would fix (numbers above).
- **Not measured:** the room and speakers (that needs a mic at the playing position).
  Not done live: the owner was playing. The synthetic palm mute is a model (additive partials).
  Its absolute spread across the sweep (low notes quieter at equal peak) is a property of the
  model, so only neighbour-relative bumps and the owner's DI are read as outliers.

## D24 — Maiden Clean → Hallowed Be Thy Name, Maiden Acoustic → Dance of Death / Dream of Mirrors

*Data:* `maiden-clean-acoustic.csv` (every candidate chain, rigsim engine, bench DI, 4.0-14.5 s).

- **Symptom (owner):** "The Iron Maiden clean doesn't sound quite like Hallowed Be Thy Name
  intro"; "the acoustic doesn't sound quite like Dance of Death or Dream of Mirrors". Crackles
  heard on the acoustic, suspected long reverb IRs.
- **Question:** what do the two bank-0 presets measure like against the records' documented
  rigs, and which catalog chains get closer?
- **Hypothesis:** the clean is the wrong era (2000s JMP-1/JCM2000 on V30s, 3.5 s halls) and
  too bassy for a 1982 Marshall turned down; the acoustic is a muffled electric, not a steel string.
- **Method:** offline only (the owner was playing). Candidate presets rendered in rigsim's
  engine (`simulate()` on in-memory JSONs with the `*` row), bands as energy shares of
  40 Hz-10 kHz. The raw DI was measured as a reference (centroid 720 Hz, 2-5 kHz −20 dB).
  Reverb IRs measured by energy-decay curve (−60 dB): EMT140-style plate 3.75 s, 480L Large
  Wood Room 1.38 s, 480L Small Wood Room 0.77 s, Sunset Sound Studio 3 room 0.54 s.
- **Result:** the old acoustic was *darker than the dry DI* (2-5 kHz −27.2 dB, centroid 686 Hz):
  the AC-3 capture alone takes 2-5 kHz to −34 dB and the 36381 body IRs add boom (low<250 up
  to −0.1 dB). A piezo→condenser NAM fed with a piezo pre-EQ, into Taylor 816 M251 IRs with a
  low cut and top lift, measures 2-5 kHz −8.9 dB, centroid 1177 Hz, crest 14.7 dB with the
  Diamond compressor in front (18.1 dB and limiter hits without it). The old clean had
  low<250 at −2.4 dB (boom); two 1982-style Marshalls (JMP 1987 vol 2, JMP 2203 gain 1) on
  G12-65s measure −7.1 dB, centroid 895 Hz. `rigsim.py "Maiden Clean" "Maiden Acoustic"
  --exact` vs HEAD: Clean −14.9→−15.1 LUFS, peak −1.0→−4.3, low −2.4→−7.1, 2-5k −12.7→−8.5,
  centroid 531→895; Acoustic −15.0→−15.0 LUFS, peak −1.6→−4.0, 250-800 −4.6→−12.9,
  2-5k −27.2→−8.9, centroid 686→1177. Longest IR tail: clean 2.9 s→1.6 s, acoustic 2.0 s→1.0 s.
- **Conclusion:** both presets rebuilt (rigs/01, rigs/02 notes carry the research). Band
  targets were read from the documented gear and the other clean presets (centroid ~1.1 kHz,
  2-5k −10 to −12), not from the records' audio, which the bench doesn't have.
- **Not measured:** on the live rig (levels are offline, rigsim matches the bench within
  ~0.1 dB per D19); whether the crackles came from tails or from the limiter catching the
  old acoustic's peaks (it now peaks at −4 dBFS); by ear against the records.

## D25 — "Clips, but the CPU isn't busy": one realtime thread, and TONE3000's reverb bursts

*Data:* `callback-cost.csv` (offline, per callback), `xrun-bench.csv` (live bench, per preset).
*Tools:* `experiments/callback_cost.py`, `experiments/xrun_bench.py`.

- **Symptom (owner):** the acoustic preset crackles, "because of those reverbs I think", and the
  rig feels sluggish without using all the CPU. Are we not spreading the work across cores?
- **Hypothesis:** yes. All of the realtime work runs in one thread. Long IRs in TONE3000 make
  that thread's load bursty, and the bursts, not the average, miss the 5.33 ms deadline.
- **Where the realtime work runs (sources):**
  - **Qtractor 1.6.4:** one JACK client and one process callback.
    - Tracks, buses and plugin chains run one after another (`qtractorAudioEngine::process`,
      `qtractorSession::process`, `qtractorPluginList::process`: "in order, of course").
    - Its CLAP thread-pool host call is a stub that returns false, so a plugin's pool jobs
      run serially.
    - The LV2 worker is one non-RT thread, used only for non-DSP jobs.
  - **TONE3000 0.0.12 (MIT, tag v0.0.12, ab5e5ae):** NAM and IR convolution run in the
    host's callback.
    - "Multi-core" (`multiCore` in `~/.config/TONE3000/preferences.settings`, default on)
      only forks a split rig's right lane, oversampled NAM phases and dual-mono voices to
      its `RtWorkerPool`. A mono, 1× rig gets no parallelism from it.
    - Every IR over 1.0 s (`kShortIrMaxSeconds`) uses JUCE `Convolution::NonUniform{8192}`.
      Its 8192-frame tail partition (FFT 16384) is computed inside one callback every 8192
      frames, which is every 32nd quantum at 256. JUCE's background thread only installs IRs.
    - A bypassed block is skipped. An enabled block with mix 0 still convolves.
  - **PipeWire 1.6.8:** `context.num-data-loops` is the default 1 in the daemon. Each JACK
    client has its own RT thread, and the driver wakes independent clients through their own
    eventfds, so separate clients would run on separate cores in the same cycle. But the rig
    is one client.
- **Live, before (thread evidence):** the bench rig at quantum 256 with the DI
  `di-palm-b.wav` injected and the speakers unlinked. The owner wasn't playing (no Qtractor,
  no GuitarMood running). 14 runs of 20 s.
  - Qtractor's JACK thread (`data-loop.0`, SCHED_FIFO 83) used 34–57 % of one core:
    **1.8–3.1 ms of each 5.33 ms quantum on average**, with B/Q peaks of 0.71–0.85.
  - Only 2–3 Qtractor threads ever passed 5 % (the RT thread and one TONE3000 DSP worker).
    The whole process used 53–73 % of one core, so about 11 of 12 cores idled.
  - Xruns: 108 in 280 s, spread across the 80s cleans (This Charming Man 15/min, Hysteria
    Clean 72/min with its delay toggled) and 3/min on the Maiden scenes.
- **Offline, per callback (the realtime proxy):** the real VST3 hosted as in rigsim, the DI fed
  one 256-frame block per `process()` call, 8 s per preset, every call timed.

| Preset (rigs at) | as-is p50 / p99 / max ms | worst bursts | DAW tails p50 / p99 / max ms |
|---|---|---|---|
| Maiden Acoustic (main) | 1.23 / **3.80** / **4.70** (88 % of 5.33) | 3.9 ms every 32 blocks | 0.62 / 1.29 / 1.43 |
| Maiden Clean (main) | 0.60 / 2.67 / 4.03 | 2.1 ms every 32 | 0.43 / 0.59 / 0.99 |
| Maiden Heavy (main) | 0.75 / 2.33 / 2.71 | 2.4 ms every 32 | 0.45 / 0.64 / 2.13 (one) |
| Every Breath You Take | 0.44 / 1.24 / 1.53 | | 0.30 / 0.69 / 0.98 |
| This Charming Man | 0.40 / 1.36 / 1.90 | 1.3 ms every 32 | 0.34 / 0.48 / 2.08 (one) |
| Is This Love / Rule the World / Hysteria Clean | 0.33–0.49 / 1.18–1.38 / 1.28–1.87 | 1.2–1.6 ms every 32 | unchanged (their delay is footswitched, so it stays) |
| Maiden Harmony | 0.32 / 0.50 / 0.72 | none | same |
| Maiden Acoustic (PR #7) | 0.82 / 1.36 / 1.53 | **none** (every IR ≤ 1.0 s) | 0.80 / 1.19 / 1.49 |
| Maiden Clean (PR #7) | 0.53 / **2.06** / **3.47** | 2.1 ms every 32 | 0.31 / 0.45 / 0.79 |

  The three TONE3000s run in series in Qtractor's one thread. In the acoustic scene the p99s
  add up to 2.33 + 3.80 + 0.50 = **6.6 ms** whenever their bursts land in the same cycle. A
  scene's PCs load all three instances in the same burst, so their 8192-frame phases start
  together. With DAW tails the same sum is 0.64 + 1.29 + 0.62 = 2.6 ms.
  - With the echo off, the acoustic's long hall IR is bypassed. The no-long-IR variant
    reads p99 1.17 / max 1.91 ms (first table run).
- **Fix: DAW tails** (`tone3000.daw_tail_plan`, `qtractor_rig.build_tails`; the rules are in
  rigs/README.md).
  - A qualifying long echo/reverb/ambience block leaves the TONE3000 preset; its slot becomes
    an empty insert. The block qualifies when it comes after the lane's last amp, has a kernel
    over 1.0 s after TONE3000's trim, has no EQ or gain, and no footswitch toggles it.
  - It is convolved right after that TONE3000 by x42 zeroconvolv (zita-convolver). Only the
    first 64-sample partitions run in Qtractor's thread; the later partitions run on
    zeroconvolv's own SCHED_FIFO threads (4 per convolver, prio 43–49, seen in `ps -L`).
  - The kernel is what TONE3000 would convolve: JUCE's −80 dB trim, then unit-energy
    normalisation (attenuation only), times the mix. The dry level is 1 − mix.
  - Each preset's PC brings absolute CCs on MIDI ch 9/10/11 that switch its instance's
    convolvers (`rig.py layout`).
  - Moved today: 9 convolvers.
    - Heavy instance: Maiden Heavy's room; the Pyromania/Hysteria plates; the
      Comfortably Numb / Purple Rain EMT plates; Every Breath; This Charming Man's spring.
    - Clean instance: Maiden Clean's delay+reverb and hall; the Acoustic's hall.
- **Offline equivalence (rigsim, which now renders the DAW stages):**
  - Presets with no wobble null against the old render at **−117 / −119 dB** (Every Breath,
    This Charming Man). The sim's own run-to-run floor is −123 / −129 dB.
  - Presets with spread/align wobble can't null because the wobble is random per run. As-is
    against as-is gives −8 … +0.8 dB, and as-is against DAW tails is the same size (−9 … +0.9).
  - LUFS within 0.1 dB, bands within 0.2 dB and centroid within 6 Hz on all 9 changed presets
    (exact window, di-ref).
- **Live, after (same bench and order, with the tails in the DAW):**
  - **First try:** convolvers always running and switched by their Enable port.
    **2271 xruns/min**, B/Q 0.99. Nine zeroconvolvs each do their 64-sample head partitions
    in the RT thread on every callback, even when disabled. That's worse than TONE3000's
    bursts.
  - **Second try:** the same with `buffered` = 1. 44 and 12 xruns/min on the acoustic.
  - **Kept:** the CC *bypasses* the convolver (Qtractor skips it), so only the loaded preset's
    1–2 convolvers run. Result: **3 xruns in 280 s** (one run: Every Breath, delay off),
    against 108 before.
    - The RT thread used 34–51 % of a core (1.8–2.7 ms), against 34–57 % before.
    - B/Q max fell to 0.43–0.69, from 0.45–0.85; the median rose 0.0–0.1 on the Maiden
      scenes (the zita head is steady work).
- **Caveats:**
  - The before run drifted: its RT share rose over the 6 minutes. Presets whose DSP didn't
    change (Is This Love, Rule the World, Hysteria Clean) also improved. So part of
    108 → 3 is run order or thermal, not the fix. Needed: an interleaved A/B repeat.
  - The bench's "delay off" for the clean instance flips TONE3000 slot 5, which is now an
    empty insert. The moved acoustic hall stays on, as no footswitch reaches it.
  - A bypassed zeroconvolv keeps its last state. On re-enable, up to one tail (≤2.5 s) of
    the old input can ring out once. Not heard yet. A PC itself mutes TONE3000 for 60–170 ms
    (D5), which hides most of it.
- **Conclusions:**
  - The owner's diagnosis is right. One thread (Qtractor's JACK callback) does all the DSP,
    and TONE3000's long IRs make it burst every 8192 frames. Over 11 cores idle.
  - PR #7's shorter acoustic tails alone remove the acoustic's bursts (offline).
  - PR #7's clean (1.6 s plate + 1.4 s room) still bursts: p99 2.1, max 3.5 ms on its own.
    DAW tails take it to p99 0.45 ms.
  - Not yet moved: the footswitched song delays (80s SW9, Maiden SW8/SW9). Moving them needs
    the router to hold each preset's echo on/off state, or their IRs kept at ≤ 1.0 s.
- **Side finding (sound, not engine):** JUCE's `Trim::yes` drops leading samples under
  −80 dBFS. A generated echo IR *without* a reverb starts with one delay time of exact zeros
  (375 ms → 18000 samples). So in TONE3000 its first repeat lands on the dry note, not 375 ms
  later. Echoes with a summed reverb start at 0 and are unaffected. Handed to whoever owns
  the presets.

- **Interleaved A/B (2026-10-11, coordinator).** Data: `experiments/xrun-bench-ab.csv`. Each case ran 15 s on the owner's palm-mute DI (after-5 used the bench DI), with the rig otherwise idle. Run order: after-1, after-2, before-1, after-3, before-2, after-4, after-5. Xruns summed over all 14 cases of each run:

  | before-1 | before-2 | after-1 | after-2 | after-3 | after-4 | after-5 |
  |---|---|---|---|---|---|---|
  | 0 | 41 (37 of them on Maiden Acoustic, delay on) | 0 | 0 | 1407 | 0 | 2 |

  - **The after-3 outlier.** It overran (B/Q > 1) on five consecutive presets that read 0 in every other after-run. It did not come back in after-4 or after-5 (load average about 2, 22 graph nodes), so I treat it as an outside event rather than a fault in the fix.
  - **Live xruns are bursty at this run length.** Maiden Acoustic went from 0 to 37 between the two before-runs. The offline callback timing above remains the deterministic evidence.

## D26 — TONE3000 trims leading silence: delay-only echoes played their first repeat on the dry note

*Data:* `echo-trim.csv` (every echo block, before/after), `echo-trim-rest.csv` (presets as loaded).
*Tool:* `experiments/echo_onset.py`.

- **Question:** D25's side finding. Does TONE3000 really drop a generated echo's delay, which
  echoes, and can the IR itself survive the loader without changing the sound?
- **The trim rule (sources):**
  - TONE3000 v0.0.12 loads every IR with `Convolution::Trim::yes, Normalise::no`
    (`plugin/src/ProcessorModelLoader.cpp:1039-1051`).
  - JUCE 9.0.3 `juce_dsp/frequency/juce_Convolution.cpp`, `trimImpulseResponse` (l. 571-619):
    the threshold is **absolute**, `Decibels::decibelsToGain (-80.0f)` = 1e-4 (l. 573), not
    relative to the peak. A sample counts when `std::abs (sample) >= thresholdTrim` (l. 587);
    leading and trailing runs are cut at the earliest crossing over all channels.
  - It runs in `ConvolutionEngineFactory::setImpulseResponse` (l. 771) on the file's samples,
    before resampling and before any normalisation.
  - TONE3000's unit-energy gain (`computeIrNormalizationGain`, l. 324) reads the whole,
    untrimmed file. The short/long verdict (−18 dB wet pad at ≤ 1.0 s) uses the trimmed length.
- **Hypothesis:** `analog_echo` without a `reverb` writes its first repeat at sample
  `delay_ms`, after exact zeros, so the trim removes the whole delay. One sample at index 0 just
  over −80 dBFS keeps the lead-in and can't be heard.
- **Which echoes:** 24 of the 38 echo blocks have no reverb. They span 16 presets: Van Halen I and
  1984, Pyromania, Hysteria, Comfortably Numb, Radiohead (3), Nirvana, Djent, Purple Rain, the four
  Satan presets, Stormblade, Every Breath and This Charming Man.
  - All are footswitched (the variety LEAD and 80s SW9 DELAY), so they stay in TONE3000 under
    D25, except Radiohead's always-on R3 wash. D25 didn't move that one either.
  - The other 14 sum a reverb from sample 0, and the trim takes only 2 samples (0.04 ms). That
    includes **Maiden Heavy's "Evil" (375 ms) and "Madness" (415 ms)** on SW8/SW9, so they were
    never affected.
- **Method (offline, rigsim, real TONE3000 VST3):**
  - The DI is one synthetic muted pluck (A, 110 Hz, −3 dBFS) at 1.0 s.
  - Each echo block is rendered in its lane alone, at mix 1, with the other echoes off and the
    DAW tails off, so the IR goes through TONE3000's own loader. The same lane is also rendered
    with the echo off.
  - The **first repeat** is the peak of the kernel that maps the echo-off render onto the wet
    one (regularised deconvolution). That peak is the first repeat because it has unit gain,
    feedback is under 1, and any reverb sits at least 6 dB under it.
  - Loudness: each preset with that echo's footswitch on (real mix, DAW tails as built), and
    each preset as loaded, both on the bench DI (`di-ref.wav`, exact window).
- **Result, first repeat (ms after the dry note):**

| Echo | delay_ms | before | after |
|---|---|---|---|
| 24 delay-only blocks (16 presets) | 300-550 | **0.02-0.29** | delay_ms **+0.02 … +0.50** |
| Maiden Heavy "Evil" L/R | 375 | 375.00 | 375.00 |
| Maiden Heavy "Madness" L/R | 415 | 415.00 | 415.00 |
| U2 Streets / Is This Love / Rule the World / Hysteria Clean | 531, 357 / 489 / 357 / 421 | on time | on time, IR byte-identical |

  The small positive offset is the BBD low-pass's group delay. Every block is inside ±2 ms (the
  largest is Purple Rain's 300.31, 300.50 on a repeat run, with its 2.8 kHz cutoff). A second
  full after-run matched the first within 0.3 ms and 0.03 LUFS. Maiden Clean's and the
  Acoustic's hall is louder than its repeat, so their kernel peak is the reverb (142.6 /
  131-144 ms). Their IRs are byte-identical too.
- **Fix:** `analog_echo` sets sample 0 of a delay-only IR to `ECHO_TRIM_GUARD` = −79 dBFS.
  - In 24-bit that's code 941, which reads back as 1.1218e-4 (≥ 1e-4).
  - It's **78.1 dB under the first repeat's peak** (−0.9 dBFS) and adds 1.3e-8 to the file's
    energy, so TONE3000's normalisation gain is unchanged.
  - Echoes with a reverb are untouched: their sha1s match.
  - Trimmed lengths were already 1.28-3.85 s, so no echo crosses TONE3000's 1.0 s cab/reverb
    line: no pad change.
  - `tone3000_ir`, the DAW-tail kernel, applies the same trim, so a delay-only echo moved to
    the DAW later keeps its delay too (`daw_first_ms` in the CSV).
  - rigsim's block and result caches now key on the guard.
- **Result, loudness:**
  - **As loaded**, 22 of 23 presets with an echo are within 0.03 dB (IRs identical or the
    echo off at rest). Radiohead lost 1.62 dB (R −2.1, L −0.3). Its always-on 440 ms wash had
    summed its first repeat onto every note.
    - Re-levelled in tone.csv: `r_amp_db` −10.3 → −8.2. Now −14.03 LUFS against −13.97, with L
      and R within 0.08 dB of before.
  - **With a delay footswitched on**, the 16 presets now read 1.6-2.5 dB quieter (for example,
    Van Halen I −12.81 → −14.84, This Charming Man −14.02 → −15.74).
    - The old number included the first repeat landing coherently on the dry note, which the
      BBD pulse's low-frequency gain made loud.
    - The delay-on states now sit 0.5-0.9 dB under the −14 LUFS rest level. That's the intended
      balance, so they're not re-levelled.
- **Not measured:** the live rig (the owner's instrument; offline only). Rendering CC moves after
  a preset loads isn't simulated, so the footswitched states were built by enabling the blocks.
- **Conclusion:** the trim is absolute at −80 dBFS on raw file samples. One −79 dBFS sample at
  the start of a delay-only echo IR restores every delay to within 0.5 ms of `delay_ms`, with
  nothing audible added.

## D27 — Bank 5 (80s Leads) levels, and an amp for an undocumented solo

*Data:* `80s-leads-levels.csv` (rigsim `--exact`, after the trims).

- **Question:** what `out_db` puts the five lead presets (PC 23-27) at the heavies' -14 LUFS, does
  SW8 BOOST jump the level, and which Fender Twin capture stands in for Neal Schon's undocumented
  Escape amp on the Who's Crying Now outro solo?
- **Hypothesis:** captures carry loudness metadata, so trims stay under ~6 dB; a TS9 clean push
  (D0 L10) changes level by about 1 dB but lowers the crest (more compression).
- **Method:** `uv run rigsim.py @80s-leads --exact --before none` (D19's DI bench, offline),
  untrimmed, then with tone.csv `out_db` trims. The same with a `--sheet` that flips every
  preset's `boost_on`. For Who's Crying Now, six 1971 Twin captures and mics rendered side by side
  (temporary rigs/9x files, deleted).
- **Result, untrimmed:** -15.5 (Puppets) to -20.3 LUFS (Crazy Train). Trims +3.9, +3.2, +6.3,
  +1.5, +2.5 dB. **Trimmed:** -13.95 to -14.02 LUFS, peaks -2.7 to -6.5 dBFS.
- **SW8:** toggling the boost moves the level -1.4 (Who's Crying Now, on at load, so pressing it
  turns it off) to +0.9 dB (Crazy Train). No jumps. Who's Crying Now's crest falls from 15.0 to
  13.0 dB with the push, which is why the boost is on at load for that solo.
- **Twin pick:** the 1971 Twin `6106` captures all sit dark into the Twin's own Oxford 12T6
  speakers (2-5 kHz -11 to -17 dB of band energy, vs -4 to -8 for the Marshall presets): the
  cap-edge SM57 (`55642`) is the brightest of three SM57 positions and the C414 cone is darkest.
  A JBL D120 Twin IR (`33532`) changed the 2-5 kHz band by under 3 dB, so the darkness is the
  cranked amp's (V10, Treble 7), not the IR. Cranked Norm (`419003`, V10) + TS9 was kept: the
  plain amp turned all the way up, with a pedal in front. "Driven" (V8, crest 12.5 dB) and
  "V1 pulled" (crest 12.2 dB) saturate about as much, but V1-pulled is a mod nobody ties to
  Schon, and the source says only "a Fender Twin". Not compared by ear.
- **Not measured:** live, on the rig (the owner may be playing; the coordinator builds after
  merge), and by ear. The DAW chorus (SW7) isn't simulated. The dual presets (Puppets, Eruption)
  read about 3 dB louder on the right, as every dual preset in the rig does on this bench.

## D28 — Bank 6 (Legends) levels, its stereo balance, and a phaser as the Uni-Vibe

*Data:* `legends-levels.csv` (rigsim `--exact`, after the trims).

- **Question:** what `out_db` (and right-chain trims) puts the five Legends presets (PC 28-32) at
  the heavies' -14 LUFS with both sides of the two dual rigs level? Does SW8 jump the level? And
  with no Uni-Vibe LV2 installed, what can SW7 VIBE be?
- **Hypothesis:** captures from different capturers differ by up to ~10 dB, so the dual rigs need
  a right-chain trim before the fader; boosts move the level about 1 dB (D27).
- **Method:** `uv run rigsim.py @legends --exact --before none` (D19's DI bench, offline),
  untrimmed, then with tone.csv `out_db`, `r_amp_db` / `r_cab_db` trims, in three passes. The same
  with a `--sheet` that flips every preset's `boost_on`. The plugin scan: the LV2 manifests in
  ~/.lv2, /usr/lib/lv2 and /usr/lib64/lv2 (lv2ls isn't installed).
- **Result, untrimmed:** -14.0 (Bohemian Rhapsody) to -4.3 LUFS (Whole Lotta Love). The dual
  rigs were lopsided: Pride and Joy's Dumble (right) played 8.9 dB over the Vibroverb (left), and
  Back in Black's Angus DI chain (right) 13.3 dB under Malcolm's full-rig capture (left).
- **Trims:** Pride and Joy `r_amp_db` -11.5, `out_db` +1.5; Voodoo Child `out_db` -1.2 with
  `eq_3k5` -2 / `eq_8k` -3 (the JTM45/100 + germanium fuzz read 1874 Hz centroid, the brightest of
  the bank); Bohemian Rhapsody +0.1; Whole Lotta Love -14.5; Back in Black `r_cab_db` +10.5,
  `out_db` -9.3. **Trimmed:** -13.9 to -14.0 LUFS, peaks -3.5 to -5.9 dBFS, L/R within 0.9 LU
  (Pride and Joy, panned 20/80) and 0.1 LU (Back in Black, hard panned).
- **SW8:** flipping `boost_on` moves the level -0.1 (Pride and Joy: the TS9 on at load, so
  pressing it takes it off) to +0.7 dB (Voodoo Child). Bohemian Rhapsody's treble booster (on at
  load) is the biggest tone move: off, the centroid falls from 1077 to 675 Hz and 2-5 kHz by 3.8 dB.
- **VIBE:** no gx_univibe or gx_vibe is installed. The candidates were LSP Phaser Stereo, GxPhaser
  (one speed knob, no depth or stage count) and GxTubeVibrato (pitch vibrato only). LSP Phaser was
  picked: four all-pass stages like the Uni-Vibe's four photocells, sine LFO, all stages in phase
  with staggered sweeps (150 Hz-2 kHz, overlap 60 %), no feedback, and its `Depth` port blends
  dry and all-pass inside the plugin (1 = deepest notches, the Uni-Vibe's Chorus mode). It sits
  before the heavy TONE3000 (Uni-Vibe -> Marshall), bypassed, on CC 92, with per-song rate / depth
  / mix on CC 93-95 after the PC (`qtractor_rig.vibe_ccs`).
- **Not measured:** live, on the rig (the coordinator builds after merge), by ear, and the vibe
  at all: pedalboard can't host LV2, so rigsim doesn't render it (as for the chorus). The vibe
  port mapping (CC -> port, linear over each port's range) is the chorus's, tested in
  `test_router.py`, not heard. The out-of-phase Tri-Sonic pre-EQ (Bohemian Rhapsody) is an
  estimate. Whole Lotta Love's Super Beatle and Pride and Joy's Dumbleland have no captures:
  stand-ins, noted in the presets.

## D29 — Voicing the rig for the owner's JP70: pickup voicings, low B, Eb opt-in

*Data:* `pickup-model.csv` (`pickup_voicing.py`: the LCR pickup model and its band fits),
`voicing-check.csv` (`voicing_check.py`: each voicing through four presets, relative to no
pre-EQ), `jp70-low-b.csv` (`palm_lowb.py` over `palm_boom.py` runs: the owner's palm take at
tight_db 0/−3/−6/−9 on 24 gain presets, the synthetic equal-input sweep at 0/−6 and a post-EQ
what-if on seven), `jp70-levels-voiced.csv` (rigsim `--exact` after the level loop,
`level_loop.py`).

- **Question:** every preset is played on one guitar, the owner's Sterling by Music Man JP70
  (seven strings, B E A D G B E, 25.5"). Nine presets had a hand-placed `eq_pre`, each placed a
  little differently. What should each preset's pre-model EQ be for the pickup on its record?
  Does the low B need tightening into the gain amps? And how do Eb songs get their record pitch?
- **The guitar** (cited in `rigs/README.md`):
  - Pickups: "HH", 3-way toggle, one volume and one tone, no coil split and no piezo (Sterling's
    spec page and control diagram:
    <https://sterlingbymusicman.com/products/john-petrucci-jp70-stealth-black-guitar>,
    <https://sterlingbymusicman.com/cdn/shop/files/JP70-cfd-0326.pdf>).
  - Sterling names no pickup model. Retailers list "Sterling by Music Man humbuckers"
    (Andertons) with ceramic magnets (Greentoe, zZounds).
  - DC resistance, measured on two used JP70s by Chicago Music Exchange: bridge 17.97 / 18.39 kΩ,
    neck 10.17 / 10.33 kΩ. That is a hot bridge and a moderate neck.
  - The plain JP70 has no DiMarzios. Those are on the JP70D and the JP157DFM.
- **Hypothesis:**
  - A pickup is a resonant low-pass (coil inductance against cable capacitance), so the gap
    between the JP70 and a record's pickup is mostly above 1.5 kHz, and the old curve's
    −3 dB at 100 Hz was a stand-in for that.
  - A pre-amp low shelf tightens B1 into a gain amp.
- **Method:**
  - **Voicing curves:** the lumped model in `pickup_voicing.py`, with published inductances:
    Strat 1.8–2.5 H (Planet Z), about 2 H (Blackstone Appliances), P-90 about 6 H (Blackstone),
    PAF 3.2–4.6 H (Planet Z), Filter'Tron 1.4–1.8 H (TV Jones, per a forum post), and the
    JP70 bridge at about 8 H, estimated from its 18 kΩ. The model fits the gap to the six
    bands, caps each band at ±6 dB, and offsets the curve so it is loudness-neutral.
  - **Voicing check:** `voicing_check.py` renders `di-ref.wav` with each voicing on Rule the
    World (clean), Comfortably Numb (fuzz, full rig), Satan 50 Modern (high gain) and Maiden
    Acoustic.
  - **Low B:** `palm_boom.py` over the owner's take (`di-palm-b.wav`, 76 events; low notes
    B1/C#2 against E2/F#2/G#2/A2, palm events over −25 dBFS input) and the synthetic
    equal-input sweep. The tone.csv `tight_db` column cuts the amp's pre-model 100 Hz shelf.
  - **Eb:** `pitch_st` −1 rendered on Pride and Joy through the palm take, and the notes
    re-detected.
- **Result, model:**
  - The JP70 bridge resonates at 2.0 kHz, the neck at 2.8 kHz, a Strat at 4.1 kHz, a P-90 at
    2.4 kHz and a Filter'Tron at 5.1 kHz.
  - Against the bridge, a single coil is +8.9 dB at 3.5 kHz and +13.7 dB at 8 kHz, and within
    0.4 dB below 650 Hz. Against the neck, it is +0.7 and +7.8 dB.
  - Uncapped fits reach +30 dB at 8 kHz, so the cap is necessary.
  - The model leaves out eddy-current damping and the humbucker's two-coil comb (about −2 dB at
    1.6 kHz and −3 to −6 dB at 3.5 kHz on the wound strings, by the coil spacing). Both widen
    the gap, so the capped curves are conservative.
- **Result, voicings** (`tone3000.VOICINGS`, dB at 100/250/650/1.6k/3.5k/8k; the rendered
  numbers are relative to no pre-EQ, on Rule the World through `di-ref.wav`):

  | voicing | curve | LUFS | low<250 | 2–5k | centroid |
  |---|---|---|---|---|---|
  | single-coil | −2 −2 −1.5 0 +4 +4 | −0.47 | −0.7 | +3.2 | +271 Hz |
  | p90 | −1.5 −1 0 +1 +1.5 −0.5 | +0.21 | −0.8 | +1.2 | +134 Hz |
  | filtertron | −2 −2 −1 +0.5 +4 +5 | −0.14 | −1.0 | +3.1 | +281 Hz |
  | piezo (on Maiden Acoustic) | −6 −4 −1 +3 +6 +6 | +0.36 | −2.4 | +2.0 | +338 Hz |
  | old single-coil | −3 −2.5 0 +1.5 +3 +2 | +0.28 | −1.8 | +2.5 | +280 Hz |

  - **Satan 50 Modern** moves under 0.2 dB with any voicing: the amp compresses it.
  - **Comfortably Numb** with the voicing on the Hiwatt, after the Big Muff: +2.0 dB and +790 Hz
    of centroid. Moved in front of the fuzz (`voicing_block` drive): −13.9 LUFS, +70 Hz.
  - **Piezo** keeps the acoustic's own curve, so Maiden Acoustic is unchanged (−15.0 LUFS).
- **Audit** (the record's guitar, then the voicing): every preset now names its `voicing`.
  - **humbucker:** Maiden ×3 (Murray's Strat with Hot Rails or DiMarzio humbuckers, Smith and
    Gers on humbuckers), the Van Halen presets, Hysteria, Nirvana (Super Distortion), Djent,
    Satan ×4, Stormblade, Sweet Child, Crazy Train, Master of Puppets, Eruption and Whole Lotta
    Love.
  - **single-coil:** U2 (the Edge's '73 Strat), Comfortably Numb (the Black Strat, on the Big
    Muff), Purple Rain (MadCat), Is This Love (Sykes' '61 Strat), Rule the World (Fender
    "The Strat"), Hysteria Clean (Tele), This Charming Man ('54 Tele), Pride and Joy (both
    amps), Voodoo Child (on the Fuzz Face) and Bohemian Rhapsody.
  - Bohemian Rhapsody keeps its explicit out-of-phase Tri-Sonic `eq_pre`.
  - **Split by side:** Pyromania (left humbucker, right single-coil for Clark's Tele layer),
    Radiohead (left humbucker, Jonny's Tele Plus bridge is a Lace Dually in series; right
    single-coil, Ed's Rickenbacker 360) and Back in Black (left filtertron, Malcolm's Jet
    Firebird bridge Filter'Tron; right humbucker, Angus's SG).
  - **p90:** Who's Crying Now. The Les Paul Pro Deluxe shipped with P-90s, and a bridge
    humbucker by 1981 rests on one forum post.
  - **Every Breath You Take stays humbucker:** Summers' Tele had a neck humbucker and a bridge
    single coil, and which one is on the record is undocumented.
  - **Hysteria Clean** moved its tone.csv post-EQ curve into the pre-model voicing.
- **Result, low B** (B1/C#2 minus E2–A2, in LU, then the fundamental's share in dB):
  - **Equal input (synthetic):** B1/C#2 come out under E2–A2 on all seven named presets: Maiden
    Heavy −2.5, Djent −3.4, Satan Full Rig −5.8, Satan 50 Modern −5.5, Satan 50 Low Tuned −1.7,
    Stormblade −4.0, Master of Puppets −3.4.
  - **The owner's take:** the low notes were picked 4.6 dB harder, and come out +2.0 / +3.0 /
    +2.2 / +3.3 / −0.2 / +1.9 / +0.6 LU over E2–A2 (Maiden Heavy, Low Tuned, Modern,
    Stormblade, Djent, Puppets, Full Rig). The amps compress the picking, and nothing in the
    rig adds boom.
  - **tight_db −6:** the fundamental's share falls up to 4 dB (Djent −4.0, Maiden −1.4), but
    the low notes' relative loudness rises on five of the seven (Satan 50 Modern +2.2 → +3.3,
    Puppets +1.9 → +3.1, Full Rig +0.6 → +1.8). The exceptions are Maiden Heavy (+2.0 → +1.7)
    and Djent (−0.2 → +0.1). Open low notes keep their body (60–200 Hz within ±1.3 dB).
  - **tight_db −9** goes further the same way. A post-model eq_100 of −3 moves the equal-input
    gap by at most 0.7 LU.
- **Result, Eb:** Pride and Joy with `pitch_st` −1 plays every note a semitone down (A2 110 →
  G#2 104 Hz, B1 61.5 → A#1 58 Hz) at −0.3 LU.
- **Levels:** the voiced presets were re-levelled in two passes (`level_loop.py`), all within
  0.15 LU of their D22 targets.
  - Heavies and leads at −14: Pyromania, Numb, Radiohead, Who's Crying Now, Pride and Joy,
    Voodoo Child, Back in Black and Maiden Heavy (−14.0 with tight_db −6).
  - Cleans at −15: U2, Purple Rain, Is This Love, Rule the World, Hysteria Clean and This
    Charming Man. The new single-coil curve played these 0.7–0.9 dB under the old one.
- **Conclusion:**
  - **Voicing:** a preset names its record's pickup, and the builder voices the amp's input.
    Explicit `eq_pre` overrides stay possible (rigs/README.md "Voicing, low B and tuning").
  - **Low B:** the gain presets don't need tightening at equal input. The pre-amp shelf is a
    weak lever on high-gain captures, because their low end comes from the capture and the cab
    after the amp (D23). So only Maiden Heavy, the D23 complaint, gets tight_db −6, where it
    helped on both measures. The rest stay at 0, and the column is there for tuning by ear.
  - **Eb:** opt-in per preset (`pitch_st` −1) or for all six `eb` songs (the `@eb` row), off by
    default. This Charming Man's opt-in is +2.
- **Not measured:**
  - Anything live or by ear: no build ran, the coordinator builds after merge.
  - The pitch shifter's latency (the plugin's documented 11–31 ms).
  - The JP70's inductance, which is estimated from DCR. The other pickups' figures are
    published typicals, not the record guitars.
  - Which JP70 pickup the DI WAVs used.
  - The voicings model pickup EQ but not output level: a single coil would also drive an amp
    about 6 dB less than the 18 kΩ bridge, and no preset's `in_db` was changed for that.
  - Every Breath's tuning (the record is in Ab; how Summers got there is disputed), Photograph
    (about 50 cents flat per one analysis, left alone), and Murray's and Smith's exact 1982
    guitars.

## D30 — "Everything is so over the top reverb wise": the house wet ratio, and DAW tails without their mix

*Data:* `verb-before.csv` (as on main: the designed wet ratio, and the live rig's before this
fix), `verb-after.csv` (this branch), `verb-levels.csv` (rigsim `--exact` after the level loop).
Script: `verb_ratio.py`.

- **Question:** the owner hears too much room on everything except Back in Black ("it eats up a
  lot of the sound"). How much always-on reverb does each preset play, and how do we bring all of
  them to Back in Black's level without touching the rest of each tone?
- **Hypothesis:** the presets' mixes (0.1–0.4 of long 480L/EMT plates and chambers) are wetter
  than Back in Black's 0.1 Small Wood Room. One dB knob per preset, calibrated by measurement,
  brings them to its level.
- **Method:**
  - **Wet ratio:** 10·log10(E(as loaded − dry) / E(dry)), energies summed over L and R over the
    whole render. Each preset renders in rigsim's engine (TONE3000, then the DAW tail stages, no
    limiter) through `di-ref.wav` plus 3 s of silence.
  - **Dry:** every always-on reverb is bypassed. Ambience IRs are off. An echo on at load loses
    its summed `reverb`, and a reverb-only echo is switched off.
  - **Echo + reverb blocks:** TONE3000 normalises each IR to unit energy, so the echo-only block
    plays its repeats 12–16 dB louder than they sit in the as-loaded block. A third render with
    the echo off ("thru") lets the dry be rebuilt with the repeats at their as-loaded level
    (linear chain after the block; per lane on split rigs). So the ratio counts the reverb alone.
  - **Wobble:** spread and align wobble are switched off for both renders, for the measurement
    only. Run-to-run spread is ±0.3 dB on most presets and up to ±0.5 dB on Hysteria Clean and
    This Charming Man. Back in Black read −12.54 to −12.68 dB.
  - **Tail:** `tail30_s` is the time from the DI's end (it stops mid-note) until the 50 ms level
    falls 30 dB under the program's mean. `rt60_s` is a Schroeder T20 × 3 of the same decay.
  - **Live before:** the same render with each DAW tail stage as the live rig played it (see
    the finding below).
- **Finding, the cause:** the DAW tail kernels never carried their mix.
  - D25 moved every long always-on reverb to x42 zeroconvolv: 13 convolvers, 16 presets. The
    design was kernel × mix, Dry = 1 − mix, Wet = 0 dB. `qtractor_rig.build_tails` wrote
    TONE3000's unit-energy kernel without the mix.
  - The files in `~/Music/fcb-rig/tails/` read 0.00 dB energy on every kernel, with Wet
    Signal Level 0.0 in `rig.qtr`. So every moved reverb played 1/mix too loud: +20 dB at mix
    0.1, +16.5 dB at 0.15, +12 dB at 0.25.
  - rigsim applied the mix itself, so D25's offline equivalence passed and no level run saw it.
  - Back in Black's Small Wood Room is under 1.0 s after the trim. It never moved to the DAW,
    so it was the one room that played as designed.
  - **Fix:** `qtractor_rig.tail_wav` scales each kernel by its mix.
- **Finding, the knob:** an echo's `reverb.level_db` is a weak reverb control. The summed reverb
  carries most of the IR's energy (file energy +16 to +22 dB, the echo alone +2 to +6 dB). After
  TONE3000's normalisation, `level_db` moves the echo repeats more than the reverb.
  - `verb_db` (tone.csv, add, dB) therefore scales:
    - an ambience IR or a reverb-only echo by its mix, as a wet:dry ratio;
    - an echo on at load by `level_db` plus a mix rescale that holds the repeats
      (`tone3000.apply_verb`).
  - The DAW tails take the scaled mix.
- **Result:** wet ratio in dB. Back in Black, the house level, is **−12.68 dB**: its room plays
  12.7 dB under the dry sound.
  - *live before* is what the rig played on main.
  - *designed before* is main's presets with the kernel fix.
  - *after* is this branch, re-levelled.
  - The table skips seven presets with no always-on reverb (Nirvana, Djent, the four Satans,
    Stormblade).

| PC | preset | live before | designed before | after | after − BiB | verb_db | out_db | tail30 s before → after |
|---|---|---|---|---|---|---|---|---|
| 0 | maiden-heavy | 5.81 | -13.51 | -13.51 | -0.83 | 0 | 0.8 | 0.65 → 0.4 |
| 1 | maiden-clean | 12.47 | -8.57 | -11.31 | +1.37 | -3 | 0 → -0.3 | 1.55 → 0.8 |
| 2 | maiden-acoustic | -8.76 | -8.76 | -11.54 | +1.14 | -3.5 | 0 → -0.5 | 0.2 → 0.15 |
| 3 | van-halen-1 | -2.17 | -2.17 | -12.04 | +0.64 | -13 | 3.8 → 4 | 0.45 → 0.35 |
| 4 | van-halen-1984 | -12.95 | -12.95 | -12.95 | -0.27 | 0 | 1.7 | 0.2 → 0.2 |
| 5 | def-leppard-pyromania | 2.25 | -12.36 | -12.36 | +0.32 | 0 | 1.1 | 1.4 → 0.75 |
| 6 | def-leppard-hysteria | 2.44 | -12.24 | -12.24 | +0.44 | 0 | -14 | 1.5 → 0.85 |
| 7 | u2-streets | 6.67 | 6.67 | -11.71 | +0.97 | -15 | -4.2 → -0.7 | 1.55 → 0.95 |
| 8 | comfortably-numb | 3.16 | -7.19 | -12.03 | +0.65 | -6 | -2 → -2.7 | 1.6 → 0.95 |
| 9 | radiohead | -3.49 | -3.49 | -11.92 | +0.76 | -10 | -2.9 → -2.4 | 1.35 → 1.35 |
| 12 | purple-rain | 3.08 | -5.73 | -11.58 | +1.10 | -7.5 | -0.8 → -1.7 | 1.8 → 1.2 |
| 18 | is-this-love | -4.68 | -4.68 | -12.05 | +0.63 | -6.5 | 8.9 → 8.7 | 1.45 → 1.15 |
| 19 | rule-the-world | -12.58 | -13.03 | -13.03 | -0.35 | 0 | 11.7 | 0.9 → 0.9 |
| 20 | every-breath | 2.43 | -14.08 | -13.8 | -1.12 | 0 | -0.3 | 1.55 → 0.8 |
| 21 | hysteria-clean | -10.81 | -10.98 | -12.17 | +0.51 | -1 | -9.3 → -9.5 | 0.95 → 0.95 |
| 22 | this-charming-man | 9.82 | -6.2 | -12.09 | +0.59 | -7 | 13.1 | 1.35 → 1.1 |
| 23 | whos-crying-now | 2.59 | -7.78 | -12.2 | +0.48 | -5.5 | 6.1 → 5.6 | 2.0 → 1.55 |
| 24 | sweet-child | 2.32 | -15.71 | -13.06 | -0.38 | 3 | 3.2 → 3.4 | 1.4 → 0.75 |
| 25 | crazy-train | 5.99 | -9.84 | -12.45 | +0.23 | -3 | 6.3 → 6.1 | 0.65 → 0.5 |
| 26 | master-of-puppets | -15.58 | -15.58 | -12.86 | -0.18 | 3 | 1.5 → 1.7 | 0.2 → 0.25 |
| 27 | eruption | -2.01 | -2.01 | -11.81 | +0.87 | -13 | 4.4 → 4.8 | 1.0 → 0.9 |
| 28 | pride-and-joy | 2.96 | -13.58 | -13.58 | -0.90 | 0 | 1.5 | 1.7 → 0.85 |
| 29 | voodoo-child | 2.86 | -13.68 | -13.68 | -1.00 | 0 | -1.4 | 1.65 → 0.9 |
| 30 | bohemian-rhapsody | 3.13 | -11.63 | -11.63 | +1.05 | 0 | 0.1 | 1.6 → 1.0 |
| 31 | whole-lotta-love | 5.82 | -9.89 | -12.49 | +0.19 | -3 | -14.5 → -14.7 | 0.65 → 0.45 |
| 32 | back-in-black | -12.68 | -12.68 | -12.68 | +0.00 | 0 | -9.3 | 0.2 → 0.2 |

  - **Live before:** 16 presets ran at +2 to +12.5 dB, that is 15–25 dB over Back in Black.
  - **Designed before:** U2, Van Halen I, Eruption, Radiohead and Is This Love were 8–19 dB over
    the house level. Sweet Child and Master of Puppets were 3 dB under it.
  - **After:** every preset is within −1.1 … +1.4 dB of the house level.
    - Seven presets needed only the kernel fix (verb_db 0): Maiden Heavy, Pyromania,
      Hysteria, Every Breath, Pride and Joy, Voodoo Child and Bohemian Rhapsody.
    - Sweet Child and Puppets got +3 dB.
    - Cleans and the acoustic sit at +0.5 … +1.4, inside ±1.5, so none needed the +2 dB clean
      allowance or a note.
  - **Tails:** `tail30_s` is 0.15–1.55 s, against 0.2 s for Back in Black. The long tails are the
    EMT and 480L plates (RT60 about 2.8–3.3 s). At the house ratio they decay under −30 dB within
    1.2 s, except Who's Crying Now (1.55 s, its always-on 500 ms echo) and Radiohead (1.35 s).
    No `trim_seconds` was shortened.
- **Levels:** every changed preset was re-levelled to its D22 target with `level_loop.py`, within
  0.15 LU.
  - Less reverb made most presets louder: mix down means dry (1 − mix) up.
  - U2 needed +3.5 dB of fader, because its echo's reverb had been most of its loudness.
- **Conclusion:**
  - The owner's "over the top" was a D25 build bug: the DAW tails ran 12–20 dB hot. Back in
    Black, the one preset that kept its room inside TONE3000, was the only one that sounded right.
  - With the kernel fix and `verb_db`, every preset now plays its room at Back in Black's wet
    ratio ±1.5 dB, measured one way.
  - `verb_db` with `drier`, `wetter` and `roomier` moves every always-on reverb of a preset
    together.
- **Not measured, or simulated:**
  - Nothing was built or heard live: the coordinator builds after merge. The fix changes the
    kernel files' names, so `qtractor_rig.py build` writes new ones.
  - The "live before" column models zeroconvolv as a plain convolution with the documented
    Dry/Wet. It is not a capture of the rig.
  - The audition files: `~/Music/fcb-rig/audition/verb-<maiden-clean|maiden-acoustic|whos-crying-now|is-this-love|pride-and-joy|back-in-black>-<old|new>.wav`.
    `old` is the live rig before this fix. Both are the DI plus a 3 s tail, wobble off, through
    rigsim's −1 dBFS limiter stand-in.
  - The split-lane echo correction treats U2's hard-panned lanes as separate channels. Its
    spread, enabled in the preset, cross-feeds a little.
  - Footswitched echoes (80s SW9, Maiden SW8/SW9) keep their reverb as written, by design.

## D31 — Maiden Clean and Acoustic rebuilt: a capture that distorted, and a clean that wasn't

- **Question:** the owner: "bank 0 preset 4 sounds a bit distorted … 3 isn't that nice of a clean", then "they both sound awful so start over", "I really like fender strat clean sounds". SW3 should sound like the Revelations / Infinite Dreams cleans, SW4 like the 2 A.M. acoustic. Where does the distortion come from, and which free captures stay clean under a hot JP70?
- **Hypothesis:** both presets break up inside TONE3000 at the guitar's real level. Loudness can't show that (both rendered -15 LUFS with the limiter idle), so measure harmonics.
- **Method:** `thd_bench.py`: stepped sines at 110 and 330 Hz, -36 to -3 dBFS, through the real engine, with one stage removed at a time; THD = harmonics 2-8 over the fundamental. The DI peaks at -1.3 dBFS, RMS -22. `clean_screen.py` screened 15 clean chains, 12 Strat-voiced Fender chains and 17 acoustic chains. `comp_screen.py` tried 14 compressor captures in slot 1. Records: a research agent's source list and ToneMirror's pages, both in the preset JSONs. No recording was analysed or heard by the agent, and the catalog has no capture of these rigs, so "sounds like the record" stays the owner's call: `maiden_candidates.py` renders the alternatives to `~/Music/fcb-rig/audition/d31-*.wav`. `clean_live.py` proves the chorus on the live session. `clean_cost.py`, `callback_cost.py` and `slim_null.py` cover CPU and A2 size.
- **Result (distortion, THD dB at -12 dBFS input, 110 / 330 Hz):**

| Preset | Before | After |
|---|---|---|
| Maiden Clean | -11.8 / -11.9 | -39 / -33 |
| Maiden Acoustic | -6.1 / -3.2 | -41 / -32 |

  - Removing the old acoustic's "piezo to Rode" NAM capture took it from -6.1 / -3.2 to -38.4 / -21.6 (`d31-thd-before.csv`): that capture was the distortion. Its replacement is two linear body IRs behind the compressor.
  - The old clean's two 1970s Marshalls were at -11 from -12 dBFS up: breakup, not clean. Padded 12-18 dB they still measured -20 to -27 at 330 Hz (`d31-clean-screen.csv`), and a JCM800 clean setting padded 10 dB under a Strat neck voicing -27 (audition C), so a rolled-back Marshall is an audition option only.
  - Strat-voiced Fender Twins, before any compressor: -40 to -49 (`d31-strat-screen.csv`). The new clean, compressor included, is the table's figure: 1971 Twin normal left, bright right, with the Diamond compressor and the DAW's new Clean Chorus.
- **Result (loudness and reverb, rigsim --exact):** Clean -15.1 LUFS, L/R -17.9/-17.8; Acoustic -15.0, -17.9/-17.8. Wet ratio against Back in Black's -12.68: Clean -12.29, Acoustic -13.81.
- **Result (limiter):** a clean Twin passes pick attacks that a driven Marshall flattens. Clean's pre-limiter peak is +6.7 dBFS, 2.47 % of the time over 0.5 dB of reduction, 7.7 dB at most, against This Charming Man's +6.6 and 7.6 dB and Rule the World's +4.7 and 5.7. No compressor capture moved that peak (`d31-comp-screen.csv`: +7.76 to +7.87 with or without one), so the limit is still catching hard picks. The DI is hard-picked and the DAW chorus isn't in that figure; with a numpy stand-in of the chorus the audition measures 1.11 % and 3.9 dB.
- **Result (live, Qtractor, speakers unlinked, `d31-live.csv`):** a steady 220 Hz tone's envelope swing was 7.46 dB on SW3, 2.67 on SW4, 6.29 back on SW3. SW4's take stays within ±0.3 dB in 200 ms windows, so its chorus is off and the 2.67 is the metric's short window. Rig Print peaks at -1.0 dBFS on both. The takes came out short (2.8 s of the 8 s asked, 6 s of 16), reason unknown; the swing and peak figures are from what was recorded.
- **Result (xruns, not a verdict):** Dota 2 was running at 167 % CPU, so this run says nothing about the presets on an idle machine: Maiden Clean/Acoustic 3632-6908 xruns/min, and the unchanged 80s cleans up to 7380, nine of ten rows at 2925 or more, under the same load (`xrun-bench-d31.csv`). The same 80s cleans measured 0 xruns on an idle machine in D25.
- **Result (CPU, alternating old and new, same load, `d31-callback-ab.csv`, 3 rounds, median of each column):** Clean median 2.29 ms new, 2.10 old; p99 4.63 new, 6.78 old. Acoustic median 1.01 new, 3.36 old; p99 2.03 new, 4.65 old. Timing swings about 2x under this load.
- **Result (A2 size, `d31-slim-null.csv`):** slimSize 0.5 is sample-identical to 1.0 (null -150 dB), so 0.5 selects FULL. LITE (0) cost a median 0.24 ms in one noisy run, against 2.2 for FULL, but nulls at only -16 dB and raises THD at 330 Hz from -33 to -24. A block's `slim` field now sets this; no preset uses it.
- **Updates:** nothing to apply on 2026-11-06. TONE3000 v0.0.12 is the latest release and main's 11 newer commits are iOS only; `checkupdates` lists no pending package, and qtractor 1.6.4, lsp-plugins-lv2 1.2.35 and x42-plugins-lv2 20260908 match the repos.
- **Conclusion:** *hypothesis confirmed.* Both presets distorted inside the chain, and neither loudness nor the limiter showed it, so a clean preset now gets a THD check.
- **Not measured:** xruns with the machine idle; whether these match the records, which is the owner's ear; a real Strat DI, so the 12 dB pad and the Strat voicing are estimates. Chorus settings are estimates, because none are documented.

## D32 — Bank 7 (Dream Theater): Images and Words and Train of Thought, and songs on the clean instance

- **Question:** the owner: "a proper dream theater bank please with cleans and distortion... As I Am and Images and Words era". Which free captures match Petrucci's documented 1992 and 2003 rigs and stay clean under the JP70 where they should? And how does a song preset get the chorus switched on at load, when SW7's song chorus is a toggle that starts off?
- **Hypothesis:** as in D31, most captures named "clean" break up under the hot JP70, so each clean needs a THD check. The Clean Chorus (D31) can serve a song if that song plays on the clean instance.
- **Method:** a research agent gathered the rigs, with sources in the preset JSONs. Images and Words is all six-string, standard E. In the studio the rig was a Mesa Quad Preamp into a 2:90, live a TriAxis, with a TC 2290 and a PCM70. As I Am used a Road King chosen for "a more saturated sound", one Rectifier 4x12 of V30s, "mostly dry". `screen.py` (new: a JSON list of candidate chains in, then THD, tone and limiter load, plus optional auditions) screened four rounds in `d32/`: I&W rhythm, I&W clean, ToT rhythm, and Road King cleans plus the TriAxis. `level_loop.py`, `verb_ratio.py`, `thd_bench.py` and `callback_cost.py` as in D29-D31; `audition.py` (new) renders the real presets.
- **Result (cleans, THD dB at -12 dBFS input, 110 / 330 Hz, `d32/dt-iw-clean.csv`, `d32/dt-round2.csv`):**
  - The IIC+ captures named "Clean", "80s Clean" and "Compressed Clean" measure -11 / -10, -11 / -10 and -15 / -15: breakup.
  - Road King Red Low measures -25 / -21 and Orange Low -26 / -17.
  - Clean ones: IIC+ "Yummy Clean" -50 / -41, JC-120 Ch1 Low -45 / -45.
  - The presets as built (`d32/thd-cleans.csv`): I&W Clean -35 / -38 with a `single-coil` voicing for the Ibanez's split inner coils; ToT Clean -48 / -41 after a 4 dB pad, because hard low notes broke it up at -6 dBFS input (-21 dB THD).
- **Result (captures that can't be used):** four catalog models return HTTP 400 on download: the Petrucci 90s IIC+ full rig, two Mark IV 1991 models, and the Road King II Ch1 Clean. The documented Road King's clean couldn't be used, so ToT Clean runs on a IIC+ clean, noted in its JSON.
- **Result (levels, rigsim --exact, `d32/levels.csv`):** I&W Clean -15.0, I&W Rhythm -14.0, I&W Lead -14.0, ToT Clean -15.1, As I Am -14.1 LUFS. I&W Rhythm's sides first came out 9.6 dB apart, because its TriAxis full rig runs hot; balanced with amp_db -4.8 / r_amp_db +4.8 to -17.0 / -17.0. Wet ratios against Back in Black's -12.68: -11.94, -14.12, -12.10, -13.52, -14.35. All are within 1.7 dB, after verb_db -6.5 and -5.2 on the two 2 s halls, which were 5-6.5 dB over. Limiter at 0 dB: I&W Clean 0.68 % of the time over 0.5 dB, 4.7 dB at most; ToT Clean 0.23 %, 1.6 dB; the three gain presets never.
- **Result (CPU, medians, a busy desktop, no game):** I&W Clean 0.88 ms, I&W Rhythm 1.05, As I Am 0.74, against Rule the World 0.74 in the same run.
- **Songs on the clean instance:** a song preset with `"instance": "clean"` (rig.CLEAN_SONGS) sends its PC on channel 1 and channel 2, CC 80 63, CC 81 127. GuitarMood keeps knowing the song by its channel-1 PC. `clean_chorus_ccs` switches the Clean Chorus on with the preset's settings, and `build_tails` builds its DAW tails for both instances. SW8/SW9 don't reach the clean instance, so GuitarMood shows them as empty slots there. The next heavy song's CC 81 0 brings the heavy rig back. Tests: `test_clean_songs_play_on_the_clean_instance`, and the screen-lighting test's empty-slot case.
- **Conclusion:** *hypothesis confirmed.* Six of the eight clean candidates that rendered broke up at the JP70's level, Mark IV clean (-24 / -13) included. The clean instance gives a song an always-on chorus without a new footswitch mode.
- **PC numbering (found at install):** the files first took PCs 34-38, leaving 33 to the generated Maiden Harmony, but load_rigs numbers generated presets after the last file (39), so `tone3000.py build` refused the gap at 33. The files moved to 33-37 (harmony 38), and `test_pcs_run_without_gaps` now catches a gap before build does; `tone3000.py check` doesn't.
- **Not measured:** the live rig. GuitarMood was running throughout, so nothing was installed or benched live, and the xrun bench on an idle machine (owed since D31) is still open. Whether these sound like the records is the owner's call; the auditions are `~/Music/fcb-rig/audition/d32-*.wav`. Chorus rates, delay times and EQ are estimates, because none are documented.

## D33 — The tuning buttons: TONE3000's pitch shifter is global, and only a rig start sets it

- **Question:** GuitarMood's TUNING buttons (PR #16) rewrote every preset's `pitchEnabled` / `pitchSemitones` and then reloaded each TONE3000 instance by hopping to another preset and back (a repeated PC doesn't reload, D5). Does that retune a running rig?
- **Hypothesis:** TONE3000 rereads the preset file on a Program Change (the claim in `tone3000.py tune --apply`), so the reload applies the new pitch.
- **Method:** live, by the owner: C (+1), then a rig restart, then C# (+2), then B (0). Each press saved the session before and after (SIGUSR1) and read every instance's state (`retune.instances`). Offline: the TONE3000 VST3 in pedalboard (`pitch_quantize.py`), a 220 Hz sine at `pitchSemitones` raw values a 7-bit CC can reach, the output pitch from an FFT peak (`pitch-quantize.csv`).
- **Result, live:** the presets on disk read +2 (all 39), and all six reload PCs ran, logged as `Loaded preset:` in order. After them every instance still read +1, the value it started with. On the B press the instances read +2 (the start value) with every preset at 0. The value moved only across a rig start, which builds each instance's state from its start preset (`qtractor_rig.tone3000_state`). TONE3000.md agrees: the shifter is global, an input stage before both chains. In the B run TONE3000 logged nothing after 11:02:30, so the log wait timed out (the owner's "timeout errors").
- **Result, offline:** the shifter rounds to the nearest semitone. A CC lands exactly: 58 / 61 / 63-64 / 66 / 69 = -2 / -1 / 0 / +1 / +2. The parameter is normalised (-24…24 st over 0…1).
- **Conclusion:** *hypothesis rejected.* No Program Change moves the pitch, so a retune restarts the rig (GuitarMood's `Engine._retune`: tone.csv + presets, `qtractor_rig.down` / `up`, the FCB router reconnects by itself, the playing switch is pressed again) and checks every instance in the saved session. A live CC path (`pitchSemitones` in each instance's MIDI map) would avoid the restart, and the CC values above would land. It still needs live answers: does a mapped bool (`pitchEnabled`) take CC 0 as off, or toggle on every 127? Does a PC re-apply its start values over it?
- **Not measured:** the restart path on the rig itself (tests fake it: `test_retune_restarts_the_rig_and_checks_it`), and the restart time. DAW toggles (wah, chorus, harmony, vibe) come back off, as on any start.

## D34 — Startup time: 26 s before Qtractor, nearly all of it building presets twice

- **Question:** GuitarMood took 26 s from launch to Qtractor starting (journal: launch 11:02:02, Qtractor 11:02:28; again 11:10:59 → 11:11:25), and a retune restart pays it again. Where does it go?
- **Method:** every pre-Qtractor step timed in-process, read-only, at nice 19 with the rig live (`startup-time.csv`), then cProfile of one build pass and of the imports.
- **Result:** 24 of 28 s were two full builds of all 39 presets: `qtractor_rig.build_tails` builds each to find its DAW tails, then `check_presets_match_tails` builds each again to compare. A build is pure-Python audio: `wav_read` one sample at a time (51 M `int.from_bytes` calls), `analog_echo`, `wav_write`, `reverb_tail`. Another 2.8 s was `load_rigs` at import: `_echo_scale` renders ten echo + reverb IRs per process (its lru_cache dies with the process).
- **Change:** `build_preset_and_tails` is cached on disk (`~/.cache/tone3000-rig/builds`), keyed by the rig as resolved (JSON + tone.csv), tone3000.py's source, `T3K_IR_TAIL_MAX_S` and local files' size + mtime; catalog captures are immutable by id. The preset is stored as T3KB bytes (tone3000.py runs as `__main__` and as a module). `_echo_scale` results persist in `echo-scale.json`, keyed the same way. `T3K_BUILD_CACHE=0` turns both off.
- **Result, after:** a hit is byte-identical to the build it stored (39/39 presets and tail stages); all 39 load in 0.11 s against 12.1 s to build; `load_rigs` resolves every preset identically with and without the cache. Before Qtractor: 27.9 s → 1.9 s warm, 17.3 s cold (the first start after editing tone3000.py; a tone.csv or JSON edit rebuilds only the presets it touches). The cache is ~72 MB, newest 400 files kept.
- **Not measured:** a full launch on the rig (Qtractor's own start and TONE3000's model loads, ~2 s in the journal and log). `tone3000.py build`, `tune` and rigsim share the cache, so their warm runs are faster too, but they weren't timed.

## D35 — As I Am on point, and its solo: measured against the record's guitar

- **Question:** the owner: As I Am "doesn't sound quite right", and they want the solo sound too. How far is the preset from the record, and what closes the gap?
- **References:** an AI-separated guitar stem of the album track (riff and verse 0:40-1:40; the uploader calls it "muddy", so only 250 Hz-6.3 kHz is scored) and a 50 s isolated solo, which lines up at 5:22 in the stem. The riff's lowest note is C2, so C standard, as the Songsterr track tunings say. Research (BOSS Users Group 2004, Music Player 2007): one Road King and one Rectifier 4x12 for everything, "mostly dry", effects added in the mix; tempo about 130 BPM; no settings, mics or delay times documented.
- **Method:** 1/3-octave long-term spectra, each normalised to its 100 Hz-8 kHz energy; error = RMS deviation over 250 Hz-6.3 kHz after removing the mean offset. Candidates go through `screen.py` on the owner's DI: 25 Road King mode × cab IR pairs (5 modes, 5 Rectifier/V30 IRs, a 2002 Rectifier SM57 pack among them), then an EQ grid on the best, then boosts in front of it against the solo. `as-i-am-match.csv`.
- **Result, rhythm:** the old left side (Orange High) was the honky one: +6.2 dB at 800 Hz, -4.0 at 2.5-4 kHz, error 3.65. The Red channel was closest of all 25 (2.62 into the same V30 SM57 IR); every candidate kept +2-6 dB at 800 Hz, so that part is the guitar and the mix, not the gear. +4 dB at 3.5 kHz on the cab (tone.csv eq_3k5) took it to 2.14 and closed the 2.5-4 kHz gap; a 650 Hz cut made it worse (it also cut the 500-630 Hz the record has). Now: Red High left, Red Hot-In right (a double, -2.8 dB on the right to balance), out_db 3.0: -14.0 LUFS.
- **Result, solo:** the TS9 D0 T6 L10 already on SW8 was the closest boost (1.92 alone; TS9 D3, an OD808 boost and no boost behind it; five newer captures wouldn't download, HTTP 400). The Road King Vintage Lead mode was far off (4.19). But the old SW8 + SW9 played -15.0 LUFS, quieter than the rhythm, while the record's solo sits ~3.5 dB over the riff in the stem.
- **Two builder findings:** (1) `build_block` returned an echo before applying `out_db`, so an echo's level trim was silently ignored; fixed. (2) A footswitched echo at mix 0.15 is no level stage: its out_db +3 did nothing and +7 jumped 6.9 dB. New `wet_db` echo option: dry + echoes in one IR (a unit impulse, the first echo `wet_db` under it) at mix 1, which scales like a cab. SW9 is now the solo delay *and* the lift: 462 ms (a quarter at 130 BPM), feedback 0.25, dark repeats (4.5 kHz), wet -14 dB, out_db +2. SW8 + SW9 = -11.0 LUFS, rhythm + 3 dB; error vs the solo 4.18 → 2.49. Also: rigsim's render cache key now includes tone3000.py's source, since a builder fix served the pre-fix render.
- **Not measured:** the live rig, the delay time (estimated from the tempo; the solo's echoes don't show in the onset autocorrelation, its fast lines mask them), and the stem's own colouring. Whether it sounds right is the owner's call.

## D36 — Recording the rig with OBS: a distorting desktop capture, and xrun bursts at 256

*Data:* `d36-obs-xruns.csv` (pw-top ERR deltas, live rig at quantum 256).

- **Question:** with OBS recording a webcam (Logitech BRIO, 720p60 MJPEG) and the desktop audio, the owner heard "a lot of clipping" on everything through the Scarlett (YouTube, mpv, the rig). Why, and what keeps a recording clean?
- **Method:** owner's ears for A/B, with pw-top ERR counts and float captures of the Scarlett sink monitor (overs, flat-tops, sample jumps). Ruled out in turn: digital level (no sample over 0 dBFS, flat factor 0 in the takes), the monitors (Output knob at half: still distorted), USB bandwidth (the BRIO shares the Scarlett's USB 2.0 hub chain, but streaming it at 720p60 with `ffmpeg -c copy`, the same alt setting 11, was clean).
- **Result, the distortion:** OBS open with the camera and no audio capture: clean. OBS's PulseAudio "Audio Output Capture" on the sink monitor: distorted. It runs as a 1200-frame stream against the rig's 256-frame graph; the sink's ERR rose while it ran (483 → 516). OBS's JACK Input Client linked from the sink monitor (pw-link; OBS never connects JACK ports itself) was clean, and its meter moves.
- **Result, the clicks:** what remained were bursts of Qtractor xruns at 256 while OBS ran: +32 in about 3 minutes, then 0 in the next 20 s (CSV). Qtractor's B/Q was 0.51 (2.7 ms of the 5.33 ms deadline) and the package reached 88 °C with OBS and Chromium alongside. As in L1, the bursts don't follow average load.
- **Conclusion:** record the rig through OBS's JACK source, never its PulseAudio capture. The owner chose quantum 512 (`qtractor_rig.QUANTUM`, about 5 ms more latency) over the bursts. The standalone and the benches stay at 256.
- **Result, 512 live:** before the restart, the running rig was forced to 512 with `pw-metadata -n settings 0 clock.force-quantum 512`, after +144 Qtractor xruns in about 5 minutes at 256 with OBS up. The next 20 s had 0 new ERR on Qtractor, the sink and the driver (`alsa_input.hw_USB_0`). Qtractor's B/Q was 0.44-0.46 (4.6-4.9 ms of the 10.67 ms deadline).
- **Not measured yet:** a long take at 512 with OBS recording; the round-trip latency at 512.

## D37 — A second guitar: profiles, a Guitar Match stage, and calibrating from live playing

*Data:* `d37-guitar-calibration.csv` (`guitar_calibration.py`: 4 simulated guitars × 7 reference/take pairings, the match found against the ideal one, and the level and tone left over after it).

- **Question:** the owner bought a Strandberg Boden Original N2.7: a seven-string with active Fishman POWR:D pickups (Ceramic VIII), Voice 1 "Dynamic" and Voice 2 "Precision" (higher output, tighter, more compressed) on a push/pull knob, and a 5-way switch whose positions 2 and 4 are single coils (Strandberg's POWR:D article; Thomann; Peach Guitars, cited in `rigs/guitars/`). Every preset was voiced and levelled on the JP70 (D29). How does another guitar get the rig's intended sound without 40 copies of the presets? And can it be calibrated from live playing instead of a static config?
- **Design:** one stage in front of the whole rig makes the plugged-in guitar hit the amps the way the JP70 does: **Guitar Match**, x42 fil4 (IIR, no latency) first on the Heavy track, so the heavy, clean and harmony rigs all hear it. It holds a level trim and six bands on TONE3000's EQ bands, ±6 dB each like the voicings. A guitar is a JSON profile (`guitars.py`): the repo ships the JP70 (flat) and the Boden with each voice. GuitarMood saves calibrated copies in `~/.config`, picks the active one, and moves the stage live through CC 108–114 (free on every map; 0.28 dB steps). `qtractor_rig.build` starts the session on the active guitar.
- **Hypothesis:** both differences can be measured from ordinary playing against a fingerprint of the JP70's DI takes. The level comes from how hard notes hit. The tone comes from the pickups' response, sampled at the harmonics of the notes both guitars played. (A first version compared 1/3-octave cells per register and was 4–6 dB off on the JP70 against itself, so it was rebuilt note for note.)
- **Method (`guitar_match.py`):** 171 ms frames, YIN pitch. For each note, the median level of each harmonic relative to its frame. Each harmonic search follows the last two harmonics' spacing, because the low B's 40th harmonic runs about 3 f0 sharp. Tone = a fit over the note pairs (same note, or a semitone off at half weight): difference = a per-note level + the six bands' response, so how hard each note was picked drops out. Level = the weighted median over shared notes of the per-note median attack (10 ms RMS, a rise of 9 dB in 60 ms), after the EQ's own level change. Only the JP70's DI exists, so other "guitars" are JP70 takes through a known response: an active pickup with no resonance and a Strat single coil (`pickup_voicing.py`'s LCR model, each against the JP70 bridge), and a six-band curve the stage can play exactly, each at a level offset. Ground truth is the untransformed take. "Level after" is its attack offset after the found match. "Tone after" is the 1/3-octave RMS difference, 100 Hz–6.3 kHz.
- **Result, level** (|attack offset| after the match, max over the 3 transformed guitars):
  - Against the shipped fingerprint (`ref+palm` = di-ref + di-palm-b, which is what GuitarMood uses), with a take like those: 0.5 dB, from 5.6–5.8 before.
  - The same take on both sides: 0.5 dB.
  - Different content: half B of di-ref against half A, 3.9 dB. Palm mutes against open playing, 7.7 dB, and open playing against palm mutes, 5.4 dB.
  - The attack level depends on technique, so a calibration is only as good as its likeness to the reference takes. GuitarMood asks for open strings, palm mutes and riffs, as in those takes.
- **Result, tone** (RMS dB left, mean over the transformed guitars):
  - Same phrase (di-ref on both sides): 3.13 → 1.57. The exactly playable six-band curve is recovered to 0.75 dB per band, and the LCR pickups to 2.2–2.4 dB, with the bands at the ±6 dB cap.
  - Palm on both sides: 3.15 → 3.13. Palm mutes have no harmonics above ~2 kHz to compare.
  - Different content makes it worse: half B against half A, 2.36 → 3.91, and palm against open, 2.35 → 4.46. The JP70 against itself got bands up to ±6 dB. Picking and muting move the harmonics more than the pickups do.
- **Conclusion:** *hypothesis half confirmed.*
  - The **level** is measured from playing and is the default calibration: GuitarMood's **Use level match**. Within 0.5 dB when the take resembles the reference takes.
  - The **tone** match needs the same phrase on both guitars, so it's opt-in. Calibrate the JP70 once and **Save as tone reference**; then a calibration of another guitar offers **Use level + tone**. Without a tone reference, the guitar keeps its own tone, so the Boden still sounds like a Boden.
  - Calibrating the JP70 itself measures today's input gain against the takes the presets were levelled on.
  - Not a continuous auto-gain: a stage that kept adapting would follow the picking and pump.
- **App:** `guitarmood/src/guitarmood/calibrate.py` records the guitar source with `pw-record` at the rig's quantum (512 frames; D36's distortion came from a 1200-frame stream). It reads the dry input, so the match on now doesn't skew it. It reports the level, the held peak (clip warning over −1 dBFS) and the note heard ten times a second, and stops after 30 s of playing, 120 s at most, or when you press **Done**. The GuitarMood panel (`GuitarPanel.qml`, key **G**) lists, picks, resets and deletes guitars, calibrates, and saves a result into the guitar or as a new one (another switch position or voice). Tests: `guitarmood/tests/test_guitars.py`, with synthetic plucks for pitch, same-phrase recovery and a full listen → measure → save run fed by a raw file.
- **Not measured:**
  - The real Boden: no take of it exists yet. Its shipped profiles are flat until the owner calibrates.
  - fil4's response against the model the fit uses (RBJ biquads at TONE3000's Q). The bells' bandwidth is set from that Q in octaves; the shelves keep fil4's default. Nothing was built or run live, because the owner's rig was up the whole time, so the stage's first run is the next GuitarMood start.
  - The CPU cost of fil4 (one IIR stage) and the capture on the live graph.
  - Whether `pw-record` at 512 frames stays clean alongside the rig.
  - The level's accuracy on independent content with enough notes. The halves were ~7 s of playing each, with few shared notes.

## D38 — Train of Thought gets its own rhythm and lead presets, and its own bank

*Data:* `d38/` — screen specs (`tot-rhythm*.json`, `tot-lead*.json`), screen.py's THD/tone rows
(`*-screen.csv`), spectral scores against the record (`*-score.csv`, `final-score.csv`,
`tot_score.py`), palm-mute rows (`palm-mono.csv`, `palm-rhythm.csv`, `palm-final.csv`,
`palm_screen.py` / `palm_boom.py`), levels (`levels.csv`), wet ratios (`verb-before.csv`,
`verb-after.csv`) and CPU (`callback-cost.csv`).

- **Question:** the owner: "I'm not happy with the Train of Thought patch. I need a better rhythm
  and a better lead sound." The ToT heavy patch was As I Am (D35): the Road King's Red channel,
  double-tracked, no boost, with the solo as SW8 + SW9 on the same amp. What rhythm is closest to
  the record and tighter on the owner's low B, and what dedicated lead is closer to the solo?
- **Research** (sources in the preset JSONs): one Road King Series I and a Rectifier 4x12 of V30s
  for everything, "mostly dry" (BOSS Users Group 2004, Music Player 2007). His tech names channels
  one and three with two clean, two rhythm and two lead presets (Equipboard; a later tour). Forum
  lore only: channel 4 Modern for rhythm, a lead mode for solos, "occasionally" a Tube Screamer-type
  pedal in front. No settings, mics or delay times are documented. This Dying Soul is a
  seven-string in standard B; As I Am, Honor Thy Father and In the Name of God are six-strings in
  C standard (unofficial).
- **Hypothesis:** a TS-style push in front of the Road King tightens the low B without moving the
  riff's spectrum away from the record, and a Road King lead mode with a boost scores closer to
  the solo than the rhythm amp with SW8 + SW9.
- **Method:** D35's references (the AI guitar stem's riff, 0:40-1:40, and the isolated solo) and
  scoring (1/3-octave LTAS, 250 Hz-6.3 kHz, mean offset removed), now `tot_score.py`, plus the
  5-10 kHz share ("fizz") and the 80-200 Hz share. Candidates through `screen.py` on `di-ref.wav`
  (mono chains). Low B: `palm_screen.py` (new: palm_boom.py's per-event measurement over screen.py
  candidates) and `palm_boom.py run` on the owner's palm take, summarised by `palm_lowb.py`.
  `level_loop.py`, `verb_ratio.py` and `callback_cost.py` as in D29-D32. Every render ran at nice
  19 with 2 jobs, because the owner's rig was live (`screen.py`, `level_loop.py` and
  `audition.py` gained `--jobs`; `audition.py` also `--sheet`).
- **Result, what could be screened:** the catalog's storage now answers HTTP 403 to model
  downloads, so only captures already in the local cache could render: of the Road King's 32
  modes, Red High, Red Hot-In, Red Vintage Lead, Orange High, Orange Recto-Tube, Orange Modern Lead
  and the two Low modes. The Zalt and Medium modes, the EL34 modes and the TS808 pack
  (106500) were skipped.
- **Result, rhythm** (riff error dB; fizz and low shares dB; `tot-rhythm-*.csv`):
  - 36 amp x boost pairs (Road King Red High / Hot-In / Orange High / Recto-Tube, three Dual
    Rectifiers; no boost, TS9 D0 T6 L10, Maxon OD808, Fortin 33, TS808 boost) and 9 other high-gain
    amps with the TS9 (Mark IV, Mark V, IIC+ x3, Mark VII, 5150, Dual Rectifier Rev G): the Road
    King Red channel stays closest (2.59 with any TS, 2.65 without, the next family 2.59 for the
    IIC+ Tight Rhythm and 3.0+ for the rest). With As I Am's +4 dB at 3.5 kHz on the cab, the
    TS9 versions tie As I Am (2.15-2.16): the score has a floor here, because the bench DI isn't
    the record's riff.
  - Palm-muted low notes (B1/C#2 against E2-A2): the fundamental's share falls with the TS9 and
    with tight_db, mono and as stereo builds (`palm-rhythm.csv`): no boost -22.2 dB, TS9 -22.9,
    + tight_db -3 -23.7, + tight_db -6 -24.7. in_db ±2 moved it 0.2 dB or less.
  - A 32-point EQ grid on the boosted Red channel: -2 dB at 650 Hz and 1.6 kHz with +4 at 3.5 kHz
    tied the best error (2.15) and had the least 800 Hz excess of the TS9 renders (+3.3 dB over
    the record against +4.2 flat; the TS9's mid hump), at +1 dB of fizz.
  - **ToT Rhythm as built** (TS9 always on, Red High left, Red Hot-In right at r_cab_db -3, V30
    SM57 with the grid's EQ, tight_db -3, `final-score.csv`, sides scored separately because a
    mono sum of the align wobble comb-filters): riff error 2.12 / 2.21 against As I Am's
    2.14 / 2.15; the low notes' fundamental share -23.5 against -21.8 dB (1.7 dB less boom) and
    their loudness against E2-A2 -0.4 against -1.5 LU (more even); fizz -23.5 / -24.0 against
    -25.0 / -24.9 dB, under the record riff's -22.9.
- **Result, lead** (solo error dB; `tot-lead-*.csv`):
  - 31 amp x boost pairs: the Mark IIC+ Creamy Lead was closest (1.42 with the OD808, 1.52 with
    no boost), then the Road King Orange Modern Lead (1.76 with the hot TS808, 1.77 with the TS9),
    then As I Am's solo chain (TS9 + Red High + 4 dB at 3.5 kHz, 1.92). The Red Vintage Lead mode
    was the farthest (4.1-5.0), as in D35.
  - A 48-point EQ grid on the Modern Lead: +2 dB at 3.5 kHz took it to 1.58 (hot TS808) and 1.61
    (OD808); trimming 8 kHz or adding 650 Hz / 1.6 kHz made it worse.
  - THD at 330 Hz, -12 dBFS input: Modern Lead + TS808 -7.2 dB against As I Am's solo chain -7.6
    (more saturated); Creamy Lead + OD808 -8.6.
  - **ToT Lead as built** (hot TS808 always on, Orange Modern Lead, V30 SM57 +2 dB at 3.5 kHz,
    462 ms solo delay on at load, Small Plate): solo error 2.01 against 2.49 for As I Am with
    SW8 + SW9 (both with their delay and reverb, so above the dry screen numbers); fizz -24.0
    against -26.0 dB, the record's solo -19.5.
  - The IIC+ was not chosen: it is the Images and Words lead amp (I&W Lead), and the record is all
    Road King.
- **Levels and room** (rigsim --exact): ToT Rhythm -14.0 LUFS (sides -17.04 / -17.01; Red Hot-In
  came out 3 dB hot, as in D35), ToT Lead -11.1 (rhythm + 3 dB, as the record's solo sits),
  As I Am unchanged at -14.0. Wet ratio against Back in Black: the boosted rhythm played 4.7 dB
  under (the TS9 compresses the room), so verb_db +4.5 → -1.2 dB; the lead -0.8 to -1.4 dB across
  two runs. (Back in Black itself read -12.43 and -11.79 in two runs.)
- **CPU** (callback_cost, daw-tails, nice 19 on a busy machine): ToT Rhythm median 0.62 ms, p99
  1.09; ToT Lead 0.62 / 1.55; As I Am 0.49 / 0.68; I&W Rhythm 0.49 / 0.67. The third capture
  (the TS9 in front of two amps) costs about 0.13 ms; the deadline at quantum 512 is 10.67 ms.
- **The bank:** Dream Theater splits in two (`rig.py`): bank 0 Images and Words (I&W Clean,
  Rhythm, Lead; SW4/SW5 empty), bank 1 Train of Thought (ToT Clean, ToT Rhythm, ToT Lead, and
  As I Am on SW4 for A/B). Every other bank moves up one, as in PR #17 (Maiden to 2, Legends to
  8), and GuitarMood still starts on Maiden. PCs keep their files: the new presets are 38 and 39,
  so the generated Maiden Harmony moves from 38 to 40. No flash: the router maps the pedal's
  universal addresses to the new layout.
- **Conclusion:** *hypothesis confirmed, with small margins on the rhythm.* Against the record,
  ToT Rhythm ties As I Am, and its gain is on the owner's own instrument: 1.7 dB less fundamental
  on palm-muted low notes, from the TS9 and tight_db -3. ToT Lead is a dedicated preset that is
  closer to the solo (2.01 vs 2.49), more saturated and level with the record's +3 dB, with no
  footswitch dance.
- **Not measured:** the live rig (it was in use, so nothing was built or installed), anything by
  ear (auditions: `~/Music/fcb-rig/audition/d38-*.wav`, with `d38-solo-37-as-i-am.wav` for As I
  Am's SW8 + SW9), the Road King modes whose downloads are refused, and the new guitar: every
  number is the JP70 DI, as in D29.

## D39 — A whammy on EXP A for the hardtail: which shifter, and how to switch it in cleanly

*Data:* `d39-whammy-candidates.csv` (`whammy_bench.py`: every installed shifter, offline), `d39-whammy-gain.csv` (gx_detune's shifted-path gain against shift, on both DI takes), `d39-whammy-path.csv` (`whammy_bench.py OUT path`: the chosen stage driven the way the router drives it), `d39-whammy-rigsim.csv` (dived DI through ToT Lead and Rule the World).

- **Question:** the owner: "I no longer have a whammy with that guitar [the hardtail Boden], so suddenly I need the pedal to help with dive bombs during distorted leads or wiggles during clean playing." Can EXP A be a pitch pedal, with low enough latency to play through, a dive that glides instead of stepping, and nothing changed at rest?
- **Hypothesis:** one of the installed LV2 shifters is good enough when it's only in the path while the pedal is off the toe. A 14-bit pitch bend fixes the 7-bit CC's 9.4-cent steps over −12 st.
- **Method:**
  - `experiments/lv2host.py` is a minimal offline LV2 host (ctypes, no lilv). It offers urid:map, worker:schedule (requests run after `run()`, as a host worker thread would) and boundedBlockLength. It runs each plugin's installed `.so` in 512-frame blocks at 48 kHz.
  - `whammy_bench.py` measures latency (output onset minus input onset), pitch (YIN on every pitched frame of di-ref + di-palm-b, against the input × ratio), a B1 F#2 B2 power chord (spectral correlation with the input scaled by the ratio), warble and excess AM on a held note, a 0 → −12 st glide in 1.5 s, and CPU per block.
  - Qtractor's controller handling was read from its v1.6.4 source, not guessed. A plugin `<controller type="PITCHBEND">` scales 0..0x3FFF linearly over the port (`qtractorMidiControlObserver::midiScale`), and pitch bend on the control bus reaches plugin observers as `0x2000 + value` (`qtractorMidiEngine.cpp` capture). `CONTROL14` and `NRPN` are 14-bit too.
- **Result, candidates** (latency at −2 / −12 st; pitch median |cents|; chord match; CPU per 512 frames):

  | candidate | latency ms | pitch ¢ (−2 / −12) | chord | CPU µs | note |
  |---|---|---|---|---|---|
  | gx_detune realtime | 11.2 / 10.1 | 3.3 / 1.8 | 0.79 / 0.78 | 27 | chosen |
  | gx_detune high quality | 62.7 / 69.8 | 2.3 / 4.9 | 0.91 / 0.85 | 4 (p99 106) | too late to play |
  | Rubber Band Live | 56.3 / 73.2 | 0.7 / 2.9 | 0.85 / 0.90 | 250 | too late; whole semitones + cents only |
  | Rubber Band R2 | 174 / 182 | 1.2 / 3.6 | 0.84 / 0.89 | 130 | too late |
  | x42 fat1 (offset) | 22.3 | 0.7 / — | 0.50 | 20 | ±2 st at most, one note at a time |

  - Rubber Band's LV2 ports are integers: semitones and cents can't glide on one controller.
  - gx_detune realtime warbles 0.6 cents on a held note, and its glide follows the sweep within 6 cents (median).
- **Findings that shaped the stage:**
  - **gx_detune only applies a LATENCY mode set after it starts running.** It re-plans when the port changes, but the plan reads the value its DSP last saw. That DSP doesn't run until the first re-plan, so a value set at load is never applied: after load it reports 1536 samples (high quality), and after a change of the port it reports 0 (realtime). This is `run_dsp_` → `mem_alloc` in the guitarix source. So the router moves CC 118 0 → 127 once Qtractor is up. The bench replays that sequence: 1536 after load, 0 after the move.
  - **The shifted path is not transparent at 0 st.** It's 13.5 ms late, +3.1 dB, nulls only to −9.6 dB, and loses everything above 6 kHz, because gx_detune shifts at a quarter of the sample rate. The dry path (WET 0, DRY 100) nulls to −240 dB with no delay. So at rest the stage is dry.
  - **Its gain moves with the shift:** −2.5 dB near 0 st, about 0 around −3…−5, and +1.5…+3.3 dB at −12, with the two takes within about 1.5 dB of each other (`d39-whammy-gain.csv`). WET trims it toward −0.5 dB, from the mean curve (`whammy.wet_level`). It can only cut, so near 0 st the shifted path stays about 2 dB under the dry one. The trimmed −2 / −5 / −12 st takes measure −0.34 / −0.21 / +0.39 dB against the dry take.
  - **Switching dry ↔ shifted in one block clicks.** gx_detune steps WET/DRY once a block, and the dry and shifted paths are 13 ms apart. The largest sample step was 30× the dry note's p99.9. A crossfade took it to 5× at 50 ms, 3–4× at 100 ms and 2–3× at 200 ms. 100 ms (`whammy.FADE`) keeps quick dives responsive. Steady, the shifted path is as smooth as the dry note (0.0025 against 0.0029).
- **Result, the path** (`d39-whammy-path.csv`, the router's state machine driving the plugin block by block): a slow 4 s dive to −12 st with the raw 7-bit CC stepped up to 19 cents in a block, every change over 5 cents. With the router's glide (14-bit, each 7-bit step ramped over the gap since the last), the largest step was 5 cents and no change was over 5.
- **Result, through the amps** (rigsim `--exact` on the dived DI, `d39-whammy-rigsim.csv`): ToT Lead held its level within 0.33 LU of the dry DI at −2, −5 and −12 st. Rule the World (clean) came out 1.1 / 1.6 / 0.3 LU quieter: no amp compression, and the K-weighting scores lower notes lower anyway.
- **Conclusion:** *hypothesis confirmed, with gx_detune in its realtime mode and three fixes around it.* `whammy.py` + `qtractor_rig.WHAMMY`:
  - The guitar profile's `exp_a` decides it: `whammy` on both Boden profiles, `wah` on the JP70 and by default.
  - **Placement:** the Whammy runs right after Guitar Match, so the heavy, clean and harmony rigs all get the dive and the amp distorts it. The DI track stays raw.
  - **Toe:** rest, dry and bit-exact. Leaving the toe fades in the shifted path over 100 ms while the pitch glides.
  - **Heel:** −12 st on gain and lead presets, −2 st on cleans (a clean preset, a clean scene, a clean-instance song), or the preset's own `whammy_st`.
  - **Back at the toe:** the pitch glides home, holds 250 ms (wiggles through the toe stay engaged), then fades to dry.
  - **SW6** arms and disarms it in every bank (armed when the mode comes on). The pitch is a 14-bit pitch bend with the router's glide.
- **Not measured:**
  - Anything live: the owner's rig was up the whole time.
  - The stage on Qtractor itself: the PITCHBEND controller in the session, the LATENCY move landing on both of the mono plugin's per-channel instances, and the worker thread there.
  - The round-trip latency with the stage engaged, and xruns.
  - How the 6 kHz ceiling and the ~2 dB dip near 0 st sound on cleans. On distorted presets the cab rolls off above 5 kHz anyway.
  - The FCB's own EXP A resolution and rest value. `REST_RAW` 123 assumes the toe reads 123–127.
  - The level trim is the mean of two takes, so other material may differ by about ±1 dB.

## D40 — GuitarMood's own tuner: a tenth of a cent, and why the period alone isn't enough

*Data:* `d40-tuner-accuracy.csv`: the 7 open strings B1–E4, each in tune, −7.3 and +12 cents off, with ideal strings and with wound-string stiffness (inharmonicity B = 2×10⁻⁴). For each: the median and worst |error| in cents of YIN alone and of the refined reading, after the window fills.

- **Question:** the owner asked for a "world class" tuner. SW10 opened the Fretwise bar panel. Can GuitarMood read the dry input itself, accurately enough for a seven-string's low B, and show it better?
- **Hypothesis:** YIN's period on a 171 ms window (8192 samples, about 10 periods of B1) is accurate on ideal strings. Real wound strings are stiff, so their partials run sharp and pull a period estimate sharp. Measuring the phase advance of one low harmonic over a 1024-sample hop (a phase vocoder) gives the frequency of that partial alone.
- **Method:** `guitarmood/src/guitarmood/tuner.py`. Every 1024 samples (21 ms), YIN on the last 8192 samples (Hann-windowed spectra for the refinement), then the strongest of harmonics 1–3 is refined by its phase advance and divided by its number. A refined reading more than 30 cents from YIN's falls back to YIN. Synthetic plucked strings (`tests/test_tuner.py` `string_tone`): 29 decaying partials with a pick-position comb, with noise at −80 dB.
- **Result (median over the 21 string × detune cases, then the worst case):**
  - **Ideal strings:** YIN alone 0.018 / 0.041 cents median error (worst reading 0.21). Refined 0.003 / 0.037 (worst reading 0.07).
  - **Stiff strings:** YIN alone **1.93 / 2.00** cents median error, worst reading **7.4**. Refined **0.17 / 0.17**, worst reading 0.25.
- **Conclusion:** *hypothesis confirmed.* On ideal strings the period is already good to a few hundredths of a cent. On stiff strings it reads about 2 cents sharp and swings up to 7, which is the difference between in tune and not. The phase-vocoder step keeps it under a quarter of a cent. The display takes the median of five readings (about 100 ms), holds the last note for 1.2 s after the string stops, counts ±2 cents as in tune, and marks a string tuned after 0.4 s held there.
- **The rest of the UI pass (no numbers):** a top bar (bank, guitar, tuning, rig status), a "now playing" card with the sound's record and its signal path (`RigState.chain`), switch tiles that flash on every press, and song tiles showing artist and year (`board.song_detail`) instead of repeating the name. Rendered offscreen at 1600×900, 1180×760 and 560×380.
- **Not measured:** a real guitar into the tuner. Nothing ran live, because the owner's rig was up. Also not measured: how long the tuner takes to settle on a real pluck, and the `pw-record` stream's effect on the live graph (it opens only while SW10 is on, at the rig's quantum).

## D41 — One preset per album: Dream Theater's lead and solo delay become pedals

*Data:* `d41/` — screen specs and rows for the ToT rhythm (`tot-rhythm.json`, `tot-rhythm-screen.csv`,
`tot-rhythm-score.csv`), the lead pedals into the rhythm amp (`tot-lead*.json/csv`), the I&W lead
(`iw-lead.json`, `iw-lead-screen.csv`, `iw-lead-score.csv` from `d41_vsref.py`), the final album
preset against the record (`final-score.csv`, sides), levels (`levels-rhythm.csv`, `levels-lead.csv`),
the palm bench (`palm.csv`) and CPU (`callback-cost.csv`).

- **Question:** the owner: "As I Am is just ToT rhythm or lead. We don't need all three… one preset
  per album. Different pedals for lead vs rhythm." Can one TONE3000 preset per album give the
  record's rhythm at load and its lead on a stomp, without a Program Change and without losing what
  D38 gained? And which of the new research items (the interviews below) move the sound closer?
- **Research** (cited in `36-train-of-thought.json`): Petrucci's 2006 Road King settings for "the
  last few albums" (6L6, Pentode, Bold, presence low, mids "backed off a bunch… nine and ten
  o'clock", the Vintage lead mode); his studio method (closed-back Rectifier Traditional 4x12 V30,
  SM57 + MD421 summed, Neve pre, "no compression, no EQ"; the mix used "EQ and placement"; "doesn't
  really use reverb"; quad-tracking only on Awake); no boost documented on ToT; per-song tunings.
- **Design:** the slots let one preset hold both. Slot 1 = the album's lead pedal (off), slot 2 = the
  TS9 tight push (ToT, on), slot 5 / R3 = a *lift* (an `echo` with only its dry impulse, `wet_db`
  -90, at mix 1, `out_db`), slot 6 / R4 = the solo delay (`echo2`). SW8 LEAD is the existing CC 26
  (slot 1 + slot 5 / R3), SW9 DELAY the existing CC 30 (slot 6 / R4): no new MIDI map.
- **Result, the rhythm** (riff error dB, mono left chain, `tot-rhythm-score.csv`): the D38 chain
  (TS9 + Road King Red High + V30 SM57, -2 dB 650 Hz / 1.6 kHz, +4 dB 3.5 kHz, small room) stays
  best at 2.15. The research's suggestions all scored worse against the record: dry (no room) 2.24;
  no TS9 2.42 (and boomier: D38); a broad 650 Hz cut with an 8 kHz trim 2.33-2.40, though it brings
  the 800 Hz excess from +3.3 to +1.7 dB (the record has the 500-630 Hz the cut removes, as in D35);
  two-mic Rectifier IRs (SM57 + PG27, SM57 + M160, Mesa Rectifier) 3.41-4.21 and 4-7 dB fizzier.
  No MD421 IR and no Road King 6L6/Pentode/Bold-labelled capture is cached; the catalog refuses
  downloads (HTTP 403, D38), so those weren't tried.
- **Result, the lead** (solo error dB, `tot-lead-score.csv`): the lead pedals *into the rhythm amp*.
  A hot TS808 with a pre-model mid push (-2 / 0 / +3 / +2 / 0 / -2 dB at 100 / 250 / 650 / 1.6k /
  3.5k / 8k: Petrucci's "more gain and more mids") scores 1.43; a TS9 D0 or D2 T7 with the push
  1.42-1.43; no pedal 2.00; the same pedals without the push 1.62-1.77. That beats the dedicated ToT
  Lead preset (Orange Modern Lead, 2.01) and As I Am's SW8 + SW9 (2.49), and ties D38's best (IIC+
  Creamy Lead + OD808, 1.42), on the album's own amp. The TS808 is the LEAD pedal (steady THD across
  input levels; the TS9 D0 + push jumped to -1.3 dB THD at -3 dBFS).
- **Result, Images and Words** (no record reference exists: the job's video.wav is a Mark V tutorial,
  so the target is the old I&W Lead render, `d41_vsref.py`): the TS9 push with the same mid push
  into the IIC+ Tight Rhythm lands 0.72 dB from the old I&W Lead (flat 0.79, the bare rhythm 1.35);
  into the TriAxis full rig 1.73. LEAD = the TS9 push with the mid push on both sides.
- **The lift:** TONE3000 plays a single-impulse IR 18.9 dB down at `out_db` 0 (JUCE's fixed IR
  normalisation; a lift at +2.5 first played 16.4 dB *under* the rhythm), so the lift's `out_db` is
  +21.9, measured with a what-if sheet that sets `boost_on` and `echo_on`.
- **Result, as built** (rigsim --exact; `final-score.csv` scores each side): rhythm -14.0 LUFS for
  both albums (ToT out_db 4.4 -> 4.6); LEAD on -11.1 (I&W, +2.9 dB) and -11.2 (ToT, +2.8 dB). Train of
  Thought's rhythm scores 2.12 / 2.12 against the riff (ToT Rhythm 2.12 / 2.21, As I Am 2.14 / 2.15)
  and its LEAD 1.42 / 1.46 against the solo. Fizz (5-10 kHz share) rhythm -23.5 / -23.4 dB (record
  riff -22.9), lead -22.7 (record solo -19.5). Low B (`palm.csv`, the owner's palm take): the
  fundamental's share -24.5 dB (ToT Rhythm -23.5, As I Am -21.8), low notes +0.5 LU against E2-A2
  (ToT Rhythm -0.4). CPU at load: median 0.69 / p99 0.98 ms (ToT), 0.39 / 0.68 ms (I&W), worst block
  26 % of the 5.33 ms deadline.
- **Conclusion:** *one preset per album works and measures better.* The bank is again one Dream Theater
  bank (0): SW1 Images and Words, SW2 I&W Clean, SW3 Train of Thought, SW4 ToT Clean; SW8 LEAD, SW9
  DELAY; the other banks shift back down one (Maiden 1 … Legends 7), PCs 33-36, harmony 37. I&W Rhythm,
  I&W Lead, As I Am, ToT Rhythm and ToT Lead are in `rigs/archive`. GuitarMood draws the LEAD pedal and
  the lift (as "Lift +3.0 dB") with the SW8 badge and the delay with SW9.
- **Not measured:** anything live or by ear; the delay's level with LEAD (DELAY adds its wet share on
  top); CPU with the pedals on (the toggled 2.1-2.3 s delay IR stays inside TONE3000, as D38's did);
  I&W against its record; the Road King modes and IRs the catalog won't serve.
- **Maiden, the same model** (the owner: "the same thing for the Iron Maiden bank"; data
  `maiden-levels-rhythm.csv`, `maiden-levels-lead.csv`, `callback-cost.csv`): the Maiden bank stops
  being a scene bank. SW1 MAIDEN HEAVY loads the heavy preset (rhythm) and its generated harmony
  partner on ch 3 (`rig.HARMONY_PARTNERS`); SW2 MAIDEN CLEAN and SW3 MAIDEN ACOUSTIC play on the clean
  instance like the Dream Theater cleans (their `scene` kinds still pick the instance and generate
  the harmony partner); SW7 HARMONY stays; SW8 LEAD = Gers' GE-7 mid boost (slot 1, the old SW8 lead
  boost) + the lift (slot 5 / R3); SW9 DELAY = The Evil That Men Do delay moved to slot 6 / R4. The
  switch budget has no room for the Can I Play with Madness delay (retired, its settings kept in the
  preset's notes) or CRUNCH (the old CC 80 = 48 input cut is what the guitar's volume knob does).
  GuitarMood sends the song's harmony key and solo echo time on the Maiden song's PC, as the helper
  already did. Levels: rhythm -14.0 LUFS, LEAD -11.5 (+2.5 dB; the old SOLO scene's +2 dB DAW block
  and input push can't be rendered, so they weren't compared). CPU at load: median 0.35 / p99 0.62 ms,
  worst block 13 % of the deadline. The scene machinery stays in the code (`rig.SCENE_BANK_NUMBERS`).
  Not measured: the GE-7 lead against the old SOLO scene by ear; PC gaps when switching between the
  Maiden songs (scenes switched with no PC, D5: a PC leaves a 60-170 ms hole).

## D42 — Octavarium: the third album preset, Road King with the Mark IV it "reintroduced"

*Data:* `d42/` — the spec generator (`oct_spec.py`), the stereo rhythm screen (`oct-rhythm.json`,
`oct-rhythm-screen.csv`), each amp alone, rhythm and with the LEAD pedal (`oct-mono.json`,
`oct-mono-screen.csv`), levels (`levels-rhythm.csv`, `levels-lead.csv`, the LEAD what-if sheet from
`lead_sheet.py`), wet ratios (`verb.csv`), the palm bench (`palm.csv`) and CPU (`callback-cost.csv`).

- **Question:** the owner (GuitarMood VIBE): "Dream Theater - Octavarium (2005): Petrucci rhythm at
  load, his Octavarium lead as the LEAD pedal and the solo delay as DELAY. Put it on the Dream Theater
  bank, SW5." What does the record document, and which cached captures can play it?
- **Research** (cited in `37-octavarium.json`): Petrucci, Music Player 2007: "Octavarium was also
  mostly Road King, but I reintroduced the Mark 4 and [added] the Lone Star", at the Hit Factory, and
  the first album with the DiMarzio D Sonic in the bridge. His 2006 Road King settings for "the last
  few albums" (D41). Forum only: Lone Star for the cleans, the title track's ending solo "sounds pretty
  mark-ish". Undocumented: which parts were Mark IV, cab, mics, pedals, delay times, tunings. Tempo:
  about 125 BPM for the title track (an automated estimate).
- **Hypothesis:** Train of Thought's album chain (D41) is the right base for "mostly Road King", and a
  Mark IV capture on the other side of the double can stand for the Mark IV without breaking the pair:
  the same gain, its own mids.
- **Method:** TONE3000 downloads were not signed in, so only cached captures: four right-side
  candidates against the Road King Red High left (the ToT pair as control; Mark V Ch3 MK-IV mode HG
  bal into the V30 SM57; Mark IV High Gain full rig; Mark IV "Petrucci IIC+ Crunch" full rig), each with
  and without the TS9 push, through `screen.py` on `di-ref.wav`, then every amp alone (mono) for its
  own THD and tone, with and without D41's TS808 + mid push LEAD pedal. Then `level_loop.py`, a LEAD
  what-if sheet, `verb_ratio.py`, `palm_boom.py` on the owner's palm take and `callback_cost.py`. All at
  nice 19 with 2 jobs; the owner's rig was live.
- **Result, the amps** (mono, with the TS9; THD dB at -12 dBFS, 110 / 330 Hz; band shares dB):
  - Road King Red High: -19.5 / -8.8, mid -8.3, presence -4.3, centroid 1585 Hz.
  - Mark IV High Gain full rig: -22.2 / -8.6, mid -5.3, presence -6.3, centroid 1360 Hz: the same
    gain, 3 dB more mids and darker. It plays 12 dB hotter than the Road King at the same input.
  - Mark V MK-IV mode: -5.0 dB THD at 110 Hz (the low notes break up hard) and a -13.4 dB low band.
  - Mark IV Petrucci IIC+ Crunch: -10.6 dB THD at 330 Hz and centroid 2239 Hz: a brighter crunch.
  - Chosen: Road King left, Mark IV High Gain right (the TS9 in front of both, as on ToT).
- **Result, as built** (rigsim --exact): rhythm -14.0 LUFS (out_db 4.4; sides -17.02 / -17.00 after
  r_amp_db -17), LEAD -11.2 (+2.8 dB; sides -14.2 / -14.2). Wet ratio -12.87 dB against Back in Black's
  -12.68 (-0.19; ToT -13.06 in the same run). Palm bench (owner's take): the low notes' fundamental share
  -26.8 dB against ToT's -24.5 (less boom), low notes +0.9 LU against E2-A2 (ToT +0.5), palm-note span
  13.1 against 15.4 LU. CPU at load (daw-tails, the live rig running beside it, so absolute times are
  2x D41's): median 1.51 / p99 4.13 ms against ToT 1.60 / 4.04 in the same run.
- **Board:** bank 0 SW5 = PC 37; the generated Maiden Harmony moves from 37 to 38. No bank or preset
  moved.
- **Conclusion:** *partly tested.* The pair holds together (same gain, balanced sides, the house room,
  less low-B boom than ToT), and it gives the album the Mark IV the interview documents. Whether it is
  closer to the record than Train of Thought's chain is not measured: no Octavarium reference was scored.
- **Not measured:** the record (no stem or isolated solo of Octavarium was available); anything live
  or by ear (auditions: `~/Music/fcb-rig/audition/oct-rhythm-*.wav`); the delay time (480 ms is a
  quarter at the estimated 125 BPM); DELAY's level with LEAD on; the Lone Star, Road King
  6L6/Pentode/Bold and Mark IV lead-channel captures, which aren't in the cache.

## D43 — Python, Bun or Rust for the control plane: what each costs the player

*Code and raw data:* `lang_bench/` (python/, bun/, rust/, ui/, data/). Summaries: `data/summary-router.csv`, `data/replay-timing.csv`, `data/offline-*.csv`, `data/summary-tuner-match.csv`, `data/echo-match.csv`, `data/ui-summary.jsonl`, `data/live-guitarmood*.csv`; background load: `data/err-log.csv`, `data/load-log.csv`.

- **Question:** the owner suspects Python is the wrong language and asked for data on switching to Bun (latest, AOT) or Rust. Where does Python's cost reach the player?
- **Hypothesis:** nowhere audible. Python never runs in the audio thread; the deadline is 10.67 ms per 512-frame block, and a control message costs tens to hundreds of µs whatever the language. Python's real costs are offline (pure-Python sample loops) and memory.
- **Assumptions:** "blaze" matches no Rust UI toolkit as of Dec 2026 (closest names: GlazeUI 0.1, an early iced-like toy; Halcyon, announced Nov 2026). Benchmarked instead: **Slint 1.19** (native Rust, declarative like QML) and Qt's C++ `qml` runner as the stand-in for **cxx-qt / Qt Bridge for Rust** (those keep the QML; their UI cost is Qt's). Bun: **1.4.5** `--compile` (bundles JavaScriptCore with its JIT), `--compile --bytecode`, and **1.4.6-canary.1 `--compile --aot`** (experimental real AOT: machine code, no JIT; bun:ffi works). Rust 1.100.1. Python 3.13.16, alsa-midi 1.0.4, numpy 2.5.5, PySide6 6.11.2.
- **Method:**
  - *Ports, verified:* `fcb_router.Translator` + `whammy.Whammy` ported line for line (Python's round-half-even kept), driven by one deterministic 20 807-action trace (every address, stray ch 16, EXP B taper, EXP A wah and whammy glides, fades, holds, arming, dive changes): **Rust and all three Bun builds print byte-identical MIDI to Python.** The router loop: Rust `alsa` crate; Bun via bun:ffi to libasound + libc `poll`. Tuner (YIN + phase refinement, own FFT in TS, realfft in Rust) on di-ref.wav + 7 synthetic stiff strings, 1358 hops: **0 gate/pitch-decision mismatches, max 7×10⁻¹² cents** vs Python. `analog_echo` + `wav_write`: **5/5 IRs byte-identical** in every port.
  - *Router latency:* one Rust probe with its own two ALSA clients (never the FCB/Qtractor ports): 10 000 presses round robin over the 87 mapped switches (1 ms apart; each whole burst checked), 10 000 EXP B CCs at 100 Hz (each value checked), 6 000 EXP A CCs at 100 Hz in whammy mode. Router CPU from `/proc/PID/task/*/schedstat`. Routers and probe at normal priority (brief latency runs); everything CPU-heavy at nice 19. Python = the real `fcb_router.Router`, unchanged, on the probe's ports.
  - *Live GuitarMood:* 90 s passive `/proc` + `pw-top` sampling of the owner's running instance. *UI:* a second GuitarMood (display only, offscreen QPA, EXP A replayed at 100 Hz) and the same minimal window (title, EXP meter, value; 800×480) in PySide6+QML, Qt C++ `qml`, Slint (software renderer), WebKitGTK 4.1 (GTK broadway, the engine webview-bun/Electrobun use) and Bun.WebView (headless Chrome over CDP: Bun's only built-in webview on Linux). 15 s idle, 15 s at 100 Hz, process tree summed.
- **Result — router (µs; startup = exec → its port exists, layout loaded from JSON):**

  | | startup | PSS | press p50 / p99 / max | EXP B p50 / p99 / max | idle CPU, wakeups/s | CPU per press / per EXP B CC |
  |---|---|---|---|---|---|---|
  | direct link (no router) | — | — | 3 / 30 / 108 | — | — | — |
  | Rust | 1.8 ms | 0.8 MB | 29 / 253 / 620 | 95 / 293 / 2 122 | 0.011 %, 19 | 22 / 19 |
  | Bun AOT (canary) | 5.1 ms | 25 MB | 32 / 252 / 952 | 91 / 379 / 8 833 | 0.020 %, 19 | 29 / 46 |
  | Bun bytecode | 8.9 ms | 45 MB | 32 / 254 / 5 416 | 82 / 363 / 5 888 | 0.041 %, 22 | 31 / 42 |
  | Bun JIT | 11.8 ms | 46 MB | 25 / 199 / 7 034 | 84 / 390 / 3 645 | 0.029 %, 21 | 27 / 46 |
  | Python (as shipped) | 126 ms (479 ms with `rig.py layout`) | 14 MB (RSS 24) | 172 / 1 198 / 9 006 | 187 / 1 325 / 19 453 | **1.85 %, 971** | 218 / 363 |
  | Python, poll fixed | 154 ms | 14 MB | 242 / 1 728 / 16 334 | 231 / 1 160 / 13 491 | 0.08 %, 35 | 279 / 212 |

  Whammy (EXP A at 100 Hz): pedal → first pitch bend p50 4.1–4.5 ms and pitch-bend spacing p99 6.0–6.3 ms in **every** language: that is the design's 4 ms glide tick, not the language. Pure translation (no ALSA, `replay-timing.csv`): Python 1.0–1.8 µs/action, Bun 73–163 ns, Rust 21–40 ns.
- **Result — a bug, not the language:** alsa-midi 1.0.4 (the latest) passes `event_input`'s timeout in *seconds* to `select.poll`, which takes *milliseconds*: the router's 0.25 s wait is a 1 ms busy poll. The live GuitarMood's router thread woke **958×/s** and used 1.65 % of a core of its 2.29 % total. Patched (`py_router.py --fix-poll`): 35 wakeups/s, 0.08 %.
- **Result — DSP and build kernels (best/median ms; the second pass ran all languages under the same load):**
  - Tuner, per 1024-sample hop (21.3 ms of audio): Python 0.78 median, p99 2.0 (0.35 on the quieter first pass); Bun 0.62–0.65, p99 1.2–1.3 (my TS radix-2 FFT is slower than numpy's pocketfft); Rust 0.11, p99 0.21. Even Python's p99 is under 10 % of the hop.
  - `analog_echo`, five rig echoes: Python 55–110 ms each (343 ms total); Bun JIT 33 ms total; Bun AOT 8.8 ms; Rust 6.4 ms.
  - Python only: `wav_read` (24-bit, pure Python) 40 ms vs guitar_match's numpy `read_wav` 1.5 ms on the same file (26×); `reverb_tail` 85 ms; a cold build 113 ms median per preset, 14.6 s for all 41 (the D34 cache makes warm builds 0.11 s); `load_rigs` cold 5.6 s (10 echo-scale renders); `fingerprint` 209 ms for 15 s of DI.
- **Result — UI (CPU % of one core, process tree; first frame = spawn → first frame swapped/loaded):**

  | | idle CPU | 100 Hz stream CPU | PSS (RSS) | first frame | size on disk |
  |---|---|---|---|---|---|
  | Live GuitarMood (on screen, router inside) | 2.29 % (0.6 % without the poll bug) | — | 186 MB (269), 31 threads | — | CPython 115 MB + venv 299 MB (PySide6 232) |
  | GuitarMood, display only, offscreen | 0.35 % | 22.9 % | 131 MB (172) | 0.43–0.64 s | same |
  | Minimal QML, PySide6 | 0.0 % | 4.1 % | 62 MB (94) | 0.18–0.37 s | same |
  | Minimal QML, Qt C++ runner (≈ cxx-qt) | 0.0 % | 4.0 % | 30 MB (74) | not captured | Qt libs (system) |
  | Minimal Slint (Rust) | 0.0 % | 1.1 % | 6.6 MB (11) | 0.03 s | 6.6 MB binary |
  | Minimal WebKitGTK (≈ webview-bun) | 0.0 % | 11.5 % | 161 MB (348), 6 procs | 0.6–0.9 s | + Bun 72–109 MB |
  | Minimal Bun.WebView (headless Chrome) | 0.4 % | 18.8 % | 231 MB (1160), 13 procs | 0.3–0.4 s | + Chromium 389 MB |

  The router alone: Rust binary 0.37 MB, Bun 72 MB (AOT) / 109 MB (JIT).
- **What it means for the player:**
  - *Stomp to sound:* a press reaches Qtractor 0.17 ms after the FCB's message with Python, 0.03 ms with Rust or Bun. Qtractor applies MIDI once per 10.67 ms block, so the press lands in the same block or the next one either way: the 0.14 ms difference moves 1.3 % of presses by one block. Python's p99 (1.2–1.7 ms) and max (9–19 ms, under the background load below) still fit inside one block; the worst case costs one block, as Bun's 5–9 ms maxima would. The FCB's own 31.25 kbaud DIN and USB-MIDI path is ~1–3 ms per message, larger than any router difference.
  - *Whammy:* identical in all three (4 ms glide tick, applied per 10.67 ms block).
  - *CPU and heat:* the shipped Python router costs ~1.6 % of a core in busy-polling and ~1 000 wakeups/s (which keep a core out of deep idle on a laptop that throttles at ~100 °C). That is a one-line fix in the library call, not a rewrite. The UI's own cost while an EXP pedal streams (23 % of a core for the full board, offscreen software rendering) is the biggest control-plane number; a minimal QML window costs 4 % from Python and from C++ alike, so it is the board's QML work, not Python. Slint did the minimal window for 1 %.
  - *Startup:* the router's own start is 0.13 s (Python) vs 2–12 ms; the 0.5 s Python spends on `rig.py layout` and the D34 build are the startup, and they run before Qtractor, not while playing.
- **Conclusion:** *hypothesis confirmed for the live path.* No measured Python cost adds audible latency: every router difference is a fraction of one 10.67 ms block, below the pedal's own MIDI wire time. Python measurably costs (1) ~1.6 % CPU and 1 000 wakeups/s from an alsa-midi timeout bug, fixable in one line; (2) memory: 186 MB PSS for the live app vs ~7 MB for a Slint window; (3) offline time: pure-Python sample loops are 10–50× slower than numpy or Rust (echo 343 ms vs 6 ms; cold build 14.6 s), already hidden by the D34 cache and fixable with numpy where it matters. A rewrite buys: router 0.14 ms faster at p50 (not audible), ~1.8 % of a core and ~160 MB of RAM back, a 14 s cold build down to well under a second, and a smaller install. Bun AOT is close to Rust on the router and the echo kernel but pays 25–46 MB per process, and its Linux UI options (WebKitGTK, headless Chrome) cost 3–4× more CPU and 2–4× more memory than QML. Rust + Slint is the lean option; Rust + cxx-qt keeps the QML for the same UI cost as now. Recommended first: fix the alsa-midi poll timeout (or a 10-line ctypes/cffi loop), vectorise `wav_read`/`analog_echo`/`reverb_tail` with numpy, and keep Python.
- **Confounds and xruns, honestly:**
  - The machine was not quiet. From ~17:15 a Plex transcode ran at 100–157 % CPU on this laptop, another agent ran two nice-19 screen jobs at 100 % each, and the package sat at 92–100 °C. Qtractor's ERR climbed from 26 to ~8 800 (driver 1 163 → 3 235) by 17:41, and Qtractor was restarted twice by other sessions (17:10 and before 17:45). Only the Rust router run (17:12–17:16) predates the transcode, so **the router tails (p99/max) and the per-run ERR deltas are not a language effect**. The p50s and CPU-per-event are the comparable numbers; the tuner and echo kernels were re-run back to back under the same load.
  - My own: the first full `cargo build` (all cores, nice 19) coincided with ERR 0 → 9, and the Slint build's fat-LTO link (nice 19, -j2) with a 115-xrun burst at 17:08:34–17:09:05 (B/Q 0.45 → ~1.0, package 96–97 °C). Plex Media Server restarted a minute later, so I can't separate the causes, but builds at nice 19 do not protect the rig: they heat the package and Qtractor's DSP slows. I stopped building after that.
  - The ERR log stopped updating at 17:41:15 (the UI runs after that aren't covered); `errcheck` at 17:45 read Qtractor ERR 1 070 on a restarted Qtractor.
- **Not measured:** an interleaved rerun under identical load (`bench_interleaved.py` is written, not run), and closed-loop throughput (the open-loop flood overran every router's input FIFO: ENOSPC — the Python router would raise and restart there too; the fixed probe isn't rebuilt). On-screen (GPU, Wayland) UI CPU: all UI numbers are offscreen software rendering, and Bun.WebView is headless only. cxx-qt itself (the Qt runner stands in). The Qt runner's first frame. Rig impact per language: confounded, above. Nothing was sent to the live FCB/Qtractor ports; `~/.config/TONE3000` and `rig.qtr` were not touched.

## D44 — The three fixes D43 pointed at: the board while a pedal streams, preset builds, rig start

- **Question:** D43 found Python's control-plane cost was not audible. The real costs were the full board at 23 % of a core while an EXP pedal streams, a 14.6 s cold preset build, and a slow start. Can targeted fixes close them, before considering Rust or Bun?
- **Method:**
  - **UI:** GuitarMood display-only, offscreen, fed `ui/exp_stream.py` (3 s idle, then CC 27 at 100 Hz). Per-thread CPU over 10 s, from /proc by PID. main (89bcfd4) against this branch, same machine, back to back. Frames counted with `frameSwapped`.
  - **Build:** cProfile of `tone3000.build` with the cache off.
  - **Gate:** every preset and DAW tail built with the old and the new code, block UUIDs made deterministic, compared byte for byte. A control built the old code twice.
  - **Start:** each pre-Qtractor step timed on a scratch copy of the presets folder.
- **Result, UI:**
  - **Pedal streaming:** 14.5 % → **6.7 %** of a core.
  - **Idle:** 1.77 % → 0.42 %, and zero frames after startup, where it drew about 9 a second before.
  - **Causes:**
    - Every EXP CC and every whammy glide step (250 Hz) rebuilt the whole board snapshot: banks, switches, gear, covers. QML then re-created every tile and pedal. The pedals now ride their own small `pedals` property.
    - The pedal meter animated each value, which kept it drawing every frame.
    - The VIBE poll republished every second even when nothing had changed. It now republishes on change only, and polls every 15 s unless a job runs or the panel is open.
- **Result, build** (cProfile): `wav_read` 20 s and `wav_write` 11 s of a 48 s profiled build, then the max/abs and normalise sums in `analog_echo` and the `resample` loop.
  - numpy versions keep the same operations in the same order: `rint` is round-half-even like `round()`, and the BBD recursion stays a loop.
  - All 54 presets and tails were **byte-identical** to the old code (the control: 54/54).
  - A cold build of everything went **16.7 s → 3.9 s**.
  - `tone3000.py` and `qtractor_rig.py` now declare numpy (GuitarMood already ships it). It's imported inside the functions, so the CLI's other commands don't load it.
- **Result, start:**
  - `juce_b64decode`, a per-character loop over the 3.7 M-character TONE3000 state, ran once per instance (3 × ~0.7 s). It's now numpy (70 ms) and cached, so the session is written in 0.34 s instead of about 1 s.
  - The 2.8 s numpy import in D43 was a cold disk cache: warm, `import guitarmood.app` is 0.2 s with numpy at 46 ms. Lazy imports would save nothing, since a rig start needs numpy anyway.
  - The first start after this merge rebuilds every preset once, because the build cache is keyed on tone3000.py's source: about 4 s cold, 28 s with the old code.
- **Conclusion:**
  - The streaming cost halved, idle redraws stopped, and builds are 4× faster, all without a new language.
  - What remains while streaming (about 6 %) is mostly QML redrawing on the main thread at the pedal's rate. Rust/Slint measured about 1 % for a minimal window in D43. Revisit only if the live number on the real GPU path stays high.
- **Not measured:** the live rig. The offscreen QPA renders in software, while the real screen uses the GPU (scene-graph thread), so the live figures will differ.

## D45 — A noise gate for the Boden: in front of the amps, set from each guitar's own noise

- **Question:** the Strandberg Boden (Fishman POWR:D, Voice 2) plays "a lot of noise by default" through the gain presets. TONE3000's own gate is on at −60 dB in every preset. Why doesn't it catch the noise, and what gate does?
- **Hypothesis:** the gate is set for the JP70's level. Voice 2's calibrated match adds +8.7 dB (D37), so the Boden's idle noise reaches TONE3000 at the gate's threshold and holds it open. A gate on the raw guitar, before Guitar Match, with its threshold measured from each guitar's idle noise, would close on the noise and leave the notes alone.
- **Method:**
  - **Captures:** the dry input (`pw-record` of the Scarlett's guitar source) while the owner played, 12 s. The idle noise is the quiet windows of that take, 3.5 s (`~/Music/fcb-rig/audition/d45-boden-voice2-*.wav`).
  - **Levels:** 50 ms RMS windows, the units of GuitarMood's input meter.
  - **Plugins:** each candidate run offline through the installed `.so` with `experiments/lv2host.py`, using the session's own port values (`qtractor_rig.gate_params`).
  - **Bench:** `experiments/gate_bench.py`.
  - **Controller mapping:** read from Qtractor 1.6.4's source (`qtractorMidiControlObserver::valueFromScale`).
- **Result, the noise:**
  - **Floor:** the idle input sits at −70 to −64 dBFS (loud end −64.3; −61.5 when measured from gaps between notes, decays included). Playing sits around −30 and peaks at −10.
  - **Spectrum:** mostly hum and buzz. 20–200 Hz holds half the power, with lines at 180, 60 and 120 Hz. 4–20 kHz is −20 dB.
  - **TONE3000's gate:** +8.7 dB puts the noise at about −59 dBFS at TONE3000's input, at the −60 dB threshold.
- **Result, the plugin:**
  - **guitarix `gx_expander`** has a dB threshold, but it took 0.4–0.6 s to close after a note, even at its fastest release. On the played take it never closed in a gap. Rejected.
  - **LSP Gate Stereo** (RMS sidechain at 10 ms reactivity, 1 ms attack, 40 ms hold, 100 ms release, −80 dB reduction, no lookahead) closes within about 300 ms of a phrase ending. It reports 0 latency and costs 5.8 µs a block (p99 8.8 µs).
  - **Threshold port:** linear gain, so a linear CC is useless near −60 dB. With `logarithmic=1`, Qtractor maps a CC to (cc/127)³ of the range, 2–3 dB a step around −60 dB.
  - **Hysteresis:** its threshold and zone sizes are relative to the open threshold. An absolute value (−64 dB) read as about −120 dB and kept the gate open after the first note.
- **Result, threshold vs reduction** (played take, [d45_gate_sweep.csv](d45_gate_sweep.csv)): the noise windows start to drop at −57 dB, are down 26 dB at −54 and 72 dB at −51. Decays (−54 to −45 dBFS) are untouched down to −48, and lose 9 dB at −45. Playing changes by less than 0.3 dB.
- **Result, margin over the idle noise's loud end** (a phrase, then idle; [d45_gate_margin.csv](d45_gate_margin.csv)):

  | margin | threshold | idle median | worst window |
  |---|---|---|---|
  | +4 dB | −59.3 | −55.7 dB | −0.3 dB (open) |
  | +6 dB | −57.4 | −72 dB | −6.2 dB (reopens) |
  | +8 dB | −55.6 | −72 dB | −25.4 dB |
  | **+10 dB** | **−53.9** | **−72 dB** | **−54.2 dB** |
  | +12 dB | −52.3 | −72 dB | −71.1 dB |

  A sidechain high-pass (100 or 200 Hz) didn't help: it lowered the low notes' decays along with the hum, and cut decays sooner.
- **Conclusion:**
  - **The stage:** a **Guitar Gate** is first on the Heavy track, before Guitar Match, so every rig hears the gated guitar and its threshold is in input-meter units.
  - **The threshold:** each guitar, each voice, keeps a `gate` with the threshold set **10 dB over its idle noise's loud end** (p90 of 50 ms windows, strings muted). GuitarMood's **Measure noise** listens 3 s, refuses a take where a string rang, saves the gate and sends CC 119 live.
  - **Defaults:** an unmeasured guitar plays at −66 dB. The Boden's Voice 2 from this take: −54.3 dB.
  - **TONE3000's gate** stays as it was.
- **Not measured yet:**
  - The gate in the live rig. Qtractor's controller mapping is read from source, not seen moving the port.
  - The Boden's Voice 1, and the JP70's own idle noise (its DI files have no long silences).
  - How the gate's close sounds on long sustained leads through a high-gain preset. The decay numbers are on the dry input.

## D46 — Calibrating a guitar that isn't in B standard

- **Question:** the owner has six of the Boden's seven strings in C standard. Can GuitarMood's calibration (D37) still match the level?
- **Hypothesis:** the level comes from attacks of the *same note* on both guitars. Tuned off B standard, the open strings share almost no exact notes with the JP70's take, so the level falls back to "all attacks". That fallback depends on what was played: it gave the Boden's first calibration its "no note was picked on both guitars" warning and its "low" rating.
- **Method:** synthetic plucked strings (the test suite's `plucks`). The "JP70" plays B standard 6 dB harder; the new guitar plays B standard, C standard on six strings, or those six plus a low B. Each runs through `guitar_match.compare` / `calibrate` before and after the change.
- **Result:**

  | new guitar's tuning | before: level (want −6.0) / notes paired | after: level / notes paired |
  |---|---|---|
  | B standard | −6.25 / 7 | −6.25 / 7 |
  | C standard, six strings | −5.92 / **1** (fallback, warning) | −6.69 / 6, good |
  | C standard + low B | −6.88 / 2 | −5.64 / 7, good |

- **Change:** `note_level` pairs each note with the same note on the reference first. Failing that, it pairs with the reference notes a semitone away (half weight), then two (quarter weight). The tone pairing (`pairs`) already allowed a semitone. The calibration instructions no longer say "low B to high E".
- **Not measured:** a real take in C standard against the JP70 reference.

## D47 — The whammy's glide was rebuilding the whole board

- **Question:** live after D44, GuitarMood took 11 % of a core on average (19 % at peak) while the owner rocked EXP A as a whammy (60 s sample, 400 EXP A CCs). It was 0.5 % idle. Where does that go, and is it Python?
- **Method:**
  - **Bench:** `experiments/pedal_bench.py` runs the real app offscreen with no rig, on the Boden (EXP A = whammy).
  - **Simulated router:** a thread plays the router's part. It holds `whammy.Whammy`, armed, sweeps EXP A heel to toe at 100 Hz and ticks the glide every 4 ms (`whammy.TICK`). Each burst goes to `Engine._routed`, as `fcb_router` sends it.
  - **Measured:** process CPU and CPU per thread, calls into the UI thread, and context switches over 10 s, three runs each, alternating ([d47_pedal_stream.csv](d47_pedal_stream.csv)).
  - **Isolating the cost:** two variants. One has no pedal at all. The other streams the pedal with its readouts frozen, so no redraws.
- **Result:**
  - **The UI thread's work:** every router event was its own queued call into the UI thread. The glide sends a pitch bend, WET/DRY CCs and a status every 4 ms, about **525 calls a second**.
  - **The board rebuilds:** `_on_event` counted only EXP A/B as pedals. So the whammy's WET/DRY CCs (116/117) marked the *whole board* dirty: a full snapshot and every tile re-created, 30 times a second while it glided. D44 had removed that same path for EXP alone.
  - **Before:** 12.8 % (12.3–13.2).
  - **Calls coalesced only:** pedal-only bursts keep just their newest value per pedal, and the board's 30 Hz timer takes them. 525 → 114 calls a second and half the context switches, but still 10.6 %.
  - **With frozen readouts:** the UI thread still used 6.7 %. That was the WET/DRY rebuild.
  - **Both fixes:** **5.9 %** (5.7–6.1). The UI thread is at 4.7 %, which is the pedal readouts redrawing at 30 Hz in software. The router thread is at 1.2 %.
  - **Idle:** unchanged at 0.4 %.
- **Conclusion:**
  - The cost was two avoidable paths in the app, not the language.
  - Any burst that isn't only pedal values (a press, arming the whammy) first sends the held values in order, so a press never overtakes a pedal move.
  - The audio path is untouched: the router still sends every glide step to Qtractor at 250 Hz.
- **Not measured yet:** the live number on the real GPU path with the owner's pedal.

## D48 — Does the whammy cause the xruns?

- **Question:** after D45's restart, Qtractor logged 6 xruns in about 15 minutes. Qtractor's CPU jumps from about 30 % to 70 % while the whammy shifts. Is the whammy behind the xruns?
- **Method:**
  - **Logger:** `experiments/xrun_watch.py`, 15 minutes of normal playing on the live rig, read only. Per second it records:
    - Qtractor's and the interface's ERR counters, and Qtractor's peak B/Q (`pw-top -b`);
    - the MIDI the router sent to Qtractor (`aseqdump` on the router's output port: pitch bends = the whammy gliding);
    - the CPU of Qtractor, GuitarMood and Plex (observed, never touched);
    - the load average.
  - **Temperature:** the CPU package temperature and the mean clock, logged beside it.
  - **Data:** [d48_xrun_watch.csv](d48_xrun_watch.csv), [d48_temp.csv](d48_temp.csv).
- **Result:**
  - **Xruns:** **3 in 883 s** (0.2 a minute), in two events (t = 461 s: +2, t = 486 s: +1). The interface sink logged none.
  - **Whammy:** it glided for 22 seconds (t = 268–296) with **0 xruns**. Neither event had any MIDI going to the rig: no glide, no switch.
  - **B/Q:** median 0.33, p95 0.56. The first event was the maximum, 0.72.
  - **Heat:** both events fall inside the one hot stretch of the run, t = 446–481 s. There the package spiked to 95–100 °C on 10 of its 12 seconds at or above 95 °C, against a median of 78 °C. 100 °C is where this laptop throttles. The clock was turbo bursts of 3.4–3.9 GHz. Load average 2.0–2.5.
  - **Plex:** at most 2 % for the whole run.
- **Conclusion:**
  - **Not the whammy:** its glide adds Qtractor GUI and MIDI work, but no xrun fell in or near a glide.
  - **Heat, as in D36/D43:** the few xruns there were came with heat spikes to the throttling point, while nothing on the rig changed.
  - **Headroom:** the DSP is busy about half of every 10.7 ms cycle with three TONE3000 instances (heavy, clean, harmony), and all three process even when silent.
  - **Next lever:** less DSP, which is also less heat. Deactivating the instance that isn't playing is the candidate. Not built yet, because switching to the clean rig must stay instant.
- **Not measured yet:**
  - A longer run with more whammy use. 22 s of glide is a small sample.
  - What caused the heat spike: nothing on the rig changed, and the logger shows no single process.

## D49 — A whammy that sounds like a bar: TONE3000's splice shifter, on a Floyd Rose curve

*Data:* `d49-whammy-candidates.csv` (`whammy_bench.py`, the D39 bench plus a 6–12 kHz measure), `d49-whammy-gestures.csv` (`whammy_audition.py`: the pitch each path played, per block). The audition renders are in `~/Music/fcb-rig/audition/d49/`, not in the repo.

- **Question:** the owner: "the whammy sounds really bad and unrealistic… I want a dive bomb effect… and moving the entire bar should be like a floyd rose range and no more and no less." Is there a better low-latency shifter than gx_detune (D39), and what should the pedal's travel do?
- **Search:**
  - **mod-splice-shifter:** an LV2 port of TONE3000's own MIT pitch shifter (`PitchShift.cpp`) for MOD devices. It has a continuous whammy mode, −24…+24 st, and a 20/30/40/60 ms buffer.
  - **Ruled out:** MOD's older SuperWhammy is about 40 ms (a forum report). LithiumLowChug only shifts down for drop tunings, and reTuner is ±3 st.
  - **Build and audit:** read before building: only audio code, no file, network or system calls. The owner built it into `~/.lv2`.
- **A Floyd Rose's range:** it dives until the strings are slack and pulls up 1–3 st, which depends on the setup (forum reports; no standard figure).
  - **No pull-up:** a treadle's rest has to be one of its hard stops for a foot to find it, so toe = rest and heel = slack.
  - **The curve:** bridge travel takes tension off the strings in proportion, and pitch goes as √tension. So the treadle follows 6·log₂(1 − k·travel), with k putting the heel at −24 st: a tenth of the travel is −0.9 st, half is −5.5 st, three quarters −10.5 st.
  - **One range on every preset:** the per-preset depths (−12 leads, −2 cleans, `whammy_st`) are gone.
- **Result, the shifters** (offline, the owner's DI):

  | | splice 20 ms | splice 30 ms | gx_detune realtime |
  |---|---|---|---|
  | 6–12 kHz kept at −2 st | −2.5 dB | −2.4 dB | **−77.8 dB** |
  | chord match −2 / −12 st | 0.96 / 0.87 | 0.97 / 0.88 | 0.79 / 0.78 |
  | pitch within 20 ¢, −2 / −12 st | 99 % / 97 % | 97 % / 91 % | 93 % / 84 % |
  | warble on a held note | 0.06 ¢ | 0.10 ¢ | 0.59 ¢ |
  | glide: median error / largest step | 1.8 / 8.2 ¢ | 7.8 / 7.8 ¢ | 6.1 / 21.4 ¢ |
  | CPU per 512 frames | 17 µs | 14 µs | 26 µs |

  - **At 0 st** the splice shifter's output is the input 2 ms late, bit for bit (null −300 dB). It reports 528 samples (11 ms) while shifting, and pick attacks re-sync early.
  - **Latency compensation:** Qtractor only applies a plugin's reported latency to a track that sets `plugin-list-latency` (qtractorTrack.cpp), and the session doesn't. So it doesn't delay the live path.
  - **−24 st:** the level holds (0.0 dB). YIN can't track that low, as expected.
- **The stage** (`qtractor_rig.whammy_stage`, `whammy.py`):
  - **Always in the path in whammy mode:** the splice shifter at 20 ms, Step 0, Mix 100. With no dry/shifted crossfade, gx_detune's WET/DRY fades, level trims and LATENCY nudge are gone, and with them the phasing of every fade.
  - **Off for the wah:** CC 118 (Activate) bypasses it in wah mode (the JP70). The router sends it with every rest.
  - **Disarming** glides home in 30 ms, like a bar let go, never a jump.
- **Audition:** `whammy_audition.py` drives both paths with the router's own state machine and the same gestures:
  - a held Boden chord dived to the heel;
  - B4 bar vibrato;
  - a JP70 D2 dived to slack.
  "Before" is what played until now (gx_detune, the straight −12 line, the fades); "after" is the new stage.
  - **Render:** `rigsim.py "Train of Thought" --exact` played both through the real preset (loudness −14.7 / −14.4 LUFS).
  - **A/B file:** `ToT-whammy-AB.wav`, each phrase old then new.
- **Not measured yet:**
  - **The owner's ear.**
  - **Live:** the stage in Qtractor and the round trip while shifting.
  - **Pick attacks after a deep dive:** how the tap's re-sync sounds.

## D50 — Small movements: a gentle wiggle, not autotune

- **Question:** the owner, on D49 live: "way better… doing smaller movements near the original note feels too much like autotune and less like a gentle whammy… it needs to be logarithmic or something."
- **Hypothesis:** two causes.
  - **Too deep near the note:** D49's curve follows the bar's physics from the first millimetre, so 10 % of the treadle was already −0.83 st. A bar wiggle is a sliver of a bar's travel, and a foot can't move that finely.
  - **Steps:** the router ramped each 7-bit pedal value over the gap since the last one, then held. A slow foot made a ramp–hold staircase, and stepped pitch is what pitch correction sounds like.
- **Method:** `experiments/whammy_feel.py` runs the router's state machine with no audio, sampled once per 10.7 ms block as Qtractor applies it. The gesture is a vibrato near the toe at 5 / 10 / 20 % of the travel, at 2 and 5 Hz, with the FCB sending a value whenever it changes (at most every 10 ms). Measured: vibrato depth, blocks where the pitch stood still while the foot moved, the largest jump between blocks, and pitch moves per second. Data: [d50-whammy-feel.csv](d50-whammy-feel.csv).
- **Result, before (D49):**
  - **Depth:** 40 / 83 / 180 cents at 5 / 10 / 20 % of the travel.
  - **Staircase:** pitch stood still in 11–22 % of the moving blocks at 5–10 %.
  - **Jumps:** the largest were 5.6–17.6 cents (35 at 20 %, 5 Hz).
- **Change:**
  - **The curve:** the treadle's travel is raised to `FEEL` = 1.7 before the bar's curve (`pedal_st`). 5 % is now about 5 cents, 10 % 16, 20 % 54, half −3 st, and the heel is still −24 (slack).
  - **Inertia:** the pitch follows the gliding goal through a one-pole lag, `TAU` = 20 ms, like a bar on its springs. So it keeps moving while the foot moves.
- **Result, after:**
  - **Depth:** 4.8 / 15.7 / 53 cents.
  - **Jumps:** the largest are 0.7 / 2.0 / 4.9 cents at 2 Hz, and 9.4 at 20 % / 5 Hz.
  - **Holds:** 0.4–7 % of the moving blocks from 10 % of the travel up. At 5 %, the 20 % of "holds" are moves under 0.05 cents inside a 5-cent wiggle.
  - **Heel slam:** −12 st after 48 ms (was 32), full depth after 116 ms (was 60).
  - A longer glide ceiling (120 ms) changed nothing: the pedal's messages already come within 60 ms.
- **Not measured yet:** the owner's ear on the live rig.

## D51 — The volume pedal: 14 bits and the same glide

- **Question:** after D50 the owner asked for "the same for the volume one too". EXP B is a volume stage on the Rig bus (D22), set through a 7-bit CC.
- **Finding:**
  - **The curve was right:** an audio taper, dB-linear from −40 dB just off the heel to 0 dB at the toe.
  - **Coarse steps:** Qtractor maps CC 7 *linearly* over the stage's gain, so the quiet end has only a handful of values. 5 % and 10 % of the travel both landed on CC 2 (−36.1 dB), and each step near the heel was 2.5–3.5 dB (`uv run fcb_router.py volume` prints both columns).
  - **Instant changes:** each value changed the gain at once, so a slow swell was a staircase, like the whammy before D50.
- **Change:**
  - **14 bits:** the router sends the volume as a 14-bit controller (CC 7 + 39, ALSA's CONTROL14, which Qtractor 1.6.4 captures as one 0–16383 value, `qtractorMidiEngine.cpp`). A step is 0.05 dB at −40 dB.
  - **Glide:** `fcb_router.Volume` glides between the pedal's 7-bit values over the gap since the last (5–60 ms), and the gain follows through a 15 ms one-pole lag in dB, so swells stay even. Silence is −90 dB inside the glide, which reaches 14-bit 0.
  - **The board** reads a `("volume", raw, dB)` status, coalesced with the other pedals (D47).
  - **No collisions:** CC 7 and CC 39 are on no TONE3000 MIDI map.
- **Result** (`test_a_volume_swell_slides_in_fine_steps`): a 4 s swell from the heel, one pedal step every 31 ms, sampled once per 10.7 ms block. From the −40 dB floor up, no block rises more than 0.6 dB and none falls, against 2.5–3.5 dB jumps for the 7-bit CC. It ends at 0.00 dB.
- **Not measured yet:** the owner's ear, and the stage's gain on the live rig.

## D52 — Silences that weren't: the gate's slow close, and ToT's boom

- **Question:** the owner: "TOT electric still sucks… I can't hear notes well at all… a weird low end eating all the sound… across the board", then, on the auditions: "a lot of noise… turning silences into just a wall of sound".
- **Method:**
  - **Live recording:** 60 s on Octavarium, the owner playing phrases and stopping. Recorded read-only through `pw-record` links: the dry input and the Rig bus out.
  - **Gate:** that dry input run through `qtractor_rig.gate_params` offline (`gate_bench.run`).
  - **ToT:** rigsim renders of the three album presets on the Boden's take (+8.7 dB, its Guitar Match) and the JP70 DI. 1/3-octave shares are compared with I&W and Octavarium, which the owner says sound right. A coordinate search over ToT's tone.csv row ran on what-if sheets, and three loudness-matched auditions (`~/Music/fcb-rig/audition/d52-*`).
- **Result, the "wall":**
  - **The gate stays open after the strings stop:** in the pauses, the dry input fell to −71 dBFS, but the rig's output held at playing level (−20 dBFS) for 250–300 ms. Then it dropped 11 dB at once and the room reverb decayed at about 60 dB/s. About 12 s of the 60 had a loud output over silent strings.
  - **The cause:** with D45's 6 dB zones and 100 ms release, a string's ring-down sat half-open in the gate's zone, and the high-gain amps turned it into full-level sound. The simulation reproduced it: shut after 255 ms median.
  - **Release is what matters** (`d52/gate_release.py`): 100 / 60 / 30 / 15 ms shut in 225 / 120 / 50 / 30 ms. The zones and hold barely matter, and playing is unchanged (0.00 dB) in every case.
  - **The fix:** 1 dB zones, 20 ms hold, 30 ms release (15 ms risks clicks on B1, whose period is 16 ms).
  - **Re-test on D45's bench:** at −54 dB the idle noise is now fully cut (−72 dB, was −26 with the 6 dB zones). No reopening at margins of 6 dB and up. Decays and playing are untouched.
- **Result, ToT** (Boden take, ToT minus the mean of I&W and Octavarium): +6.6 / +8.0 / +4.3 dB at 63 / 80 / 100 Hz, and −4.5 / −10.1 / −8.5 dB at 250 / 315 / 400 Hz.
  - **Why it went unchecked:** two Road Kings, no Mark on either side. D38 scored against the record only from 250 Hz up (the stem was muddy below), so the boom was never constrained.
  - **The search:** eq_100 −6 (a low shelf on both cabs) and eq_250 +4 were the only moves beyond the render noise (±0.15 dB RMS over three repeats). They took the RMS distance from 4.2 to 3.2.
  - **Shipped:** **eq_100 −6 only.** −0.1 LUFS, the low share −0.7 dB, centroid +72 Hz. The 250 Hz fill is in the classic mud region and made the preset darker (centroid −300 Hz); that is the owner's call by ear.
- **Result, the guitar:** through all three presets the Boden is +1.5 to +5.8 dB at 100–500 Hz and −1 to −2.5 dB above 1 kHz against the JP70. This is confounded by the take (C standard, other notes). Its calibration matched level only. A tone match needs the same phrase on both guitars (D37).
- **Not measured yet:**
  - The new gate live.
  - The room reverb on ToT and Octavarium (verb_db 4.5, I&W 0.5): after the gate shuts it rings about 13 dB under the playing. It is unchanged here.

## D53 — Reverb, gate placement, input level, presence and hum: what the owner heard

*Scripts:* `d53/` (as run; they read the live takes in /tmp and the owner's captures, which aren't in the repo). The auditions are in `~/Music/fcb-rig/audition/d53-*.wav`.

- **Question:** after D52 the owner said ToT was "way better… but i think i still hate this reverb", then: "there's still this electric hot sound during silences… it feels like everything is super abrupt from extreme silence to extreme loudness."
- **Method:** the owner's 60 s live take (D52, after the fix: 44.5 s of playing on ToT with pauses), gated as the rig does. It was rendered through ToT with rigsim, with offline changes after it, and the auditions loudness-matched and played on the rig's interface.
- **Reverbs** (four versions: the current Lexicon 480L Small Wood Room IR; dry; Zita-Rev1, a small room 1.2 / 1.0 s with 300 Hz −8 dB and 4 kHz −4 dB in the tail; Zita dark hall 2.2 / 1.8 s): "they all sound similar… zita is fine." The reverb isn't the problem. **Not changed.**
- **Gate after the amp, keyed by the dry guitar** (Decimator G-String style, simulated with a 120 ms fade): the tail fell 20 dB in 320 ms, against 130 ms with the gate before the amp. The owner: "first has original hot sound… second has a new extra robotic sound in addition." **Rejected.** Qtractor could not host it anyway: its LV2 host connects only as many inputs as the track has channels (`qtractorLv2Plugin.cpp`), so a sidechain stays unconnected. LSP's stand-alone JACK apps are not installed.
- **The Boden's input level:** the stored Voice 2 calibration (+8.7 dB) came from 11 s with 1 paired note, rated low. With D46's pairing:

  | take | played | paired notes | quality | match gain |
  |---|---|---|---|---|
  | live, after D52 | 50 s, 219 attacks | 15 | good | +3.1 dB |
  | live, earlier | 28 s, 70 attacks | 10 | good | +6.1 dB |
  | D45 take | 9 s, 7 attacks | 0 | low | +3.7 dB |

  - **Measured:** through ToT, +8.7 → +3.1 dB moved the output 0.3 dB, with the same fizz (−26.1 / −26.2 dB) and the same dynamics. The amps are saturated either way, while the noise reaching them falls with the input.
  - **The owner** (on +3.1): "made the problem less bad, but also killed the guitar tone a bit."
  - **Proposed: +5 dB**, between the two good takes. **Not applied:** the profile is the owner's.
- **ToT's presence:** ToT is the only album preset with +4 dB at 3.5 kHz (D38's match to the record). It has the most 2–5 kHz (−5.8 dB against −7.4 for I&W and Octavarium) and the most fizz (−25.2 against −28.5 / −26.8 dB). With it removed, ToT measures like the other two (2–5 kHz −7.8 dB, centroid 881 Hz). The owner: "second was actually worse." **Kept.** eq_8k −2 / −4 changed nothing beyond the render noise.
- **Hum:** mains harmonics carry 28–58 % of the Boden's idle noise power (two live takes, about −71 dBFS idle), mostly 180 Hz (−3.5 to −7.3 dB of it), then 60 Hz.
  - **Notches** (Q 25) at 60–360 Hz before the amp cost the notes 0.6 dB and did not lower the mains-harmonic energy in ToT's output (−13.3 → −10.8 dB). Notes in C standard sit near those harmonics, so the measure can't separate hum from music.
  - **Not shipped.** A hum source on the interface's ground (the laptop charger, a ground loop) is untested.
- **Conclusion:** nothing here changes the rig.
  - **Kept:** the reverb, the gate's place before the amp, and ToT's presence.
  - **Open:** the Boden's input level (+5 dB proposed), whether the charger is the hum, and which sound "hot electric" means (fizz on the notes, buzz under them, or hiss between them).
