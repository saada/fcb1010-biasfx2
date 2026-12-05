"""Guitar profiles, the Guitar Match stage and calibration (guitars.py, guitar_match.py, D37)."""

import json
import threading
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from guitarmood import calibrate
from guitarmood import engine as engine_mod
from guitarmood.board import fcb, qr, t3k

gm, guitars = calibrate.gm, calibrate.guitars


@pytest.fixture(autouse=True)
def saved(tmp_path, monkeypatch):
    """Every test gets its own saved-guitars folder: never the owner's ~/.config."""
    monkeypatch.setenv("GUITARMOOD_GUITARS", str(tmp_path / "guitars"))
    return tmp_path / "guitars"


# ------------------------------------------------------------------ the store
def test_shipped_guitars_reference_first_and_no_measurements():
    ids = [g["id"] for g in guitars.load_all()]
    assert ids[0] == guitars.REFERENCE == "jp70"
    assert {"boden-n27", "boden-n27"} <= set(ids)
    assert not any("." in i for i in ids), "fingerprints/takes are not guitars"
    assert guitars.active_id() == "jp70"  # nothing picked yet: the reference
    assert guitars.get("jp70")["match"] == guitars.flat_match()


def test_bands_are_tone3000s():
    assert [(k, f) for k, f, _ in t3k.EQ_BANDS] == guitars.BANDS
    assert [q for *_, q in t3k.EQ_BANDS] == pytest.approx(gm.BAND_Q, abs=0.01)


def test_saving_a_shipped_guitar_overrides_it_and_delete_resets_it(saved):
    g = guitars.get("boden-n27")
    out = guitars.save(g | {"match": {"gain_db": 3.04, "eq_db": [0, 0, 0, 0, -9, 1]}})
    assert out["origin"] == "saved" and out["shipped"]
    assert out["match"] == {"gain_db": 3.0, "eq_db": [0, 0, 0, 0, -6.0, 1.0]}  # clamped to the voicing cap
    assert not (guitars.SHIPPED / "boden-n27.json").read_text().count("3.0"), "the repo file is untouched"
    guitars.set_active("boden-n27")
    assert guitars.active()["match"]["gain_db"] == 3.0
    guitars.delete("boden-n27")
    assert guitars.get("boden-n27")["match"] == guitars.flat_match()
    assert guitars.active_id() == "boden-n27"  # still there, back to its shipped profile


def test_new_guitars_get_fresh_ids_and_deleting_the_active_one_falls_back(saved):
    a = guitars.save({"id": guitars.new_id("Boden neck"), "name": "Boden neck"})
    b = guitars.save({"id": guitars.new_id("Boden neck"), "name": "Boden neck"})
    assert (a["id"], b["id"]) == ("boden-neck", "boden-neck-2")
    guitars.set_active("boden-neck-2")
    guitars.delete("boden-neck-2")
    assert guitars.active_id() == "jp70"
    with pytest.raises(KeyError):
        guitars.set_active("no-such-guitar")


def test_a_broken_file_shows_up_with_its_error(saved):
    saved.mkdir(parents=True)
    (saved / "broken.json").write_text("{not json")
    broken = guitars.get("broken")
    assert broken["error"] and broken["match"] == guitars.flat_match()


def test_match_ccs_land_on_the_stages_ports():
    g = {"match": {"gain_db": 4.5, "eq_db": [-1, 0, 0.5, 0, 6, -6]}}
    ccs = guitars.match_ccs(g)
    assert [cc for cc, _ in ccs] == [108, 109, 110, 111, 112, 113, 114]
    q = guitars.quantized(g["match"])
    assert q["gain_db"] == pytest.approx(4.5, abs=0.15)
    assert q["eq_db"] == pytest.approx([-1, 0, 0.5, 0, 6, -6], abs=0.15)
    assert guitars.to_cc(0.0) in (63, 64) and guitars.to_cc(-18) == 0 and guitars.to_cc(18) == 127


def test_match_ccs_are_free():
    """No other part of the rig listens to 108-114 on any channel's map."""
    taken = {cc for _, cc in t3k.MIDI_MAP} | set(qr.fcb_router.ADDRESS_CC.values()) | {
        v for k, v in vars(qr).items() if k.startswith("CC_") and isinstance(v, int)} | {
        fcb.VOLUME_CC, fcb.WAH_SWEEP_CC, t3k.SCENE_DRIVE_CC, t3k.SCENE_SELECT_CC}
    for cc in (guitars.CC_GAIN, *guitars.CC_BANDS):
        assert cc not in taken
        for n in (1, 2):
            assert cc not in (qr.CC_SOLO_TIME, qr.CC_HARMONY_SCALE + n)


