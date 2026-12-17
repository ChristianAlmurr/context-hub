#!/usr/bin/env python3
"""Offline checks of Health's "Helpers in worktrees" row and of the worktree setting every hub session carries.

No server, no Claude session, no network, and no real store: the home folder is a temporary one, with two projects made by
the kit's own installer in it and a repo the config lists as no_vcs, and the six HUB_* variables describe a throwaway second
instance (set here, whatever the caller's are). git is a stand-in on the hub's PATH that writes down every call and then runs
the real one, so the check can say the row started none.

- A project whose settings the kit hasn't reached (the worktree keys taken out, as in a repo synced before them) fails the
  row, named, with the one command that puts it right; so does a worktree that exists with no memory/ link.
- After that command the row passes, in the exact words, and `server.py --check` prints it.
- A no_vcs repo that would fail is left out.
- Working the row out starts no git, and takes well under a second.
- The settings files the hub starts every session with carry worktree.symlinkDirectories ["memory"], and nothing that would
  override a repo's own baseRef.

Run from hub/: /usr/bin/python3 tests/worktree_health_check.py
"""
import io, json, os, shutil, subprocess, sys, tempfile, time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="hub-worktree-health-")))
HOME = ROOT / "home"
KIT = Path(__file__).resolve().parents[2] / "agent-memory-kit"
(HOME / ".local" / "bin").mkdir(parents=True)
(ROOT / "jobs").mkdir()
REAL_GIT = shutil.which("git") or "/usr/bin/git"
GIT_LOG = ROOT / "git-calls.log"
(HOME / ".local" / "bin" / "git").write_text(f'#!/bin/sh\necho "$PWD :: $*" >> {GIT_LOG}\nexec {REAL_GIT} "$@"\n')
(HOME / ".local" / "bin" / "git").chmod(0o755)
(ROOT / "config.json").write_text(json.dumps({"login": "t@t", "origin": "http://127.0.0.1:8620", "no_vcs": ["projects/partner"]}))
os.environ.update({"HOME": str(HOME), "HUB_PORT": "8620", "HUB_STATE": str(ROOT / "state"), "HUB_TMUX": "agent-hub-orch-p0-health",
                   "HUB_CONFIG": str(ROOT / "config.json"), "HUB_KIT": str(KIT), "HUB_JOBS": str(ROOT / "jobs"), "AGENT_KIT_NO_SCHEDULE": "1"})
for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "AGENT_MEMORY_DIR", "CLAUDE_CODE_SESSION_ID"):
    os.environ.pop(name, None)
(ROOT / "state").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    fails += 0 if ok else 1


def sh(*args, cwd=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, text=True, env={**os.environ, "PATH": f"{HOME}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"})


try:
    for key, value in (("user.name", "test"), ("user.email", "t@t"), ("init.defaultBranch", "main")):
        sh("git", "config", "--global", key, value)
    projects = HOME / "projects"
    for name in ("shop", "notes", "partner"):
        repo = projects / name
        repo.mkdir(parents=True)
        sh("git", "init", "-q", cwd=repo)
        (repo / "a.txt").write_text("one\n")
        sh("git", "add", "-A", cwd=repo)
        sh("git", "commit", "-qm", "base", cwd=repo)
        made = sh("sh", KIT / "install-store.sh", name, repo)
        check(f"the kit installs into {name}", made.returncode == 0, made.stdout + made.stderr)
    # shop: settings from before the worktree keys. partner: the same, but the config lists it as no_vcs.
    for name in ("shop", "partner"):
        path = projects / name / ".claude" / "settings.json"
        data = json.loads(path.read_text())
        data.pop("worktree")
        path.write_text(json.dumps(data, indent=2))
    # notes: a worktree that exists with no memory/ link, as Claude Code leaves one it made before the fix
    sh("git", "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "-b", "agent-x", projects / "notes" / ".claude" / "worktrees" / "agent-x", cwd=projects / "notes")
    check("the worktree made with hooks off has no memory/ link", not os.path.lexists(projects / "notes" / ".claude" / "worktrees" / "agent-x" / "memory"))

    import hub_base
    import hub_data
    import hub_settings
    check("this check runs as a second instance, on its own home folder", hub_base.STORES == HOME / "agent-memory" and hub_base.SECOND)
    check("the config's no_vcs repo is off limits to the hub", hub_base.off_limits(projects / "partner"))

    GIT_LOG.unlink(missing_ok=True)
    began = time.monotonic()
    row = hub_settings._worktree_row()
    took = time.monotonic() - began
    calls = GIT_LOG.read_text() if GIT_LOG.exists() else ""
    check("the row has the shape of its neighbours", set(row) == {"name", "ok", "text", "fix"} and row["name"] == "Helpers in worktrees", row)
    check("a project the kit hasn't reached fails the row, by name, and so does one with a worktree that has no link",
          row["ok"] is False and "shop" in row["text"] and "notes" in row["text"] and "can't reach memory" in row["text"]
          and "start from the remote's default branch" in row["text"], row)
    check("the fix is one command: the kit's sync of those projects", row["fix"] == f"sh {hub_base.pasteable(KIT / 'sync-kit.sh')} notes shop", row["fix"])
    check("the no_vcs repo is left out", "partner" not in row["text"] and "partner" not in row["fix"], row)
    check("working the row out starts no git", calls == "", calls)
    check(f"and takes well under a second ({took * 1000:.0f} ms)", took < 1.0, took)

    synced = sh("sh", KIT / "sync-kit.sh", "shop", "notes")
    check("the fix runs", synced.returncode == 0, synced.stdout + synced.stderr)
    row = hub_settings._worktree_row()
    check("after it the row passes, in its words", row == {"name": "Helpers in worktrees", "ok": True,
                                                            "text": "Helpers in their own worktree can reach memory and start from your commit", "fix": ""}, row)
    out = io.StringIO()
    with redirect_stdout(out):
        hub_settings.cli_check()
    check("server.py --check prints the row", "✓ Helpers in worktrees: Helpers in their own worktree can reach memory and start from your commit" in out.getvalue(), out.getvalue())
    check("Health lists it among the parts", any(part["name"] == "Helpers in worktrees" for part in hub_settings.health(fresh=True)["parts"]))

    # a repo that set its own baseRef: the row says so, and its fix is the repo's setting, since a sync keeps that choice
    path = projects / "shop" / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["worktree"]["baseRef"] = "fresh"
    path.write_text(json.dumps(data, indent=2))
    row = hub_settings._worktree_row()
    check("a repo whose own settings choose another baseRef fails the row, and the fix names its settings file",
          row["ok"] is False and "shop sets worktree.baseRef itself" in row["text"] and str(path.name) in row["fix"] and "baseRef" in row["fix"], row)

    # the settings every hub session starts with
    hub_data.prepare()
    for file in (hub_data.HOOKS, hub_data.HUB_SETTINGS):
        data = json.loads(file.read_text())
        check(f"{file.name} carries worktree.symlinkDirectories [\"memory\"] and no baseRef", data.get("worktree") == {"symlinkDirectories": ["memory"]}, data.get("worktree"))
finally:
    subprocess.run(["chflags", "-R", "nouchg", str(ROOT)], capture_output=True)  # the kit locks each throwaway store's ORG.md, as test-kit.sh unlocks its own
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
