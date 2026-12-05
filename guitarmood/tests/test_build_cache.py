"""D34: the build cache behind tone3000.build_preset_and_tails and the persisted _echo_scale."""
import json

import pytest

from guitarmood.board import t3k


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(t3k, "BUILD_CACHE", tmp_path / "builds")
    monkeypatch.delenv("T3K_BUILD_CACHE", raising=False)
    return tmp_path / "builds"


@pytest.fixture(scope="module")
def light():
    """The lightest preset: a quick build."""
    rigs = t3k.load_rigs()
    return min(rigs, key=lambda r: sum(b.get("type") != "insert" for b in r["left"] + r.get("right", [])))


def test_a_hit_is_the_build_it_stored(cache, light, monkeypatch):
    root, stages = t3k.build_preset_and_tails(light)
    assert len(list(cache.glob("*.pickle"))) == 1
    monkeypatch.setattr(t3k, "_build_preset_and_tails", lambda rig: pytest.fail("a hit must not rebuild"))
    root2, stages2 = t3k.build_preset_and_tails(light)
    assert t3k.dump_preset(root2) == t3k.dump_preset(root) and stages2 == stages
    root2.set("name", "edited")  # callers may edit what they get: the next hit is untouched
    assert t3k.build_preset_and_tails(light)[0].get("name") == light["name"]


def test_any_change_to_the_rig_is_a_new_key(light):
    edited = json.loads(json.dumps(light))
    edited["left"][-1]["out_db"] = (edited["left"][-1].get("out_db") or 0) + 0.5
    assert t3k.build_key(edited) != t3k.build_key(light)
    assert t3k.build_key(json.loads(json.dumps(light))) == t3k.build_key(light)


def test_a_local_file_change_is_a_new_key(tmp_path, light):
    f = tmp_path / "ir.wav"
    f.write_bytes(b"one")
    rig = {**light, "left": [*light["left"], {"type": "ir", "file": str(f)}]}
    before = t3k.build_key(rig)
    f.write_bytes(b"three")
    assert t3k.build_key(rig) != before


def test_a_torn_file_is_rebuilt(cache, light):
    root, _ = t3k.build_preset_and_tails(light)
    path = next(cache.glob("*.pickle"))
    path.write_bytes(b"not a pickle")
    root2, _ = t3k.build_preset_and_tails(light)
    assert root2.get("name") == root.get("name") and path.read_bytes() != b"not a pickle"


def test_off_switch_bypasses_the_cache(cache, light, monkeypatch):
    monkeypatch.setenv("T3K_BUILD_CACHE", "0")
    t3k.build_preset_and_tails(light)
    assert not cache.exists() or not list(cache.glob("*.pickle"))


def test_echo_scale_reads_back_exactly(tmp_path, monkeypatch):
    """The persisted value is the rendered one, float for float."""
    echo = next(b for r in t3k.load_rigs() for b in r["left"] if b.get("type") == "echo" and b.get("delay_ms")
                and b.get("reverb"))
    args = (float(echo["delay_ms"]), float(echo.get("feedback", 0.6)), float(echo.get("cutoff_hz", 2800.0)),
            json.dumps(echo["reverb"], sort_keys=True), float(echo["reverb"].get("level_db", -6.0)))
    monkeypatch.setattr(t3k, "ECHO_SCALE_CACHE", tmp_path / "echo-scale.json")
    t3k._echo_scales.cache_clear()
    t3k._echo_scale.cache_clear()
    rendered = t3k._echo_scale_render(*args)
    assert t3k._echo_scale(*args) == rendered  # computed, then written
    t3k._echo_scales.cache_clear()
    t3k._echo_scale.cache_clear()
    monkeypatch.setattr(t3k, "_echo_scale_render", lambda *a: pytest.fail("a stored value must not re-render"))
    assert t3k._echo_scale(*args) == rendered
    t3k._echo_scales.cache_clear()
    t3k._echo_scale.cache_clear()


def test_numpy_wav_paths_match_the_reference_loops():
    """D44: wav_read / wav_write / juce_b64decode were vectorised; they must give the same bytes and values."""
    import os, struct
    from guitarmood.board import t3k
    vals = [0.0, 0.5, -0.5, 1.0, -1.0, 0.123456789, -0.999999, 1e-9, 0.5 / 8388607, 1.5 / 8388607]
    wav = t3k.wav_write(vals)
    pcm = b"".join(max(-8388608, min(8388607, int(round(v * 8388607)))).to_bytes(3, "little", signed=True)
                   for v in vals)
    assert wav.endswith(pcm)  # round-half-even and clipping exactly as the old per-sample loop
    (ch,), rate = t3k.wav_read(wav)
    assert rate == 48000 and ch == [int.from_bytes(pcm[i:i + 3], "little", signed=True) / 8388608 for i in range(0, len(pcm), 3)]
    for n in range(0, 40):
        data = os.urandom(n)
        assert t3k.juce_b64decode(t3k.juce_b64encode(data)) == data == t3k._juce_b64decode_loop(t3k.juce_b64encode(data))
