"""The whammy: EXP A as a pitch pedal, for a guitar with no tremolo (experiments D39).

The guitar profile decides what EXP A and SW6 do (guitars.py `"exp_a"`): "wah" (the default, the
JP70 has a tremolo) or "whammy" (the hardtail Strandberg). In whammy mode, in every bank:
- EXP A is a Floyd Rose bar (experiments D49): toe = rest (no shift, where the pedal rests),
  heel = the bar all the way down, strings slack. One range on every preset, no more and no less:
  the pedal's travel follows a bar's tension, so pitch = sqrt(tension) falls slowly near rest (a
  small rock is a wiggle) and races to slack at the heel (floyd_st). A Floyd also pulls up 1-3 st,
  but a treadle's rest has to be one of its two hard stops for the foot to find it: the toe.
- SW6 arms and disarms it (armed whenever the mode comes on), so a bumped pedal can't detune.

The stage is gx_detune in its realtime mode, first on the Heavy track after Guitar Match, so the
heavy, clean and harmony rigs all hear the dive and the amp distorts the dived note
(qtractor_rig.WHAMMY). D39 measured every installed shifter offline: gx_detune realtime plays
10-12 ms late while shifting, 2-3 cents off; Rubber Band 55-180 ms, fat1 22 ms and +-2 st only.

At rest it plays its dry path: bit-exact, no latency (WET 0, DRY 100). Leaving the toe crossfades
to the shifted path (WET 100, DRY 0) over FADE; back at the toe, once the glide reaches 0, it
fades back. The plugin keeps running, so its buffers are never stale when it engages. gx_detune
steps WET/DRY once per block, so a one-block switch clicked (D39): the fade spreads it out.

The pitch is a 14-bit pitch bend on MIDI ch 1 that Qtractor maps onto DETUNE (-12..+12 st), not a
7-bit CC (9.4 cents a step over -12). The pedal still sends 7-bit values, so the router glides
between them: each new value ramps over the time since the previous one (5-60 ms), so a slow
dive is a ramp, not a staircase.
"""

import math

PORT_RANGE = (-12.0, 12.0)  # gx_detune's DETUNE port, which the pitch bend spans
DIVE_ST = PORT_RANGE[0]  # the heel: the bar on the body, strings slack (as deep as the stage goes)
PB_MAX = 0x3FFF
REST_RAW = 123  # EXP A at or past this (toward the toe) = rest: a pedal's toe rarely reads 127
GLIDE_MIN, GLIDE_MAX = 0.005, 0.06  # s
FADE = 0.1  # s: the dry <-> shifted crossfade (gx_detune steps WET/DRY per block; one jump clicks, D39)
HOLD = 0.25  # s at the toe before fading back to dry, so wiggles that touch the toe don't fade in and out
# gx_detune's shifted path is not level: its gain against the dry path, by shift (dB, the mean of
# the owner's two DI takes, experiments d39-whammy-gain.csv). WET trims it toward WET_TARGET_DB
# (it can only cut), so a dive doesn't swell +3 dB at 0 and -12 st.
GAIN_DB = [(0.0, 2.94), (-0.05, -2.74), (-0.1, -2.61), (-0.25, -2.26), (-0.5, -2.21), (-0.75, -1.75), (-1.0, -1.63), (-1.5, -1.14), (-2.0, -0.86), (-3.0, -0.35), (-4.0, -0.22), (-5.0, -0.55), (-6.0, 0.12), (-7.0, 0.91), (-8.0, 0.81), (-9.0, 0.84), (-10.0, 1.26), (-11.0, 1.76), (-12.0, 2.37)]
WET_TARGET_DB = -0.5
TICK = 0.004  # s between glide steps (the audio applies one value per 10.7 ms block anyway)

# MIDI ch 1 CCs (free on every map: guitarmood test_whammy_ccs_are_free)
CC_ARMED = 115    # the router reports the armed state (absolute, 127/0); nothing in Qtractor listens
CC_WET = 116      # Whammy WET (0-100 %)
CC_DRY = 117      # Whammy DRY (0-100 %)
CC_LATENCY = 118  # Whammy LATENCY mode: 0 then 127 after start puts gx_detune in realtime (D39)
WAH_TOGGLE_CC = 20  # SW6 in every bank's layout


