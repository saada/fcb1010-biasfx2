// Replay a gen_trace.py trace through the TS Translator; same output format as replay.py (D43).
import { fmt, parseLayout, Translator, PC, CC, type Msg } from "./translator";

type Act = { k: string; t: number; m: Msg | null; job: string };

function parse(text: string): Act[] {
  const acts: Act[] = [];
  for (const line of text.split("\n")) {
    if (!line) continue;
    const f = line.split(" ");
    const t = parseFloat(f[1]);
    if (f[0] === "E") {
      const m: Msg = f[2] === "pc" ? [PC, +f[3], +f[4], 0] : [CC, +f[3], +f[4], +f[5]];
      acts.push({ k: "E", t, m, job: "" });
    } else acts.push({ k: f[0], t, m: null, job: f[2] ?? "" });
  }
  return acts;
}

function run(tr: Translator, acts: Act[], record: boolean): string[] {
  const lines: string[] = [];
  const out: Msg[] = [];
  let sink = 0;
  for (const a of acts) {
    out.length = 0;
    let addr = -1;
    if (a.k === "E") addr = tr.translate(a.m as Msg, a.t, out);
    else if (a.k === "T") tr.tick(a.t, out);
    else if (a.k === "M") tr.setExpA(a.job, out);
    else if (a.k === "A" && tr.whammy.mode) tr.whammy.toggleArm(a.t, out);
    if (record) {
      const head = addr < 0 ? "-" : `${addr >> 4},${addr & 15}`;
      lines.push(head + "|" + out.map(fmt).join(";"));
    } else sink += out.length;
  }
  if (sink < 0) console.log(sink);
  return lines;
}

const [layoutPath, tracePath, outPath, rep] = process.argv.slice(2);
const layout = parseLayout(await Bun.file(layoutPath).text());
const acts = parse(await Bun.file(tracePath).text());
await Bun.write(outPath, run(new Translator(layout, layout.expA), acts, true).join("\n") + "\n");
const repeat = parseInt(rep ?? "1");
if (repeat > 1) {
  const times: number[] = [];
  for (let i = 0; i < repeat; i++) {
    const tr = new Translator(parseLayout(await Bun.file(layoutPath).text()), layout.expA);
    const t0 = Bun.nanoseconds();
    run(tr, acts, false);
    times.push(Bun.nanoseconds() - t0);
  }
  times.sort((a, b) => a - b);
  console.log(`bun replay: ${acts.length} actions, best of ${repeat}: ${(times[0] / 1e6).toFixed(2)} ms = ` +
    `${(times[0] / acts.length).toFixed(0)} ns/action (median ${(times[repeat >> 1] / acts.length).toFixed(0)})`);
}
