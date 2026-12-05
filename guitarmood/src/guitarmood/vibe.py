"""Vibe: make new presets, album presets or whole banks from a prompt, with Claude Opus doing the
work the way every preset in this repo was made (research the record's rig, pick captures,
write the JSON, level and score it with rigsim, place it on the board, test, open a PR).

A job is a folder in ~/.cache/guitarmood/vibe/<id>/ (job.json, events.jsonl, stderr.log,
result.json) and a git worktree on branch vibe/<id> off origin/main. The agent is `claude -p`
(Claude Code, headless, model opus) started detached (its own session), so it keeps going if
GuitarMood closes; GuitarMood follows its stream-json events from the file and shows them. The
agent's tools are an allowlist: file edits in its worktree, web research, `uv run` of the repo's
tools, git and `gh pr create`. It may never build or touch the live rig (AGENTS.md "Shared
hardware"); installing is the owner's button: merge the PR, update the launcher checkout,
restart GuitarMood, which rebuilds the presets and the session (engine.build_presets).
"""

import json
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

from .board import REPO

ROOT = Path(os.environ.get("GUITARMOOD_VIBE_DIR") or Path.home() / ".cache/guitarmood/vibe")
MODEL = os.environ.get("GUITARMOOD_VIBE_MODEL", "opus")
KINDS = {
    "song": "one new song preset (one switch)",
    "album": "one preset for a whole album, rhythm at load, its lead as the LEAD pedal and its solo delay as DELAY (like Dream Theater's, D41)",
    "bank": "a whole new bank: up to five song or album presets that belong together, a bank name and tagline",
}
ALLOWED = ["Read", "Edit", "Write", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite",
           "Bash(uv run:*)", "Bash(nice:*)", "Bash(git:*)", "Bash(gh pr create:*)", "Bash(gh pr view:*)",
           "Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)", "Bash(grep:*)",
           "Bash(find:*)", "Bash(mkdir:*)", "Bash(cp:*)", "Bash(mv:*)", "Bash(diff:*)", "Bash(python3:*)", "Bash(jq:*)"]
DENIED = ["Bash(uv run tone3000.py build:*)", "Bash(nice -n 19 uv run tone3000.py build:*)", "Bash(uv run qtractor_rig.py:*)",
          "Bash(nice -n 19 uv run qtractor_rig.py:*)", "Bash(git push --force:*)", "Bash(git push -f:*)",
          "Bash(gh pr merge:*)", "Bash(rm -rf:*)", "Bash(aseqsend:*)", "Bash(pw-play:*)", "Bash(pw-record:*)",
          "Bash(pkill:*)", "Bash(kill:*)", "Bash(systemctl:*)"]

SYSTEM = """You are GuitarMood's preset builder, working in a worktree of the owner's guitar-rig repo.
The owner asked for {kind_text}. Their words: "{prompt}"

Do it the way this repo builds every preset. Read AGENTS.md, rigs/README.md and the newest lab notebook
entries in experiments/README.md (D32, D35, D38, D41 show the method) before you start.

1. Research the record: the guitarist's guitar, pickups, amp (channel/settings), cab, mics, pedals,
   delay/reverb, tuning, tempo. Cite every source URL in the preset's `sources`. Say what is
   documented, reported or inferred (the `record` field's `sure` values). Don't invent settings.
2. Captures: `uv run tone3000.py cached <words>` lists the captures already downloaded (usable now);
   `uv run tone3000.py search <words>` and `uv run tone3000.py models <tone_id>` browse the catalog.
   New downloads only work if `uv run tone3000.py auth` says signed in; if a download fails (403 /
   PermissionError), use the best cached capture instead and say so in the notes.
3. Write rigs/NN-<slug>.json: the next PCs after the last rigs/*.json file, no gaps (the generated
   Maiden Harmony moves to after the last file; `test_pcs_run_without_gaps` checks). Fill `reference`,
   `rig`, `sources`, `notes`, `voicing` (the record's pickup, rigs/README.md "Voicing"), `record`
   (last key) and the slots in the fixed order (boost, drive, amp, cab, echo, ambience). Add the
   preset(s) to rigs/albums/index.json (artist, album, year, type) so the cover shows.
   For an album preset: rhythm at load, LEAD = CC 26 (slot 1 + slot 5 / R3) and DELAY = CC 30 (slot 6 /
   R4), exactly as rigs/34-images-and-words.json and rigs/36-train-of-thought.json do.
4. Place it on the board in rig.py: a song or album goes on an empty SW1-SW5 of the bank that fits it
   best (or a new bank); a new bank takes the next free bank number (an FCB1010 has 0-9) with a
   BANK_NAMES title, its toggles row (BANK_TOGGLES, like the album banks' LEAD/DELAY row when it holds
   album presets) and a display name + tagline in guitarmood/src/guitarmood/bank_names.json keyed by
   that title. Never move or renumber existing banks or presets.
5. Measure, then claim: level with rigsim --exact (experiments/level_loop.py): gain presets -14 LUFS,
   cleans -15, LEAD about +2.5 to +3 dB; check the house wet ratio (experiments/verb_ratio.py) and the
   callback cost (experiments/callback_cost.py). Run every render at `nice -n 19` with at most 2 jobs.
   Add a short lab notebook entry (the next D number) with the numbers and what was not measured.
6. Check: `uv run tone3000.py check`, `uv run rig.py syx /tmp/vibe-check.syx`, `uv run tone3000.py docs`,
   `cd guitarmood && uv run pytest -q`. Fix what fails.
7. Commit on this branch (commit messages end with "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"),
   `git push -u origin HEAD`, and `gh pr create` (ready for review; the body ends with
   "🤖 Generated with [Claude Code](https://claude.com/claude-code)"). Do not merge: the owner installs it.
8. Last, write {result} as JSON: {{"pr_url": "...", "pr_number": N, "summary": "two sentences for the owner",
   "presets": [{{"name": "...", "pc": N, "bank": B, "switch": S, "lufs": X}}], "bank": B, "switch": S,
   "new_bank": true|false, "captures_cached_only": true|false, "not_measured": "..."}}.
   bank/switch = where the owner should land after installing.

Never commit audio (WAV/FLAC/MP3) or other large binaries: renders and auditions go to
~/Music/fcb-rig/audition/ (name them d<NN>-<what>.wav) and the notebook links them there; CSVs and
scripts are what goes in the repo. Take the next free D number by reading experiments/README.md on
origin/main right before you write the entry.

Hard rules: the owner's rig may be live. Never run `tone3000.py build`, `qtractor_rig.py`, anything that
writes ~/.config/TONE3000 or ~/Music/fcb-rig/rig.qtr, sends MIDI or opens audio devices. Never print
or log TONE3000 tokens. Leave nothing running. If the request can't be done well (no capture comes
close, no information exists), say so in the summary rather than shipping something bad.
"""


