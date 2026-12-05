// A port of tone3000.analog_echo (no reverb, no wet_db) + wav_write (experiments D43).
import { pyround } from "./translator";

export function analogEchoIr(delayMs: number, feedback: number, repeats: number, cutoffHz: number, rate: number): Float64Array {
  const d = Math.trunc(rate * delayMs / 1000);
  let h = new Float64Array(d * (repeats + 1) + Math.floor(rate / 10));
  const a = Math.exp(-2 * Math.PI * cutoffHz / rate);
  const pulse = new Float64Array(1 + Math.floor(rate / 20));
  pulse[0] = 1.0;
  const y = new Float64Array(pulse.length);
  for (let k = 1; k <= repeats; k++) {
    let prev = 0.0;
    for (let i = 0; i < pulse.length; i++) { prev = (1 - a) * pulse[i] + a * prev; y[i] = prev; }
    prev = 0.0;
    const g = k > 1 ? feedback : 1.0;
    for (let i = 0; i < y.length; i++) { prev = (1 - a) * y[i] + a * prev; pulse[i] = prev * g; }
    for (let i = 0; i < pulse.length; i++) h[k * d + i] += pulse[i];
  }
  let peak = 0;
  for (const v of h) peak = Math.max(peak, Math.abs(v));
  let last = 0;
  for (let i = h.length - 1; i >= 0; i--) if (Math.abs(h[i]) > peak * 1e-3) { last = i; break; }
  h = h.slice(0, Math.min(last + Math.floor(rate / 50), h.length));
  for (let i = 0; i < h.length; i++) h[i] = h[i] / peak;
  let p2 = 0;
  for (const v of h) p2 = Math.max(p2, Math.abs(v));
  for (let i = 0; i < h.length; i++) h[i] = h[i] / p2 * 0.9;
  h[0] = Math.pow(10, -79 / 20);
  return h;
}

export function wavWrite(samples: Float64Array, rate: number): Uint8Array {
  const n = samples.length + (samples.length % 2);
  const out = new Uint8Array(44 + n * 3);
  const dv = new DataView(out.buffer);
  out.set(new TextEncoder().encode("RIFF"), 0);
  dv.setUint32(4, 4 + 8 + 16 + 8 + n * 3, true);
  out.set(new TextEncoder().encode("WAVEfmt "), 8);
  dv.setUint32(16, 16, true);
  dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, rate, true); dv.setUint32(28, rate * 3, true);
  dv.setUint16(32, 3, true); dv.setUint16(34, 24, true);
  out.set(new TextEncoder().encode("data"), 36);
  dv.setUint32(40, n * 3, true);
  for (let i = 0; i < n; i++) {
    const v = i < samples.length ? samples[i] : 0.0;
    const s = Math.max(-8388608, Math.min(8388607, pyround(v * 8388607)));
    const o = 44 + i * 3;
    out[o] = s & 255; out[o + 1] = (s >> 8) & 255; out[o + 2] = (s >> 16) & 255;
  }
  return out;
}
