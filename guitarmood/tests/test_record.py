"""Every preset in rigs/ carries `record`, the record's real rig as chips for GuitarMood
(rigs/README.md, "The record"), and tone3000.validate() rejects a malformed one."""

import json

import pytest

from guitarmood.board import t3k

PRESETS = sorted(t3k.RIGS.glob("[0-9][0-9]-*.json"))


def test_presets_found():
    assert len(PRESETS) >= 37


@pytest.mark.parametrize("path", PRESETS, ids=lambda p: p.stem)
def test_every_preset_has_a_valid_record(path):
    rig = json.loads(path.read_text())
    record = rig.get("record")
    assert record, f"{path.name}: no record"
    assert list(rig)[-1] == "record", "record is the last top-level key"
    assert record["chain"], "the chain is never empty"
    assert t3k.validate_record(record) == []
    if rig.get("right") is None:
        assert "right" not in record, "a mono preset has one lane"


def good():
    return {"guitar": "", "chain": [{"kind": "amp", "name": "undocumented", "detail": "", "sure": "inferred"}],
            "note": ""}


@pytest.mark.parametrize("change, fragment", [
    (lambda r: r.update(chain=[]), "non-empty list"),
    (lambda r: r["chain"][0].update(kind="synth"), "kind 'synth'"),
    (lambda r: r["chain"][0].update(sure="certain"), "sure 'certain'"),
    (lambda r: r["chain"][0].update(name="x" * 33), "max 32"),
    (lambda r: r["chain"][0].update(detail="x" * 29), "max 28"),
    (lambda r: r["chain"][0].update(name=""), "non-empty string"),
    (lambda r: r.pop("note"), "record.note"),
    (lambda r: r.update(right={"guitar": "", "chain": []}), "record.right.chain"),
    (lambda r: r.update(extra=1), "unknown key"),
])
def test_validate_rejects_bad_records(change, fragment):
    record = good()
    change(record)
    errs = t3k.validate({"left": [], "record": record})
    assert any(fragment in e for e in errs), errs


def test_validate_accepts_a_good_record():
    assert t3k.validate({"left": [], "record": good()}) == []