def slug(text, n=36):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:n].strip("-") or "vibe"


def _git(*args, cwd=REPO, check=True):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def main_repo():
    """The repository's main working tree (worktrees are added from it)."""
    common = _git("rev-parse", "--git-common-dir").stdout.strip()
    return (Path(REPO) / common).resolve().parent


def jobs():
    """Every job, newest first: their job.json plus live status."""
    out = []
    if ROOT.is_dir():
        for d in ROOT.iterdir():
            if (d / "job.json").is_file():
                try:
                    out.append(status(d.name))
                except (OSError, ValueError):
                    continue
    return sorted(out, key=lambda j: j.get("created", 0), reverse=True)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    try:  # a zombie of ours counts as finished
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return False


def status(job_id):
    d = ROOT / job_id
    job = json.loads((d / "job.json").read_text())
    final = None
    events = d / "events.jsonl"
    if events.exists():
        with events.open() as fh:
            for line in fh:
                if '"type":"result"' in line.replace(" ", ""):
                    try:
                        final = json.loads(line)
                    except ValueError:
                        pass
    result = None
    if (d / "result.json").exists():
        try:
            result = json.loads((d / "result.json").read_text())
        except ValueError:
            result = {"summary": "result.json is not valid JSON"}
    running = _alive(job.get("pid"))
    if running:
        state = "running"
    elif job.get("installed"):
        state = "installed"
    elif job.get("discarded"):
        state = "discarded"
    elif final and not final.get("is_error") and result and result.get("pr_url"):
        state = "done"
    elif job.get("cancelled"):
        state = "cancelled"
    else:
        state = "failed"
    return {**job, "state": state, "result": result,
            "cost": (final or {}).get("total_cost_usd"), "elapsed": (final or {}).get("duration_ms", (time.time() - job["created"]) * 1000) / 1000,
            "error": (final or {}).get("result", "")[:400] if state == "failed" and final else
                     (d / "stderr.log").read_text()[-400:] if state == "failed" and (d / "stderr.log").exists() else ""}


