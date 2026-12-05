"""The in-app tuner (tuner.py): accuracy on synthetic strings, strings per tuning, display rules."""

import math

import numpy as np
import pytest

from guitarmood import tuner

SR = tuner.SR


def string_tone(hz, seconds=1.2, inharmonic=1e-4, noise=1e-4, decay=1.5, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * seconds)) / SR
    x = np.zeros_like(t)
    for k in range(1, 30):
        fk = k * hz * math.sqrt(1 + inharmonic * k * k)
        if fk > 10000:
            break
        x += (abs(math.sin(math.pi * k * 0.13)) / k) * np.exp(-t * decay * (1 + 0.3 * k)) * np.sin(2 * np.pi * fk * t + rng.uniform(0, 6))
    return 0.3 * x / np.abs(x).max() + rng.normal(0, noise, len(t))


def readings(x):
    est = tuner.Estimator()
    return [hz for hz, _ in est.feed(x)]


def cents(a, b):
    return 1200 * math.log2(a / b)


@pytest.mark.parametrize("midi", [35, 40, 45, 50, 55, 59, 64])  # B1 .. E4: the 7-string, open
@pytest.mark.parametrize("detune", [0.0, -7.3, 12.0])
def test_reads_each_string_to_under_a_cent(midi, detune):
    hz = 440 * 2 ** ((midi - 69) / 12) * 2 ** (detune / 1200)
    r = [h for h in readings(string_tone(hz, inharmonic=0)) if h][10:]  # after the window fills
    assert len(r) > 20
    err = [abs(cents(h, hz)) for h in r]
    assert np.median(err) < 0.3 and max(err) < 1.5


def test_wound_string_stiffness_costs_little():
    """Real wound strings run their upper partials sharp; the tuner tracks the low ones."""
    hz = 440 * 2 ** ((35 - 69) / 12)  # B1
    r = [h for h in readings(string_tone(hz, inharmonic=2e-4)) if h][10:]
    assert abs(np.median([cents(h, hz) for h in r])) < 1.0


def test_silence_reads_nothing():
    assert not any(readings(np.random.default_rng(1).normal(0, 1e-5, SR)))


def test_strings_for_each_tuning():
    assert [(s["name"], s["midi"]) for s in tuner.string_targets("B E A D G B E")] == \
        [("B", 35), ("E", 40), ("A", 45), ("D", 50), ("G", 55), ("B", 59), ("E", 64)]
    assert [s["midi"] for s in tuner.string_targets("E A D G B E")] == [40, 45, 50, 55, 59, 64]
    assert [s["midi"] for s in tuner.string_targets("D A D G B E")] == [38, 45, 50, 55, 59, 64]
    assert [s["midi"] for s in tuner.string_targets("F# B E A D G B E")] == [30, 35, 40, 45, 50, 55, 59, 64]
    assert tuner.string_targets("Eb Ab Db Gb Bb Eb")[0]["midi"] == 39
    assert tuner.string_targets("B E A D G B E", a4=432)[1]["hz"] == pytest.approx(432 * 2 ** (-29 / 12))


def test_reading_names_the_string_and_holds_in_tune():
    t = tuner.Tuner(lambda r: None, a4=440.0)
    a2 = 110.0 * 2 ** (1.0 / 1200)
    r = t.reading(a2, -20, 0.0)
    assert (r["note"], r["octave"], r["string"], r["inTune"], r["held"]) == ("A", 2, 2, True, False)
    for i in range(1, 6):
        r = t.reading(a2, -20, i * 0.1)
    assert r["held"] and r["strings"][2]["tuned"]
    r = t.reading(0.0, -80, 0.6)  # the string stops: the reading holds a moment
    assert r["note"] == "A" and not r["live"]
    r = t.reading(0.0, -80, 3.0)
    assert not r["pitched"] and r["strings"][2]["tuned"]


def test_a4_is_clamped_and_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(tuner, "SETTINGS", tmp_path / "tuner.json")
    t = tuner.Tuner(lambda r: None)
    t.set_a4(500)
    assert t.a4 == tuner.A4_RANGE[1] and tuner.load_a4() == tuner.A4_RANGE[1]
    t.set_a4(432)
    assert tuner.load_a4() == 432.0


def test_the_live_tuner_reads_a_capture(monkeypatch, tmp_path):
    raw = tmp_path / "a.f32"
    string_tone(82.41, seconds=2.0).astype("<f4").tofile(raw)
    monkeypatch.setenv("GUITARMOOD_CAPTURE_SOURCE", f"cat {raw}")
    got = []
    t = tuner.Tuner(got.append).start()
    t.thread.join(10)
    pitched = [r for r in got if r.get("pitched") and r.get("live")]
    assert pitched and pitched[-1]["note"] == "E" and pitched[-1]["string"] == 1
    assert t.proc.poll() is not None
