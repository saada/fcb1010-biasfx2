// min.html in Bun.WebView (experiments D43): Bun's own webview, which on Linux drives a headless
// Chrome over the DevTools protocol. Idle for IDLE_S, then set(v) at 100 Hz for STREAM_S.
//   bun src/min_webview.ts IDLE_S STREAM_S
const [idleS, streamS] = process.argv.slice(2).map(Number);
const url = new URL("../../ui/min.html", import.meta.url).href;
const view = new Bun.WebView({ width: 800, height: 480 });
await view.navigate(url);
await view.evaluate("document.title");
console.log("FIRST_FRAME");
await Bun.sleep(idleS * 1000);
const t0 = performance.now();
let k = 0, sent = 0;
while (performance.now() - t0 < streamS * 1000) {
  k++;
  const ph = (k % 200) / 200;
  await view.evaluate(`set(${Math.round(127 * Math.abs(1 - 2 * ph))})`);
  sent++;
  const due = t0 + k * 10 - performance.now();
  if (due > 0) await Bun.sleep(due);
}
const frames = await view.evaluate("frames");
console.log(`FRAMES stream_updates ${sent} raf ${frames}`);
view.close();
process.exit(0);
