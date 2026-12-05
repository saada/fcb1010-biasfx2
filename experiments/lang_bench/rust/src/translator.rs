//! A line-for-line port of fcb_router.Translator + whammy.Whammy (experiments D43).
//! Python's round() is round-half-to-even: every round here is `round_ties_even`.

use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Msg {
    Pc(u8, u8),
    Cc(u8, u8, u8),
    Pb(u8, i32),
}

impl Msg {
    pub fn fmt(&self) -> String {
        match *self {
            Msg::Pc(ch, v) => format!("pc {ch} {v}"),
            Msg::Cc(ch, c, v) => format!("cc {ch} {c} {v}"),
            Msg::Pb(ch, v) => format!("pb {ch} {v}"),
        }
    }
}

pub const SCENE_SELECT_CC: u8 = 81;
pub const ADDRESS_CHANNEL: u8 = 15;
pub const VOLUME_CC: u8 = 7;
pub const EXP_A_CC: u8 = 27;
const ADDRESS_CC: [u8; 5] = [102, 103, 104, 105, 106];

// whammy.py
pub const DIVE_ST: f64 = -12.0;
const PORT_RANGE: (f64, f64) = (-12.0, 12.0);
const PB_MAX: f64 = 16383.0;
const REST_RAW: i32 = 123;
const GLIDE_MIN: f64 = 0.005;
const GLIDE_MAX: f64 = 0.06;
const FADE: f64 = 0.1;
const HOLD: f64 = 0.25;
const GAIN_DB: [(f64, f64); 19] = [
    (0.0, 2.94), (-0.05, -2.74), (-0.1, -2.61), (-0.25, -2.26), (-0.5, -2.21), (-0.75, -1.75), (-1.0, -1.63),
    (-1.5, -1.14), (-2.0, -0.86), (-3.0, -0.35), (-4.0, -0.22), (-5.0, -0.55), (-6.0, 0.12), (-7.0, 0.91),
    (-8.0, 0.81), (-9.0, 0.84), (-10.0, 1.26), (-11.0, 1.76), (-12.0, 2.37),
];
const WET_TARGET_DB: f64 = -0.5;
pub const TICK: f64 = 0.004;
const CC_ARMED: u8 = 115;
const CC_WET: u8 = 116;
const CC_DRY: u8 = 117;
pub const WAH_TOGGLE_CC: u8 = 20;

fn pyround(x: f64) -> i64 {
    x.round_ties_even() as i64
}

pub fn volume_cc(raw: i32) -> u8 {
    let travel = raw as f64 / 127.0;
    if travel <= 0.0 {
        return 0;
    }
    let db = -40.0 * (1.0 - travel.min(1.0));
    let trim = 1.0 / 10.0;
    let cc = pyround(10f64.powf(db / 20.0) / (trim * 10.0) * 127.0);
    cc.clamp(0, 127) as u8
}

pub fn pitchbend(st: f64) -> i32 {
    let (lo, hi) = PORT_RANGE;
    pyround((st - lo) / (hi - lo) * PB_MAX).clamp(0, 16383) as i32
}

fn sorted_gain() -> [(f64, f64); 19] {
    let mut pts = GAIN_DB;
    pts.sort_by(|a, b| a.partial_cmp(b).unwrap());
    pts
}

pub fn wet_gain_db(st: f64, pts: &[(f64, f64); 19]) -> f64 {
    let st = pts[0].0.max(pts[18].0.min(st));
    for w in pts.windows(2) {
        let ((a, ga), (b, gb)) = (w[0], w[1]);
        if a <= st && st <= b {
            return if b > a { ga + (gb - ga) * (st - a) / (b - a) } else { ga };
        }
    }
    pts[18].1
}

pub fn shift_for(raw: i32, dive: f64) -> f64 {
    if raw >= REST_RAW {
        return 0.0;
    }
    dive * (REST_RAW - raw) as f64 / REST_RAW as f64
}

pub struct Whammy {
    pub mode: bool,
    pub armed: bool,
    pub dive: f64,
    pub raw: i32,
    pub cur: f64,
    pub pb: i32,
    pub engaged: bool,
    ramp: Option<(f64, f64, f64, f64)>,
    fade: Option<(f64, f64, f64, f64)>,
    mix: f64,
    sent: (i64, i64),
    home_at: Option<f64>,
    last_pedal: Option<f64>,
    fade_s: f64,
    gain: [(f64, f64); 19],
}

impl Whammy {
    pub fn new(mode: bool) -> Self {
        Whammy {
            mode, armed: true, dive: DIVE_ST, raw: 127, cur: 0.0, pb: pitchbend(0.0), engaged: false,
            ramp: None, fade: None, mix: 0.0, sent: (0, 127), home_at: None, last_pedal: None, fade_s: FADE,
            gain: sorted_gain(),
        }
    }

    fn wet_level(&self, st: f64) -> f64 {
        10f64.powf((0.0f64).min(WET_TARGET_DB - wet_gain_db(st, &self.gain)) / 20.0)
    }

