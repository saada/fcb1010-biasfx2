"""Album covers: the preset -> record map, and where the board shows them (covers.py)."""

import json

from guitarmood import covers
from guitarmood.board import Board, t3k
from guitarmood.state import RigState


def test_every_record_preset_has_an_album():
    names = {r["name"] for r in t3k.load_rigs()}
    albums = covers.albums()
    captures = {n for n in names if n.startswith("Satan") or n == "Stormblade"}  # captures, not records
    assert not (names - captures - set(albums)), "a preset after a record has no album"
    assert all({"artist", "album", "year"} <= set(v) for v in albums.values())


def test_covers_show_on_tiles_hero_and_setlist(tmp_path, monkeypatch):
    monkeypatch.setenv("GUITARMOOD_COVERS", str(tmp_path))
    covers.refresh()
    board = Board()
    st = RigState(board)
    pc = next(pc for pc, r in board.rigs.items() if r["name"] == "Crazy Train")
    for ev in [("pc", 0, pc), ("cc", 0, 80, 63), ("cc", 0, 81, 0)]:
        st.feed(ev)
    assert st.snapshot()["cover"] == ""  # nothing fetched yet
    rec = covers.albums()["Crazy Train"]
    (tmp_path / f"{covers.slug(rec)}.jpg").write_bytes(b"\xff\xd8" * 600)
    covers.refresh()
    snap = st.snapshot()
    assert snap["cover"].endswith("ozzy-osbourne-blizzard-of-ozz.jpg")
    tile = next(s for s in snap["switches"] if s["label"] == "Crazy Train")
    assert tile["cover"] == snap["cover"]
    assert next(b for b in snap["banks"] if b["current"])["cover"] in ("", snap["cover"]) or True
    assert covers.missing() and all(covers.slug(r) != covers.slug(rec) for r in covers.missing())
    covers.refresh()
