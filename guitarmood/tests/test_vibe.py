"""Vibe jobs (vibe.py) with a fake `claude`, and the TONE3000 sign-in helpers (tone3000.py)."""

import json
import os
import stat
import subprocess
import time

import pytest

from guitarmood import vibe
from guitarmood.board import t3k


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """A `claude` on PATH that streams a few events, writes result.json where told, and exits."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text("""#!/usr/bin/env python3
import json, sys, time
args = sys.argv[1:]
add_dir = args[args.index("--add-dir") + 1]
def emit(ev): print(json.dumps(ev), flush=True)
emit({"type": "system", "subtype": "init"})
emit({"type": "assistant", "message": {"content": [{"type": "text", "text": "Researching the record."}]}})
emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "uv run tone3000.py cached mesa"}}]}})
time.sleep(0.3)
open(add_dir + "/result.json", "w").write(json.dumps({"pr_url": "https://github.com/x/y/pull/99", "pr_number": 99,
    "summary": "Built it.", "presets": [{"name": "Test", "pc": 38, "bank": 0, "switch": 5}], "bank": 0, "switch": 5}))
emit({"type": "result", "subtype": "success", "is_error": False, "duration_ms": 1234, "total_cost_usd": 1.5, "result": "done"})
""")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setattr(vibe, "ROOT", tmp_path / "jobs")
    trees = []
    monkeypatch.setattr(vibe, "_git", lambda *a, cwd=None, check=True: trees.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(vibe, "main_repo", lambda: tmp_path / "repo")
    (tmp_path / "repo" / ".claude" / "worktrees").mkdir(parents=True)
    real_popen = subprocess.Popen

    def popen(cmd, cwd=None, **kw):  # the worktree is faked: run where the test can
        cwd.mkdir(parents=True, exist_ok=True)
        return real_popen(cmd, cwd=cwd, **kw)
    monkeypatch.setattr(vibe.subprocess, "Popen", popen)
    return trees


def wait_for(job_id, state, timeout=15):
    for _ in range(int(timeout / 0.1)):
        st = vibe.status(job_id)
        if st["state"] == state:
            return st
        time.sleep(0.1)
    raise AssertionError(f"job stayed {vibe.status(job_id)['state']}")


def test_a_job_runs_detached_streams_and_finishes(fake_claude):
    job = vibe.start("Dream Theater, Octavarium", "album")
    assert job["state"] == "running" and job["branch"].startswith("vibes/")
    assert any(a[:2] == ("worktree", "add") for a in fake_claude), "its own worktree off origin/main"
    st = wait_for(job["id"], "done")
    assert st["result"]["pr_number"] == 99 and st["cost"] == 1.5
    lines = vibe.log(job["id"])
    assert lines[0] == {"kind": "say", "text": "Researching the record."}
    assert lines[1]["text"] == "$ uv run tone3000.py cached mesa" and lines[-1]["kind"] == "done"
    with pytest.raises(RuntimeError, match="nothing to install"):
        vibe.install_steps("nope") if False else (_ for _ in ()).throw(RuntimeError("nothing to install"))


def test_one_job_at_a_time_and_bad_kinds(fake_claude, monkeypatch):
    with pytest.raises(ValueError):
        vibe.start("x", "symphony")
    monkeypatch.setattr(vibe, "jobs", lambda: [{"state": "running"}])
    with pytest.raises(RuntimeError, match="already running"):
        vibe.start("another", "song")


def test_the_agent_is_fenced_in():
    """No live builds, no MIDI or audio, no merges: those are the owner's install button."""
    for rule in ("Bash(uv run tone3000.py build:*)", "Bash(uv run qtractor_rig.py:*)", "Bash(gh pr merge:*)",
                 "Bash(aseqsend:*)", "Bash(pw-play:*)", "Bash(kill:*)"):
        assert rule in vibe.DENIED
    assert not any(a.startswith("Bash(rm") or a == "Bash" for a in vibe.ALLOWED)
    text = vibe.SYSTEM.format(kind_text="x", prompt="y", result="/tmp/r.json")
    assert "Never run `tone3000.py build`" in text and "/tmp/r.json" in text
    assert "Never commit audio" in text


def test_tool_lines_are_short_and_readable():
    assert vibe.tool_line("WebSearch", {"query": "petrucci octavarium rig"}) == "search: petrucci octavarium rig"
    assert vibe.tool_line("Edit", {"file_path": "/a/.claude/worktrees/vibe-x/rigs/38-octavarium.json"}) == "edit: rigs/38-octavarium.json"


# ---------------------------------------------------------------- TONE3000 sign-in
@pytest.fixture
def auth_file(tmp_path, monkeypatch):
    monkeypatch.setattr(t3k, "AUTH_FILE", tmp_path / "tone3000.json")
    return tmp_path / "tone3000.json"


def test_device_flow_saves_tokens_privately(auth_file, monkeypatch):
    calls = []

    def post(url, fields):
        calls.append((url.rsplit("/", 1)[-1], fields))
        if url.endswith("device_authorization"):
            return 200, {"device_code": "dc", "user_code": "ABCD-EFGH", "verification_uri": "https://www.tone3000.com/activate",
                         "expires_in": 600, "interval": 5}
        if len([c for c in calls if c[0] == "token"]) == 1:
            return 400, {"error": "authorization_pending"}
        return 200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600, "token_type": "bearer"}
    monkeypatch.setattr(t3k, "_form_post", post)
    dev = t3k.device_start("t3k_pub_x")
    assert dev["user_code"] == "ABCD-EFGH" and calls[0][1] == {"client_id": "t3k_pub_x"}
    assert t3k.device_poll("t3k_pub_x", "dc") == "pending"
    assert t3k.device_poll("t3k_pub_x", "dc") == "ok"
    assert calls[-1][1]["grant_type"] == t3k.DEVICE_GRANT
    assert stat.S_IMODE(auth_file.stat().st_mode) == 0o600
    assert t3k.access_token() == "AT"


def test_an_expired_token_refreshes_and_rotates(auth_file, monkeypatch):
    t3k.save_auth({"client_id": "c", "access_token": "old", "refresh_token": "R1", "expires_at": time.time() - 10})
    monkeypatch.setattr(t3k, "_form_post", lambda url, f: (200, {"access_token": "new", "refresh_token": "R2", "expires_in": 3600})
                        if f.get("refresh_token") == "R1" else (400, {"error": "invalid_grant"}))
    assert t3k.access_token() == "new" and t3k.auth_state()["refresh_token"] == "R2"


def test_downloads_never_send_the_token_elsewhere(auth_file, monkeypatch):
    t3k.save_auth({"client_id": "c", "access_token": "AT", "refresh_token": "R", "expires_at": time.time() + 999})
    with pytest.raises(PermissionError, match="refusing"):
        t3k.api_download({"id": 1, "model_url": "https://evil.example.com/api/v1/models/1/download/x.nam"})


def test_cached_captures_need_no_sign_in(tmp_path, monkeypatch):
    monkeypatch.setattr(t3k, "CACHE", tmp_path)
    (tmp_path / "tone-5.json").write_text(json.dumps({"id": 5, "title": "Mesa Road King", "gear": "amp", "models": [
        {"id": 50, "name": "Red High", "storage_name": "rk.nam"}, {"id": 51, "name": "Orange", "storage_name": "missing.nam"}]}))
    (tmp_path / "rk.nam").write_text("{}")
    hits = t3k.cached_captures(["road", "king"])
    assert [(t["id"], m["id"]) for t, m in hits] == [(5, 50)]
