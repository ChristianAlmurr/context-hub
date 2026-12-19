"""Is there a newer Context Hub than the one running? Asked of the clone the hub runs from, never of anything else.

At most once a day, at start and when the person asks, a background thread asks the clone's own `origin` for its default
branch with `git ls-remote` and, only when that differs from HEAD, fetches that one branch to count the new commits and
read their subjects. Nothing about the person or their projects is sent: git asks the remote for refs and objects, and
that is all. The answer is kept in the hub's state folder (update.json) and read by the page; a request never waits for
git. The other half is whether the hub itself is behind its own clone: a `git pull` brings new files, but the server goes
on with the code it started with, so status() says `restart` until it is. Nothing is installed by itself: the person presses Update, or runs update.sh, which refuse an unsafe clone.

Off, and quiet, when the config says "updates": false, when the hub doesn't run from a git clone, when the clone has no
origin, or when the remote can't be reached. A clone with local changes, or with commits of its own that the remote
lacks, is told to update by hand. One on another branch or a detached HEAD, with nothing of its own, can be updated
with one press: update.sh moves it to the default branch and leaves the branch it was on as it was. Unless the clone's
own default branch has commits the remote lacks: that is by hand too.
"""
import json, os, re, shlex, subprocess, threading, time
from pathlib import Path

from hub_base import APP, ENV, SETTINGS, STATE, Refused

ROOT = APP.parent          # the clone: hub/ and agent-memory-kit/ sit in it
FILE = STATE / "update.json"
LOG = STATE / "update.log"
EVERY = 24 * 3600          # seconds between two checks the hub starts by itself
TIMEOUT = 20               # seconds for one git call that talks to the remote
SHOWN = 20                 # commit subjects kept for the notice
RUNNING = STATE / "running.json"  # the commit this server started from, for update.sh
_lock = threading.Lock()
_busy = False
_boot = None  # that commit's version(), kept by started()
_run_now = None  # the last press of Update in this server's life: {"state": running, done or failed, "said": its last words}


def enabled() -> bool:
    return SETTINGS.get("updates", True) is not False


def git(*args, timeout=10):
    """git in the clone, with nothing from the caller's environment that could point it elsewhere, and no prompt: a
    remote that wants a password fails at once rather than waiting for one."""
    env = {k: v for k, v in ENV.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/usr/bin/false", SSH_ASKPASS="/usr/bin/false",
               GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=10")
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], env=env, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, 124, "", "timed out")


def out(*args, timeout=10) -> str:
    done = git(*args, timeout=timeout)
    return done.stdout.strip() if done.returncode == 0 else ""


def version():
    """The commit this hub runs from and its date, or None outside a git clone."""
    if not (ROOT / ".git").exists():
        return None
    line = out("log", "-1", "--format=%h%x09%cs")
    return dict(zip(("commit", "date"), line.split("\t"))) if "\t" in line else None


def started():
    """Called once, as the server starts: from here on a clone that moves leaves this server behind."""
    global _boot
    _boot = {**(version() or {}), "head": out("rev-parse", "HEAD")}
    spare = RUNNING.with_suffix(".tmp")
    spare.write_text(json.dumps({"commit": _boot["head"], "clone": str(ROOT)}))
    os.replace(spare, RUNNING)


def behind_itself(head: str) -> bool:
    """The clone moved since this server started, and the hub's own code with it (a change to the docs needs no restart)."""
    return bool(_boot and _boot["head"] and head and head != _boot["head"] and out("diff", "--name-only", _boot["head"], head, "--", "hub/*.py", "hub/ui"))


def git_dir() -> Path:
    """Where this clone keeps its notes: .git itself, or for a worktree (where .git is a file) the folder git names."""
    found = out("rev-parse", "--absolute-git-dir")
    return Path(found) if found else ROOT / ".git"


def kit_left() -> str:
    """What update.sh could not finish in the repos, in its words; or that a pull by hand brought a newer kit than they
    have. "" when all is well, or when no update.sh that keeps these notes has run."""
    try:
        return ". ".join(line.strip().rstrip(".") for line in (git_dir() / "context-hub-kit-left").read_text().splitlines() if line.strip())[:1000]
    except OSError:
        pass
    try:
        was = (git_dir() / "context-hub-kit").read_text().strip()
    except OSError:
        return ""
    return "The files here are newer than the copies in your projects." if re.match(r"^[0-9a-f]{40,64}$", was) and out("diff", "--name-only", was, "HEAD", "--", "agent-memory-kit") else ""


def first_line(text: str) -> str:
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")[:300]


