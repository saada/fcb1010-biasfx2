"""The real fcb_router.Router on the bench probe's ports (experiments D43).

  guitarmood/.venv/bin/python py_router.py LAYOUT.json "CLIENT NAME" [wah|whammy] [--fix-poll] [--real-layout]

Runs fcb_router.Router unchanged (its ALSA loop, translator, whammy, once-a-second _connect),
wired to "LB probe tx":tx -> router -> "LB probe rx":rx instead of the FCB and Qtractor.
--real-layout loads the layout the way the live router does (`rig.py layout` in a subprocess)
instead of from LAYOUT.json. --fix-poll patches alsa-midi 1.0.4's event_input timeout, which
hands seconds to select.poll (milliseconds), so a 0.25 s wait is a 1 ms busy poll.
"""

import errno
import json
import signal
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
import fcb_router  # noqa: E402


def fix_poll():
    from alsa_midi import client

    def event_input(self, prefer_bytes=False, timeout=None):
        until = time.monotonic() + timeout if timeout else None
        while True:
            result, event = self._event_input(prefer_bytes=prefer_bytes)
            if result != -errno.EAGAIN:
                break
            remaining = None
            if until is not None:
                remaining = until - time.monotonic()
                if remaining <= 0:
                    return None
            self._read_poll.poll(None if remaining is None else remaining * 1000)
        client._check_alsa_error(result)
        return event

    client.SequencerClient.event_input = event_input


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    layout, name = args[0], args[1]
    if "--fix-poll" in sys.argv:
        fix_poll()
    if "--real-layout" in sys.argv:
        table, ranges, exp_a = fcb_router.load_layout(full=True)
    else:
        data = json.loads(Path(layout).read_text())
        table = {(b, s): [tuple(e) for e in events] for b, s, events in data["layout"]}
        ranges, exp_a = {int(k): v for k, v in data["whammy"].items()}, data["exp_a"]
    exp_a = args[2] if len(args) > 2 else exp_a
    router = fcb_router.Router(source=("LB probe tx", "tx"), dest=("LB probe rx", "rx"), name=name,
                               table=table, watch=False, restore_direct=False)
    router.translator = fcb_router.Translator(table=table, ranges=ranges, exp_a=exp_a)
    signal.signal(signal.SIGTERM, lambda *_: router.stop())
    print("ready", flush=True)
    router.run()


if __name__ == "__main__":
    main()