    pub fn rest(&mut self, out: &mut Vec<Msg>) {
        self.cur = 0.0;
        self.ramp = None;
        self.engaged = false;
        self.fade = None;
        self.mix = 0.0;
        self.sent = (0, 127);
        self.home_at = None;
        self.pb = pitchbend(0.0);
        out.push(Msg::Pb(0, self.pb));
        out.push(Msg::Cc(0, CC_DRY, 127));
        out.push(Msg::Cc(0, CC_WET, 0));
        out.push(Msg::Cc(0, CC_ARMED, if self.mode && self.armed { 127 } else { 0 }));
    }

    pub fn set_mode(&mut self, on: bool, out: &mut Vec<Msg>) {
        self.mode = on;
        self.armed = true;
        self.raw = 127;
        self.rest(out);
    }

    pub fn toggle_arm(&mut self, now: f64, out: &mut Vec<Msg>) {
        self.armed = !self.armed;
        if !self.armed {
            return self.rest(out);
        }
        out.push(Msg::Cc(0, CC_ARMED, 127));
        self.retarget(now, GLIDE_MIN, out);
    }

    pub fn set_dive(&mut self, dive: f64, now: f64, out: &mut Vec<Msg>) {
        if dive == self.dive {
            return;
        }
        self.dive = dive;
        if self.engaged || self.raw < REST_RAW {
            self.retarget(now, GLIDE_MIN, out);
        }
    }

    pub fn target(&self) -> f64 {
        if self.mode && self.armed { shift_for(self.raw, self.dive) } else { 0.0 }
    }

    pub fn gliding(&self) -> bool {
        self.ramp.is_some() || self.fade.is_some() || self.home_at.is_some()
    }

    pub fn pedal(&mut self, raw: i32, now: f64, out: &mut Vec<Msg>) {
        self.raw = raw;
        if !self.mode || !self.armed {
            return;
        }
        let gap = match self.last_pedal { None => GLIDE_MAX, Some(t) => now - t };
        self.last_pedal = Some(now);
        self.retarget(now, GLIDE_MIN.max(GLIDE_MAX.min(gap)), out);
    }

    fn retarget(&mut self, now: f64, glide: f64, out: &mut Vec<Msg>) {
        let target = self.target();
        if target != 0.0 {
            self.home_at = None;
            if !self.engaged {
                self.engaged = true;
                self.cur = 0.0;
                self.pb = pitchbend(0.0);
                out.push(Msg::Pb(0, self.pb));
                self.start_fade(now, true);
            }
        }
        self.ramp = Some((now, now + glide, self.cur, target));
        self.tick(now, out);
    }

    fn start_fade(&mut self, now: f64, to_wet: bool) {
        let target = if to_wet { 1.0 } else { 0.0 };
        if self.fade_s <= 0.0 {
            self.fade = None;
            self.mix = target;
        } else {
            self.fade = Some((now, now + self.fade_s, self.mix, target));
        }
    }

    fn mix_ccs(&mut self, out: &mut Vec<Msg>) {
        let wet = pyround(127.0 * self.mix * self.wet_level(self.cur));
        let dry = pyround(127.0 * (1.0 - self.mix));
        if wet != self.sent.0 {
            out.push(Msg::Cc(0, CC_WET, wet as u8));
        }
        if dry != self.sent.1 {
            out.push(Msg::Cc(0, CC_DRY, dry as u8));
        }
        self.sent = (wet, dry);
    }

    pub fn tick(&mut self, now: f64, out: &mut Vec<Msg>) {
        if let Some((t0, t1, s0, s1)) = self.ramp {
            let frac = if now >= t1 { 1.0 } else { (0.0f64).max((now - t0) / (t1 - t0)) };
            self.cur = s0 + (s1 - s0) * frac;
            let pb = pitchbend(self.cur);
            if pb != self.pb {
                self.pb = pb;
                out.push(Msg::Pb(0, pb));
            }
            if frac >= 1.0 {
                self.ramp = None;
                if s1 == 0.0 && self.engaged {
                    self.home_at = Some(now);
                }
            }
        }
        if let Some(h) = self.home_at {
            if now - h >= HOLD && self.target() == 0.0 {
                self.home_at = None;
                self.engaged = false;
                self.start_fade(now, false);
            }
        }
        if let Some((t0, t1, m0, m1)) = self.fade {
            let frac = if now >= t1 { 1.0 } else { (0.0f64).max((now - t0) / (t1 - t0)) };
            self.mix = m0 + (m1 - m0) * frac;
            if frac >= 1.0 {
                self.fade = None;
            }
        }
        if self.engaged || self.mix > 0.0 || self.sent != (0, 127) {
            self.mix_ccs(out);
        }
    }
}

pub struct Layout {
    pub table: HashMap<(u8, u8), Vec<Msg>>,
    pub ranges: HashMap<i64, f64>,
    pub exp_a: String,
}