def start(prompt, kind="song"):
    """Start a job: a worktree off origin/main and a detached `claude -p`. -> its status."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if any(j["state"] == "running" for j in jobs()):
        raise RuntimeError("a vibe is already running: one at a time (the renders share the CPU with the rig)")
    if not shutil.which("claude"):
        raise RuntimeError("Claude Code (`claude`) is not installed or not on PATH")
    job_id = time.strftime("%Y%m%d-%H%M%S-") + slug(prompt, 28)
    d = ROOT / job_id
    d.mkdir(parents=True)
    repo = main_repo()
    _git("fetch", "-q", "origin", "main", cwd=repo)
    tree = repo / ".claude" / "worktrees" / f"vibe-{job_id}"
    branch = f"vibes/{job_id}"  # not vibe/: a local branch named "vibe" would block every vibe/* ref
    made = _git("worktree", "add", "-q", "-b", branch, str(tree), "origin/main", cwd=repo, check=False)
    if made.returncode:
        shutil.rmtree(d, ignore_errors=True)
        raise RuntimeError("git worktree add: " + (made.stderr or made.stdout).strip()[-300:])
    system = SYSTEM.format(kind_text=KINDS[kind], prompt=prompt.replace('"', "'"), result=d / "result.json")
    cmd = ["claude", "-p", f"Build this for the owner's rig: {prompt}", "--model", MODEL,
           "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits",
           "--append-system-prompt", system, "--add-dir", str(d),
           "--allowedTools", *ALLOWED, "--disallowedTools", *DENIED]
    with (d / "events.jsonl").open("w") as out, (d / "stderr.log").open("w") as err:
        proc = subprocess.Popen(cmd, cwd=tree, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                start_new_session=True)  # its own session: it outlives GuitarMood
    job = {"id": job_id, "prompt": prompt, "kind": kind, "created": time.time(), "pid": proc.pid,
           "worktree": str(tree), "branch": branch, "model": MODEL}
    (d / "job.json").write_text(json.dumps(job, indent=1))
    return status(job_id)


def _update(job_id, **fields):
    path = ROOT / job_id / "job.json"
    job = json.loads(path.read_text())
    job.update(fields)
    path.write_text(json.dumps(job, indent=1))


def cancel(job_id):
    job = json.loads((ROOT / job_id / "job.json").read_text())
    if _alive(job.get("pid")):
        try:
            os.killpg(job["pid"], signal.SIGTERM)
        except OSError:
            pass
    _update(job_id, cancelled=True)


def log(job_id, n=80):
    """The job's last n events as display lines: what Opus said and what it ran."""
    path = ROOT / job_id / "events.jsonl"
    lines = []
    if not path.exists():
        return lines
    with path.open() as fh:
        for raw in fh:
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            if ev.get("type") == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") == "text" and block.get("text", "").strip():
                        lines.append({"kind": "say", "text": " ".join(block["text"].split())[:300]})
                    elif block.get("type") == "tool_use":
                        lines.append({"kind": "tool", "text": tool_line(block.get("name", ""), block.get("input") or {})})
            elif ev.get("type") == "result":
                lines.append({"kind": "done" if not ev.get("is_error") else "error",
                              "text": f"finished in {ev.get('duration_ms', 0) / 60000:.1f} min"
                                      + (f", ${ev['total_cost_usd']:.2f}" if ev.get("total_cost_usd") else "")})
    return lines[-n:]


def tool_line(name, inp):
    if name == "Bash":
        return "$ " + " ".join(str(inp.get("command", "")).split())[:160]
    if name in ("WebSearch",):
        return "search: " + str(inp.get("query", ""))[:140]
    if name in ("WebFetch",):
        return "read: " + str(inp.get("url", ""))[:140]
    if name in ("Edit", "Write", "Read"):
        p = str(inp.get("file_path", ""))
        return f"{name.lower()}: " + (p.split("/worktrees/", 1)[-1].split("/", 1)[-1] if "/worktrees/" in p else p)[:140]
    return name + (": " + str(next(iter(inp.values()), ""))[:120] if inp else "")


def install_steps(job_id):
    """Merge the job's PR; the caller then updates the launcher checkout and restarts GuitarMood.
    -> (bank, switch) to land on."""
    st = status(job_id)
    res = st.get("result") or {}
    if st["state"] != "done" or not res.get("pr_number"):
        raise RuntimeError(f"nothing to install ({st['state']})")
    # squash: only the PR's final state lands on main (an agent's intermediate commits may hold
    # things it later removed, like renders)
    merge = subprocess.run(["gh", "pr", "merge", str(res["pr_number"]), "--squash", "--delete-branch"], cwd=REPO,
                           capture_output=True, text=True)
    if merge.returncode:
        raise RuntimeError("gh pr merge: " + (merge.stderr or merge.stdout).strip()[-300:])
    _update(job_id, installed=True)
    return res.get("bank"), res.get("switch")


def update_launcher():
    """Fast-forward the checkout GuitarMood runs from to origin/main (rig closed first)."""
    _git("fetch", "-q", "origin", "main")
    r = _git("pull", "--ff-only", "--autostash", "-q", "origin", "main", check=False)
    if r.returncode:
        raise RuntimeError("git pull --ff-only: " + (r.stderr or r.stdout).strip()[-300:])


def discard(job_id):
    """Close the PR (if any), delete the branch and the worktree."""
    st = status(job_id)
    if st["state"] == "running":
        cancel(job_id)
    res = st.get("result") or {}
    if res.get("pr_number"):
        subprocess.run(["gh", "pr", "close", str(res["pr_number"]), "--delete-branch"], cwd=REPO, capture_output=True)
    if st.get("worktree") and Path(st["worktree"]).exists():
        _git("worktree", "remove", "--force", st["worktree"], cwd=main_repo(), check=False)
    _git("branch", "-D", st["branch"], cwd=main_repo(), check=False)
    _update(job_id, discarded=True)
