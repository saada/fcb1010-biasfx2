// A line-for-line port of fcb_router.Translator + whammy.Whammy (experiments D43).
// Python's round() is round-half-to-even: every round here is pyround().

export type Msg = [number, number, number, number]; // [kind 0=pc 1=cc 2=pb, ch, a, b]
export const PC = 0, CC = 1, PB = 2;

export function fmt(m: Msg): string {
  if (m[0] === PC) return `pc ${m[1]} ${m[2]}`;
  if (m[0] === CC) return `cc ${m[1]} ${m[2]} ${m[3]}`;
  return `pb ${m[1]} ${m[2]}`;
}

const SCENE_SELECT_CC = 81;
export const ADDRESS_CHANNEL = 15;
export const VOLUME_CC = 7;
export const EXP_A_CC = 27;
const ADDRESS_CC = [102, 103, 104, 105, 106];

export const DIVE_ST = -12.0;
const LO = -12.0, HI = 12.0;
const PB_MAX = 16383;
const REST_RAW = 123;
const GLIDE_MIN = 0.005, GLIDE_MAX = 0.06;
const FADE = 0.1;
const HOLD = 0.25;
const GAIN_DB: [number, number][] = [
  [0.0, 2.94], [-0.05, -2.74], [-0.1, -2.61], [-0.25, -2.26], [-0.5, -2.21], [-0.75, -1.75], [-1.0, -1.63],
  [-1.5, -1.14], [-2.0, -0.86], [-3.0, -0.35], [-4.0, -0.22], [-5.0, -0.55], [-6.0, 0.12], [-7.0, 0.91],
  [-8.0, 0.81], [-9.0, 0.84], [-10.0, 1.26], [-11.0, 1.76], [-12.0, 2.37],
];
const PTS = [...GAIN_DB].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
const WET_TARGET_DB = -0.5;
export const TICK = 0.004;
const CC_ARMED = 115, CC_WET = 116, CC_DRY = 117;
export const WAH_TOGGLE_CC = 20;

