// The tuner estimator and analog_echo in Bun, timed like offline_bench.py (experiments D43).
//   dsp_bench WORKDIR OUT_DIR LABEL
import { readFileSync, writeFileSync } from "node:fs";
import { analogEchoIr, wavWrite } from "./echo";
import { Estimator, HOP } from "./tuner";

const [work, outDir, label] = process.argv.slice(2);
const ECHOS: [number, number, number, number][] = [[320.0, 0.35, 8, 3500.0], [375.0, 0.3, 8, 5000.0], [440.0, 0.3, 8, 3200.0],
  [550.0, 0.5, 8, 2800.0], [300.0, 0.6, 8, 2800.0]];
const ms = () => Bun.nanoseconds() / 1e6;
function stats(v: number[]): [number, number, number, number] {
  const s = [...v].sort((a, b) => a - b);
  return [s[0], s[s.length >> 1], s[Math.min(s.length - 1, Math.floor(s.length * 0.99))], s[s.length - 1]];
}
const rows = ["lang,component,op,n,unit,best_ms,median_ms,repeats,note"];
const t0 = ms();
const raw = readFileSync(`${work}/input.f32`);
const f32 = new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
const x = Float64Array.from(f32);
const est = new Estimator(48000);
const setup = ms() - t0;
const lines = ["hop,hz,level_db,us"];
const per: number[] = [], pitched: number[] = [];
const r: [number, number][] = [];
let hop = 0;
for (let i = 0; i + HOP <= x.length; i += HOP) {
  r.length = 0;
  const t = ms();
  est.feed(x.subarray(i, i + HOP), r);
  const dt = ms() - t;
  per.push(dt);
  for (const [hz, lv] of r) {
    lines.push(`${hop},${hz},${lv},${(dt * 1000).toFixed(1)}`);
    if (hz > 0) pitched.push(dt);
    hop++;
  }
}
writeFileSync(`${outDir}/tuner-${label}.csv`, lines.join("\n") + "\n");
let [b, m, p99, mx] = stats(per);
rows.push(`${label},tuner,Estimator.feed per hop (all),${per.length},hop,${b.toFixed(4)},${m.toFixed(4)},${per.length},p99 ${p99.toFixed(3)} ms max ${mx.toFixed(3)} ms; read+FFT tables ${setup.toFixed(1)} ms`);
[b, m, p99] = stats(pitched);
rows.push(`${label},tuner,Estimator.feed per hop (pitched),${pitched.length},hop,${b.toFixed(4)},${m.toFixed(4)},${pitched.length},p99 ${p99.toFixed(3)} ms`);
console.log(`tuner: ${per.length} hops, median ${m.toFixed(4)} ms/hop`);
ECHOS.forEach(([d, fb, rep, cut], k) => {
  const times: number[] = [];
  let wav: Uint8Array = new Uint8Array(0);
  for (let i = 0; i < 5; i++) {
    const t = ms();
    wav = wavWrite(analogEchoIr(d, fb, rep, cut, 48000), 48000);
    times.push(ms() - t);
  }
  writeFileSync(`${work}/echo-${label}-${k}.wav`, wav);
  const [bb, mm] = stats(times);
  rows.push(`${label},echo,"analog_echo(${d.toFixed(1)}, ${fb}, ${rep}, ${cut.toFixed(1)})",1,call,${bb.toFixed(4)},${mm.toFixed(4)},5,${wav.length} bytes`);
  console.log(`echo ${k}: best ${bb.toFixed(3)} ms (first ${times[0].toFixed(3)} ms)`);
});
writeFileSync(`${outDir}/offline-${label}.csv`, rows.join("\n") + "\n");
