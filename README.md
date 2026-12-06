# fcb1010-biasfx2

End-to-end automation for a Behringer FCB1010 MIDI foot controller driving
Positive Grid BIAS FX 2 — no front-panel foot-dance, no MIDI-learn clicking.
Two scripts configure both ends from plain files:

- **`rig.py`** programs the FCB1010: generates its full 2352-byte SysEx memory
  dump from a declarative layout and uploads it over MIDI.
- **`biasfx2.py`** programs BIAS FX 2: builds a dedicated preset bank, maps
  Program Changes to presets, wires footswitch CCs to specific pedals, and can
  even insert missing pedals (wah / octaver / harmonizer / volume) directly
  into preset chains.

Both are single-file [uv](https://docs.astral.sh/uv/) scripts — no install, no
virtualenv: `uv run rig.py`.

## The layout: full pedal map

Declared once, as data, in `rig.py` (`uv run rig.py show` prints it). Everything is on
MIDI channel 1, except PC 2 (channel 2, the DAW's clean rig) and PC 3 (channel 3, its
harmony rig).

```
BANK 0  DREAM THEATER: one preset per album, rhythm at load, the lead as a pedal (two DOWN from 80s)
          SW1 IMAGES AND WORDS   SW2 I&W CLEAN   SW3 TRAIN OF THOUGHT   SW4 ToT CLEAN   SW5 OCTAVARIUM
          SW6 WAH      SW7 CHORUS   SW8 LEAD         SW9 DELAY          SW10 TUNER
          (LEAD = the album's lead pedal + a ~3 dB lift; DELAY = the solo delay. The cleans play on
          the clean rig with their chorus on: SW6-SW9 do nothing there)

BANK 1  MAIDEN (Brave New World / Dance of Death tone; GuitarMood starts here)
          SW1 MAIDEN HEAVY   SW2 MAIDEN CLEAN   SW3 MAIDEN ACOUSTIC   SW4 —   SW5 —
          SW6 WAH      SW7 HARMONY  SW8 LEAD         SW9 DELAY          SW10 TUNER
          (LEAD = Gers' GE-7 mid boost + a ~2.5 dB lift; DELAY = The Evil That Men Do, 375 ms.
          The clean and acoustic play on the clean rig: SW6-SW9 do nothing there)

BANK 2  80s: one song preset per switch
          SW1 VAN HALEN I   SW2 VAN HALEN 1984   SW3 DEF LEPPARD PYROMANIA   SW4 DEF LEPPARD HYSTERIA   SW5 U2 STREETS
          SW6 WAH      SW7 CHORUS   SW8 BOOST        SW9 DELAY          SW10 TUNER

BANK 3  80s CLEAN: the chorused cleans, one song preset per switch (one UP from the 80s bank)
          SW1 IS THIS LOVE   SW2 RULE THE WORLD   SW3 EVERY BREATH YOU TAKE   SW4 HYSTERIA CLEAN   SW5 THIS CHARMING MAN
          SW6 WAH      SW7 CHORUS   SW8 BOOST        SW9 DELAY          SW10 TUNER

BANK 4  VARIETY: one song preset per switch
          SW1 COMFORTABLY NUMB   SW2 RADIOHEAD   SW3 NIRVANA   SW4 DJENT   SW5 PURPLE RAIN
          SW6 WAH      SW7 OCTAVER  SW8 LEAD (boost + echo)  SW9 DRIVE  SW10 TUNER

BANK 5  MODERN: Randall Satan sounds (Ola Englund's rig) and Glenn Fricker's Stormblade, one preset per switch
          SW1 SATAN FULL RIG   SW2 SATAN 50 MODERN   SW3 SATAN 50 LOW TUNED   SW4 SATAN 50 LEAD   SW5 STORMBLADE
          SW6 WAH      SW7 OCTAVER  SW8 LEAD (boost + echo)  SW9 DRIVE  SW10 TUNER

BANK 6  80s LEADS: classic 80s solo tones, one song preset per switch (one UP from Modern)
          SW1 WHO'S CRYING NOW   SW2 SWEET CHILD O' MINE   SW3 CRAZY TRAIN   SW4 MASTER OF PUPPETS   SW5 ERUPTION
          SW6 WAH      SW7 CHORUS   SW8 BOOST        SW9 DELAY          SW10 TUNER

BANK 7  LEGENDS: 60s-80s guitar heroes, one song preset per switch (the last bank: one UP from 80s Leads)
          SW1 PRIDE AND JOY   SW2 VOODOO CHILD   SW3 BOHEMIAN RHAPSODY   SW4 WHOLE LOTTA LOVE   SW5 BACK IN BLACK
          SW6 WAH      SW7 VIBE     SW8 BOOST        SW9 DELAY          SW10 TUNER

EVERY BANK:  EXP A = wah sweep (CC 27)    EXP B = volume (CC 7): heel silent, toe = 0 dB = YouTube level (rock it forward to reset)
```

| Switch | Sends | Does |
|---|---|---|
| Maiden SW1 MAIDEN HEAVY | PC 0 + PC 38 (ch 3, the harmony partner), CC 80 = 63, CC 81 = 0 | twin-guitar rhythm (Murray JMP-1 left, Smith JCM2000 right), LEAD and DELAY off |
| Maiden SW2 MAIDEN CLEAN | PC 1 (ch 1 + 2), CC 81 = 127 | the reverby clean with its chorus (its own 380 ms echo is always on) |
| Maiden SW3 MAIDEN ACOUSTIC | PC 2 (ch 1 + 2), CC 81 = 127 | electric-to-acoustic (Journeyman) |
| Maiden SW8 LEAD | CC 26 (toggle) | Gers' GE-7 mid boost + a ~2.5 dB lift (slot 1 + slot 5 / R3); D41 |
| Maiden SW9 DELAY | CC 30 (toggle) | The Evil That Men Do: 375 ms, feedback 0.3, 25 % wet, bright, short plate tail (slot 6 / R4) |
| Song SW1–5 (banks 0, 2–7) | PC 34, 33, 36, 35, 37 (Dream Theater), 3–7 (80s), 18–22 (80s Clean), 8–12 (Variety), 13–17 (Modern), 23–27 (80s Leads), 28–32 (Legends); CC 80 = 63, CC 81 = 0 | loads the song; resets the scene state |
| Dream Theater SW8 LEAD | CC 26 (toggle) | the album's lead: slot 1's lead pedal (ToT and Octavarium: a hot TS808, I&W: the TS9 push, each with a pre-amp mid push) + the slot-5 lift (+~3 dB); experiments D41, D42 |
| Dream Theater SW9 DELAY | CC 30 (toggle) | the solo delay (slot 6 / R4): ToT 462 ms, I&W 420 ms, Octavarium 480 ms |
| SW6 WAH | CC 20 (toggle) | Guitarix wah (DAW); EXP A sweeps it |
| SW7 HARMONY / CHORUS / VIBE / OCTAVER | CC 25 / CC 31 / CC 92 / CC 21 (toggle) | Maiden: twin-lead harmony a third up in E minor; 80s, 80s Clean and 80s Leads: a real stereo chorus (LSP, DAW) at the song's rate, depth and mix; Legends: a Uni-Vibe-style 4-stage phaser (LSP, DAW, before the amp) at the song's rate, depth and mix (CC 93–95); Variety/Modern: octave down |
| 80s / 80s Clean / 80s Leads / Legends SW8 BOOST / SW9 DELAY | CC 22 / CC 24 (toggle) | the preset's lead boost (on by default in Who's Crying Now, Pride and Joy and Bohemian Rhapsody); the song's delay (on by default in U2 Streets, Is This Love, Rule the World, Hysteria Clean, Who's Crying Now and Eruption) |
| Variety/Modern SW8 LEAD / SW9 DRIVE | CC 26 / CC 23 (toggle) | boost + solo echo together; the song's drive pedal (Modern: the Fortin 33 or Solar CHUG) |
| SW10 TUNER | CC 28 (toggle) | mutes the rig and turns GuitarMood into a tuner on the dry input (without GuitarMood: the Fretwise bar plugin); press again to play |

