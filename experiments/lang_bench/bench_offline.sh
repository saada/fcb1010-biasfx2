#!/usr/bin/env bash
# The pure-compute benches at nice 19 (experiments D43): translator replay (verify + time) and
# the tuner/echo kernels in every language. Golden outputs come from Python; cmp/diff must match.
set -e
cd "$(dirname "$0")"
PY=../../guitarmood/.venv/bin/python
W=/tmp/lb
mkdir -p $W
./errcheck.sh
echo "lang,ns_per_action_best,ns_per_action_median,identical_to_python" > data/replay-timing.csv
run_replay() {  # label, command...
  local label=$1; shift
  local line; line=$(nice -n 19 "$@" data/layout.json data/router.trace $W/replay-$label.txt 20 | tail -1)
  local same=no; cmp -s data/replay-python.txt $W/replay-$label.txt && same=yes
  echo "$label,$(echo "$line" | sed -E 's/.*= ([0-9]+) ns\/action \(median ([0-9]+)\).*/\1,\2/'),$same" >> data/replay-timing.csv
}
nice -n 19 uv run --no-project python/replay.py data/layout.json data/router.trace data/replay-python.txt 5 | tail -1 \
  | sed -E 's/.*= ([0-9]+) ns\/action \(median ([0-9]+)\).*/python,\1,\2,yes/' >> data/replay-timing.csv
run_replay rust rust/target/release/replay
for v in jit bytecode aot; do run_replay bun-$v bun/dist/replay-$v; done
cat data/replay-timing.csv
nice -n 19 $PY python/offline_bench.py $W data
nice -n 19 rust/target/release/dsp_bench $W data
for v in jit bytecode aot; do nice -n 19 bun/dist/dsp_bench-$v $W data bun-$v; done
echo "lang,echo_set,identical_bytes" > data/echo-match.csv
for l in rust bun-jit bun-bytecode bun-aot; do for k in 0 1 2 3 4; do
  s=no; cmp -s $W/echo-$k.wav $W/echo-$l-$k.wav && s=yes; echo "$l,$k,$s" >> data/echo-match.csv; done; done
cat data/echo-match.csv | sort | uniq -c | head
./errcheck.sh
