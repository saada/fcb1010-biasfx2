# /// script
# requires-python = ">=3.10"
# ///
"""Summarise the D43 raw data into data/summary-*.csv and print markdown tables.

  uv run analyze.py
"""

import csv
import json
import math
import statistics
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))] if xs else float("nan")


def whammy(path):
    """EXP A in whammy mode: pedal -> first pitch bend after it, and the pitch-bend cadence."""
    tx, rx = [], []
    for r in csv.DictReader(open(path)):
        (tx if r["dir"] == "tx" else rx).append((float(r["t_us"]), r["kind"]))
    pbs = [t for t, k in rx if k == "pb"]
    lat, j = [], 0
    for t, _ in tx:
        while j < len(pbs) and pbs[j] < t:
            j += 1
        if j < len(pbs) and pbs[j] - t < 100000:
            lat.append(pbs[j] - t)
    gaps = [b - a for a, b in zip(pbs, pbs[1:]) if b - a < 20000]
    return {"pb_events": len(pbs), "pedal_to_pb_p50_us": pct(lat, .5), "pedal_to_pb_p99_us": pct(lat, .99),
            "pedal_to_pb_max_us": max(lat) if lat else float("nan"),
            "pb_gap_p50_us": pct(gaps, .5), "pb_gap_p99_us": pct(gaps, .99), "pb_gap_max_us": max(gaps) if gaps else float("nan")}


def router():
    recs = [json.loads(l) for l in open(DATA / "router-summary.jsonl") if l.strip()]
    by = {}
    for r in recs:
        if "variant" not in r or "mode" not in r and "errcheck_after" not in r:
            continue
        v = by.setdefault(r["variant"], {})
        key = r.get("mode", "err")
        if key == "stream":
            key = "stream_whammy" if r.get("exp_a") == "whammy" else "stream_volume"
        v[key] = r
    rows = []
    for v, d in by.items():
        row = {"variant": v}
        if "startup" in d:
            row.update(startup_p50_ms=d["startup"]["p50_ms"], startup_min_ms=d["startup"]["min_ms"])
            su = list(csv.DictReader(open(DATA / f"router-{v}-startup.csv")))
            row["rss_mb_at_start"] = round(statistics.median(int(r["rss_kb"]) for r in su) / 1024, 1)
            row["pss_mb_at_start"] = round(statistics.median(int(r["pss_kb"]) for r in su) / 1024, 1)
        if "switch" in d:
            s = d["switch"]
            row.update(press_first_p50_us=s["first_p50_us"], press_first_p99_us=s["first_p99_us"], press_first_max_us=s["first_max_us"],
                       press_burst_p50_us=s["burst_p50_us"], press_burst_p99_us=s["burst_p99_us"], press_burst_max_us=s["burst_max_us"],
                       press_mismatched=s["mismatched"], press_cpu_us_per_press=round(s["router_cpu_ms"] * 1000 / s["presses"], 1) if s["router_cpu_ms"] else 0)
        if "stream_volume" in d:
            s = d["stream_volume"]
            row.update(expb_p50_us=s["p50_us"], expb_p99_us=s["p99_us"], expb_max_us=s["max_us"], expb_mismatched=s["mismatched"],
                       expb_cpu_pct=s["router_cpu_pct"], expb_cpu_us_per_event=round(s["router_cpu_ms"] * 1000 / s["events"], 1))
        if "stream_whammy" in d:
            s = d["stream_whammy"]
            row.update(expa_cpu_pct=s["router_cpu_pct"], expa_cpu_us_per_event=round(s["router_cpu_ms"] * 1000 / s["events"], 1),
                       expa_wakeups_per_s=s["router_wakeups_per_s"])
            p = DATA / f"router-{v}-stream-cc27.csv"
            if p.exists():
                row.update({f"expa_{k}": round(x, 1) for k, x in whammy(p).items()})
        if "blast" in d:
            row.update(blast_events_per_s=d["blast"]["events_per_s"], blast_received=d["blast"]["received"])
        if "idle" in d:
            s = d["idle"]
            row.update(idle_cpu_pct=s["router_cpu_pct"], idle_wakeups_per_s=s["router_wakeups_per_s"],
                       idle_rss_mb=round(s["router_rss_kb"] / 1024, 1), idle_pss_mb=round(s["router_pss_kb"] / 1024, 1))
        rows.append(row)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(DATA / "summary-router.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    return rows


def tuner():
    ref = [(float(r["hz"]), float(r["level_db"])) for r in csv.DictReader(open(DATA / "tuner-python.csv"))]
    out = []
    for p in sorted(DATA.glob("tuner-*.csv")):
        lang = p.stem[6:]
        if lang == "python":
            continue
        got = [(float(r["hz"]), float(r["level_db"])) for r in csv.DictReader(open(p))]
        both = [(a, b) for (a, _), (b, _) in zip(ref, got) if a > 0 and b > 0]
        out.append({"lang": lang, "hops": len(got), "pitched": len(both),
                    "pitch_decision_mismatches": sum((a > 0) != (b > 0) for (a, _), (b, _) in zip(ref, got)),
                    "max_abs_cents": max(abs(1200 * math.log2(b / a)) for a, b in both),
                    "max_level_db_diff": max(abs(a[1] - b[1]) for a, b in zip(ref, got))})
    with open(DATA / "summary-tuner-match.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    return out


def table(rows, cols):
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")


if __name__ == "__main__":
    if (DATA / "router-summary.jsonl").exists():
        rows = router()
        table(rows, ["variant", "startup_p50_ms", "pss_mb_at_start", "press_first_p50_us", "press_first_p99_us", "press_first_max_us",
                     "press_burst_p99_us", "expb_p50_us", "expb_p99_us", "expb_max_us", "expa_pedal_to_pb_p50_us", "expa_pb_gap_p99_us",
                     "expa_pb_gap_max_us", "idle_cpu_pct", "idle_wakeups_per_s", "expb_cpu_us_per_event", "press_cpu_us_per_press",
                     "blast_events_per_s", "press_mismatched", "expb_mismatched"])
    if (DATA / "tuner-python.csv").exists():
        print()
        table(tuner(), ["lang", "hops", "pitched", "pitch_decision_mismatches", "max_abs_cents", "max_level_db_diff"])
