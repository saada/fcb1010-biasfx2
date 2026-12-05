// The FCB router's ALSA loop in TypeScript over bun:ffi (experiments D43). Same shape as
// fcb_router.Router and the Rust port: wait (TICK while the whammy glides, else 250 ms), translate,
// one drain per burst, a housekeeping tick after every wake, a port scan once a second.
//   router LAYOUT.json "CLIENT NAME" [wah|whammy]
import { readFileSync } from "node:fs";
import { CAP_READ, CAP_SUBS_READ, CAP_SUBS_WRITE, CAP_WRITE, EV_CONTROLLER, EV_PGMCHANGE, EV_PITCHBEND, SeqClient } from "./alsa";
import { CC, PB, PC, parseLayout, TICK, Translator, type Msg } from "./translator";

const args = process.argv.slice(2);
const layout = parseLayout(readFileSync(args[0], "utf8"));
const name = args[1] ?? "LB Router bun";
const tr = new Translator(layout, args[2] ?? layout.expA);

const seq = new SeqClient(name);
seq.port("from FCB", CAP_WRITE | CAP_SUBS_WRITE);
seq.outPort = seq.port("to rig", CAP_READ | CAP_SUBS_READ);
console.log("ready");

const t0 = performance.now();
const now = () => (performance.now() - t0) / 1000;
const out: Msg[] = [];

function send(msgs: Msg[]): void {
  if (msgs.length === 0) return;
  for (const m of msgs) {
    if (m[0] === PC) seq.output(EV_PGMCHANGE, m[1], 0, m[2]);
    else if (m[0] === CC) seq.output(EV_CONTROLLER, m[1], m[2], m[3]);
    else if (m[0] === PB) seq.output(EV_PITCHBEND, m[1], 0, m[2] - 0x2000);
  }
  seq.drain();
}

let nextCheck = 1.0;
let running = true;
while (running) {
  const ev = seq.input();
  if (ev !== null) {
    out.length = 0;
    const [type, ch, param, value] = ev;
    if (type === EV_PGMCHANGE) tr.translate([PC, ch, value, 0], now(), out);
    else if (type === EV_CONTROLLER) tr.translate([CC, ch, param, value], now(), out);
    send(out);
    out.length = 0;
    tr.tick(now(), out);
    send(out);
  } else {
    seq.wait(Math.ceil((tr.whammy.gliding() ? TICK : 0.25) * 1000));
    if (seq.pending() === 0) {
      out.length = 0;
      tr.tick(now(), out);
      send(out);
    }
  }
  const t = now();
  if (t >= nextCheck) {
    seq.scanPorts();
    nextCheck = t + 1.0;
  }
}
