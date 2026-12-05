"""What-if tone.csv with LEAD on (boost_on 1 + echo_on 1) for the named rows (D41/D42 lead levels).

  python3 experiments/d42/lead_sheet.py OUT.csv STEM [STEM ...]
"""

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main(out, stems):
    rows = list(csv.reader(open(REPO / "rigs/tone.csv")))
    head = rows[0]
    for r in rows:
        if r and r[0] in stems:
            r[head.index("boost_on")] = "1"
            r[head.index("echo_on")] = "1"
    with open(out, "w", newline="") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]))