def dive_st(rig=None, tags=()):
    """How far the heel dives (semitones): the bar's whole range, the same on every preset (D49)."""
    return DIVE_ST


def ranges(rigs=None, sheet=None):
    """{PC: dive semitones} for every preset (heavy and clean instances share PC numbers' meaning:
    the router looks up the PC of whichever instance plays)."""
    import tone3000 as t3k
    from pathlib import Path
    sheet = sheet or t3k.tone_sheet()
    rigs = rigs or t3k.load_rigs(sheet)
    tags = sheet.get("tags", {})
    return {r["pc"]: dive_st(r, tags.get(Path(r.get("_file", "")).stem, ())) for r in rigs}


def pitchbend(st):
    """Semitones -> the 14-bit pitch bend value (0..16383) that Qtractor maps onto DETUNE."""
    lo, hi = PORT_RANGE
    return max(0, min(PB_MAX, round((st - lo) / (hi - lo) * PB_MAX)))


def st_from_pitchbend(value):
    lo, hi = PORT_RANGE
    return lo + value / PB_MAX * (hi - lo)


def wet_gain_db(st):
    """gx_detune's gain at `st` (interpolated from GAIN_DB)."""
    pts = sorted(GAIN_DB)
    st = max(pts[0][0], min(pts[-1][0], st))
    for (a, ga), (b, gb) in zip(pts, pts[1:]):
        if a <= st <= b:
            return ga + (gb - ga) * (st - a) / (b - a) if b > a else ga
    return pts[-1][1]


def wet_level(st):
    """WET (0..1) that trims the shifted path at `st` to WET_TARGET_DB, or less loud if it can't."""
    return 10 ** (min(0.0, WET_TARGET_DB - wet_gain_db(st)) / 20)


def floyd_st(travel, dive=DIVE_ST):
    """A tremolo bar `travel` of the way down (0 = rest, 1 = on the body) -> semitones (D49).
    The bridge's travel takes tension off the strings in proportion, and a string's pitch goes as
    the square root of its tension: 12*log2(sqrt(1 - k*travel)) = 6*log2(1 - k*travel), with k
    so the bottom lands on `dive`. Slow near rest, racing to slack at the bottom: with -24 at the
    heel, a quarter of the travel is -2.3 st, half -5.5, three quarters -10.5."""
    travel = max(0.0, min(1.0, travel))
    k = 1.0 - 2.0 ** (dive / 6.0)
    return 6.0 * math.log2(1.0 - k * travel) if travel else 0.0


def shift_for(raw, dive=DIVE_ST):
    """EXP A's raw 0-127 -> semitones: 0 from REST_RAW to the toe, the bar's curve to `dive` at the heel."""
    if raw >= REST_RAW:
        return 0.0
    return floyd_st((REST_RAW - raw) / REST_RAW, dive)