# ------------------------------------------------------------------ the session
def test_the_session_starts_with_the_active_guitar_first_on_the_heavy_track(saved):
    guitars.save(guitars.get("boden-n27") | {"match": {"gain_db": -2.5, "eq_db": [0, 0, 0, 0, -3, 0]}})
    guitars.set_active("boden-n27")
    root = ET.fromstring(qr.session_xml(tails={}).split("\n", 2)[2])
    heavy = next(t for t in root.iter("track") if t.get("name") == "Heavy")
    labels = [p.findtext("label") for p in heavy.find("plugins").findall("plugin")]
    assert labels[:4] == ["Guitar", "Guitar Match", "Whammy", "Tuner Mute"], "before the tuner mute, the Selector and the harmony tap"
    match = heavy.find("plugins").findall("plugin")[1]
    params = {int(p.get("index")): float(p.text) for p in match.find("params")}
    assert params[qr.MATCH_GAIN_PORT] == -2.5 and params[31] == -3.0 and params[29] == 3500.0
    ctl = {int(c.findtext("param")): int(c.get("index")) for c in match.find("controllers")}
    assert ctl == {108: 3, 109: 15, 110: 19, 111: 23, 112: 27, 113: 31, 114: 35}
    assert all(c.findtext("hook") == "1" and c.findtext("channel") == "0" for c in match.find("controllers"))


# ------------------------------------------------------------------ the analysis
def plucks(notes, seconds=0.6, level=0.3, seed=1):
    """Plucked, decaying harmonic notes (a little inharmonic, a pick-position comb), MIDI numbers."""
    rng = np.random.default_rng(seed)
    out = []
    t = np.arange(int(gm.SR * seconds)) / gm.SR
    for n in notes:
        f0 = 440 * 2 ** ((n - 69) / 12)
        x = np.zeros_like(t)
        pos = rng.uniform(0.08, 0.2)  # where the pick hits the string
        for k in range(1, int(9000 / f0) + 1):
            fk = k * f0 * np.sqrt(1 + 1e-4 * k * k)
            amp = abs(np.sin(np.pi * k * pos)) / k
            x += amp * np.exp(-t * (2 + 0.6 * k)) * np.sin(2 * np.pi * fk * t + rng.uniform(0, 6.3))
        x *= level * rng.uniform(0.8, 1.2) / np.abs(x).max()
        out += [x, np.zeros(int(gm.SR * 0.08))]
    return np.concatenate(out) + rng.normal(0, 1e-5, sum(len(o) for o in out))


@pytest.mark.parametrize("f0", [61.74, 82.41, 110.0, 196.0, 329.63, 659.26])
def test_yin_finds_the_pitch(f0):
    t = np.arange(gm.N) / gm.SR
    x = sum(np.sin(2 * np.pi * k * f0 * t) / k for k in range(1, 12))
    assert gm.yin(x[None, :])[0] == pytest.approx(f0, rel=0.01)


SEVEN_STRINGS = [47, 52, 57, 62, 67, 71, 76]  # B1 E2 A2 D3 G3 B3 E4, open


def test_same_phrase_on_another_guitar_is_recovered():
    """A guitar that differs from the reference by a curve the stage can play: the calibration
    finds the inverse (D37's same-phrase case, synthetic)."""
    ref = plucks(SEVEN_STRINGS * 4)
    curve = {"gain_db": -5.0, "eq_db": [-2.0, 1.5, 0.0, -1.0, 4.0, 3.0]}
    new = gm.apply_match(ref, curve)
    res = gm.compare(gm.fingerprint(new), gm.fingerprint(ref))
    assert res["level_db"] == pytest.approx(-5.0, abs=1.0)
    found = gm.apply_match(new, res["match"])
    assert float(np.median(gm.attacks(found)) - np.median(gm.attacks(ref))) == pytest.approx(0, abs=0.75)
    # the bands the plucks reach (no harmonics under 62 Hz, few at 8 kHz)
    assert res["match"]["eq_db"][1:5] == pytest.approx([-1.5, 0.0, 1.0, -4.0], abs=1.5)
    assert res["quality"] == "good" and res["note_pairs"] == 7


def test_calibrate_keeps_tone_off_without_a_same_phrase_reference():
    ref = gm.fingerprint(plucks(SEVEN_STRINGS * 3))
    new = gm.fingerprint(gm.apply_match(plucks(SEVEN_STRINGS * 3, seed=2), {"gain_db": 6, "eq_db": [0] * 6}))
    out = gm.calibrate(new, ref)
    assert set(out["matches"]) == {"level"} and out["tone"] is None
    assert out["matches"]["level"]["eq_db"] == [0.0] * 6
    assert out["matches"]["level"]["gain_db"] == pytest.approx(-6.0, abs=1.5)
    with_tone = gm.calibrate(new, ref, tone_ref=ref)
    assert set(with_tone["matches"]) == {"level", "tone"}


def test_wav_round_trip(tmp_path):
    x = np.sin(np.linspace(0, 100, 4800)) * 0.5
    gm.write_wav(tmp_path / "a.wav", x)
    y, rate = gm.read_wav(tmp_path / "a.wav")
    assert rate == gm.SR and y == pytest.approx(x, abs=1e-6)


def test_the_shipped_fingerprint_is_the_jp70_takes():
    fp = gm.reference_fingerprint()
    assert fp["sources"] == ["di-ref.wav", "di-palm-b.wav"]
    assert {"B1", "E2", "A2"} <= set(fp["notes"]) and fp["attacks"] > 50


