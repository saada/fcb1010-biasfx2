import html, json
C = {"Rust": "#338ced", "Bun": "#e76624", "Python": "#00a888", "before": "#6b6b6b", "other": "#8a8a8a"}
def bars(title, unit, rows, note="", fmt=lambda v: f"{v:g}", ref=None):
    """rows: [(label, value, colorkey, sublabel)] -> one horizontal bar chart, lower is better."""
    W, rowh, left, right = 560, 34, 170, 110
    vmax = max(v for _, v, _, _ in rows) * 1.0
    H = 18 + rowh * len(rows) + 8
    out = [f'<figure class="chart"><figcaption><b>{html.escape(title)}</b> <span class="unit">{html.escape(unit)} · lower is better</span></figcaption>',
           f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{html.escape(title)}">']
    plot = W - left - right
    out.append(f'<line x1="{left}" y1="10" x2="{left}" y2="{H-6}" class="axis"/>')
    for i, (label, v, ck, sub) in enumerate(rows):
        y = 14 + i * rowh
        w = max(2.0, plot * v / vmax)
        col = C[ck]
        tip = f"{label}: {fmt(v)} {unit}" + (f" — {sub}" if sub else "")
        out.append(f'<g class="bar"><title>{html.escape(tip)}</title>'
                   f'<rect x="{left-6}" y="{y-4}" width="{W-left+6}" height="{rowh}" class="hit"/>'
                   f'<text x="{left-10}" y="{y+15}" text-anchor="end" class="lab">{html.escape(label)}</text>'
                   + (f'<text x="{left-10}" y="{y+27}" text-anchor="end" class="sub">{html.escape(sub)}</text>' if sub else "")
                   + f'<path d="M{left},{y+4} h{w-4} a4,4 0 0 1 4,4 v10 a4,4 0 0 1 -4,4 h-{w-4} z" fill="{col}"/>'
                   f'<text x="{left+w+8}" y="{y+17}" class="val">{html.escape(fmt(v))}</text></g>')
    out.append('</svg>')
    if note:
        out.append(f'<p class="note">{note}</p>')
    out.append('</figure>')
    return "\n".join(out)

L = lambda name: name  # labels
charts = [
 ("Stomp → Qtractor, typical press (p50)", "µs", [("Rust", 29.2, "Rust", ""), ("Bun (AOT)", 32.1, "Bun", ""), ("Python", 172.4, "Python", "")],
  "Audio is applied once per <b>10,670 µs</b> block. Even Python's 172 µs is 1.6 % of one block; a raw cable with no router: 3 µs."),
 ("Stomp → Qtractor, slow presses (p99)", "µs", [("Rust", 253.0, "Rust", ""), ("Bun (AOT)", 252.0, "Bun", ""), ("Python", 1198.0, "Python", "")],
  "1 press in 100 is slower than this. Python's p99 ran with a Plex transcode in the background (Rust's ran before it), so its tail is inflated."),
 ("CPU spent per press", "µs", [("Rust", 22.1, "Rust", ""), ("Bun (AOT)", 29.2, "Bun", ""), ("Python", 218.4, "Python", "")], ""),
 ("Router idle CPU", "% of a core", [("Rust", 0.011, "Rust", ""), ("Bun (AOT)", 0.02, "Bun", ""), ("Python", 0.08, "Python", "poll fixed (live now)"),
                                      ("Python, before", 1.847, "before", "alsa-midi poll bug")],
  "The 1.85 % was a library bug (seconds passed as milliseconds), not Python. Fixed today (PR #45)."),
 ("Router startup", "ms", [("Rust", 1.8, "Rust", ""), ("Bun (AOT)", 5.1, "Bun", ""), ("Python", 125.9, "Python", "")],
  "Python with the real rig layout: 479 ms. Once at launch; GuitarMood's whole start is ~6 s (Qtractor + amp models)."),
 ("Router memory (PSS)", "MB", [("Rust", 0.8, "Rust", ""), ("Bun (AOT)", 25.2, "Bun", ""), ("Python", 13.7, "Python", "")], ""),
 ("Tuner pitch math, per 21 ms of audio", "ms", [("Rust", 0.11, "Rust", ""), ("Bun (AOT)", 0.62, "Bun", "plain TS FFT"), ("Python", 0.78, "Python", "numpy")],
  "Run back to back under the same load. Budget per hop: 21.3 ms. All three match to 7·10⁻¹² cents."),
 ("Building the 5 echo IRs", "ms", [("Rust", 6.4, "Rust", ""), ("Bun (AOT)", 8.8, "Bun", ""), ("Python", 343.0, "Python", "pure-Python loop")],
  "Offline (preset build), never while playing. All five outputs byte-identical. numpy would close most of this gap."),
 ("On-disk size of the router", "MB", [("Rust", 0.37, "Rust", "one binary"), ("Bun (AOT)", 72.0, "Bun", "bundled runtime"), ("Python", 414.0, "Python", "CPython + venv (PySide6 232)")], ""),
]
ui = ("A minimal window, CPU while a pedal streams at 100 Hz", "% of a core",
      [("Slint (Rust)", 1.1, "Rust", ""), ("Qt QML from C++", 4.0, "other", "cxx-qt stand-in"), ("Qt QML from Python", 4.1, "Python", "PySide6, today"),
       ("WebKitGTK", 11.5, "other", "webview stand-in"), ("Bun.WebView", 18.8, "Bun", "headless Chrome")],
      "QML costs the same from Python or C++: the UI's cost is the toolkit, not the language. Slint is the lean option.")
live = ("Live GuitarMood on your rig, before → after today's two fixes", "wakeups per second",
        [("Before", 1733, "before", "poll bug + breathing dot"), ("After", 164, "Python", "PRs #45 + #46")],
        "CPU went from ~14 % to 2.7 % of a core; Qtractor logged 0 new xruns over 15 s afterwards.")

diagram = '''<figure class="diagram"><figcaption><b>Where each language actually runs</b> <span class="unit">audio never touches Python</span></figcaption>
<svg viewBox="0 0 1180 300" width="1180" height="300" role="img" aria-label="signal and control paths">
<defs><marker id="a" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#9c9c9c"/></marker></defs>
<rect x="10" y="24" width="1160" height="110" rx="14" class="lane audio"/><text x="1154" y="48" class="lanelab" text-anchor="end">AUDIO PATH · C++ only · one 10.67 ms block at a time</text>
<rect x="10" y="160" width="1160" height="128" rx="14" class="lane ctrl"/><text x="1154" y="184" class="lanelab" text-anchor="end">CONTROL PLANE · Python today (Rust / Bun ports measured)</text>
<g class="box"><rect x="36" y="64" width="150" height="56" rx="10"/><text x="111" y="88">Guitar</text><text x="111" y="106" class="s">Scarlett in</text></g>
<g class="box"><rect x="246" y="64" width="210" height="56" rx="10"/><text x="351" y="88">Qtractor</text><text x="351" y="106" class="s">match · whammy · wah · tails</text></g>
<g class="box"><rect x="516" y="64" width="230" height="56" rx="10"/><text x="631" y="88">TONE3000</text><text x="631" y="106" class="s">NAM amps + IRs (CLAP)</text></g>
<g class="box"><rect x="806" y="64" width="170" height="56" rx="10"/><text x="891" y="88">Limiter → out</text><text x="891" y="106" class="s">Scarlett out</text></g>
<path d="M186,92 H240" class="flow" marker-end="url(#a)"/><path d="M456,92 H510" class="flow" marker-end="url(#a)"/><path d="M746,92 H800" class="flow" marker-end="url(#a)"/>
<g class="box py"><rect x="36" y="200" width="150" height="70" rx="10"/><text x="111" y="228">FCB1010</text><text x="111" y="248" class="s">your feet</text></g>
<g class="box py"><rect x="246" y="200" width="210" height="70" rx="10"/><text x="351" y="224">Router</text><text x="351" y="244" class="s">address → layout → MIDI</text><text x="351" y="260" class="s">0.17 ms (Rust 0.03)</text></g>
<g class="box py"><rect x="516" y="200" width="230" height="70" rx="10"/><text x="631" y="224">GuitarMood UI</text><text x="631" y="244" class="s">Qt QML · pedalboard · tuner</text><text x="631" y="260" class="s">2.7 % of a core idle</text></g>
<g class="box py"><rect x="806" y="200" width="170" height="70" rx="10"/><text x="891" y="224">Offline tools</text><text x="891" y="244" class="s">preset build · rigsim</text><text x="891" y="260" class="s">vibe · calibration</text></g>
<path d="M186,235 H240" class="flow" marker-end="url(#a)"/><path d="M351,200 V126" class="ctl" marker-end="url(#a)"/>
<text x="362" y="160" class="s" text-anchor="start">MIDI into the next block</text>
<path d="M456,235 H510" class="flow" marker-end="url(#a)"/>
<g class="box"><rect x="1010" y="64" width="150" height="56" rx="10"/><text x="1085" y="88">Speakers</text><text x="1085" y="106" class="s">what you hear</text></g>
<path d="M976,92 H1004" class="flow" marker-end="url(#a)"/>
</svg></figure>'''

legend = ''.join(f'<span class="key"><i style="background:{C[k]}"></i>{n}</span>' for k, n in (("Rust", "Rust"), ("Bun", "Bun (compiled)"), ("Python", "Python"), ("before", "before a fix"), ("other", "other toolkit")))
table_rows = [("Typical press (µs)", 29.2, 32.1, 172.4), ("p99 press (µs)", 253, 252, 1198), ("CPU per press (µs)", 22.1, 29.2, 218.4),
              ("Idle CPU (%)", 0.011, 0.02, 0.08), ("Startup (ms)", 1.8, 5.1, 125.9), ("Memory PSS (MB)", 0.8, 25.2, 13.7),
              ("Tuner per hop (ms)", 0.11, 0.62, 0.78), ("5 echo IRs (ms)", 6.4, 8.8, 343), ("Size on disk (MB)", 0.37, 72, 414)]
table = "<table><thead><tr><th></th><th>Rust</th><th>Bun (AOT)</th><th>Python</th></tr></thead><tbody>" + "".join(
    f"<tr><td>{a}</td><td>{b:g}</td><td>{c:g}</td><td>{d:g}</td></tr>" for a, b, c, d in table_rows) + "</tbody></table>"

page = f'''<!doctype html><html><head><meta charset="utf-8"><title>Rust vs Bun vs Python · GuitarMood control plane (D43)</title>
<style>
.viz-root{{color-scheme:dark;--surface-1:#191919;--surface-2:#222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#3a3a3a}}
body{{margin:0;background:var(--surface-1);color:var(--text-primary);font:14px/1.45 ui-sans-serif,system-ui,sans-serif}}
.wrap{{max-width:1220px;margin:0 auto;padding:28px}}
h1{{font-size:26px;margin:0 0 4px}} .lede{{color:var(--text-secondary);margin:0 0 18px}}
.verdict{{background:var(--surface-2);border-radius:12px;padding:14px 18px;margin:0 0 22px;font-size:15px}}
.legend{{margin:6px 0 18px}} .key{{margin-right:18px;color:var(--text-secondary)}} .key i{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
.grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 28px}}
.chart,.diagram{{margin:0;background:var(--surface-2);border-radius:12px;padding:14px 16px}}
figcaption{{margin-bottom:6px}} .unit{{color:var(--text-secondary);font-size:12px;margin-left:6px}}
.note{{color:var(--text-secondary);font-size:12.5px;margin:6px 0 0}}
svg text{{fill:var(--text-primary);font:13px ui-sans-serif,system-ui,sans-serif}}
.lab{{font-weight:600}} .sub{{fill:var(--text-secondary);font-size:11px}} .val{{font-variant-numeric:tabular-nums}}
.axis{{stroke:var(--grid);stroke-width:1}} .hit{{fill:transparent}} .bar:hover .hit{{fill:#ffffff0d}}
.lane{{fill:none;stroke-width:1.5}} .lane.audio{{stroke:#338ced66}} .lane.ctrl{{stroke:#00a88866}}
.lanelab{{fill:var(--text-secondary);font-size:11.5px;letter-spacing:1.5px}}
.box rect{{fill:#2a2a2a;stroke:#4a4a4a}} .box.py rect{{stroke:#00a888}} .box text{{text-anchor:middle;font-weight:600}} .box text.s{{font-weight:400;fill:var(--text-secondary);font-size:11.5px}}
.flow{{stroke:#9c9c9c;stroke-width:2;fill:none}} .ctl{{stroke:#00a888;stroke-width:2;fill:none;stroke-dasharray:5 4}}
table{{border-collapse:collapse;margin-top:10px;font-variant-numeric:tabular-nums}} td,th{{padding:6px 14px;border-bottom:1px solid var(--grid);text-align:right}} td:first-child,th:first-child{{text-align:left;color:var(--text-secondary)}}
details{{margin-top:22px}} summary{{cursor:pointer;color:var(--text-secondary)}}
</style></head><body class="viz-root"><div class="wrap">
<h1>Rust vs Bun vs Python</h1>
<p class="lede">GuitarMood's control plane on the rig's own laptop (i7-1365U, 92–100 °C), experiments D43. Every port produced byte-identical output.</p>
<div class="verdict"><b>Verdict:</b> nothing Python does here is audible. A press reaches Qtractor in 0.17 ms (Rust/Bun 0.03 ms), and audio moves in 10.67 ms blocks. Python's real costs were a library bug and an endless UI animation, both fixed today. What's left is offline: slow pure-Python build loops (numpy fixes most of it) and 2.8 s of imports at launch.</div>
{diagram}
<div class="legend">{legend}</div>
<div class="grid">
{"".join(bars(t, u, r, n) for t, u, r, n in charts)}
{bars(*ui)}
{bars(*live)}
</div>
<details open><summary>The same numbers as a table</summary>{table}</details>
</div></body></html>'''
open(__import__("pathlib").Path(__file__).with_name("report.html"), "w").write(page)
print("ok")
