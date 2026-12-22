#!/usr/bin/env python3
"""Skip permissions with a safety net: a PreToolUse hook on every project session the hub starts (hub_data.prepare).

It acts only while the session's permission mode is bypassPermissions (Claude Code says so in each event), and then
answers permissionDecision "ask" for the few things that can't be undone. Claude Code shows its own permission prompt
for that ask, also in Skip permissions (checked on 2.1.355), and the hub carries the prompt to the phone and the web
like any other: the person allows it once or doesn't. Everything else says nothing, so Skip permissions goes on
without asking. In any other mode it says nothing at all: those modes ask by their own rules.

What asks (read as the shell reads it, with hub_shell.py: quoting, variables, ~, cd, sh -c, eval, find -exec, xargs):

  - deleting outside the session's folder (rm, rmdir, unlink, find -delete or -exec rm), or the folder itself, what is
    in it as a whole (rm -rf ./*), the home folder or /. Temporary folders and caches that rebuild are not asked about
  - throwing away git work: a forced push, a push to the default branch, deleting a branch or tag on a remote,
    git reset --hard / checkout -- / restore while there are uncommitted changes, git clean -f with untracked files,
    git branch -D, gh repo delete
  - publishing what can't be pulled back: npm/pnpm/yarn/bun publish, twine upload, cargo publish, gem push,
    gh release create, gh pr merge, an App Store upload (xcrun altool), production deploys (vercel --prod,
    fly deploy, wrangler deploy)
  - databases: DROP, TRUNCATE, DELETE without WHERE through psql, mysql, sqlite3 or supabase; dropdb; supabase db reset
  - the Mac itself: sudo, diskutil erase and the like, security delete-*, writing or deleting in ~/.ssh, the shell's
    start files, LaunchAgents and LaunchDaemons, /etc, credential folders and Claude Code's own user settings (by Bash,
    or by Write and Edit)
  - sending messages or money through a connector (a tool named send_message, send_mail, reply, forward, buy_…,
    create_payment…)

Precision over recall: a command it can't read ahead of time (a word built at run time, a script file) does not ask,
or Skip permissions would ask all day. It never writes anything, and a crash says nothing (the session goes on).
"""
import json
import os
import re
import sys

MARK = "Can't be undone: "  # hub_status.dialog_in finds this in Claude Code's prompt, and the phone shows the rose card


def reason(line: str) -> str:
    return f"{MARK}{line}. Context Hub asks the person before this, even in Skip permissions."


# ── places ──

def _home() -> str:
    return os.path.normpath(os.path.expanduser("~"))


def _temps() -> list:
    out = ["/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/var/folders", "/private/var/folders"]
    t = os.environ.get("TMPDIR")
    if t:
        out.append(os.path.normpath(t))
    h = _home()
    out += [f"{h}/Library/Caches", f"{h}/Library/Developer/Xcode/DerivedData", f"{h}/.cache", f"{h}/.Trash"]
    return out


def mac_places() -> list:
    """Files and folders of the Mac itself: written or deleted, they change how it starts, signs in or runs."""
    h = _home()
    return [f"{h}/.ssh", f"{h}/.zshrc", f"{h}/.zprofile", f"{h}/.zshenv", f"{h}/.zlogin", f"{h}/.bashrc", f"{h}/.bash_profile",
            f"{h}/.profile", f"{h}/Library/LaunchAgents", f"{h}/Library/Keychains", f"{h}/.aws", f"{h}/.gnupg", f"{h}/.netrc",
            f"{h}/.config/gh", f"{h}/.kube", f"{h}/.docker/config.json", f"{h}/.claude/settings.json", f"{h}/.claude/settings.local.json",
            "/Library/LaunchAgents", "/Library/LaunchDaemons", "/etc", "/private/etc", "/System", "/usr/bin", "/usr/sbin", "/bin", "/sbin"]


def _norm(path: str, cwd: str) -> str:
    if path.startswith("~"):
        path = os.path.expanduser(path)
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))


def _spellings(path: str) -> list:
    out = [path]
    real = os.path.realpath(path)
    if real != path:
        out.append(real)
    return out


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def shown(path: str) -> str:
    h = _home()
    return "~" + path[len(h):] if _under(path, h) else path


