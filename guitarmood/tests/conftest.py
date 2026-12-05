"""Every test runs against its own empty saved-guitars and covers folders: never the owner's
~/.config/guitarmood (a test that reads the active guitar must not depend on, or migrate, theirs)."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path_factory, monkeypatch):
    base = tmp_path_factory.mktemp("guitarmood-config")
    monkeypatch.setenv("GUITARMOOD_GUITARS", str(base / "guitars"))
    monkeypatch.setenv("GUITARMOOD_COVERS", str(base / "covers"))
    monkeypatch.setenv("TONE3000_AUTH", str(base / "tone3000.json"))