LEAD and DELAY are blocks in the album's heavy TONE3000 preset (Dream Theater, Maiden), so a
press of the album's own switch (it reloads the preset) turns them off. They don't reach the
cleans and the acoustic, which carry their own echo and reverb.

**Whose solo?** Both guitarists play at once, Murray left and Smith or Gers right. To tell
the soloists apart, switch pickups: neck for Murray's fluid legato, bridge for Smith's and
Gers' bite. LEAD then adds the push on top; add a delay with SW8 or SW9.

## GuitarMood: the rig as an Omarchy app

GuitarMood (`guitarmood/`) is the rig's face. Open it and the rig starts; close it and the
rig is saved and shut down. It shows the board as it sits under your feet, live: the bank
and era, what every switch does in that bank, which scene and toggles are on, both
expression pedals, the song's key, tempo and solo echo, and what UP/DOWN would take you to.

```
uv run --project guitarmood guitarmood install   # once: Omarchy launcher entry + Hyprland rules
```

Then **SUPER+SPACE → GuitarMood** turns the rig on and **SUPER+W** turns it off. Launching
it again only focuses the window, so there is never a second rig.

- **Two-way:** click a switch (or press **1–9, 0** for SW1–SW10) and the rig switches exactly as
  if you stomped it. GuitarMood sends the same messages the FCB would, taken from the layout
  `rig.py` uploads, into the same Qtractor port. Clicking a bank in the setlist or the UP/DOWN
  tile (or pressing **↑/↓**) loads that bank's SW1. The FCB1010 itself can't be told what
  happened, so its display keeps its own bank, and GuitarMood marks the press "on screen".
  Toggles work from any bank on the pedal.
- **Tuning:** the **TUNING A · A# · B · C · C#** buttons in the header (or **[ / ]**) shift the
  whole rig from the guitar's B standard: TONE3000's input pitch shifter, −2 to +2 semitones,
  on every preset and all three instances. The guitar stays in B and you play the same shapes.
  A press writes the `*` row's `pitch_st` in `rigs/tone.csv` (so `tone3000.py build` and the
  next rig start keep it), sets the two pitch params in every live preset and nothing else, then
  restarts the rig (the STARTING overlay, as at launch). The shifter is global and no Program
  Change moves it, so a rig start is the one thing that sets it (experiments D33). The FCB router
  reconnects by itself and GuitarMood presses the scene or song you were on again. DAW toggles
  (wah, chorus, harmony, vibe) come back off, as at any start.
  GuitarMood then saves the session and checks each instance's pitch shifter: the button goes
  back to steady only when all three match, and the footer says which one missed if not. While
  shifted, a yellow "C standard · pitch shifted" chip sits next to the key: the shifter adds
  11–31 ms. B turns it off. A preset or `@tag` row with its own `pitch_st` keeps it.
