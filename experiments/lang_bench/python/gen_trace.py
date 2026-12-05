# /// script
# requires-python = ">=3.10"
# ///
"""A deterministic control trace for checking the router ports against fcb_router.Translator (D43).

  uv run gen_trace.py OUT.trace [SEED]

One line per action, at virtual time t (seconds, Python repr, so every language parses the same
double):
  E t pc CH V | E t cc CH C V   an incoming message -> Translator.translate(msg, t)
  T t                           the router's housekeeping tick -> Translator.tick(t)
  M t whammy|wah                the guitar changed -> Translator.set_exp_a(job, t)
  A t                           SW6 on screen in whammy mode -> Whammy.toggle_arm(t)
Covers: every universal address (mapped or not), stray channel-16 messages, EXP B (volume
taper), EXP A as a wah (passthrough) and as the whammy (glides, crossfades, the hold at the toe,
dive changes on preset switches, arming), and plain passthrough on channels 1-15.
"""

import random
import sys

ADDRESS_CC = [102, 103, 104, 105, 106]


def main():
    out, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 42
    rnd = random.Random(seed)
    t = 0.0
    lines = []

    def press():
        bank, sw = rnd.randrange(10), rnd.randrange(1, 11)
        if sw <= 5:
            lines.append(f"E {t!r} pc 15 {bank * 10 + sw - 1}")
        else:
            lines.append(f"E {t!r} cc 15 {ADDRESS_CC[sw - 6]} {bank}")

    def misc():
        r = rnd.random()
        if r < 0.3:
            lines.append(f"E {t!r} cc 0 7 {rnd.randrange(128)}")  # EXP B
        elif r < 0.5:
            lines.append(f"E {t!r} cc 15 {rnd.randrange(128)} {rnd.randrange(128)}")  # stray ch16
        elif r < 0.7:
            lines.append(f"E {t!r} pc {rnd.choice([0, 1, 2])} {rnd.randrange(60)}")  # passthrough PCs
        else:
            lines.append(f"E {t!r} cc {rnd.randrange(15)} {rnd.randrange(128)} {rnd.randrange(128)}")

    def exp_a_sweep(seconds, rate=100.0, start=127, wiggle=False):
        """EXP A at `rate` Hz, ticks every 4 ms in between, heel-toe sweeps (or wiggles)."""
        nonlocal t
        n = int(seconds * rate)
        raw = start
        next_tick = t
        for i in range(n):
            target_t = t + 1.0 / rate
            while next_tick < target_t:
                lines.append(f"T {next_tick!r}")
                next_tick += 0.004
            t = target_t
            phase = i / n
            if wiggle:
                raw = max(0, min(127, raw + rnd.choice([-3, -2, -1, 0, 1, 2, 3])))
            else:
                raw = int(round(127 * abs(1 - 2 * ((phase * 3) % 1)))) if phase < 0.9 else 127
            lines.append(f"E {t!r} cc 0 27 {raw}")
            if rnd.random() < 0.01:
                press()
            if rnd.random() < 0.005:
                lines.append(f"A {t!r}")
        for _ in range(100):  # 0.4 s of ticks: the hold at the toe and the fade back
            t += 0.004
            lines.append(f"T {t!r}")

    for _ in range(4000):  # wah mode: switches and passthrough
        t += rnd.choice([0.001, 0.01, 0.05, 0.3])
        press() if rnd.random() < 0.6 else misc()
        if rnd.random() < 0.2:
            lines.append(f"E {t!r} cc 0 27 {rnd.randrange(128)}")
    t += 0.1
    lines.append(f"M {t!r} whammy")
    for k in range(6):
        exp_a_sweep(3.0 + k, wiggle=k % 2 == 1, start=127)
        for _ in range(300):
            t += rnd.choice([0.002, 0.004, 0.02])
            r = rnd.random()
            if r < 0.4:
                press()
            elif r < 0.7:
                lines.append(f"T {t!r}")
            elif r < 0.75:
                lines.append(f"A {t!r}")
            else:
                misc()
    t += 0.1
    lines.append(f"M {t!r} wah")
    for _ in range(2000):
        t += 0.01
        press() if rnd.random() < 0.5 else misc()
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines)} actions, {t:.1f} s of virtual time -> {out}")


if __name__ == "__main__":
    main()
