"""D35: echo blocks with `wet_db` (dry + echoes in one IR) and `out_db` on echo blocks."""
import pytest

from guitarmood.board import t3k


def samples(raw):
    chans, rate = t3k.wav_read(raw)
    assert rate == 48000
    return chans[0]


def test_dry_plus_echoes_is_a_unit_impulse_then_echoes_under_it():
    h = samples(t3k.analog_echo(400, 0.25, cutoff_hz=4500.0, wet_db=-14.0))
    d = int(48000 * 0.4)
    assert h[0] == pytest.approx(0.9, abs=1e-6)  # the dry impulse is the peak, normalised to 0.9
    assert max(abs(v) for v in h[1:d]) < 1e-6  # nothing between the dry sound and the first echo
    first = max(abs(v) for v in h[d:2 * d])
    assert 20 * __import__("math").log10(first / h[0]) == pytest.approx(-14.0, abs=0.5)


def test_wet_only_echo_is_unchanged():
    h = samples(t3k.analog_echo(400, 0.25, cutoff_hz=4500.0))
    assert h[0] == pytest.approx(t3k.ECHO_TRIM_GUARD, rel=0.01)  # no dry: the D26 guard sample only


def test_echo_blocks_take_out_db_and_wet_db_gets_its_own_model():
    base = {"role": "echo", "type": "echo", "delay_ms": 400, "feedback": 0.25, "cutoff_hz": 4500.0, "enabled": True}
    wet = t3k.build_block({**base, "mix": 0.15})
    dry = t3k.build_block({**base, "mix": 1.0, "wet_db": -14.0, "out_db": 2.0})
    assert dry.get("outputGain") == pytest.approx(0.5 + 2.0 / 48)
    assert wet.get("outputGain") in (None, 0.5)
    ids = [n.get("modelId") or n.get("toneModelId") for n in (wet, dry)]
    assert ids[0] != ids[1] or t3k.dump_t3kb(wet) != t3k.dump_t3kb(dry)


def test_wet_db_refuses_a_summed_reverb():
    with pytest.raises(ValueError, match="wet_db"):
        t3k.build_block({"role": "echo", "type": "echo", "delay_ms": 400, "wet_db": -14.0,
                         "reverb": {"tone_id": 1, "model_id": 1}})
