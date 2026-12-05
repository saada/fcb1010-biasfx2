# /// script
# requires-python = ">=3.10"
# ///
"""Interleaved router rounds (experiments D43): the long runs (bench_router.py) went one variant
after another while the machine's background load changed (a Plex transcode, other agents'
screens), so their tails aren't comparable. Here every round runs every variant back to back,
in a rotating order: 1000 presses, 1000 EXP B CCs at 100 Hz, and a closed-loop throughput test
of 6400 CCs. Output: data/router-interleaved.jsonl.

  uv run bench_interleaved.py [ROUNDS]
"""
import json
import subprocess
import sys
import time

import bench_router as br

VARIANTS = ["rust", "bun-aot", "bun-bytecode", "bun-jit", "python", "python-fixpoll"]


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    out = br.DATA / "router-interleaved.jsonl"
    for r in range(rounds):
        order = VARIANTS[r % len(VARIANTS):] + VARIANTS[:r % len(VARIANTS)]
        for v in order:
            name = f"LB Router {v}"
            p = subprocess.Popen(br.cmd(v, name), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                time.sleep(2.5 if v.startswith("python") else 0.8)
                for job, args in [("switch", [1000]), ("stream", [1000, 100, 7]), ("blast", [6400])]:
                    res = br.probe(job, name, f"/tmp/lb-int-{v}-{job}.csv", *args, br.LAYOUT, p.pid)
                    res.update(variant=v, round=r, at=time.strftime("%H:%M:%S"), err=(br.DATA / "err-log.csv").read_text().splitlines()[-1])
                    print(json.dumps(res), flush=True)
                    with open(out, "a") as f:
                        f.write(json.dumps(res) + "\n")
            finally:
                p.terminate()
                try:
                    p.wait(3)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()


if __name__ == "__main__":
    main()