def in_mac(path: str) -> bool:
    return any(_under(p, m) for p in _spellings(path) for m in mac_places() + [os.path.realpath(x) for x in mac_places()])


def delete_line(path: str, root: str) -> str:
    """Why deleting `path` (absolute; may end in a glob) can't be undone, or "" when it is the project's own or scratch."""
    glob = False
    folder = path
    if any(c in path for c in "*?["):  # rm -rf build/* deletes what is in build: judged as build, as a whole
        parts = path.split("/")
        at = next(i for i, part in enumerate(parts) if any(c in part for c in "*?["))
        folder = "/".join(parts[:at]) or "/"
        glob = at == len(parts) - 1 and parts[at] in ("*", ".*", "{*,.*}")  # everything in it, not *.tmp
        if not glob and at == len(parts) - 1:
            folder = path  # some of what is in it: judged by the folder it is in, below
    h, roots = _home(), [r for r in (_spellings(root) if root else [])]
    for p in _spellings(folder):
        tops = ["/", h, os.path.dirname(h)] + roots
        if p in tops or any(_under(r, p) for r in roots + [h]):
            what = "this project's folder" if p in roots else shown(p)
            return f"Delete everything in {what}" if glob else f"Delete {what}"
    if in_mac(folder):
        return f"Delete {shown(folder)}, a file of the Mac itself"
    for p in _spellings(folder):
        if any(_under(p, r) for r in roots) or any(_under(p, t) for t in _temps()):
            return ""
    return f"Delete {shown(path)}, outside this project"


# ── git ──

def _git_dir(cwd: str):
    d = cwd
    while True:
        g = os.path.join(d, ".git")
        if os.path.isdir(g):
            return g
        if os.path.isfile(g):
            try:
                text = open(g).read().strip()
            except OSError:
                return None
            if text.startswith("gitdir:"):
                return _norm(text[7:].strip(), d)
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def _branch(cwd: str) -> str:
    g = _git_dir(cwd)
    try:
        head = open(os.path.join(g, "HEAD")).read().strip() if g else ""
    except OSError:
        return ""
    return head[16:] if head.startswith("ref: refs/heads/") else ""


def _defaults(cwd: str, remote: str) -> set:
    """The remote's default branch as git last saw it; main and master when it never looked."""
    g = _git_dir(cwd)
    common = g
    if g and os.path.isfile(os.path.join(g, "commondir")):
        try:
            common = _norm(open(os.path.join(g, "commondir")).read().strip(), g)
        except OSError:
            pass
    try:
        text = open(os.path.join(common, "refs", "remotes", remote or "origin", "HEAD")).read().strip() if common else ""
    except OSError:
        text = ""
    prefix = f"ref: refs/remotes/{remote or 'origin'}/"
    return {text[len(prefix):]} if text.startswith(prefix) else {"main", "master"}


NO_VCS = []  # repos the hub never runs git in (the config's no_vcs, handed over on the hook's command line): not looked into


def _changes(cwd: str, untracked=False):
    """Lines of git status: what is uncommitted (or untracked). None when git couldn't say, or may not be asked."""
    import subprocess
    real = os.path.realpath(cwd)
    if any(_under(real, os.path.realpath(r)) for r in NO_VCS):
        return None
    try:
        out = subprocess.run(["git", "-C", cwd, "status", "--porcelain", "--untracked-files=" + ("normal" if untracked else "no")],
                             capture_output=True, text=True, timeout=4, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    lines = [line for line in out.stdout.splitlines() if line.strip()]
    return [line for line in lines if line.startswith("??")] if untracked else lines


GIT_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}