- **Whammy (a guitar with no tremolo):** a guitar profile with `"exp_a": "whammy"` (both Boden
  profiles) turns EXP A into a pitch pedal and SW6 into its on/off, in every bank. Picking the
  guitar switches it live, and the board shows SW6 as WHAMMY and EXP A as the pitch ("-7.0 st").
  - **Toe:** no shift. At rest the stage is dry: bit-exact, no latency.
  - **Rocking back:** the shifted path fades in over 100 ms and the pitch glides down (a 14-bit
    pitch bend that the FCB router smooths between the pedal's 7-bit steps).
  - **Heel:** the bar all the way down, strings slack, on every preset. The travel follows a
    Floyd Rose's tension curve: a small rock is a wiggle, the last third is the dive bomb (D49).
  - **Back at the toe:** the pitch glides home, and after 250 ms the stage fades back to dry.
  - **While it shifts:** it plays about 10 ms late and drops everything above 6 kHz. Near 0 st it
    runs about 2 dB quieter, and the dive's level is trimmed (experiments D39).
  - The JP70 keeps its wah.
- **Guitars:** the **GUITAR** chip in the header (or **G**) opens the guitar list and calibration.
  Every preset is voiced and levelled on the JP70, so another guitar gets one stage in front of
  the whole rig, **Guitar Match** (x42 fil4, first on the Heavy track, before the tuner mute, the
  Selector and the harmony tap). It holds a level trim and six bands on TONE3000's EQ bands that
  make that guitar hit the amps the way the JP70 does. The DI track still records the raw guitar.
  - **Pick** the guitar that's plugged in. Its match moves live (CC 108–114, no restart), and the
    next rig start builds the session with it. Shipped profiles live in `rigs/guitars/`: the JP70
    (the reference, flat) and the Strandberg Boden Original N2.7, one guitar whose **Voice 1 / Voice 2**
    (its push/pull knob) are chips on its row, each voice with its own calibrated match.
    Calibrated copies and new guitars are saved in `~/.config/guitarmood/guitars/`, so the repo
    never changes. **reset** brings back a shipped profile, and **delete** removes a guitar you
    made.
  - **Calibrate:** press **● Calibrate**. Pick each open string 4 times, then play your usual
    riffs. GuitarMood listens to the dry input (`pw-record` at the rig's quantum) until it has
    30 s of playing, and shows the input level, the note it hears and a clip warning. It then
    compares the attacks of the notes both guitars played with the JP70's DI takes
    (`rigs/guitars/jp70.fingerprint.json`) and offers **Use level match**, or **Save new** to keep
    it as a new guitar (another switch position or voice). In simulation the level came out within
    0.5 dB when the playing was like the JP70 takes (open strings, palm mutes, riffs). With
    different material it was up to 4 dB off (experiments D37), so play the phrase.
  - **Tone** is matched only from the same phrase on both guitars. From free playing the
    estimate was off by up to 6 dB per band, because what you play moves the spectrum more than
    the pickups do (D37). So calibrate the JP70 once, **Save as tone reference**, then calibrate
    the other guitar with the same phrase, and **Use level + tone** appears. Without that, the
    guitar keeps its own tone and only its level is matched.
  - Calibrating the JP70 itself measures today's input gain against the takes the presets were
    levelled on.
- **Now playing:** under the top bar is the sound that's on (scene or song), the record it's after,
  and its signal path drawn as a **pedalboard**. Real-looking gear, cabled left to right: the
  plugged-in guitar, the wah, stompboxes, the amp head, the cab, the delay and reverb, the second
  rig of a dual preset, and the DAW chorus, vibe, octaver and harmony (`gear.py`).
  - Knobs show the settings the preset records. They're parsed from the capture labels ("D0 T6
    L10", "V4 T6 M7 B5", "3 o'clock", "dimed"), from the echo's time, feedback and mix, from the
    room's mix and decay, and from each song's chorus or vibe settings. An amp capture without
    recorded settings shows TONE3000's tone stack. A knob nobody recorded isn't drawn.
  - Colours follow the real gear: a TS9 is green, a DS-1 orange, a Marshall head black with a gold
    panel.
  - A lit LED means it's in the sound. Bypassed gear dims. "?" means a joined rig can't know until
    the next press.
  - Below it, **THE RECORD** lists the gear the artist actually used (each preset's `record`
    field). A solid chip is documented, "?" means reported, "~" means inferred.
  - **The gear is the footswitch.** Each piece a switch toggles in this bank wears its number
    (SW6 wah, SW7 chorus, vibe, harmony or octaver, SW8 boost, SW9 delay or drive), and clicking it
    stomps that switch, exactly as the FCB would. A press from either flashes it. So the board
    shows SW1–SW5 (the scenes or songs) and UP/DOWN as tiles. The tuner is a pedal too, the first
    after the guitar (SW10, LED meter), and **▶ PLAY** on the tuner screen goes back.
  - **Bank names:** each bank has a display name and a tagline (`guitarmood/src/guitarmood/bank_names.json`,
    keyed by its rig.py title): Guitar Heroes, Arena Rock, Chorus & Jangle, Alt & Beyond, Modern
    Metal, Legends, Iron Maiden, Dream Theater. They lead the header and the setlist.
  - **VIBE (V, or ✦ VIBE in the top bar):** describe a **song**, an **album preset** or a **whole
    bank**. Claude Opus builds it the way every preset here was built (`vibe.py`):
    - It researches the record's rig with sources, picks captures, writes the preset (with `record`,
      voicing and album), levels it with rigsim (−14 LUFS, cleans −15, LEAD +2.5–3 dB), places it
      on a free switch or a new bank, runs the tests, and opens a PR.
    - Each job runs headless (`claude -p --model opus`) in its own worktree on a `vibes/…` branch. It's
      detached, so it keeps going if GuitarMood closes, and the panel shows its live log.
    - The agent works from a tool allowlist. It can never build, touch the live rig, send MIDI or
      merge.
    - **Install & play it** merges the PR, closes the rig, updates this checkout and restarts
      GuitarMood on the new preset (the restart rebuilds presets and session). **Discard** closes the
      PR and removes the branch. One job runs at a time, and a song takes Opus roughly 10–25 minutes.
    - **TONE3000 sign-in:** the catalog's public storage refuses downloads since late 2026 (HTTP 403).
      Without a sign-in, vibes use the captures already downloaded (`uv run tone3000.py cached`). To
      unlock the whole catalog, paste a publishable key (tone3000.com/settings → API Keys) into
      the panel's **Connect** and enter the code it shows at tone3000.com/activate (OAuth device
      flow). The tokens stay in `~/.config/guitarmood/tone3000.json` (0600), and `tone3000.py` sends
      them only to tone3000.com when a capture isn't cached. `uv run tone3000.py auth` shows the state.
  - **Search (/ or Ctrl+K, or SEARCH in the top bar):** finds any scene or song across the banks by
    song, artist, album, year, bank or preset (every word must match). ↑↓ choose, **Enter** loads
    that bank and presses that switch, exactly as the pedal would. Esc closes.
  - **Album covers** are on each song or scene tile (like a record sleeve), on the "now playing"
    card and in the setlist. `rigs/albums/index.json` maps each preset to its record (artist,
    album, year); captures that aren't records have none. The images come from the Cover Art
    Archive (MusicBrainz) and are kept in `~/.config/guitarmood/covers/`, never in the repo.
    GuitarMood fetches any missing ones in the background at launch, or run
    `uv run --project guitarmood guitarmood covers`.
  - **The guitar lies on the board**, on its card, in the guitar list and in the top-bar chip. It
    shows its photo, `~/.config/guitarmood/guitars/<id>.png` (or .jpg/.webp, or the profile's
    `image`): a front shot with the background cut out (product shots on white work, for example
    `magick in.jpg -alpha set -fuzz 7% -fill none -floodfill +0+0 white -trim +repage out.png`).
    Photos stay on the machine and never go in the repo. A guitar without one is drawn from its
    profile's `look`: shape `superstrat` or `headless`, burst colours and hardware colour.
  - Every press flashes the switch or the gear it landed on, from the pedal or the screen.