def default_branch() -> str:
    named = out("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if named.startswith("origin/"):
        return named[len("origin/"):]
    listed = out("ls-remote", "--symref", "origin", "HEAD", timeout=TIMEOUT)
    match = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", listed, re.M)
    return match[1] if match else "main"


def commits_page(url: str, branch: str):
    """The remote's page of commits, for a GitHub remote; None for any other."""
    match = re.match(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{match[1]}/{match[2]}/commits/{branch}" if match else None


def look() -> dict:
    """One check, start to end. Every outcome is a record with a `state`; only `available` shows a notice that can be acted on."""
    now = time.time()
    if not enabled():
        return {"state": "off", "at": now}
    if not (ROOT / ".git").exists():
        return {"state": "not a clone", "at": now}
    url = out("remote", "get-url", "origin")
    if not url:
        return {"state": "no origin", "at": now}
    branch = default_branch()
    head = out("rev-parse", "HEAD")
    listed = git("ls-remote", "origin", f"refs/heads/{branch}", timeout=TIMEOUT)
    remote = listed.stdout.split()[0] if listed.returncode == 0 and listed.stdout.split() else ""
    if not remote:
        return {"state": "offline", "at": now, "branch": branch, "why": f"git said: {first_line(listed.stderr) or 'nothing'}"}
    base = {"at": now, "remote": remote, "branch": branch, "link": commits_page(url, branch), "head": head}
    if remote == head:
        return {**base, "state": "current"}
    fetched = git("fetch", "--quiet", "--no-tags", "origin", branch, timeout=TIMEOUT * 3)
    if fetched.returncode != 0:
        return {**base, "state": "offline", "why": f"git said: {first_line(fetched.stderr) or 'nothing'}"}
    if git("merge-base", "--is-ancestor", remote, "HEAD").returncode == 0:
        return {**base, "state": "current"}  # this copy is ahead of the remote: nothing to take
    at, script = shlex.quote(str(ROOT)), shlex.quote(str(ROOT / "update.sh"))
    current = out("symbolic-ref", "--short", "-q", "HEAD")
    # Each "by hand" says, in one sentence, what is in the way and what to do: "…, so update it by hand: <steps>."
    where = f"This copy is on {current}, not {branch}" if current and current != branch else "This copy isn't on a branch" if not current else ""
    count = int(out("rev-list", "--count", f"HEAD..{remote}") or 0)
    rows = out("log", f"-{SHOWN}", "--format=%h%x09%cs%x09%s", f"HEAD..{remote}").splitlines()
    record = {**base, "state": "available", "behind": count, "newest": out("log", "-1", "--format=%cs", remote),
              "commits": [dict(zip(("commit", "date", "subject"), row.split("\t", 2))) for row in rows if row.count("\t") >= 2]}

    def own(tip):  # "a commit of its own (abc A subject)" or "2 commits of its own (…; …)"
        n, listed = int(out("rev-list", "--count", f"{remote}..{tip}") or 0), "; ".join(out("log", "-3", "--format=%h %s", f"{remote}..{tip}").splitlines())
        return (f"a commit" if n == 1 else f"{n} commits"), listed, ("it" if n == 1 else "them")

    if git("merge-base", "--is-ancestor", "HEAD", remote).returncode != 0:
        what, listed, it = own("HEAD")
        if where and current:  # its own branch, with work on it: that is left alone, and the person moves to the default branch
            return {**record, "state": "by hand", "why": f"{where}, and it has {what} of its own ({listed}), so update it by hand: switch to {branch}, then update. {current} stays as it is.",
                    "fix": f"git -C {at} checkout {branch} && sh {script}"}
        if where:  # a detached HEAD with work on it: a branch keeps that work first, or the switch would leave it on none
            keep = f"keep-{out('rev-parse', '--short', 'HEAD')}"
            return {**record, "state": "by hand", "why": f"{where}, and it has {what} of its own ({listed}), so update it by hand: keep {it} on a branch ({keep}), switch to {branch}, then update.",
                    "fix": f"git -C {at} branch {keep} HEAD && git -C {at} checkout {branch} && sh {script}"}
        return {**record, "state": "by hand", "why": f"This copy has {what} of its own that the repository doesn't have ({listed}), so update it by hand: put {it} on top of the new version, then update.",
                "fix": f"git -C {at} pull --rebase origin {branch} && sh {script}"}
    if git("diff", "--quiet", "HEAD").returncode != 0:
        files = out("diff", "--name-only", "HEAD").splitlines()
        return {**record, "state": "by hand", "why": f"This copy has changes that aren't committed, in {', '.join(files[:3])}{f' and {len(files) - 3} more' if len(files) > 3 else ''}, so update it by hand: stash them (git stash keeps them), then update.",
                "fix": f"git -C {at} stash && sh {script}"}
    if where:
        # Off the default branch, with nothing of its own: one press moves it there (update.sh), and the branch it was on
        # stays as it is. Unless the copy's own default branch has commits the repository lacks: that one is the person's.
        local = out("rev-parse", "--verify", "-q", f"refs/heads/{branch}")
        if local and git("merge-base", "--is-ancestor", local, remote).returncode != 0:
            what, listed, it = own(local)
            return {**record, "state": "by hand", "why": f"{where}, and its own {branch} has {what} the repository doesn't have ({listed}), so update it by hand: switch to {branch}, put {it} on top of the new version, then update.",
                    "fix": f"git -C {at} checkout {branch} && git -C {at} pull --rebase origin {branch} && sh {script}"}
        elsewhere = checked_out_elsewhere(branch)
        if elsewhere:  # git won't check out a branch another worktree has: that one is moved where it is
            return {**record, "state": "by hand", "why": f"{where}, and {branch} is checked out in another worktree ({elsewhere}), so update it by hand: update that copy instead, or switch this one to {branch} yourself.",
                    "fix": f"git -C {shlex.quote(elsewhere)} pull --ff-only origin {branch}"}
        record["move"] = {"from": current, "to": branch, "made": not local, "at": out("rev-parse", "--short", "HEAD")}
    return record


def checked_out_elsewhere(branch: str) -> str:
    """The folder of another worktree of this clone that has `branch` checked out, or ""."""
    here, path = os.path.realpath(ROOT), ""
    for line in out("worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line == f"branch refs/heads/{branch}" and path and os.path.realpath(path) != here:
            return path
    return ""


def _run():
    global _busy
    try:
        record = look()
    except Exception as error:  # a check must never take the hub down; say it once in the log
        print(f"error: update check: {type(error).__name__}: {error}", flush=True)
        record = {"state": "offline", "at": time.time()}
    spare = FILE.with_suffix(".tmp")
    spare.write_text(json.dumps(record))
    os.replace(spare, FILE)
    with _lock:
        _busy = False


def check(force=False) -> bool:
    """Start a check in the background unless one runs, or (unless forced) one ran in the last day. True when started."""
    global _busy
    with _lock:
        if _busy or (not force and time.time() - (last().get("at") or 0) < EVERY):
            return False
        _busy = True
    threading.Thread(target=_run, daemon=True).start()
    return True


def last() -> dict:
    try:
        found = json.loads(FILE.read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def status() -> dict:
    """What the page shows: the last check, whether one runs now, and the version this hub runs. Starts a daily check if due."""
    record = last() if enabled() else {"state": "off"}
    head = out("rev-parse", "HEAD") if (ROOT / ".git").exists() else ""
    if record.get("head") and head and record["head"] != head:
        check(force=True)  # the clone moved (update.sh ran): what was found before no longer holds
        record = {"state": "current", "at": record.get("at")}
    else:
        check()
    old = behind_itself(head)
    if old and (record.get("state") != "available" or record.get("why")):  # an update that can be taken restarts the hub too
        record = {"state": "restart", "at": record.get("at"), "branch": record.get("branch"), "remote": head, "now": version()}
    elif record.get("state") in ("current", "offline", "off") and enabled():
        left = kit_left()
        if left:
            record = {"state": "kit", "at": record.get("at"), "branch": record.get("branch"), "remote": head, "why": left}
    return {**record, "checking": _busy, "run": _run_now, "version": {key: _boot[key] for key in ("commit", "date")} if old else version()}


def check_now() -> dict:
    if not enabled():
        raise Refused('Update checks are off in this hub\'s config ("updates": false).')
    check(force=True)
    return {"checking": True}


def apply() -> dict:
    """Run update.sh from the clone, detached, so it survives the hub's own restart. It takes nothing from the request.
    When the files are here already, and only this server or the kit in the repos is old, it runs the steps after the
    fetch alone."""
    global _run_now
    record = status()
    finish = record["state"] in ("restart", "kit")
    if not finish and (record.get("state") != "available" or record.get("why")):
        raise Refused(record.get("why") or "There is no update to apply.")
    script = ROOT / "update.sh"
    if not script.is_file():
        raise Refused("This copy has no update.sh. Update it by hand with git.")
    with _lock:
        if _run_now and _run_now["state"] == "running":
            raise Refused("An update is running already.")
        _run_now = {"state": "running", "said": ""}
    try:
        with open(LOG, "w") as log:
            proc = subprocess.Popen(["/bin/sh", str(script), "--finish" if finish else "--from-hub"], cwd=str(ROOT), env={k: v for k, v in ENV.items() if not k.startswith("GIT_")},
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as error:
        _run_now = {"state": "failed", "said": f"update.sh didn't start: {error}"}
        raise Refused(_run_now["said"])
    threading.Thread(target=_watch, args=(proc,), daemon=True).start()
    return {"started": True, "log": str(LOG).replace(str(Path.home()), "~", 1)}


def _watch(proc):
    """How it ended, for the page. An update that restarts this hub ends this thread with it: the new server has no run to tell of."""
    global _run_now
    code = proc.wait()
    lines = [line.strip() for line in LOG.read_text(errors="replace").splitlines() if line.strip()]
    stopped = [line for line in lines if line.startswith("update.sh: ")]
    said = (stopped or lines or ["It said nothing."])[-1]
    _run_now = {"state": "failed" if code else "done", "said": said.replace("update.sh: ", "", 1)[:600]}