pub fn load_layout(path: &str) -> Layout {
    let text = std::fs::read_to_string(path).expect("layout file");
    let v: serde_json::Value = serde_json::from_str(&text).expect("layout json");
    let mut table = HashMap::new();
    for row in v["layout"].as_array().unwrap() {
        let (b, s) = (row[0].as_u64().unwrap() as u8, row[1].as_u64().unwrap() as u8);
        let evs = row[2].as_array().unwrap().iter().map(|e| {
            let n = |i: usize| e[i].as_i64().unwrap();
            match e[0].as_str().unwrap() {
                "pc" => Msg::Pc(n(1) as u8, n(2) as u8),
                "cc" => Msg::Cc(n(1) as u8, n(2) as u8, n(3) as u8),
                _ => Msg::Pb(n(1) as u8, n(2) as i32),
            }
        }).collect();
        table.insert((b, s), evs);
    }
    let mut ranges = HashMap::new();
    if let Some(m) = v["whammy"].as_object() {
        for (k, val) in m {
            ranges.insert(k.parse::<i64>().unwrap(), val.as_f64().unwrap());
        }
    }
    let exp_a = v["exp_a"].as_str().unwrap_or("wah").to_string();
    Layout { table, ranges, exp_a }
}

pub fn decode(m: &Msg) -> Option<(u8, u8)> {
    match *m {
        Msg::Pc(ch, v) if ch == ADDRESS_CHANNEL && v <= 99 && v % 10 < 5 => Some((v / 10, v % 10 + 1)),
        Msg::Cc(ch, c, v) if ch == ADDRESS_CHANNEL && (102..=106).contains(&c) && v <= 9 => {
            Some((v, ADDRESS_CC.iter().position(|&x| x == c).unwrap() as u8 + 6))
        }
        _ => None,
    }
}

pub struct Translator {
    pub table: HashMap<(u8, u8), Vec<Msg>>,
    pub ranges: HashMap<i64, f64>,
    pub whammy: Whammy,
    heavy_pc: Option<i64>,
    clean_pc: Option<i64>,
    clean_selected: bool,
    volume: [u8; 128],
}

impl Translator {
    pub fn new(l: &Layout, exp_a: &str) -> Self {
        let mut volume = [0u8; 128];
        for (raw, v) in volume.iter_mut().enumerate() {
            *v = volume_cc(raw as i32);
        }
        Translator {
            table: l.table.clone(), ranges: l.ranges.clone(), whammy: Whammy::new(exp_a == "whammy"),
            heavy_pc: None, clean_pc: None, clean_selected: false, volume,
        }
    }

    pub fn set_exp_a(&mut self, job: &str, out: &mut Vec<Msg>) {
        if (job == "whammy") == self.whammy.mode {
            return;
        }
        self.whammy.set_mode(job == "whammy", out);
    }

    fn follow(&mut self, events: &[Msg], now: f64, out: &mut Vec<Msg>) {
        for e in events {
            match *e {
                Msg::Pc(0, v) => self.heavy_pc = Some(v as i64),
                Msg::Pc(1, v) => self.clean_pc = Some(v as i64),
                Msg::Cc(0, SCENE_SELECT_CC, v) => self.clean_selected = v > 63,
                _ => {}
            }
        }
        let pc = if self.clean_selected { self.clean_pc } else { self.heavy_pc };
        let dive = pc.and_then(|p| self.ranges.get(&p).copied()).unwrap_or(DIVE_ST);
        self.whammy.set_dive(dive, now, out);
    }

    pub fn tick(&mut self, now: f64, out: &mut Vec<Msg>) {
        self.whammy.tick(now, out);
    }

    /// Appends the MIDI to send to `out`; returns the address, if any.
    pub fn translate(&mut self, ev: Msg, now: f64, out: &mut Vec<Msg>) -> Option<(u8, u8)> {
        let addr = decode(&ev);
        let Some(a) = addr else {
            match ev {
                Msg::Cc(0, VOLUME_CC, v) => out.push(Msg::Cc(0, VOLUME_CC, self.volume[v as usize])),
                Msg::Cc(0, EXP_A_CC, v) if self.whammy.mode => self.whammy.pedal(v as i32, now, out),
                Msg::Pc(ADDRESS_CHANNEL, _) | Msg::Cc(ADDRESS_CHANNEL, _, _) | Msg::Pb(ADDRESS_CHANNEL, _) => {}
                _ => {
                    out.push(ev);
                    self.follow(&[ev], now, out);
                }
            }
            return None;
        };
        let start = out.len();
        if let Some(evs) = self.table.get(&a) {
            out.extend_from_slice(evs);
        }
        let arm = Msg::Cc(0, WAH_TOGGLE_CC, 127);
        if self.whammy.mode && out[start..].contains(&arm) {
            let mut kept: Vec<Msg> = out[start..].iter().copied().filter(|e| *e != arm).collect();
            self.whammy.toggle_arm(now, &mut kept);
            out.truncate(start);
            out.extend(kept);
        }
        let evs: Vec<Msg> = out[start..].to_vec();
        self.follow(&evs, now, out);
        addr
    }
}
