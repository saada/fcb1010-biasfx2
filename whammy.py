"""The whammy: EXP A as a Floyd Rose bar, for a guitar with no tremolo (experiments D39, D49).

The guitar profile decides what EXP A and SW6 do (guitars.py `"exp_a"`): "wah" (the default, the
JP70 has a tremolo) or "whammy" (the hardtail Strandberg). In whammy mode, in every bank:
- EXP A is a Floyd Rose bar (D49): toe = rest (no shift, where the pedal rests), heel = the bar
  all the way down, strings slack (-24 st). One range on every preset, no more and no less: the
  pedal's travel follows a bar's tension, so pitch = sqrt(tension) falls slowly near rest (a small
  rock is a wiggle) and races to slack at the heel (floyd_st). A Floyd also pulls up 1-3 st, but a
  treadle's rest has to be one of its two hard stops for the foot to find it: the toe. The treadle
  spends more of its travel near the note than a bar does (pedal_st: travel**FEEL), and the pitch
  follows it with a bar's inertia (TAU), so a small rock is a gentle wiggle that slides, not the
  stepped pitch of autotune (D50).
- SW6 arms and disarms it (armed whenever the mode comes on), so a bumped pedal can't detune.

The stage is TONE3000's splice shifter (mod-splice-shifter, LV2, MIT; qtractor_rig.WHAMMY) first
on the Heavy track after Guitar Match, so the heavy, clean and harmony rigs all hear the dive and
the amp distorts the dived note. It replaced gx_detune (D39), which cut everything above 6 kHz,
smeared chords and warbled (D49: 6-12 kHz -2.5 dB against -78, chords 0.96 against 0.79, 0.06
cents of warble against 0.59). It is a delay line whose tap drifts at the pitch ratio and splices
where the waveform matches, re-synced on each pick attack: at 0 st its output is the input 2 ms
late, bit for bit, so it simply stays in the path (no dry/shifted crossfade, so none of the
phasing gx_detune's fades made). In wah mode the stage is switched off (CC_ACTIVE) and adds nothing.

The pitch is a 14-bit pitch bend on MIDI ch 1 that Qtractor maps onto the shifter's Pitch port
(-24..+24 st), not a 7-bit CC. The pedal still sends 7-bit values, so the router glides between
them: each new value ramps over the time since the previous one (5-60 ms), so a slow dive is a
ramp, not a staircase.
"""

import math

PORT_RANGE = (-24.0, 24.0)  # the splice shifter's Pitch port, which the pitch bend spans
DIVE_ST = PORT_RANGE[0]  # the heel: the bar on the body, strings slack (as deep as the stage goes)
PB_MAX = 0x3FFF
REST_RAW = 123  # EXP A at or past this (toward the toe) = rest: a pedal's toe rarely reads 127
GLIDE_MIN, GLIDE_MAX = 0.005, 0.06  # s
RELEASE = 0.03  # s: disarming glides home this fast (the bar let go), never a jump
FEEL = 1.7  # the treadle's travel is raised to this before the bar's curve: more of it near the note (D50)
TAU = 0.02  # s: the pitch follows the pedal like a bar on springs, never ramp-and-hold (D50)
SETTLED = (PORT_RANGE[1] - PORT_RANGE[0]) / PB_MAX / 2  # st: closer than half a pitch-bend step = arrived
TICK = 0.004  # s between glide steps (the audio applies one value per 10.7 ms block anyway)

# MIDI ch 1 CCs (free on every map: guitarmood test_whammy_ccs_are_free)
CC_ARMED = 115    # the router reports the armed state (absolute, 127/0); nothing in Qtractor listens
CC_ACTIVE = 118   # the Whammy stage on (127, whammy mode) or bypassed (0, wah mode): Qtractor's Activate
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
    """Semitones -> the 14-bit pitch bend value (0..16383) that Qtractor maps onto the Pitch port."""
    lo, hi = PORT_RANGE
    return max(0, min(PB_MAX, round((st - lo) / (hi - lo) * PB_MAX)))


def st_from_pitchbend(value):
    lo, hi = PORT_RANGE
    return lo + value / PB_MAX * (hi - lo)


def floyd_st(travel, dive=DIVE_ST):
    """A tremolo bar `travel` of the way down (0 = rest, 1 = on the body) -> semitones (D49).
    The bridge's travel takes tension off the strings in proportion, and a string's pitch goes as
    the square root of its tension: 12*log2(sqrt(1 - k*travel)) = 6*log2(1 - k*travel), with k
    so the bottom lands on `dive`. Slow near rest, racing to slack at the bottom: with -24 at the
    heel, a quarter of the travel is -2.3 st, half -5.5, three quarters -10.5."""
    travel = max(0.0, min(1.0, travel))
    k = 1.0 - 2.0 ** (dive / 6.0)
    return 6.0 * math.log2(1.0 - k * travel) if travel else 0.0


