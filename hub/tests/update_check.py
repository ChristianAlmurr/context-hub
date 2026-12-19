#!/usr/bin/env python3
"""Offline checks of the update check (hub_update.py) and update.sh. No server, no Claude session, no network.

Everything happens in a temporary folder that is HOME for every command run here: a bare repository stands in for the
project's origin, a clone of it is the install, and a store in the temporary HOME has one repo attached. The hub's
check runs in a child process with all six HUB_* variables pointing into that folder, so nothing of a real hub is read.
Run: /usr/bin/python3 tests/update_check.py
"""
import json, os, plistlib, shutil, subprocess, sys, tempfile
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[2]
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    fails += 0 if ok else 1


place = Path(tempfile.mkdtemp(prefix="update-check."))
HOME = place / "home"
HOME.mkdir()
ENV = {"HOME": str(HOME), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "AGENT_KIT_NO_SCHEDULE": "1", "LANG": "en_US.UTF-8",
       "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}


def sh(*cmd, cwd=None, extra=None):
    return subprocess.run(list(map(str, cmd)), cwd=cwd, env={**ENV, **(extra or {})}, capture_output=True, text=True, timeout=300)


def git(where, *args):
    done = sh("git", "-C", where, *args)
    assert done.returncode == 0, f"git {' '.join(map(str, args))}: {done.stderr}"
    return done.stdout.strip()


def look(install, updates=True, then="d = u.look()"):
    """What the hub's check finds for this install, run as a second instance of the hub would run it. `then` sets d."""
    config = place / "config.json"
    config.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:1", **({} if updates else {"updates": False})}))
    instance = {"HUB_PORT": "1", "HUB_STATE": str(place / "state"), "HUB_TMUX": "update-check", "HUB_CONFIG": str(config),
                "HUB_KIT": str(install / "agent-memory-kit"), "HUB_JOBS": str(place / "jobs")}
    code = f"import json, sys; sys.path.insert(0, sys.argv[1]); import hub_update as u\n{then}\nprint(json.dumps(d))"
    done = sh("/usr/bin/python3", "-c", code, install / "hub", extra=instance)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def update(install):
    return sh("/bin/sh", install / "update.sh", cwd=install)


try:
    # origin: a bare repository holding the release as it is now
    source, origin, install = place / "source", place / "origin.git", place / "install"
    shutil.copytree(RELEASE, source, ignore=shutil.ignore_patterns(".git", "__pycache__", "memory"))  # memory: the link to a private store, never part of a release
    git(source, "init", "-q", "-b", "main"); git(source, "add", "-A"); git(source, "commit", "-qm", "release")
    sh("git", "clone", "-q", "--bare", source, origin)
    sh("git", "clone", "-q", origin, install)

    # a store with one repo, attached by the install's own kit
    repo = HOME / "projects" / "app"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main"); (repo / "README.md").write_text("app\n"); git(repo, "add", "-A"); git(repo, "commit", "-qm", "init")
    done = sh("sh", install / "agent-memory-kit/install-store.sh", "app", repo)
    check("a store is attached by the install's kit", done.returncode == 0, done.stderr)
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "the kit")

    found = look(install)
    check("a fresh clone is current", found["state"] == "current", found)

    # the author pushes two commits, one of them to the kit
    git(source, "remote", "add", "origin", origin)
    (source / "agent-memory-kit/scripts/needs.py").write_text((source / "agent-memory-kit/scripts/needs.py").read_text() + "\n# a change to the kit\n")
    git(source, "commit", "-qam", "Kit: a small change"); (source / "README.md").write_text((source / "README.md").read_text() + "\nMore.\n")
    git(source, "commit", "-qam", "README: one more line"); git(source, "push", "-q", "origin", "main")
    found = look(install)
    check("two new commits upstream: available, 2 changes, both subjects, newest first, nothing to do by hand",
          found["state"] == "available" and found["behind"] == 2 and [c["subject"] for c in found["commits"]] == ["README: one more line", "Kit: a small change"] and not found.get("why"), found)
    check("the check itself changes nothing in the clone", git(install, "rev-parse", "HEAD") != git(source, "rev-parse", "HEAD") and not git(install, "status", "--porcelain"))
    check("with \"updates\": false nothing is asked", look(install, updates=False)["state"] == "off")

    # a dirty clone: by hand, with the command, and update.sh refuses with nothing changed
    head = git(install, "rev-parse", "HEAD")
    (install / "README.md").write_text("local edit\n")
    found, ran = look(install), update(install)
    check("a clone with uncommitted changes is told to update by hand, with the command", found["state"] == "by hand" and "aren't committed" in found.get("why", "") and "stash" in found.get("fix", "") and found.get("behind") == 2, found)
    check("update.sh refuses a dirty clone and changes nothing", ran.returncode == 1 and "uncommitted changes" in ran.stderr and git(install, "rev-parse", "HEAD") == head, ran.stderr)
    git(install, "checkout", "-q", "--", "README.md")

    # Off the default branch. Each case in a clone of its own, at the release, two commits behind origin's main.
    base = head
    def clone_at(name, branch="sync", keep_main=True):
        """A clone on `branch` at the release (None: a detached HEAD there), with its own main kept (at the release) or deleted."""
        where = place / name
        sh("git", "clone", "-q", origin, where)
        git(where, "checkout", "-q", "--detach", base) if branch is None else git(where, "checkout", "-q", "-b", branch, base)
        if keep_main:
            git(where, "branch", "-q", "-f", "main", base)
        else:
            git(where, "branch", "-q", "-D", "main")
        return where
    def refs(where):
        return {line.split()[1]: line.split()[0] for line in git(where, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads").splitlines()}
    def on(where):
        return sh("git", "-C", where, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    tip = git(source, "rev-parse", "HEAD")

    one = clone_at("on-sync")
    found = look(one)
    check("on another clean branch that is behind: available, with no why, and the move named",
          found["state"] == "available" and not found.get("why") and found["behind"] == 2 and found.get("move", {}).get("from") == "sync" and found["move"]["to"] == "main" and found["move"]["made"] is False, found)
    ran = update(one)
    check("update.sh lands it on main, fast-forwarded to origin's, and says which branch it left",
          ran.returncode == 0 and on(one) == "main" and git(one, "rev-parse", "HEAD") == tip and "The branch sync is left as it was" in ran.stdout and "moved forward from" in ran.stdout, ran.stdout + ran.stderr)
    check("the old branch is kept where it was", refs(one).get("refs/heads/sync") == base)
    check("afterwards the check is current", look(one)["state"] == "current")

    two = clone_at("on-sync-no-main", keep_main=False)
    found = look(two)
    check("with no main of its own: available, and the move says main is new", found["state"] == "available" and not found.get("why") and found.get("move", {}).get("made") is True, found)
    ran = update(two)
    check("update.sh makes main at origin's and checks it out, following origin's main",
          ran.returncode == 0 and on(two) == "main" and git(two, "rev-parse", "HEAD") == tip and git(two, "config", "branch.main.remote") == "origin" and git(two, "config", "branch.main.merge") == "refs/heads/main" and "a new branch" in ran.stdout, ran.stdout + ran.stderr)
    check("and keeps sync", refs(two).get("refs/heads/sync") == base)

    three = clone_at("detached", branch=None)
    found = look(three)
    check("a detached HEAD that is behind: available, the move from no branch", found["state"] == "available" and not found.get("why") and "move" in found and found["move"]["from"] == "", found)
    ran = update(three)
    check("update.sh puts it on main, at origin's", ran.returncode == 0 and on(three) == "main" and git(three, "rev-parse", "HEAD") == tip and "detached HEAD" in ran.stdout, ran.stdout + ran.stderr)

    # by hand, off main: nothing moves, nothing at all
    four = clone_at("sync-dirty")
    (four / "README.md").write_text("local edit\n")
    was, found, ran = refs(four), look(four), update(four)
    check("on another branch with uncommitted changes: by hand, with the command", found["state"] == "by hand" and "aren't committed" in found["why"] and found.get("fix"), found)
    check("update.sh refuses it and moves nothing", ran.returncode == 1 and "uncommitted changes" in ran.stderr and refs(four) == was and on(four) == "sync" and (four / "README.md").read_text() == "local edit\n", ran.stderr)
    (place / "state").mkdir(exist_ok=True)
    pressed = look(four, then="u.started(); u.FILE.write_text(json.dumps(u.look()))\ntry:\n    u.apply(); d = {'started': True}\nexcept Exception as e:\n    d = {'refused': str(e)}")
    check("the hub's Update refuses it too, saying why, and nothing moved", "aren't committed" in pressed.get("refused", "") and refs(four) == was and on(four) == "sync", pressed)
    shutil.rmtree(place / "state", ignore_errors=True)

    five = clone_at("sync-own")
    (five / "MINE.md").write_text("mine\n"); git(five, "add", "MINE.md"); git(five, "commit", "-qm", "work of my own on sync")
    was, found, ran = refs(five), look(five), update(five)
    check("on another branch with commits of its own: by hand, told to switch, the commit named", found["state"] == "by hand" and "work of my own on sync" in found["why"] and "checkout main" in found.get("fix", ""), found)
    check("update.sh refuses it and moves nothing", ran.returncode == 1 and "commits of its own" in ran.stderr and "checkout main" in ran.stderr and refs(five) == was and on(five) == "sync", ran.stderr)

    six = clone_at("main-own")
    git(six, "checkout", "-q", "main"); (six / "MINE.md").write_text("mine\n"); git(six, "add", "MINE.md"); git(six, "commit", "-qm", "a commit on my main"); git(six, "checkout", "-q", "sync")
    was, found, ran = refs(six), look(six), update(six)
    check("on another branch while its own main has commits of its own: by hand, that commit named", found["state"] == "by hand" and "a commit on my main" in found["why"] and "pull --rebase" in found.get("fix", ""), found)
    check("update.sh refuses it and moves nothing", ran.returncode == 1 and "its own main has commits" in ran.stderr and refs(six) == was and on(six) == "sync", ran.stderr)

    seven = clone_at("sync-in-the-way")
    (source / "IN-THE-WAY.md").write_text("theirs\n"); git(source, "add", "IN-THE-WAY.md"); git(source, "commit", "-qm", "a new file"); git(source, "push", "-q", "origin", "main")
    (seven / "IN-THE-WAY.md").write_text("an untracked file of mine\n")
    was, ran = refs(seven), update(seven)
    check("a file of its own in the way of the switch: update.sh stops, says what git said, and nothing moved, main included",
          ran.returncode == 1 and "couldn't switch" in ran.stderr and "overwritten" in ran.stderr and refs(seven) == was and on(seven) == "sync" and (seven / "IN-THE-WAY.md").read_text() == "an untracked file of mine\n", (ran.stdout, ran.stderr))
    tip = git(source, "rev-parse", "HEAD")

    # a detached HEAD with a commit of its own: the fix keeps it on a branch before the switch, so nothing is stranded
    ten = clone_at("detached-own", branch=None)
    (ten / "MINE.md").write_text("mine\n"); git(ten, "add", "MINE.md"); git(ten, "commit", "-qm", "work on a detached HEAD")
    mine, short = git(ten, "rev-parse", "HEAD"), git(ten, "rev-parse", "--short", "HEAD")
    was, found, ran = refs(ten), look(ten), update(ten)
    check("a detached HEAD with commits of its own: by hand, and the fix keeps them on a branch first",
          found["state"] == "by hand" and f"branch keep-{short} HEAD && " in found.get("fix", "") and "stays as it is" not in found["why"] and f"keep-{short}" in found["why"], found)
    check("update.sh refuses it, names the same branch to keep them on, and moves nothing", ran.returncode == 1 and f"branch keep-{short} HEAD" in ran.stderr and refs(ten) == was and git(ten, "rev-parse", "HEAD") == mine, ran.stderr)
    followed = sh("/bin/sh", "-c", found["fix"])
    check("following the fix: the commit is on keep-<short>, and the clone is on main at origin's",
          followed.returncode == 0 and f"keep-{short}" in git(ten, "branch", "--contains", mine) and on(ten) == "main" and git(ten, "rev-parse", "HEAD") == tip, (followed.stdout[-300:], followed.stderr[-300:]))

    # main checked out in another worktree of the clone: git won't switch to it, so it's by hand, naming that worktree
    eleven = clone_at("sync-worktree")
    other = place / "eleven-main"
    git(eleven, "worktree", "add", "-q", other, "main")
    was, found, ran = refs(eleven), look(eleven), update(eleven)
    check("main checked out in another worktree: by hand, that worktree named, no Update", found["state"] == "by hand" and str(other) in found["why"] and "move" not in found, found)
    check("update.sh refuses it, naming that worktree, and moves nothing", ran.returncode == 1 and str(other) in ran.stderr and "another worktree" in ran.stderr and refs(eleven) == was and on(eleven) == "sync", ran.stderr)
    check("that worktree itself, on main, is simply behind: available", look(other)["state"] == "available")
    # a hub that runs from a worktree (.git is a file there, not a folder) updates like any clone
    ran = update(other)
    check("update.sh in a worktree moves it forward, though its .git is a file", (other / ".git").is_file() and ran.returncode == 0 and git(other, "rev-parse", "HEAD") == tip, ran.stdout[-300:] + ran.stderr[-300:])

    eight = clone_at("sync-offline")
    git(eight, "remote", "set-url", "origin", str(place / "nowhere.git"))
    was, found, ran = refs(eight), look(eight), update(eight)
    check("on another branch with the remote out of reach: offline, and update.sh moves nothing", found["state"] == "offline" and ran.returncode == 1 and "couldn't reach origin" in ran.stderr and refs(eight) == was and on(eight) == "sync", (found, ran.stderr))
    check("off: nothing is asked on another branch either", look(eight, updates=False)["state"] == "off")

    # the Update button on another branch: the hub runs update.sh, which moves it, and the page hears it was done
    nine = clone_at("button-on-sync", keep_main=False)
    (place / "state").mkdir(exist_ok=True)
    was = look(nine, then="import time; u.started(); u.FILE.write_text(json.dumps(u.look())); u.apply()\nfor _ in range(200):\n    d = u.status()\n    if (d.get('run') or {}).get('state') != 'running': break\n    time.sleep(.1)")
    check("Update from another branch is done, on main at origin's, sync kept", (was.get("run") or {}).get("state") == "done" and on(nine) == "main" and git(nine, "rev-parse", "HEAD") == tip and refs(nine).get("refs/heads/sync") == base, (was, on(nine)))
    shutil.rmtree(place / "state", ignore_errors=True)

    # offline: a remote that can't be reached is quiet, and update.sh says nothing changed
    url = git(install, "remote", "get-url", "origin")
    git(install, "remote", "set-url", "origin", str(place / "nowhere.git"))
    found, ran = look(install), update(install)
    check("an unreachable remote is quiet (offline), and what git said is kept", found["state"] == "offline" and "nowhere" in found.get("why", ""), found)
    check("update.sh with no network changes nothing", ran.returncode == 1 and "couldn't reach origin" in ran.stderr and git(install, "rev-parse", "HEAD") == head, ran.stderr)
    git(install, "remote", "set-url", "origin", url)

    # the update itself
    ran = update(install)
    check("update.sh moves the clone forward to the remote", ran.returncode == 0 and git(install, "rev-parse", "HEAD") == git(source, "rev-parse", "HEAD"), ran.stdout + ran.stderr)
    check("it says what changed and copies the kit into the store's repo, which now has kit files to commit",
          "Kit: a small change" in ran.stdout and f"synced {repo}: its kit files changed" in ran.stdout and "# a change to the kit" in (repo / "scripts/needs.py").read_text(), ran.stdout)
    check("it commits nothing in the repo", git(repo, "log", "--oneline").count("\n") == 1)
    check("with no launchd job it says to restart the hub", "Restart the hub" in ran.stdout, ran.stdout)
    found, again = look(install), update(install)
    check("afterwards the check is current, and a second run says up to date", found["state"] == "current" and again.returncode == 0 and "up to date" in again.stdout, again.stdout)

    # moved by hand: `git pull` brings the files, and nothing else. The kit in the repos and the running hub stay old,
    # which looks exactly like an update that did nothing.
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "the kit again")
    (source / "agent-memory-kit/scripts/needs.py").write_text((source / "agent-memory-kit/scripts/needs.py").read_text() + "\n# a second change\n")
    (source / "hub/hub_diff.py").write_text((source / "hub/hub_diff.py").read_text() + "\n# a change to the hub\n")
    git(source, "commit", "-qam", "Kit and hub: a second change"); git(source, "push", "-q", "origin", "main")
    started = git(install, "rev-parse", "HEAD")
    (place / "state").mkdir(exist_ok=True)
    was = look(install, then=f"u.started(); import subprocess; subprocess.run(['git', '-C', {str(install)!r}, 'pull', '-q'], check=True); d = u.status()")
    check("a hub whose clone was pulled by hand says it still runs the older version", was["state"] == "restart" and was["version"]["commit"] == started[:len(was["version"]["commit"])], was)
    (HOME / ".local/state/agent-hub").mkdir(parents=True)
    (HOME / ".local/state/agent-hub/running.json").write_text(json.dumps({"commit": started, "clone": str(install)}))
    ran = update(install)
    check("update.sh after a pull by hand still brings the kit to the repos", ran.returncode == 0 and "# a second change" in (repo / "scripts/needs.py").read_text(), ran.stdout + ran.stderr)
    check("and says the running hub needs its restart", "Restart the hub" in ran.stdout, ran.stdout)
    (HOME / ".local/state/agent-hub/running.json").write_text(json.dumps({"commit": git(install, "rev-parse", "HEAD"), "clone": str(install)}))
    again = update(install)
    check("once that is done, it is up to date and does nothing", again.returncode == 0 and "up to date" in again.stdout and "Copying" not in again.stdout and "Restart" not in again.stdout, again.stdout)

    # two copies on one Mac: updating the one the hub doesn't run from changes nothing you can see
    jobs = HOME / "Library/LaunchAgents"; jobs.mkdir(parents=True)
    (jobs / "ai.agent-hub.plist").write_bytes(plistlib.dumps({"Label": "ai.agent-hub", "ProgramArguments": ["/usr/bin/python3", str(place / "elsewhere/hub/server.py")]}))
    (place / "elsewhere").mkdir()
    ran = update(install)
    (place / "elsewhere").rmdir()
    check("in a copy the hub doesn't run from, update.sh names the one it does, and restarts nothing", str(place / "elsewhere") in ran.stdout and "Restarted" not in ran.stdout, ran.stdout)
    (jobs / "ai.agent-hub.plist").write_bytes(plistlib.dumps({"Label": "ai.agent-hub", "ProgramArguments": ["/usr/bin/python3", "-u", str(install / "hub/server.py")]}))
    (HOME / ".local/state/agent-hub/running.json").write_text(json.dumps({"commit": git(install, "rev-parse", "HEAD")}))
    typed = install.parent / "INSTALL"  # the same folder where letter case doesn't count, as on a Mac
    ran = update(typed if typed.is_dir() else install)
    check("the hub's own copy is known as that, whatever letter case it was typed in or options its job has", "another copy" not in ran.stdout + ran.stderr and "up to date" in ran.stdout, ran.stdout + ran.stderr)
    (jobs / "ai.agent-hub.plist").write_bytes(plistlib.dumps({"Label": "ai.agent-hub", "ProgramArguments": ["/usr/bin/python3", str(place / "elsewhere/hub/server.py")]}))
    ran = update(install)
    check("a job that points to a folder that is gone is told to install again", "install.sh" in ran.stdout, ran.stdout)
    (place / "elsewhere").mkdir()
    (install / "README.md").write_text("local edit\n")
    ran = update(install)
    check("also when it refuses, where it names the files in the way", ran.returncode == 1 and str(place / "elsewhere") in ran.stderr and "README.md" in ran.stderr, ran.stderr)
    git(install, "checkout", "-q", "--", "README.md"); shutil.rmtree(HOME / "Library")

    # the Update button: what update.sh said comes back to the page, above all when it stopped
    (source / "MORE.md").write_text("more\n"); git(source, "add", "-A"); git(source, "commit", "-qm", "more"); git(source, "push", "-q", "origin", "main")
    press = "import time; u.FILE.write_text(json.dumps(u.look())); u.apply()\nfor _ in range(200):\n    d = u.status()\n    if (d.get('run') or {}).get('state') != 'running': break\n    time.sleep(.1)"
    (install / "update.sh").rename(place / "kept.sh"); (install / "update.sh").write_text("echo 'update.sh: it broke' >&2; exit 1\n")
    git(install, "update-index", "--assume-unchanged", "update.sh")
    was = look(install, then=press)
    check("an update that stops says why on the page, not \"Updating\" for ever", (was.get("run") or {}).get("state") == "failed" and "it broke" in was["run"]["said"], was)
    shutil.move(place / "kept.sh", install / "update.sh"); git(install, "update-index", "--no-assume-unchanged", "update.sh")
    was = look(install, then="u.started()\n" + press)
    check("one that works is done, and the clone has moved", (was.get("run") or {}).get("state") == "done" and git(install, "rev-parse", "HEAD") == git(source, "rev-parse", "HEAD"), was)

    # a project the kit couldn't reach: the page says so, and the next run finishes it
    (source / "agent-memory-kit/scripts/needs.py").write_text((source / "agent-memory-kit/scripts/needs.py").read_text() + "\n# a third change\n")
    git(source, "commit", "-qam", "Kit: a third change"); git(source, "push", "-q", "origin", "main")
    repo.rename(repo.parent / "away")
    ran = update(install)
    was = look(install, then="u.started(); u.FILE.write_text(json.dumps(u.look())); d = u.status()")
    check("a project whose folder is gone is named on the page: the update isn't finished", was["state"] == "kit" and "app was not synced" in was["why"], (was, ran.stdout))
    (repo.parent / "away").rename(repo)
    was = update(install)
    check("and the next run finishes it", "# a third change" in (repo / "scripts/needs.py").read_text() and look(install, then="u.started(); u.FILE.write_text(json.dumps(u.look())); d = u.status()")["state"] == "current", was.stdout)

    # diverged: a local commit and a new remote commit
    (install / "LOCAL.md").write_text("mine\n"); git(install, "add", "LOCAL.md"); git(install, "commit", "-qm", "a local commit")
    (source / "NEW.md").write_text("theirs\n"); git(source, "add", "NEW.md"); git(source, "commit", "-qm", "upstream"); git(source, "push", "-q", "origin", "main")
    mine = git(install, "rev-parse", "HEAD")
    found, ran = look(install), update(install)
    check("a clone with commits of its own is told to update by hand, rebasing them on the new version", found["state"] == "by hand" and "pull --rebase" in found.get("fix", "") and "stays as it is" not in found["why"], found)
    check("update.sh refuses diverged history and changes nothing", ran.returncode == 1 and "commits of its own" in ran.stderr and git(install, "rev-parse", "HEAD") == mine, ran.stderr)

    # no origin, not a clone
    git(install, "remote", "remove", "origin")
    check("a clone with no origin is quiet", look(install)["state"] == "no origin")
    shutil.rmtree(install / ".git")
    check("a copy that isn't a git clone is quiet", look(install)["state"] == "not a clone")
finally:
    subprocess.run(["chflags", "-R", "nouchg", str(place)], capture_output=True)
    shutil.rmtree(place, ignore_errors=True)
print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