- **Tuner (SW10, or T):** the rig mutes as before (Qtractor's Tuner Mute) and the window turns into
  a tuner reading the dry input, before the Guitar Match stage. It shows the note and octave, a
  needle over ±50 cents with a green ±2-cent zone, and a strobe that drifts right when sharp, left
  when flat, and stands still in tune. Below that is every string of the plugged-in guitar's
  tuning (its profile's `tuning`) with the one you're playing lit, its cents, and a ✓ once it has
  held in tune. A ring closes around the note when it's held. A4 is adjustable from 425 to 455 Hz
  and kept in `~/.config/guitarmood/tuner.json`. Accuracy: under 0.3 cents on synthetic strings,
  and under 0.25 cents with stiff wound strings, where period-only tracking reads 2–7 cents sharp
  (experiments D40). `GUITARMOOD_FRETWISE=1` brings back the Fretwise panel.
- **Autoscale:** everything is sized from the window, so any tile works. A wide tile adds the
  setlist; a small one shrinks to the scene name plus the toggles that are lit.
- **Themed:** colours come from the active Omarchy theme (`colors.toml`) and follow a theme
  switch live. The font is the system monospace.
- **Out of sight:** Qtractor opens on a hidden special workspace; **SUPER+CTRL+G** peeks at it.
- **One source of truth:** GuitarMood does the helper's job itself: it sends the per-song echo
  and harmony key, and runs the SW10 tuner. So the tuner light on screen is the real state.
  If the rig was already running (`qtractor_rig.py up`), GuitarMood joins it. It takes over
  the helper, reads the wah, harmony and tuner states from the running session, and shows
  "?" on anything only a press can tell (bank, scene, TONE3000 blocks) until you press a switch.
- **The state model** follows the rig's own rules. Wah, octaver, chorus and harmony are Qtractor
  plugins and survive a song change. Boost, drive, delay and lead are TONE3000 blocks, so
  every preset load puts them back to the preset's state. A scene is read from the CC 81 that
  ends each scene switch's burst. The FCB's UP/DOWN send no MIDI, so the bank shown is the one
  your last press came from.
- **Self-installing:** a fresh start (not a joined rig) first rebuilds the TONE3000 presets from
  `rigs/` and `tone.csv` (`tone3000.build`, cached, about 2 s), then the session. A merged preset
  change is live on the next launch. If the build fails, the rig starts on the installed presets
  and the footer says why. `GUITARMOOD_NO_BUILD=1` skips it.
- **Clean shutdown:** closing the window, logging out (SIGTERM) or Ctrl-C all close the
  tuner, save the session (SIGUSR1) and quit Qtractor.

Tests replay a real session from the FCB (`guitarmood/tests/fixtures/fcb-live.log`):
`cd guitarmood && uv run --group dev pytest`.

## Practice guide

### Once

1. **Install** the packages from "DAW rig" below and the Fretwise tuner (`omarchy plugin add https://github.com/WayneKruger/omarchy-fretwise.git --enable`). Run `./bootstrap.sh` to build every preset and the session, then `uv run --project guitarmood guitarmood install`.
2. **Program the FCB1010:**
   - Write the layout: `uv run rig.py syx ~/Music/fcb-rig/fcb1010-maiden.syx`.
   - Put the pedal in receive mode: hold DOWN at power-on, tap UP to CONFIGURATION, then tap SW7 (SYSEX RCV).
   - Send it: `amidi -p hw:2,0 -s ~/Music/fcb-rig/fcb1010-maiden.syx`.
   - Hold DOWN to save.
   - Recalibrate the pedals: hold SW1+SW5 at power-on, then heel and toe each pedal.
3. **Real-time audio:** add your user to the `realtime` group (`realtime-privileges`) and log out and back in. `~/.config/pipewire/jack.conf` turns rtkit off for JACK apps, because rtkit's 200 ms cap kills Qtractor.
4. **Gain staging:** set the Scarlett's monitor knob to your loudest comfortable level. The Linux output (sink) stays at 100 %. Play Spotify or YouTube at 100 %: the guitar is levelled to sit just above it.

### Every session

1. Plug in the Scarlett (guitar in **Input 2**) and the FCB, then open **GuitarMood** (SUPER+SPACE). It takes about 10 s and starts on the Maiden bank (bank 1; Dream Theater is one DOWN, bank 0).
2. **Tune:** press SW10 (or **T** in GuitarMood). The rig mutes and GuitarMood becomes a tuner: the note, a needle and a strobe, and every string of the plugged-in guitar. Tune, then press SW10 again.
3. **Pick a bank** with UP/DOWN. In the Dream Theater, Maiden, 80s, 80s Clean, Variety, Modern, 80s Leads and Legends banks each of SW1–5 is a song (Dream Theater: one per album and its clean; Maiden: heavy, clean, acoustic; in both, SW8 LEAD and SW9 DELAY are pedals). Dream Theater is the first bank, one DOWN from Maiden. 80s Leads is one UP from Modern, and Legends, the last bank, one UP from 80s Leads; its SW7 is **VIBE** (a Uni-Vibe-style phaser at each song's rate) instead of the chorus. The 80s Clean bank is one UP from the 80s bank: stomp **SW7 CHORUS** for the chorus these songs live on (it stays on across songs until you press it again). Each song carries its own rate, depth and mix (`chorus` in its preset, sent as CC 89–91 by `qtractor_rig.chorus_ccs` from whatever reads the FCB); until that is wired, the session default plays: 0.6 Hz, 4 ms, 50 % wet.
4. Play along with the track in Spotify or YouTube.
5. **Record** a take: `uv run qtractor_rig.py record` / `stop`. It saves the full rig and the dry DI in `~/Music/fcb-rig/`, so you can re-amp later.
6. When you're done, close GuitarMood (SUPER+W): it saves and stops the rig.

### Song recipes

Maiden songs all play on bank 1, which has the Brave New World / Dance of Death tone.

| Song (bank) | How to play it on the board |
|---|---|
| Pull Me Under / Take the Time / Under a Glass Moon (0) | SW1 IMAGES AND WORDS for the riffs; stomp **SW8 LEAD** for a solo (the TS9 push with mids, +3 dB) and **SW9 DELAY** for the 420 ms delay. SW2 I&W CLEAN for the chorused intros (Another Day, Surrounded; neck pickup). Standard tuning, top six strings. |
| This Dying Soul / Honor Thy Father / As I Am / In the Name of God (0) | SW3 TRAIN OF THOUGHT: the TS9 into the Road King's Red channel, double-tracked, tight on the low B. For a solo stomp **SW8 LEAD** (a hot TS808 with mids into the same amp, +3 dB) and **SW9 DELAY** (462 ms, a quarter at 130 BPM); stomp them again for the rhythm. SW4 ToT CLEAN for the Endless Sacrifice intro. This Dying Soul is seven-string standard; the C-standard songs are one fret up on the low B (or the TUNING buttons). Experiments D41. |
| The Evil That Men Do (1) | SW1 MAIDEN HEAVY, then **SW9 DELAY** for the melodic lines and **SW8 LEAD** for the solo. SW7 HARMONY for the harmonised bridge. |
| Can I Play with Madness (1) | SW1 MAIDEN HEAVY, **SW8 LEAD** + **SW9 DELAY** for the lead lines and the solo (the Madness delay itself was retired in D41: the Evil one plays). |
| The Wicker Man / Blood Brothers (1) | SW1 MAIDEN HEAVY gallop → SW8 LEAD for the solos. SW7 HARMONY on the twin lines (E minor). |
| Revelations / Infinite Dreams (1) | SW2 MAIDEN CLEAN for the intros (Fender Twin, Strat voicing, chorus always on) → SW1 → SW8 LEAD. |
| Hallowed Be Thy Name / The Trooper (1) | SW2 MAIDEN CLEAN for the Hallowed intro → SW1 → SW8 LEAD. SW7 HARMONY for the twin lines. |
| Fear of the Dark (1) | SW1 with the guitar's volume rolled back + SW9 DELAY for the quiet intro melody → volume up for the gallop → SW8 LEAD. |
| 2 A.M. / Journeyman (1) | SW3 MAIDEN ACOUSTIC for the quiet parts, best on the neck pickup, picked lightly. |
| Ain't Talkin' 'bout Love / Runnin' with the Devil (2) | SW1 VAN HALEN I. SW8 BOOST for the solos. |
| Panama / Hot for Teacher (2) | SW2 VAN HALEN 1984. SW9 DELAY (319 ms) for the solo. |
| Photograph / Rock of Ages (2) | SW3 PYROMANIA. SW9 DELAY (363 ms) for Photograph's solo. |
| Pour Some Sugar on Me / Armageddon It (2) | SW4 HYSTERIA. SW9 DELAY (529 ms) for the solo. |
| Where the Streets Have No Name (2) | SW5 U2 STREETS: the dotted-eighth delays are already on; play eighths. |
| Who's Crying Now, outro solo (6) | SW1 WHO'S CRYING NOW: a cranked '71 Fender Twin with the TS9 push (SW8) and a 500 ms quarter-note delay (SW9) already on; bridge humbucker, long vibrato. The amp is undocumented: this is an approximation. |
| Sweet Child O' Mine / Welcome to the Jungle (6) | SW2 SWEET CHILD O' MINE. SW8 BOOST for the solos, SW6 WAH + EXP A for Sweet Child's outro solo, SW9 DELAY (318 ms) for the Jungle intro. Eb tuning. |
| Crazy Train (6) | SW3 CRAZY TRAIN: the Distortion+ and its EQ curve are always on. SW9 DELAY (380 ms) for the solo. |
| Master of Puppets (6) | SW4 MASTER OF PUPPETS: stereo, tight gate. SW8 BOOST + SW9 DELAY (400 ms) for Kirk's solo. |
| Eruption (6) | SW5 ERUPTION: the 300 ms tape echo is on; SW9 off for the body, back on for the ending. Half step down. |
| Pride and Joy (7) | SW1 PRIDE AND JOY: Vibroverb left + Dumble right with the TS9 (SW8) already on; neck/middle pickup if you have one (the rig adds a Strat voicing). SW7 VIBE is the slow Vibratone of Cold Shot. Half step down. |
| Voodoo Child (Slight Return) (7) | SW2 VOODOO CHILD: Fuzz Face into a 100 W Marshall, always on. SW6 WAH + EXP A for the intro; SW7 VIBE for the 1969-70 live versions (Uni-Vibe). Half step down. |
| Bohemian Rhapsody, guitar solo (7) | SW3 BOHEMIAN RHAPSODY: the treble booster (SW8) into a dimed AC30 is on; SW8 off for a darker AC30. |
| Whole Lotta Love (7) | SW4 WHOLE LOTTA LOVE: Les Paul into a Plexi (a stand-in for Page's Vox Super Beatle). For the solo, SW6 WAH and park EXP A forward. |
| Back in Black (7) | SW5 BACK IN BLACK: Malcolm's Super Bass left, Angus's Super Lead right, low gain. SW8 BOOST (the Schaffer-Vega) for the solos. |

The seven Maiden era banks (Number of the Beast to Dance of Death) are retired. Their research
is in `rigs/archive/`, and the builder skips it.

**Two soloists:** use the neck pickup for Murray's fluid legato and the bridge for Smith's and Gers' bite. **Wah** is SW6 plus EXP A; **volume swells** are EXP B.

**On the hardtail Boden** (any guitar whose profile says `exp_a: whammy`): SW6 + EXP A are the whammy instead of the wah. On a lead preset, rock back to the heel for a dive bomb (−12 st), and flick it for a gargle. On a clean preset, small rocks are bar wiggles (−2 st at the heel). SW6 disarms it, so a bumped pedal can't detune.

### When something's off

| Symptom | Fix |
|---|---|
| No sound | The tuner mute may be on: press SW10. Otherwise check Input 2 and the Scarlett's monitor knob. |
| A song's lead stays on after a song change | It doesn't: a song's PC puts LEAD and DELAY back off. If the pedalboard shows "?", press the song again. |
| Crackles or dropouts | Close the tuner (SW10). Log out and in so Qtractor gets real-time priority. Avoid heavy apps while playing. |
| Guitar too loud or quiet next to the music | Use the Scarlett monitor knob for overall level and EXP B for the guitar; leave the Linux volume at 100 %. |
| The rig won't start | GuitarMood shows the error. Close it and open it again; from a terminal, `uv run qtractor_rig.py down`, then `up`. For details: `journalctl --user -u qtractor-rig`. |
| GuitarMood shows "?" | It joined a rig that was already running: press a scene switch and it syncs. |

## FCB1010 side

**The pedal is a fixed address generator, flashed once; all mapping is software.** Every
switch sends only its own address on MIDI channel 16 (bank b: SW1–5 = PC `b*10 + sw-1`, SW6–10 =
CC 102–106 with value `b`; EXP A/B stay CC 27/7 on channel 1). `fcb_router.py`, a persistent
ALSA sequencer client ("FCB Router"), sits between the FCB and Qtractor's "FCB" bus: it turns
each address into exactly what `rig.py`'s layout defines for that switch (plus the song's
chorus CCs after a song's PC), passes everything else through, and reloads the layout within a
second of any edit to `rig.py`, `tone3000.py` or `rigs/`. **A layout change never needs a flash.**

```
FCB1010 ──ch16 address──► FCB Router ──rig.py layout──► Qtractor "FCB" bus ──► TONE3000s, DAW plugins
```

The router runs whenever the rig is up: in-process in GuitarMood, or inside the
`qtractor-rig-helper` unit that `qtractor_rig.py up` starts (never both: GuitarMood stops the
unit when it joins). It connects itself (FCB → router → Qtractor) and drops any direct
FCB → Qtractor link, so nothing arrives twice. If no router runs, GuitarMood's footer says
**FCB ROUTER DOWN** in red. It adds about 0.06 ms (experiments D21).

```
uv run rig.py show              # print the board layout
uv run fcb_router.py table      # every address and what it sends right now
uv run rig.py syx --universal   # write ~/Music/fcb-rig/fcb1010-universal.syx (verified)
uv run rig.py send --port "USB Midi"   # the one-time flash: the universal address map
uv run rig.py monitor           # watch what each press sends (decodes the addresses)
uv run rig.py pull              # read back the device's memory and check it
uv run fcb_router.py bench      # measure the router's added latency on test ports
```

Upload flow (stock firmware, once): hold DOWN while powering on → tap UP until the
CONFIGURATION LED lights → tap footswitch 7 (SYSEX RCV) → `rig.py send --port "USB Midi"` →
**hold DOWN ~2.5 s to save** → recalibrate the expression pedals (hold 1+5
while powering on). Full details in [RIG-NOTES.md](RIG-NOTES.md).

The SysEx encoding is vendored from
[riban-bw/fcb1010](https://github.com/riban-bw/fcb1010) (MIT), verified
against real V2.5 hardware.

## BIAS FX 2 side

BIAS FX 2 stores everything as JSON under
`~/Documents/PositiveGrid/BIAS_FX2/` — reverse-engineered here:

| File | Role |
|---|---|
| `midi.json` | global map: PC number → preset UUID (`preset.goto`), CC → app action (`utility.tuner`) |
| `GlobalPresets/bank.json` | bank registry (`LiveBanks`) |
| `GlobalPresets/<bank>/preset.json` | bank index (`LivePresets`) — presets invisible until listed here |
| `GlobalPresets/<bank>/<preset>/data.json` | signal chain (`sigPath`), scenes, embedded amps |
| `GlobalPresets/<bank>/<preset>/midi.json` | per-pedal CC wiring (`power_midi` toggle, `midi_param` sweep) |

Key findings that make file-level editing safe:

- A preset's `midi.json` references chain modules by the `id` field in
  `data.json` — stable UUIDs.
- Scene snapshots (`scenes.slot[].iTonesPreset.Fxs`) are keyed by module
  `uniqueid`, **not position**, so inserting modules doesn't corrupt scenes —
  append matching snapshot entries and everything stays consistent.
- PC targets any bank by UUID, so pedal-triggered presets don't have to share
  a bank (this repo builds a dedicated, PC-ordered bank anyway).

```
uv run biasfx2.py map      # preview PC -> preset and CC -> pedal wiring
uv run biasfx2.py wire     # build the bank, write all MIDI mappings
uv run biasfx2.py pedals   # insert missing pedals into chains, then wire
```

Quit BIAS FX 2 before running — it overwrites these files on exit.
`wire` is idempotent and preserves in-app chain edits; re-run it after adding
modules in the app and they get wired automatically.

## Hardware gotcha worth knowing

Cheap no-name USB-MIDI cables can pass 3-byte channel messages perfectly and
**silently drop SysEx — sometimes in one direction only**. A working
`monitor` proves nothing about dumps. `pull`'s byte count is the real test;
if it stays silent while the pedal's transmit LED blinks, the cable eats
SysEx and you need a proper interface (Roland UM-ONE mkII works).

## Adapting it

Fork, then edit the tables at the top of each script: `SONGS`/`TOGGLES` in
`rig.py`; `TARGETS` (source bank/preset UUIDs from your own library) and
`ADDITIONS` in `biasfx2.py`. `TONES.md` documents the reference rig's 15
presets — from Gilmour to djent — as a worked example.

Quit the app and back up `~/Documents/PositiveGrid/BIAS_FX2/` before the
first `wire`.

## TONE3000 side (Linux)

`tone3000.py` builds the same rig for the native TONE3000 plugin (NAM
captures + IRs), using full-stack captures of each player's actual record/live
rig from the public TONE3000 catalog.

The rig is built and measured against **TONE3000 v0.0.12** (linux-x64 release from
[GitHub](https://github.com/tone-3000/tone3000-plugin/releases/tag/v0.0.12), sha256
`c45ea5d64e6eef991b14f1883a4249ed1a883253db1a9d9f0605e0540aba5fc7`). `./bootstrap.sh`
downloads, checks and installs that release; by hand it's `tar xzf` and the tarball's
`./install.sh` (VST3/LV2/CLAP/standalone + factory presets under `~/.config/TONE3000`),
then `uv run tone3000.py configure` to restore the launcher's PipeWire quantum. Don't run
an older build: v0.0.9 sized every IR convolver to the host's *maximum* block (Qtractor
promises 2048 at a 256 quantum), which glitched the acoustic presets (experiments D15).

```
uv run tone3000.py map        # preview presets and MIDI map
uv run tone3000.py configure  # standalone: JACK 48k/256, guitar input, FCB MIDI in,
                              # mono input, NAM calibration, interface at unity
uv run tone3000.py build      # download captures, write 15 presets + MIDI map
```

Quit TONE3000 first — the standalone rewrites its settings on exit.

What's reverse-engineered:

| File | Role |
|---|---|
| `~/.config/TONE3000/Presets/<id>.t3kpreset` | preset: `T3KH` + int32 header size + a `T3KPresetHeader` (id, name) ValueTree + the `T3KPreset` body (TONE3000 ≥ 0.0.10; v0.0.9's `T3KB` + body still loads, its id = the file stem); each block embeds its tone JSON and the raw `.nam`/`.wav` |
| `~/.config/TONE3000/Presets/order.json` | JSON array of `user:<id>` / `factory:<id>`; Program Change N = Nth entry |
| `~/.config/TONE3000/TONE3000.settings` | JUCE standalone settings; `filterState` (JUCE base64) holds plugin state incl. `MidiMappings`, `audioSetup` holds device + enabled MIDI inputs |

TONE3000 has no wah/modulation/delay blocks (v0.0.12 adds only a global input pitch
shifter, see TONE3000.md) and maps CCs globally by block
*position*, so every preset shares one layout: block 1 lead boost (CC 22),
block 2 song drive (CC 23), block 3 full stack; CC 20 noise gate, CC 21 stereo
spread, CC 27 treble sweep. Toggles flip on any value ≥ 64 (and on a
value < 64 that doesn't follow one ≥ 64, i.e. isn't a release),
so the stock FCB1010's constant 127 works. The tuner isn't MIDI-mappable.

## DAW rig (Qtractor, Linux)

`qtractor_rig.py` puts the same TONE3000 presets inside Qtractor. It adds real
pedals, a compressor and limiter after the amp, and recording. The whole session
is generated, so there is nothing to click:

```
sudo pacman -S --needed qtractor x42-plugins-lv2 lsp-plugins-lv2 guitarix uv
omarchy plugin add https://github.com/WayneKruger/omarchy-fretwise.git --enable   # the SW10 tuner
uv run qtractor_rig.py up       # write ~/Music/fcb-rig/rig.qtr, launch at quantum 512 (GuitarMood does this for you)
uv run qtractor_rig.py record   # take: processed stereo rig + dry DI
uv run qtractor_rig.py stop
uv run qtractor_rig.py down     # save + quit
```

```
Scarlett In 2 ─► Wah ─► TONE3000 (CLAP) ─► Octaver ─► Compressor ─► Volume ─► Limiter ─► Scarlett out
FCB1010 ─► PC/CC straight into TONE3000; Qtractor binds SW6 wah, SW7 octaver, EXP A wah sweep,
           EXP B the Volume stage (Rig bus, before the limiter)
```

This brings back the FCB layout's original intent: SW6 wah, SW7 octaver, EXP A wah
sweep. TONE3000 keeps its block toggles (song banks: SW8 LEAD, SW9 drive; Maiden banks: SW8 boost, SW9 delay + reverb) SW10 is the tuner. EXP B is the
DAW's Volume stage on the Rig bus, just before the limiter: it covers all three rigs, a preset
change never resets it, and the router gives it an audio taper (heel silent, full toe = 0 dB,
where the rig starts: the presets' level, matched to YouTube's -14 LUFS for play-along;
`uv run fcb_router.py volume` prints the curve,
experiments D22). The
limiter keeps peaks under −1 dBFS. The compressor is in the chain but bypassed by default:
it cut the loudness spread across presets from 9.2 to 4.6 dB (`experiments/README.md` D0–D4),
but it also flattened palm mutes, and the rig sounds better without it (D16). Run the standalone
*or* the DAW, not both.

### Iron Maiden scenes (history: the seven era banks 03–09, now retired to rigs/archive; the Maiden bank, now bank 1, keeps the 2000s rig and the same scene mechanics)

*Since D41 the Maiden bank is a song bank (SW1 MAIDEN HEAVY, SW2 CLEAN, SW3 ACOUSTIC, SW8 LEAD, SW9 DELAY); the scene switches below are history, kept as the record of how it played.*

| Bank | Era | Rigs (Murray left, partner right) |
|---|---|---|
| 03 | The Number of the Beast (1982) | Marshall JMP 2204 / JMP 1987 jumpered |
| 04 | Piece of Mind (1983) | '76 JMP 50 W full rig / JMP 2204 |
| 05 | Powerslave (1984) | Marshall 1987 50 W / JMP 2203 |
| 06 | Somewhere in Time (1986) | Gallien-Krueger 250ML ×2 |
| 07 | Seventh Son (1988) | GK 250ML / GK 2000CPL |
| 08 | Fear of the Dark (1992) | JCM900 4100 / JCM800 2203 (Gers) |
| 09 | Brave New World / Dance of Death | Marshall JMP-1 / JCM2000 DSL |

Every bank has the same footswitches (full map at the top of this README):

```
SW1 RHYTHM   SW2 SOLO     SW3 CLEAN   SW4 ACOUSTIC        SW5 CRUNCH
SW6 wah      SW7 HARMONY  SW8 boost   SW9 delay + reverb  SW10 TUNER
EXP A wah sweep                        EXP B volume
```

Scenes switch instantly. The DAW runs a heavy and a clean TONE3000 side by side, and
each switch sends absolute CCs, never a mid-song preset load (which would leave a
60–170 ms hole). What each switch does:

- **SOLO** pushes the amps and adds +2 dB with a lead echo timed to the era's signature
  song (The Trooper 375 ms, Fear of the Dark 750 ms, …).
- **HARMONY** (toggle) adds the second guitarist, a diatonic third above whatever you play,
  in the song's key, through the partner's own amp: Smith or Gers for that era. It's built
  from x42 autotune stages on the clean DI, and pitch tests put 8/8 notes on the right third.
- **CRUNCH** is the volume-knob-down sound, like the Fear of the Dark intro.
- **CLEAN** and **ACOUSTIC** use the era's reverby clean and electric-to-acoustic presets.
- **Changing song or bank:** press RHYTHM, CLEAN or ACOUSTIC first; each of those loads the era.

All 21 presets are levelled and both guitar sides are balanced to within 0.1 dB
(experiments D8–D10). A small helper (`qtractor_rig.py helper`, started by `up`; GuitarMood does the same job in-process) applies
each song's echo time and harmony key when the era loads (D11–D12). The gear and its sources are in `rigs/RIGS.md` and each
`rigs/NN-maiden-*.json`.

Upload the FCB layout (`uv run rig.py syx out.syx && amidi -p hw:2,0 -s out.syx`, with the
FCB in SYSEX RCV mode; see RIG-NOTES.md), then open GuitarMood (or `uv run qtractor_rig.py up`).
The SW10 tuner is [Fretwise](https://github.com/WayneKruger/omarchy-fretwise), a verified
Omarchy bar plugin. It listens only while its panel is open, so SW10 sets its `captureSource`
to the guitar input and summons the panel (`omarchy-shell shell summon`), and the next press
hides it. Off Omarchy, the helper falls back to Chromatic (Flathub), re-patched onto the guitar.

## License

MIT. Vendored `lib/fcb1010.py` is MIT © Brian Walton (riban.co.uk).
