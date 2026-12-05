// Radix-2 FFT and real FFT (half-size complex trick) in plain TypeScript (experiments D43).
// numpy uses pocketfft and Rust realfft; JS has no standard FFT, so this is what a Bun port ships.

export class ComplexFFT {
  n: number; cos: Float64Array; sin: Float64Array; rev: Uint32Array;
  constructor(n: number) {
    this.n = n;
    this.cos = new Float64Array(n / 2);
    this.sin = new Float64Array(n / 2);
    for (let i = 0; i < n / 2; i++) {
      this.cos[i] = Math.cos(2 * Math.PI * i / n);
      this.sin[i] = Math.sin(2 * Math.PI * i / n);
    }
    this.rev = new Uint32Array(n);
    const bits = Math.log2(n) | 0;
    for (let i = 0; i < n; i++) {
      let r = 0;
      for (let b = 0; b < bits; b++) r |= ((i >> b) & 1) << (bits - 1 - b);
      this.rev[i] = r;
    }
  }

  /** In place; sign -1 forward (e^-i), +1 inverse (unscaled). */
  run(re: Float64Array, im: Float64Array, sign: number): void {
    const n = this.n, rev = this.rev, cs = this.cos, sn = this.sin;
    for (let i = 0; i < n; i++) {
      const j = rev[i];
      if (j > i) {
        let t = re[i]; re[i] = re[j]; re[j] = t;
        t = im[i]; im[i] = im[j]; im[j] = t;
      }
    }
    for (let size = 2; size <= n; size <<= 1) {
      const half = size >> 1, step = n / size;
      for (let start = 0; start < n; start += size) {
        for (let k = 0; k < half; k++) {
          const wr = cs[k * step], wi = sign * sn[k * step];
          const a = start + k, b = a + half;
          const xr = re[b] * wr - im[b] * wi, xi = re[b] * wi + im[b] * wr;
          re[b] = re[a] - xr; im[b] = im[a] - xi;
          re[a] += xr; im[a] += xi;
        }
      }
    }
  }
}

/** rfft / irfft of size n (numpy conventions: forward unscaled, inverse scaled by 1/n). */
export class RealFFT {
  n: number; h: number; c: ComplexFFT; zr: Float64Array; zi: Float64Array; wc: Float64Array; ws: Float64Array;
  constructor(n: number) {
    this.n = n; this.h = n / 2;
    this.c = new ComplexFFT(this.h);
    this.zr = new Float64Array(this.h); this.zi = new Float64Array(this.h);
    this.wc = new Float64Array(this.h + 1); this.ws = new Float64Array(this.h + 1);
    for (let k = 0; k <= this.h; k++) {
      this.wc[k] = Math.cos(2 * Math.PI * k / n);
      this.ws[k] = Math.sin(2 * Math.PI * k / n);
    }
  }

  /** x (length n, zero-padded if shorter: pass len) -> X[0..n/2] into outRe/outIm (length n/2+1). */
  forward(x: Float64Array, len: number, outRe: Float64Array, outIm: Float64Array): void {
    const h = this.h, zr = this.zr, zi = this.zi;
    for (let i = 0; i < h; i++) {
      zr[i] = 2 * i < len ? x[2 * i] : 0;
      zi[i] = 2 * i + 1 < len ? x[2 * i + 1] : 0;
    }
    this.c.run(zr, zi, -1);
    for (let k = 0; k <= h; k++) {
      const a = k % h, b = (h - k) % h;
      const er = (zr[a] + zr[b]) / 2, ei = (zi[a] - zi[b]) / 2;   // even part: (Z[k] + conj Z[h-k]) / 2
      const or_ = (zi[a] + zi[b]) / 2, oi = -(zr[a] - zr[b]) / 2; // odd part: (Z[k] - conj Z[h-k]) / 2i
      const c = this.wc[k], s = -this.ws[k];                       // e^{-2 pi i k / n}
      outRe[k] = er + (or_ * c - oi * s);
      outIm[k] = ei + (or_ * s + oi * c);
    }
  }

  /** X[0..n/2] -> x (length n), scaled 1/n. The DC and Nyquist imaginary parts are ignored. */
  inverse(inRe: Float64Array, inIm: Float64Array, out: Float64Array): void {
    const h = this.h, zr = this.zr, zi = this.zi;
    for (let k = 0; k < h; k++) {
      const xr = inRe[k], xi = k === 0 ? 0 : inIm[k];
      const yr = inRe[h - k], yi = (h - k === h || h - k === 0) ? 0 : -inIm[h - k]; // conj X[h-k]
      const er = (xr + yr) / 2, ei = (xi + yi) / 2;
      const dr = (xr - yr) / 2, di = (xi - yi) / 2;
      const c = this.wc[k], s = this.ws[k];                         // e^{+2 pi i k / n}
      const or_ = dr * c - di * s, oi = dr * s + di * c;
      zr[k] = er - oi;   // Z = E + i O
      zi[k] = ei + or_;
    }
    this.c.run(zr, zi, 1);
    for (let i = 0; i < h; i++) {
      out[2 * i] = zr[i] / h;
      out[2 * i + 1] = zi[i] / h;
    }
  }
}
