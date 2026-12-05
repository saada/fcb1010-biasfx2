// A port of guitarmood's tuner.Estimator + guitar_match.yin (experiments D43).
import { RealFFT } from "./fft";
import { pyround } from "./translator";

export const WINDOW = 8192, HOP = 1024;
const GATE_DB = -60.0, F0_MIN = 55.0, F0_MAX = 1100.0, YIN_THRESHOLD = 0.15;

function princarg(x: number): number {
  const m = 2 * Math.PI;
  let r = (x + Math.PI) % m;
  if (r !== 0 && r < 0) r += m;
  return r - Math.PI;
}

export class Estimator {
  sr: number;
  buf = new Float64Array(WINDOW);
  win = new Float64Array(WINDOW);
  tmp = new Float64Array(WINDOW);
  specRe = new Float64Array(WINDOW / 2 + 1); specIm = new Float64Array(WINDOW / 2 + 1);
  prevRe = new Float64Array(WINDOW / 2 + 1); prevIm = new Float64Array(WINDOW / 2 + 1);
  hasPrev = false;
  pending: number[] = [];
  fw = new RealFFT(WINDOW); f2 = new RealFFT(2 * WINDOW);
  aRe = new Float64Array(WINDOW + 1); aIm = new Float64Array(WINDOW + 1);
  bRe = new Float64Array(WINDOW + 1); bIm = new Float64Array(WINDOW + 1);
  r = new Float64Array(2 * WINDOW);
  sq = new Float64Array(WINDOW + 1);
  d = new Float64Array(WINDOW); dn = new Float64Array(WINDOW);

  constructor(sr = 48000) {
    this.sr = sr;
    for (let n = 0; n < WINDOW; n++) this.win[n] = 0.5 - 0.5 * Math.cos(2 * Math.PI * n / (WINDOW - 1));
  }

  feed(x: Float64Array, out: [number, number][]): void {
    for (let i = 0; i < x.length; i++) this.pending.push(x[i]);
    while (this.pending.length >= HOP) {
      this.buf.copyWithin(0, HOP);
      for (let i = 0; i < HOP; i++) this.buf[WINDOW - HOP + i] = this.pending[i];
      this.pending.splice(0, HOP);
      out.push(this.estimate());
    }
  }

  estimate(): [number, number] {
    let s = 0;
    for (let i = WINDOW - 2048; i < WINDOW; i++) s += this.buf[i] * this.buf[i];
    const level = 10 * Math.log10(s / 2048 + 1e-12);
    for (let i = 0; i < WINDOW; i++) this.tmp[i] = this.buf[i] * this.win[i];
    // prev, prev_spec = prev_spec, spec: swap the buffers, then fill the current one
    const hadPrev = this.hasPrev;
    let sw = this.prevRe; this.prevRe = this.specRe; this.specRe = sw;
    sw = this.prevIm; this.prevIm = this.specIm; this.specIm = sw;
    this.fw.forward(this.tmp, WINDOW, this.specRe, this.specIm);
    const curRe = this.specRe, curIm = this.specIm, oldRe = this.prevRe, oldIm = this.prevIm;
    this.hasPrev = true;
    if (level < GATE_DB) return [0.0, level];
    const f0 = this.yin();
    if (!f0 || !hadPrev) return [f0, level];
    const df = this.sr / WINDOW;
    const n = WINDOW / 2 + 1;
    let bestK = -1, bestB = -1, bestMag = 0.0;
    for (let k = 1; k <= 3; k++) {
      let b = pyround(k * f0 / df);
      if (b <= 1 || b >= n - 1) continue;
      let j = 0, m = Math.hypot(curRe[b - 1], curIm[b - 1]);
      for (let i = 0; i < 2; i++) {
        const v = Math.hypot(curRe[b + i], curIm[b + i]);
        if (v > m) { m = v; j = i + 1; }
      }
      b = b - 1 + j;
      const mag = Math.hypot(curRe[b], curIm[b]);
      if (mag > bestMag * (k === 1 ? 1.0 : 1.6)) { bestK = k; bestB = b; bestMag = mag; }
    }
    if (bestK < 0) return [f0, level];
    const omega = 2 * Math.PI * bestB / WINDOW;
    const dphi = princarg(Math.atan2(curIm[bestB], curRe[bestB]) - Math.atan2(oldIm[bestB], oldRe[bestB]) - omega * HOP);
    const fk = (omega + dphi / HOP) * this.sr / (2 * Math.PI);
    const refined = fk / bestK;
    if (Math.abs(1200 * Math.log2(refined / f0)) > 30) return [f0, level];
    return [refined, level];
  }

  yin(): number {
    const width = WINDOW, w = width / 2;
    const tmax = Math.min(Math.floor(this.sr / F0_MIN) + 2, w);
    const tmin = Math.floor(this.sr / F0_MAX);
    this.f2.forward(this.buf, width, this.aRe, this.aIm);
    this.f2.forward(this.buf, w, this.bRe, this.bIm);
    const aRe = this.aRe, aIm = this.aIm, bRe = this.bRe, bIm = this.bIm;
    for (let k = 0; k <= width; k++) {
      const xr = aRe[k] * bRe[k] + aIm[k] * bIm[k];   // a * conj(b)
      const xi = aIm[k] * bRe[k] - aRe[k] * bIm[k];
      aRe[k] = xr; aIm[k] = xi;
    }
    this.f2.inverse(aRe, aIm, this.r);
    const sq = this.sq, buf = this.buf, d = this.d, dn = this.dn, r = this.r;
    sq[0] = 0;
    let acc = 0;
    for (let i = 0; i < width; i++) { acc += buf[i] * buf[i]; sq[i + 1] = acc; }
    const e0 = sq[w];
    for (let tau = 0; tau < tmax; tau++) d[tau] = Math.max(e0 + (sq[tau + w] - sq[tau]) - 2 * r[tau], 0);
    d[0] = 0;
    dn[0] = 1;
    let cm = 0;
    for (let tau = 1; tau < tmax; tau++) {
      cm += d[tau];
      dn[tau] = d[tau] / Math.max(cm / tau, 1e-20);
    }
    let t = -1;
    const segLen = tmax - 1 - tmin;
    for (let i = 0; i < segLen; i++) if (dn[tmin + i] < YIN_THRESHOLD) { t = i; break; }
    if (t < 0) return 0.0;
    while (t + 1 < segLen && dn[tmin + t + 1] < dn[tmin + t]) t++;
    const tau = t + tmin;
    const y0 = dn[tau - 1], y1 = dn[tau], y2 = dn[tau + 1];
    const den = y0 - 2 * y1 + y2;
    return this.sr / (tau + (Math.abs(den) > 1e-12 ? 0.5 * (y0 - y2) / den : 0.0));
  }
}