def pedal_st(travel, dive=DIVE_ST):
    """The treadle's travel (0 = toe, 1 = heel) -> semitones: the bar's curve on travel**FEEL (D50).
    A bar's wiggle is a sliver of its travel; a foot can't move that finely, so the pedal spends
    more of its travel near the note: 5 % is about 5 cents, 10 % 16, 20 % 54, half -3 st, and the
    heel still lands on `dive`."""
    return floyd_st(max(0.0, min(1.0, travel)) ** FEEL, dive)


def shift_for(raw, dive=DIVE_ST):
    """EXP A's raw 0-127 -> semitones: 0 from REST_RAW to the toe, the pedal curve to `dive` at the heel."""
    if raw >= REST_RAW:
        return 0.0
    return pedal_st((REST_RAW - raw) / REST_RAW, dive)


class Whammy:
    """The whammy's state, pure: callers pass the time and send what comes back.
    Events are ("cc", 0, cc, value) and ("pb", 0, 0..16383); status() is for displays."""

    def __init__(self, mode=False, dive=DIVE_ST):
        self.mode, self.armed, self.dive = mode, True, dive
        self.raw, self.cur, self.pb = 127, 0.0, pitchbend(0.0)
        self.ramp = None  # (t0, t1, s0, s1): the goal, gliding between the pedal's 7-bit values
        self.goal = 0.0  # where the ramp says the bar is now; the pitch (cur) follows it with TAU
        self.last_tick = None
        self.last_pedal = None

    # ---- what the router sends to put the stage at rest
    def rest(self):
        """At rest, now: no shift, the stage on in whammy mode and bypassed otherwise."""
        self.cur, self.goal, self.ramp, self.last_tick = 0.0, 0.0, None, None
        self.pb = pitchbend(0.0)
        return [("pb", 0, self.pb), ("cc", 0, CC_ACTIVE, 127 if self.mode else 0),
                ("cc", 0, CC_ARMED, 127 if self.mode and self.armed else 0)]

    def set_mode(self, on):
        self.mode, self.armed = bool(on), True
        self.raw = 127
        return self.rest()

    def toggle_arm(self, now=0.0):
        self.armed = not self.armed
        out = [("cc", 0, CC_ARMED, 127 if self.armed else 0)]
        return out + self._retarget(now, GLIDE_MIN if self.armed else RELEASE)

    def set_dive(self, dive, now=None):
        if dive == self.dive:
            return []
        self.dive = dive
        return self._retarget(now) if self.raw < REST_RAW else []

    @property
    def target(self):
        return shift_for(self.raw, self.dive) if self.mode and self.armed else 0.0

    @property
    def gliding(self):
        """The pitch is still moving: keep ticking."""
        return self.ramp is not None or abs(self.cur - self.goal) > SETTLED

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
        target = self.target
        if not self.gliding and target == self.cur:
            return []  # already there (a rest message at the toe): nothing to glide
        self.ramp = (now, now + glide, self.goal, target)
        return self.tick(now)

    def tick(self, now):
        """Advance the glide to `now`. -> the pitch bends to send. The goal glides between the
        pedal's values; the pitch follows the goal through a one-pole lag (TAU), so it slides
        continuously, as a bar with springs does, instead of ramping and holding (D50)."""
        if not self.gliding:
            self.last_tick = now
            return []
        if self.ramp is not None:
            t0, t1, s0, s1 = self.ramp
            frac = 1.0 if now >= t1 else max(0.0, (now - t0) / (t1 - t0))
            self.goal = s0 + (s1 - s0) * frac
            if frac >= 1.0:
                self.ramp = None
        dt = TICK if self.last_tick is None else max(0.0, now - self.last_tick)
        self.last_tick = now
        self.cur += (self.goal - self.cur) * (1.0 - math.exp(-dt / TAU))
        if self.ramp is None and abs(self.cur - self.goal) <= SETTLED:
            self.cur = self.goal
        pb = pitchbend(self.cur)
        if pb != self.pb:
            self.pb = pb
            return [("pb", 0, pb)]
        return []

    def status(self):
        return ("whammy", self.mode, self.armed, round(self.cur, 2), self.dive, self.raw)