# ------------------------------------------------------------------ GuitarMood
def test_a_calibration_listens_measures_and_saves(saved, tmp_path, monkeypatch):
    take = gm.apply_match(plucks(SEVEN_STRINGS * 6, level=0.2), {"gain_db": 0, "eq_db": [0] * 6})
    raw = tmp_path / "take.f32"
    take.astype("<f4").tofile(raw)
    monkeypatch.setenv("GUITARMOOD_CAPTURE_SOURCE", f"cat {raw}")
    ref = gm.fingerprint(plucks(SEVEN_STRINGS * 6, level=0.4, seed=3))  # the "JP70" picks 6 dB harder
    monkeypatch.setattr(gm, "reference_fingerprint", lambda gid="jp70": ref)
    events, done = [], threading.Event()

    def progress(p):
        events.append(p)
        if p["phase"] in ("done", "error", "cancelled"):
            done.set()

    cal = calibrate.Calibration("boden-n27", progress, play_seconds=999).start()
    assert done.wait(30)
    assert [e["phase"] for e in events][-2:] == ["analysing", "done"], events[-1]
    assert any(e["phase"] == "listening" and e["note"] for e in events), "the panel shows the note being played"
    r = events[-1]["result"]
    assert r["level_db"] == pytest.approx(-6.0, abs=1.0) and r["quality"] == "good"
    saved_g = calibrate.apply(r, guitars.get("boden-n27"))
    assert saved_g["match"]["gain_db"] == pytest.approx(6.0, abs=1.0) and saved_g["calibration"]["mode"] == "level"
    new = calibrate.apply(r, guitars.get("boden-n27"), name="Boden neck, Voice 1")
    assert new["id"] == "boden-neck-voice-1" and new["strings"] == 7 and new["name"] == "Boden neck, Voice 1"
    assert cal.proc.poll() is not None, "no capture left running"


def test_a_capture_that_fails_is_an_error(monkeypatch):
    monkeypatch.setenv("GUITARMOOD_CAPTURE_SOURCE", "true")  # exits with nothing
    events, done = [], threading.Event()
    calibrate.Calibration("jp70", lambda p: (events.append(p), p["phase"] in ("done", "error") and done.set())).start()
    assert done.wait(10)
    assert events[-1]["phase"] == "error" and "no audio" in events[-1]["detail"]


def test_picking_a_guitar_sends_its_match_live(monkeypatch):
    sent = []
    monkeypatch.setattr(qr, "qtractor_port", lambda: "128:0")
    monkeypatch.setattr(engine_mod.subprocess, "run", lambda cmd, **kw: sent.append(cmd))
    eng = engine_mod.Engine(lambda s: None, lambda ev: None, lambda daw: None)
    eng.actions.put(("guitar", {"match": {"gain_db": 18, "eq_db": [0, 0, 0, 0, -6, 0]}}))
    eng.actions.put(("send", []))
    t = threading.Thread(target=eng._act_loop, daemon=True)
    t.start()
    for _ in range(100):
        if len(sent) >= 7:
            break
        threading.Event().wait(0.02)
    assert sent[0] == ["aseqsend", "-p", "128:0", "B0", "6C", "7F"]  # CC 108 = +18 dB
    assert sent[5][-2:] == ["71", f"{guitars.to_cc(-6):02X}"]  # CC 113 = 3.5 kHz -6 dB


def test_profiles_are_valid_json_with_sources():
    for path in guitars.SHIPPED.glob("*.json"):
        data = json.loads(path.read_text())
        if "." not in path.stem:
            assert data["id"] == path.stem and data["name"] and data["sources"]


def test_one_guitar_with_two_voices_each_with_its_own_match(saved):
    g = guitars.get("boden-n27")
    assert [v["id"] for v in g["voices"]] == ["voice1", "voice2"] and g["voice"] == "voice2"
    guitars.save(g | {"match": {"gain_db": 4.0, "eq_db": [0] * 6}})  # calibrated on Voice 2
    guitars.set_voice("boden-n27", "voice1")
    assert guitars.get("boden-n27")["match"]["gain_db"] == 0.0  # Voice 1: still its own (flat)
    guitars.save(guitars.get("boden-n27") | {"match": {"gain_db": 7.5, "eq_db": [0] * 6}})
    guitars.set_voice("boden-n27", "voice2")
    assert guitars.get("boden-n27")["match"]["gain_db"] == 4.0
    guitars.set_voice("boden-n27", "voice1")
    assert guitars.get("boden-n27")["match"]["gain_db"] == 7.5
    with pytest.raises(KeyError):
        guitars.set_voice("boden-n27", "voice9")


def test_the_old_two_profiles_carry_over(saved):
    """A rig that had 'boden-n27-voice1' picked comes back on the one Boden, on Voice 1, with its photo."""
    saved.mkdir(parents=True, exist_ok=True)
    (saved / "active").write_text("boden-n27-voice1\n")
    (saved / "boden-n27-voice1.png").write_bytes(b"png")
    assert guitars.active_id() == "boden-n27" and guitars.active()["voice"] == "voice1"
    assert guitars.image_for(guitars.active()).name == "boden-n27-voice1.png"