class Whammy:
    """The whammy's state, pure: callers pass the time and send what comes back.
    Events are ("cc", 0, cc, value) and ("pb", 0, 0..16383); status() is for displays."""

    def __init__(self, mode=False, dive=DIVE_ST):
        self.mode, self.armed, self.dive = mode, True, dive
        self.raw, self.cur, self.pb = 127, 0.0, pitchbend(0.0)
        self.engaged = False
        self.ramp = None  # (t0, t1, s0, s1)
        self.fade = None  # (t0, t1, mix0, mix1): mix 0 = dry path, 1 = shifted path
        self.mix, self.sent = 0.0, (0, 127)  # the last (WET, DRY) CCs sent
        self.home_at = None  # when the pitch came home at the toe (the fade back waits HOLD)
        self.last_pedal = None
        self.fade_s = FADE

    # ---- what the router sends to put the stage at rest
    def rest(self):
        self.cur, self.ramp, self.engaged, self.fade, self.mix = 0.0, None, False, None, 0.0
        self.sent, self.home_at = (0, 127), None
        self.pb = pitchbend(0.0)
        return [("pb", 0, self.pb), ("cc", 0, CC_DRY, 127), ("cc", 0, CC_WET, 0),
                ("cc", 0, CC_ARMED, 127 if self.mode and self.armed else 0)]

    @staticmethod
    def startup():
        """After Qtractor starts: move gx_detune's LATENCY port so it re-plans in realtime mode
        (a value set at load is never applied, D39), then rest."""
        return [("cc", 0, CC_LATENCY, 0), ("cc", 0, CC_LATENCY, 127)]

    def set_mode(self, on):
        self.mode, self.armed = bool(on), True
        self.raw = 127
        return self.rest()

    def toggle_arm(self, now=0.0):
        self.armed = not self.armed
        if not self.armed:
            return self.rest()
        return [("cc", 0, CC_ARMED, 127)] + self._retarget(now)

    def set_dive(self, dive, now=None):
        if dive == self.dive:
            return []
        self.dive = dive
        return self._retarget(now) if self.engaged or self.raw < REST_RAW else []

    @property
    def target(self):
        return shift_for(self.raw, self.dive) if self.mode and self.armed else 0.0

    @property
    def gliding(self):
        """Something is still moving (pitch, crossfade, or the wait at the toe): keep ticking."""
        return self.ramp is not None or self.fade is not None or self.home_at is not None

    def pedal(self, raw, now):
        """EXP A moved to `raw`. -> events to send now (the rest come from tick())."""
        self.raw = raw
        if not self.mode or not self.armed:
            return []
        gap = GLIDE_MAX if self.last_pedal is None else now - self.last_pedal
        self.last_pedal = now
        return self._retarget(now, max(GLIDE_MIN, min(GLIDE_MAX, gap)))

    def _retarget(self, now, glide=GLIDE_MIN):
        now = 0.0 if now is None else now
        out = []
        target = self.target
        if target != 0.0:
            self.home_at = None
            if not self.engaged:  # leaving the toe: fade to the shifted path, from 0
                self.engaged = True
                self.cur, self.pb = 0.0, pitchbend(0.0)
                out.append(("pb", 0, self.pb))
                self._start_fade(now, True)
        self.ramp = (now, now + glide, self.cur, target)
        return out + self.tick(now)

    def _start_fade(self, now, to_wet):
        target = 1.0 if to_wet else 0.0
        self.fade = None if self.fade_s <= 0 else (now, now + self.fade_s, self.mix, target)
        if self.fade is None:
            self.mix = target

    def _mix_ccs(self):
        """WET/DRY for the current mix and pitch: WET carries the level trim (wet_level)."""
        wet = round(127 * self.mix * wet_level(self.cur))
        dry = round(127 * (1.0 - self.mix))
        out = []
        if wet != self.sent[0]:  # wet first, dry second: never a silent block between them
            out.append(("cc", 0, CC_WET, wet))
        if dry != self.sent[1]:
            out.append(("cc", 0, CC_DRY, dry))
        self.sent = (wet, dry)
        return out

    def tick(self, now):
        """Advance the glide and the crossfade to `now`. -> pitch bends and WET/DRY steps; the fade
        back to the dry path once the pitch has been home at the toe for HOLD."""
        out = []
        if self.ramp is not None:
            t0, t1, s0, s1 = self.ramp
            frac = 1.0 if now >= t1 else max(0.0, (now - t0) / (t1 - t0))
            self.cur = s0 + (s1 - s0) * frac
            pb = pitchbend(self.cur)
            if pb != self.pb:
                self.pb = pb
                out.append(("pb", 0, pb))
            if frac >= 1.0:
                self.ramp = None
                if s1 == 0.0 and self.engaged:
                    self.home_at = now
        if self.home_at is not None and now - self.home_at >= HOLD and self.target == 0.0:
            self.home_at, self.engaged = None, False
            self._start_fade(now, False)
        if self.fade is not None:
            t0, t1, m0, m1 = self.fade
            frac = 1.0 if now >= t1 else max(0.0, (now - t0) / (t1 - t0))
            self.mix = m0 + (m1 - m0) * frac
            if frac >= 1.0:
                self.fade = None
        if self.engaged or self.mix > 0 or self.sent != (0, 127):
            out += self._mix_ccs()
        return out

    def status(self):
        return ("whammy", self.mode, self.armed, round(self.cur, 2), self.dive, self.raw)