export function pyround(x: number): number {
  const f = Math.floor(x);
  const d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

export function volumeCc(raw: number): number {
  const travel = raw / 127;
  if (travel <= 0) return 0;
  const db = -40.0 * (1 - Math.min(travel, 1.0));
  const trim = 1 / 10;
  const cc = pyround(Math.pow(10, db / 20) / (trim * 10.0) * 127);
  return Math.max(0, Math.min(127, cc));
}

export function pitchbend(st: number): number {
  return Math.max(0, Math.min(PB_MAX, pyround((st - LO) / (HI - LO) * PB_MAX)));
}

function wetGainDb(st: number): number {
  st = Math.max(PTS[0][0], Math.min(PTS[PTS.length - 1][0], st));
  for (let i = 0; i + 1 < PTS.length; i++) {
    const [a, ga] = PTS[i], [b, gb] = PTS[i + 1];
    if (a <= st && st <= b) return b > a ? ga + (gb - ga) * (st - a) / (b - a) : ga;
  }
  return PTS[PTS.length - 1][1];
}

function wetLevel(st: number): number {
  return Math.pow(10, Math.min(0.0, WET_TARGET_DB - wetGainDb(st)) / 20);
}

function shiftFor(raw: number, dive: number): number {
  if (raw >= REST_RAW) return 0.0;
  return dive * (REST_RAW - raw) / REST_RAW;
}

type Span = [number, number, number, number] | null;

export class Whammy {
  mode: boolean; armed = true; dive = DIVE_ST; raw = 127; cur = 0.0; pb = pitchbend(0.0);
  engaged = false; ramp: Span = null; fade: Span = null; mix = 0.0; sentWet = 0; sentDry = 127;
  homeAt: number | null = null; lastPedal: number | null = null; fadeS = FADE;

  constructor(mode: boolean) { this.mode = mode; }

  rest(out: Msg[]): void {
    this.cur = 0.0; this.ramp = null; this.engaged = false; this.fade = null; this.mix = 0.0;
    this.sentWet = 0; this.sentDry = 127; this.homeAt = null;
    this.pb = pitchbend(0.0);
    out.push([PB, 0, this.pb, 0], [CC, 0, CC_DRY, 127], [CC, 0, CC_WET, 0],
             [CC, 0, CC_ARMED, this.mode && this.armed ? 127 : 0]);
  }

  setMode(on: boolean, out: Msg[]): void {
    this.mode = on; this.armed = true; this.raw = 127;
    this.rest(out);
  }

  toggleArm(now: number, out: Msg[]): void {
    this.armed = !this.armed;
    if (!this.armed) return this.rest(out);
    out.push([CC, 0, CC_ARMED, 127]);
    this.retarget(now, GLIDE_MIN, out);
  }

  setDive(dive: number, now: number, out: Msg[]): void {
    if (dive === this.dive) return;
    this.dive = dive;
    if (this.engaged || this.raw < REST_RAW) this.retarget(now, GLIDE_MIN, out);
  }

  target(): number { return this.mode && this.armed ? shiftFor(this.raw, this.dive) : 0.0; }

  gliding(): boolean { return this.ramp !== null || this.fade !== null || this.homeAt !== null; }

  pedal(raw: number, now: number, out: Msg[]): void {
    this.raw = raw;
    if (!this.mode || !this.armed) return;
    const gap = this.lastPedal === null ? GLIDE_MAX : now - this.lastPedal;
    this.lastPedal = now;
    this.retarget(now, Math.max(GLIDE_MIN, Math.min(GLIDE_MAX, gap)), out);
  }

  retarget(now: number, glide: number, out: Msg[]): void {
    const target = this.target();
    if (target !== 0.0) {
      this.homeAt = null;
      if (!this.engaged) {
        this.engaged = true; this.cur = 0.0; this.pb = pitchbend(0.0);
        out.push([PB, 0, this.pb, 0]);
        this.startFade(now, true);
      }
    }
    this.ramp = [now, now + glide, this.cur, target];
    this.tick(now, out);
  }

  startFade(now: number, toWet: boolean): void {
    const target = toWet ? 1.0 : 0.0;
    if (this.fadeS <= 0) { this.fade = null; this.mix = target; }
    else this.fade = [now, now + this.fadeS, this.mix, target];
  }

  mixCcs(out: Msg[]): void {
    const wet = pyround(127 * this.mix * wetLevel(this.cur));
    const dry = pyround(127 * (1.0 - this.mix));
    if (wet !== this.sentWet) out.push([CC, 0, CC_WET, wet]);
    if (dry !== this.sentDry) out.push([CC, 0, CC_DRY, dry]);
    this.sentWet = wet; this.sentDry = dry;
  }

  tick(now: number, out: Msg[]): void {
    const r = this.ramp;
    if (r !== null) {
      const frac = now >= r[1] ? 1.0 : Math.max(0.0, (now - r[0]) / (r[1] - r[0]));
      this.cur = r[2] + (r[3] - r[2]) * frac;
      const pb = pitchbend(this.cur);
      if (pb !== this.pb) { this.pb = pb; out.push([PB, 0, pb, 0]); }
      if (frac >= 1.0) {
        this.ramp = null;
        if (r[3] === 0.0 && this.engaged) this.homeAt = now;
      }
    }
    if (this.homeAt !== null && now - this.homeAt >= HOLD && this.target() === 0.0) {
      this.homeAt = null; this.engaged = false;
      this.startFade(now, false);
    }
    const f = this.fade;
    if (f !== null) {
      const frac = now >= f[1] ? 1.0 : Math.max(0.0, (now - f[0]) / (f[1] - f[0]));
      this.mix = f[2] + (f[3] - f[2]) * frac;
      if (frac >= 1.0) this.fade = null;
    }
    if (this.engaged || this.mix > 0 || this.sentWet !== 0 || this.sentDry !== 127) this.mixCcs(out);
  }
}

export interface Layout { table: Map<number, Msg[]>; ranges: Map<number, number>; expA: string }

export function parseLayout(text: string): Layout {
  const data = JSON.parse(text);
  const table = new Map<number, Msg[]>();
  for (const [b, s, events] of data.layout as [number, number, [string, number, number, number?][]][]) {
    table.set(b * 16 + s, events.map(e => e[0] === "pc" ? [PC, e[1], e[2], 0] as Msg
      : e[0] === "cc" ? [CC, e[1], e[2], e[3] as number] as Msg : [PB, e[1], e[2], 0] as Msg));
  }
  const ranges = new Map<number, number>();
  for (const [k, v] of Object.entries(data.whammy ?? {})) ranges.set(parseInt(k), v as number);
  return { table, ranges, expA: data.exp_a ?? "wah" };
}

export function decode(m: Msg): number {  // bank*16 + sw, or -1
  if (m[1] !== ADDRESS_CHANNEL) return -1;
  if (m[0] === PC && m[2] >= 0 && m[2] <= 99 && m[2] % 10 < 5) return Math.floor(m[2] / 10) * 16 + (m[2] % 10) + 1;
  if (m[0] === CC) {
    const i = ADDRESS_CC.indexOf(m[2]);
    if (i >= 0 && m[3] >= 0 && m[3] <= 9) return m[3] * 16 + i + 6;
  }
  return -1;
}

export class Translator {
  table: Map<number, Msg[]>; ranges: Map<number, number>; whammy: Whammy;
  heavyPc: number | null = null; cleanPc: number | null = null; cleanSelected = false;
  volume: Uint8Array;

  constructor(l: Layout, expA: string) {
    this.table = l.table; this.ranges = l.ranges; this.whammy = new Whammy(expA === "whammy");
    this.volume = new Uint8Array(128);
    for (let raw = 0; raw < 128; raw++) this.volume[raw] = volumeCc(raw);
  }

  setExpA(job: string, out: Msg[]): void {
    if ((job === "whammy") === this.whammy.mode) return;
    this.whammy.setMode(job === "whammy", out);
  }

  follow(events: Msg[], from: number, now: number, out: Msg[]): void {
    for (let i = from; i < events.length; i++) {
      const e = events[i];
      if (e[0] === PC && e[1] === 0) this.heavyPc = e[2];
      else if (e[0] === PC && e[1] === 1) this.cleanPc = e[2];
      else if (e[0] === CC && e[1] === 0 && e[2] === SCENE_SELECT_CC) this.cleanSelected = e[3] > 63;
    }
    const pc = this.cleanSelected ? this.cleanPc : this.heavyPc;
    const dive = pc === null ? DIVE_ST : (this.ranges.get(pc) ?? DIVE_ST);
    this.whammy.setDive(dive, now, out);
  }

  tick(now: number, out: Msg[]): void { this.whammy.tick(now, out); }

  /** Appends the MIDI to send to `out`; returns bank*16+sw or -1. */
  translate(ev: Msg, now: number, out: Msg[]): number {
    const addr = decode(ev);
    const w = this.whammy;
    if (addr < 0) {
      if (ev[0] === CC && ev[1] === 0 && ev[2] === VOLUME_CC) out.push([CC, 0, VOLUME_CC, this.volume[ev[3]]]);
      else if (w.mode && ev[0] === CC && ev[1] === 0 && ev[2] === EXP_A_CC) w.pedal(ev[3], now, out);
      else if (ev[1] !== ADDRESS_CHANNEL) {
        const start = out.length;
        out.push(ev);
        this.follow(out, start, now, out);
      }
      return -1;
    }
    let events = (this.table.get(addr) ?? []).slice();
    if (w.mode && events.some(e => e[0] === CC && e[1] === 0 && e[2] === WAH_TOGGLE_CC && e[3] === 127)) {
      events = events.filter(e => !(e[0] === CC && e[1] === 0 && e[2] === WAH_TOGGLE_CC && e[3] === 127));
      w.toggleArm(now, events);
    }
    const start = out.length;
    for (const e of events) out.push(e);
    const end = out.length;
    this.follow(out.slice(start, end), 0, now, out);
    return addr;
  }
}