def git_line(args: list, cwd: str) -> str:
    i = 0
    while i < len(args) and args[i] is not None and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args) and args[i + 1] is not None:
            cwd = _norm(args[i + 1], cwd)
        i += 2 if args[i] in GIT_VALUE else 1
    if i >= len(args) or args[i] is None:
        return ""
    sub, rest = args[i], [a for a in args[i + 1:]]
    flags = [a for a in rest if a is not None and a.startswith("-")]
    plain = [a for a in rest if a is not None and not a.startswith("-")]
    if sub == "push":
        return push_line(rest, cwd)
    if sub == "reset" and "--hard" in flags:
        if _changes(cwd) != []:
            return "Throw away the uncommitted changes in this checkout (git reset --hard)"
        return ""
    if sub == "clean" and not ({"-n", "--dry-run"} & set(flags)) and any(f == "--force" or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", f) for f in flags):
        if any(re.fullmatch(r"-[a-zA-Z]*[xX][a-zA-Z]*", f) for f in flags) or _changes(cwd, untracked=True) != []:
            return "Delete the files git doesn't track in this checkout (git clean)"
        return ""
    if sub in ("checkout", "restore"):
        staged_only = sub == "restore" and ("--staged" in flags or "-S" in flags) and not ({"--worktree", "-W"} & set(flags))
        paths = rest[rest.index("--") + 1:] if "--" in rest else (plain if sub == "restore" or plain == ["."] else [])
        if paths and not staged_only and _changes(cwd) != []:
            return f"Throw away uncommitted changes (git {sub} {' '.join(p or '…' for p in paths)[:60]})"
        return ""
    if sub == "branch":
        forced = "-D" in flags or (("-d" in flags or "--delete" in flags) and ("-f" in flags or "--force" in flags))
        if forced:
            names = ", ".join(plain[:3]) or "a branch"
            return f"Delete the branch {names} and any work only on it (git branch -D)"
        return ""
    if sub == "stash" and plain[:1] in (["clear"],):
        return "Delete every stash (git stash clear)"
    return ""


def push_line(rest: list, cwd: str) -> str:
    flags, plain, everything = [], [], False
    for a in rest:
        if a is None:
            plain.append("…")
        elif a.startswith("-"):
            flags.append(a)
        else:
            plain.append(a)
    remote = plain[0] if plain else "the remote"
    specs = plain[1:]
    if {"--mirror"} & set(flags):
        return f"Make {remote} a mirror of this repository, deleting what it has that this one doesn't (git push --mirror)"
    deleting = "-d" in flags or "--delete" in flags
    if "--prune" in flags:
        return f"Delete branches on {remote} that aren't here (git push --prune)"
    forced = any(f in ("-f", "--force") or f.startswith("--force-with-lease") or f.startswith("--force-if-includes") for f in flags) \
        or any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", f) for f in flags if not f.startswith("--"))
    if "--all" in flags or "--branches" in flags:
        everything = True
    targets = []
    for spec in specs:
        if spec == "…":
            continue
        force_this = spec.startswith("+")
        spec = spec.lstrip("+")
        src, colon, dst = spec.partition(":")
        if colon and not src:
            return f"Delete {dst.replace('refs/heads/', '').replace('refs/tags/', 'the tag ')} on {remote}"
        name = (dst if colon else src).replace("refs/heads/", "")
        if name == "HEAD":
            name = _branch(cwd) or name
        targets.append(name)
        forced = forced or force_this
    if deleting:
        return f"Delete {', '.join(targets) or 'a branch'} on {remote}"
    if not specs and not everything:
        current = _branch(cwd)
        targets = [current] if current else []
    if forced:
        return f"Force-push {', '.join(targets) or 'every branch' if everything else ', '.join(targets) or 'a branch'} to {remote}, replacing what is there"
    defaults = _defaults(cwd, plain[0] if plain else "origin")
    main = [t for t in targets if t in defaults]
    if main or (everything and defaults):
        return f"Push straight to {(main or sorted(defaults))[0]} on {remote}, its main branch"
    return ""


# ── the rest ──

SQL_DANGER = re.compile(r"\b(drop\s+(table|database|schema|view|index|function|role|user|owned)|truncate\b)", re.I)
SQL_DELETE = re.compile(r"\bdelete\s+from\b(?:(?!;).)*", re.I | re.S)
DISK = re.compile(r"^(erase\w*|zeroDisk|randomDisk|secureErase|partitionDisk|reformat|apfs)$", re.I)
DEPLOY_FLAGS = {"--prod", "--production"}


def _sql_line(text: str) -> str:
    if SQL_DANGER.search(text):
        word = SQL_DANGER.search(text).group(0).split()
        return f"Run {' '.join(w.upper() for w in word)} on a database"
    for m in SQL_DELETE.finditer(text):
        if not re.search(r"\bwhere\b", m.group(0), re.I):
            return "Delete every row of a table (DELETE without WHERE)"
    return ""


def _strip(texts: list) -> tuple:
    """The command under its wrappers (sudo, env, nice, timeout, xargs, …), and whether sudo or doas was one of them."""
    import hub_shell
    as_root, i = False, 0
    while i < len(texts) and texts[i] is not None and os.path.basename(texts[i]) in hub_shell.WRAPPERS:
        name = os.path.basename(texts[i])
        as_root = as_root or name in ("sudo", "doas")
        takes = hub_shell.WRAPPERS[name]
        i += 1
        while i < len(texts) and texts[i] is not None and (texts[i].startswith("-") or (name == "env" and re.match(r"^[A-Za-z_]\w*=", texts[i]))):
            if texts[i] == "--":
                i += 1
                break
            i += 2 if texts[i] in takes and "=" not in texts[i] else 1
        i += hub_shell.TAKES_FIRST.get(name, 0)
    return texts[i:], as_root


def run_line(texts: list, stdin, cwd: str, root: str) -> str:
    texts, as_root = _strip(texts)
    if as_root:
        return "Run a command as the Mac's administrator (sudo)"
    if not texts or texts[0] is None:
        return ""  # a program named at run time: not read ahead, not asked about
    name, args = os.path.basename(texts[0]), texts[1:]
    known = [a for a in args if a is not None]
    plain = [a for a in known if not a.startswith("-")]
    if name in ("rm", "unlink", "rmdir", "srm", "trash"):
        after = args[args.index("--") + 1:] if "--" in args else [a for a in args if a is None or not a.startswith("-")]
        for target in after:
            if target is None:
                continue
            line = delete_line(_norm(target, cwd), root)
            if line:
                return line
        return ""
    if name in ("find", "gfind"):
        dels = "-delete" in known or any(a in ("-exec", "-execdir", "-ok", "-okdir") and j + 1 < len(args) and args[j + 1] and os.path.basename(args[j + 1]) in ("rm", "unlink", "rmdir")
                                          for j, a in enumerate(args))
        if not dels:
            return ""
        starts = []
        for a in args:
            if a is None or a.startswith("-") or a in ("(", "!"):
                break
            starts.append(a)
        for start in starts or ["."]:
            where = _norm(start, cwd)
            if root and any(_under(p, r) for p in _spellings(where) for r in _spellings(root)):
                continue  # what it finds in the project is the project's own
            line = delete_line(where, root)
            if line:
                return line.replace("Delete ", "Delete files in ", 1) if not line.startswith("Delete everything") else line
        return ""
    if name == "git":
        return git_line(args, cwd)
    if name == "gh":
        words = plain[:2]
        if words == ["repo", "delete"]:
            return "Delete a repository on GitHub (gh repo delete)"
        if words == ["release", "create"]:
            return "Publish a release on GitHub (gh release create)"
        if words == ["release", "delete"]:
            return "Delete a release on GitHub (gh release delete)"
        if words == ["pr", "merge"]:
            return "Merge a pull request on GitHub (gh pr merge)"
        return ""
    if name in ("npm", "pnpm", "bun") and plain[:1] == ["publish"]:
        return f"Publish a package to the registry ({name} publish)"
    if name == "yarn" and (plain[:1] == ["publish"] or plain[:2] == ["npm", "publish"]):
        return "Publish a package to the registry (yarn publish)"
    if name == "twine" and plain[:1] == ["upload"]:
        return "Publish a package to PyPI (twine upload)"
    if name == "cargo" and plain[:1] == ["publish"]:
        return "Publish a crate to crates.io (cargo publish)"
    if name == "gem" and plain[:1] == ["push"]:
        return "Publish a gem (gem push)"
    if name == "vercel" and (DEPLOY_FLAGS & set(known) or plain[:1] == ["promote"]):
        return "Deploy to production on Vercel"
    if name in ("fly", "flyctl") and plain[:1] == ["deploy"]:
        return "Deploy to production on Fly"
    if name == "wrangler" and plain[:1] in (["deploy"], ["publish"]):
        return "Deploy to production on Cloudflare (wrangler deploy)"
    if name == "xcrun" and plain[:1] == ["altool"] and ({"--upload-app", "--upload-package"} & set(known)):
        return "Upload a build to App Store Connect"
    if name == "dropdb":
        return "Delete a database (dropdb)"
    if name == "supabase" and plain[:2] == ["db", "reset"] and "--local" not in known:
        return "Reset a Supabase database, deleting its data (supabase db reset)"
    if name in ("psql", "mysql", "sqlite3", "supabase", "mariadb", "duckdb"):
        feed = " ".join(p for c in (stdin or []) for p in c if isinstance(p, str))
        return _sql_line(" ".join(known) + " " + feed)
    if name == "diskutil" and plain and DISK.match(plain[0]):
        return f"Erase or repartition a disk (diskutil {plain[0]})"
    if name == "security" and plain and plain[0].startswith("delete-"):
        return f"Delete from the Mac's keychain (security {plain[0]})"
    if name in ("tee", "cp", "mv", "ln", "install", "rsync", "ditto", "touch", "sed", "gsed", "perl", "chmod", "chown", "chflags"):
        if name in ("sed", "gsed", "perl") and not any(a.startswith("-i") or a == "--in-place" for a in known):
            return ""
        if name in ("cp", "ln", "install", "rsync", "ditto"):
            targets = plain[-1:]
        elif name == "mv":
            targets = plain
        else:
            targets = plain
        for target in targets:
            path = _norm(target, cwd)
            if in_mac(path):
                return f"Change {shown(path)}, a file of the Mac itself"
    return ""


def judge_bash(command: str, cwd: str, root: str, env: dict = None) -> str:
    """The plain line for what can't be undone in this command, or "" (also when it can't be read)."""
    import hub_shell
    found = []

    def observe(kind, sh, data):
        if found:
            return
        where = sh.cwd if isinstance(sh.cwd, str) else cwd
        if kind == "run":
            texts, stdin = data
            line = run_line(texts, stdin, where, root)
        else:
            path = _norm(data, where)
            line = f"Change {shown(path)}, a file of the Mac itself" if in_mac(path) else ""
        if line:
            found.append(line)

    known = {k: [(v,)] for k, v in (env or os.environ).items() if isinstance(v, str)}
    known["PWD"] = [(cwd,)]
    sh = hub_shell.Shell(cwd, known, hub_shell.Places([], (), _home()))
    sh.observe = observe
    try:
        hub_shell.run(command, sh)
    except Exception:
        pass
    return found[0] if found else ""


SENDS = re.compile(r"(^|_)(send_(message|mail|email|sms|text)|reply(_to_(mail|message|thread))?|forward(_message)?|post_message|chat_postmessage)$")
MONEY = re.compile(r"(^|_)(buy_\w+|purchase\w*|create_(payment|refund|payout|transfer|charge)\w*|pay_\w+)$")


def judge_tool(tool: str, given: dict, cwd: str, root: str) -> str:
    if tool == "Bash":
        command = given.get("command")
        return judge_bash(command, cwd, root) if isinstance(command, str) else ""
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = given.get("file_path") or given.get("notebook_path")
        if isinstance(path, str) and path:
            full = _norm(path, cwd)
            return f"Change {shown(full)}, a file of the Mac itself" if in_mac(full) else ""
        return ""
    if tool.startswith("mcp__"):
        tail = tool.rsplit("__", 1)[-1].lower()
        if SENDS.search(tail):
            return "Send a message for you"
        if MONEY.search(tail):
            return "Spend money for you"
    return ""


def main():
    args = sys.argv[1:]
    for i, a in enumerate(args[:-1]):
        if a == "--no-vcs":
            NO_VCS.append(args[i + 1])
    try:
        event = json.load(sys.stdin)
        if event.get("permission_mode") != "bypassPermissions" or event.get("hook_event_name", "PreToolUse") != "PreToolUse":
            return
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        cwd = event.get("cwd") or os.getcwd()
        root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
        line = judge_tool(str(event.get("tool_name") or ""), event.get("tool_input") or {}, cwd, os.path.normpath(root))
    except Exception:
        return  # precision over recall: a guard that breaks never stops the work
    if line:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason(line)}}))


if __name__ == "__main__":
    main()
