#!/usr/bin/env python3
"""Offline checks of Skip permissions with a safety net (hub_handover.py) and of Skip permissions after a plan
(hub_data.follow_mode). No server, no Claude session: commands are only read, never run, and the git repos are
throwaway ones in a temporary folder.

- What asks in bypassPermissions, said in plain words, and what goes on unasked (the everyday work of a session).
- The hook: silent in every other mode, for other events and for what it can't read; "ask" with the hub's mark.
- Claude Code's prompt for that ask (tests/screens/handover-danger.txt, captured from 2.1.355) is read as a permission
  with `danger`, which no notice may answer; the plan dialog of a session in Skip permissions offers Skip first.
- A session saved in Skip permissions that a plan leaves in auto mode or accepting edits is switched back; one the
  person put in "manually approve" is not; a mode the footer shows twice is kept for a resume; Plan never is.
- prepare() gives every project session the guard (orchestrator and pull request ones build on it), a hub-wide one not.
Run: /usr/bin/python3 tests/handover_check.py (with the six HUB_* variables of a second instance, as for the other tests)
"""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import hub_handover as h

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


HOME = os.path.normpath(os.path.expanduser("~"))
ROOT = f"{HOME}/projects/handover-check-app"  # a project folder that need not exist: commands are only read

# ── what asks, and what doesn't ──
ASKS = {
    "rm -rf ~/projects/other-app": "Delete ~/projects/other-app, outside this project",
    "rm -rf ..": "Delete ~/projects",
    f"rm -rf {ROOT}": "Delete this project's folder",
    "rm -rf ./*": "Delete everything in this project's folder",
    "rm -rf ~": "Delete ~",
    "rm -rf /": "Delete /",
    "rm -rf $HOME/Documents": "Delete ~/Documents, outside this project",
    "cd ~ && rm -rf Desktop": "Delete ~/Desktop, outside this project",
    "bash -c 'rm -rf ~/Pictures'": "Delete ~/Pictures, outside this project",
    "eval \"rm -rf ~/Music\"": "Delete ~/Music, outside this project",
    "D=~/Movies; rm -r \"$D\"": "Delete ~/Movies, outside this project",
    "find ~ -name '*.log' -delete": "Delete files in ~",
    "find ~/notes -exec rm {} +": "Delete files in ~/notes, outside this project",
    "rm ~/.ssh/id_ed25519": "Delete ~/.ssh/id_ed25519, a file of the Mac itself",
    "git push --force origin feat/x": "Force-push feat/x to origin, replacing what is there",
    "git push -f": "Force-push",
    "git push origin +feat/x": "Force-push feat/x to origin",
    "git push origin main": "Push straight to main on origin, its main branch",
    "git push origin HEAD:master": "Push straight to master on origin",
    "git push origin :old-feature": "Delete old-feature on origin",
    "git push --delete origin v1.0": "Delete v1.0 on origin",
    "git push origin :refs/tags/v2": "Delete the tag v2 on origin",
    "git push --mirror backup": "Make backup a mirror",
    "git branch -D spike": "Delete the branch spike and any work only on it",
    "gh repo delete me/app --yes": "Delete a repository on GitHub",
    "gh pr merge 12 --squash": "Merge a pull request on GitHub",
    "gh release create v1.2.0": "Publish a release on GitHub",
    "npm publish": "Publish a package to the registry (npm publish)",
    "pnpm publish --access public": "Publish a package to the registry (pnpm publish)",
    "twine upload dist/*": "Publish a package to PyPI",
    "vercel --prod": "Deploy to production on Vercel",
    "vercel deploy --prod": "Deploy to production on Vercel",
    "fly deploy": "Deploy to production on Fly",
    "npx wrangler deploy": "",  # npx runs a program named after it: read as npx, not asked (precision over recall)
    "wrangler deploy": "Deploy to production on Cloudflare",
    "xcrun altool --upload-app -f App.ipa": "Upload a build to App Store Connect",
    "psql $DB -c 'DROP TABLE users'": "Run DROP TABLE on a database",
    "sqlite3 app.db 'TRUNCATE logs'": "Run TRUNCATE on a database",
    "sqlite3 app.db 'delete from sessions'": "Delete every row of a table (DELETE without WHERE)",
    "psql <<'SQL'\nDROP DATABASE shop;\nSQL": "Run DROP DATABASE on a database",
    "dropdb shop": "Delete a database (dropdb)",
    "supabase db reset --linked": "Reset a Supabase database",
    "sudo rm -rf build": "Run a command as the Mac's administrator (sudo)",
    "diskutil eraseDisk APFS Blank disk4": "Erase or repartition a disk (diskutil eraseDisk)",
    "security delete-generic-password -s app": "Delete from the Mac's keychain",
    "echo 'export X=1' >> ~/.zshrc": "Change ~/.zshrc, a file of the Mac itself",
    "cp agent.plist ~/Library/LaunchAgents/": "Change ~/Library/LaunchAgents, a file of the Mac itself",
    "tee -a ~/.ssh/config < host.txt": "Change ~/.ssh/config, a file of the Mac itself",
    "sed -i '' 's/a/b/' ~/.claude/settings.json": "Change ~/.claude/settings.json, a file of the Mac itself",
}
QUIET = ["rm -rf build dist node_modules", "rm -rf ./build/*", "rm -f a.txt", f"rm -rf {ROOT}/.next", "rm -rf /tmp/thing",
         "rm -rf \"$TMPDIR/hub-x\"", "X=/private/tmp/cache; rm -rf $X/y", "rm -rf ~/Library/Caches/com.example.app",
         "rm -rf ~/Library/Developer/Xcode/DerivedData/App-abc", "rm -rf \"$UNSET_VAR/x\"", "rm -rf $(cat list.txt)",
         "find . -name '*.pyc' -delete", "git push", "git push -u origin feat/x", "git push origin feat/x", "git commit -am wip",
         "git branch -d merged", "git checkout feat/x", "git reset --soft HEAD~1", "gh pr view 3", "gh pr create --fill",
         "npm test", "npm install", "vercel deploy", "vercel", "psql -c 'select 1'", "sqlite3 a.db 'delete from t where id = 3'",
         "echo hello > out.txt", "cp a b", "cat ~/.zshrc", "ls ~/.ssh", "python3 -c 'print(1)'", "./scripts/cleanup.sh",
         "for f in *.tmp; do rm \"$f\"; done", "echo 'rm -rf ~'", "grep -r 'git push --force' docs", "if true; then echo; fi",
         "unparseable 'quote", "git clean -n"]

old_cwd = os.getcwd()
for command, want in ASKS.items():
    got = h.judge_bash(command, ROOT, ROOT, {"HOME": HOME, "TMPDIR": "/private/tmp/x/"})
    if command.startswith("git push") and command in ("git push -f",):
        ok = got.startswith(want)
    else:
        ok = got.startswith(want) if want else got == ""
    check(f"asks: {command!r} → {want or 'nothing'}", ok, got)
for command in QUIET:
    got = h.judge_bash(command, ROOT, ROOT, {"HOME": HOME, "TMPDIR": "/private/tmp/x/"})
    check(f"goes on unasked: {command!r}", got == "", got)

# git that throws work away asks only when there is work to throw away (a real throwaway repo)
with tempfile.TemporaryDirectory() as tmp:
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.email=lab@example.com", "-c", "user.name=lab", *a], capture_output=True, text=True)
    git("init", "-q", "-b", "main")
    Path(repo, "a.txt").write_text("one\n")
    git("add", ".")
    git("commit", "-qm", "first")
    clean = {c: h.judge_bash(c, repo, repo) for c in ("git reset --hard", "git checkout -- .", "git restore .", "git clean -fd", "git push")}
    check("a clean checkout: reset --hard, checkout -- ., restore . and clean -fd go on unasked", not any(clean[c] for c in clean if c != "git push"), clean)
    check("git push on the default branch (main) asks: it is a push straight to it", clean["git push"].startswith("Push straight to main"), clean["git push"])
    Path(repo, "a.txt").write_text("two\n")
    Path(repo, "new.txt").write_text("new\n")
    dirty = {c: h.judge_bash(c, repo, repo) for c in ("git reset --hard", "git checkout -- .", "git restore a.txt", "git restore --staged a.txt", "git clean -fd")}
    check("with uncommitted changes: git reset --hard asks", dirty["git reset --hard"].startswith("Throw away the uncommitted changes"), dirty)
    check("with uncommitted changes: git checkout -- . and git restore <file> ask", dirty["git checkout -- ."].startswith("Throw away") and dirty["git restore a.txt"].startswith("Throw away"), dirty)
    check("git restore --staged only unstages: unasked", dirty["git restore --staged a.txt"] == "", dirty)
    check("with untracked files: git clean -fd asks", dirty["git clean -fd"].startswith("Delete the files git doesn't track"), dirty)
    h.NO_VCS[:] = [repo]
    check("in a repo the hub never runs git in, git status isn't run and a reset --hard asks", h._changes(repo) is None and h.judge_bash("git reset --hard", repo, repo).startswith("Throw away"))
    h.NO_VCS[:] = []
    git("checkout", "-q", "-b", "feat/x")
    check("git push on another branch goes on unasked", h.judge_bash("git push", repo, repo) == "")
    check("git -C <repo> reset --hard reads that repo", h.judge_bash(f"git -C {repo} reset --hard", ROOT, ROOT).startswith("Throw away"))

# Write and Edit, and connectors
check("Write to ~/.zshrc asks", h.judge_tool("Write", {"file_path": f"{HOME}/.zshrc"}, ROOT, ROOT).startswith("Change ~/.zshrc"))
check("Edit of ~/.ssh/config asks", h.judge_tool("Edit", {"file_path": "~/.ssh/config"}, ROOT, ROOT).startswith("Change ~/.ssh/config"))
check("Write inside the project, its .claude/ and .git/ included, goes on unasked",
      all(h.judge_tool("Write", {"file_path": f"{ROOT}/{p}"}, ROOT, ROOT) == "" for p in ("a.txt", ".claude/settings.json", ".git/info/exclude", ".vscode/settings.json")))
check("a connector that sends a message asks", h.judge_tool("mcp__claude_ai_Gmail__send_message", {}, ROOT, ROOT) == "Send a message for you"
      and h.judge_tool("mcp__claude_ai_Zoho__ZohoMail_reply_to_mail", {}, ROOT, ROOT) == "Send a message for you")
check("a connector that spends money asks", h.judge_tool("mcp__claude_ai_Vercel__buy_domain", {}, ROOT, ROOT) == "Spend money for you")
check("a connector that only reads or drafts goes on unasked", all(h.judge_tool(t, {}, ROOT, ROOT) == "" for t in
      ("mcp__claude_ai_Gmail__create_draft", "mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Vercel__list_projects", "Read", "Grep")))


# ── the hook itself ──
def hook(event, *args):
    done = subprocess.run(["/usr/bin/python3", "-S", str(HERE / "hub_handover.py"), *args], input=event if isinstance(event, str) else json.dumps(event),
                          capture_output=True, text=True, timeout=20, env={**os.environ, "CLAUDE_PROJECT_DIR": ROOT})
    return done.returncode, done.stdout.strip()


danger = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm -rf ~/projects/other-app"}, "cwd": ROOT}
code, said = hook({**danger, "permission_mode": "bypassPermissions"})
out = json.loads(said) if said else {}
spec = out.get("hookSpecificOutput") or {}
check("in Skip permissions the hook answers ask, with the hub's mark and the plain line", code == 0 and spec.get("permissionDecision") == "ask"
      and spec.get("permissionDecisionReason", "").startswith(h.MARK + "Delete ~/projects/other-app, outside this project."), said)
for mode in ("default", "auto", "acceptEdits", "plan", None):
    code, said = hook({**danger, **({"permission_mode": mode} if mode else {})})
    check(f"in {mode or 'no'} mode the hook says nothing: that mode asks by its own rules", code == 0 and said == "", said)
code, said = hook({**danger, "permission_mode": "bypassPermissions", "tool_input": {"command": "npm test && rm -rf build"}})
check("everyday work in Skip permissions: nothing said", code == 0 and said == "", said)
code, said = hook("not json")
check("what it can't read: nothing said, exit 0 (the session goes on)", code == 0 and said == "", said)
code, said = hook({**danger, "permission_mode": "bypassPermissions", "tool_input": {"command": "git reset --hard"}, "cwd": ROOT}, "--no-vcs", ROOT)
check("its --no-vcs folders are taken from its command line", code == 0 and "Throw away" in said, said)
t0 = time.monotonic()
for _ in range(5):
    hook({**danger, "permission_mode": "auto"})
check("outside Skip permissions it costs only Python's start (under 0.4 s a call)", (time.monotonic() - t0) / 5 < 0.4, (time.monotonic() - t0) / 5)

# ── Claude Code's prompt for that ask, and the plan dialog in Skip permissions ──
import hub_status
screens = HERE / "tests" / "screens"
d = hub_status.dialog_in((screens / "handover-danger.txt").read_text())
check("Claude Code's prompt for the guard's ask is a permission with `danger`, the plain line", d and d["kind"] == "permission"
      and d.get("danger") == "Delete ~/old-site-backup, outside this project" and [o["label"] for o in d["options"]] == ["Yes", "No"], d)
asked = hub_status.ask_of("handover-check", {"found": d})
check("its ask carries the line, `held` (notices and widgets only open the app) and is never answerable from a notice",
      asked.get("danger") == d.get("danger") and asked.get("held") is True and asked["answerable"] is False and asked["kind"] == "permission", asked)
plain_ask = hub_status.ask_of("handover-check-2", {"found": hub_status.dialog_in((screens / "handover-plan-bypass.txt").read_text())})
check("any other ask has no `held`", "held" not in plain_ask, plain_ask)
check("the notice says the line", hub_status.say_line("handover-check") == "Delete ~/old-site-backup, outside this project")
plain = hub_status.dialog_in((screens / "permission-command.txt").read_text()) if (screens / "permission-command.txt").exists() else None
check("an ordinary permission has no `danger`", plain is None or "danger" not in plain, plain)
p = hub_status.dialog_in((screens / "handover-plan-bypass.txt").read_text())
check("the plan dialog of a session in Skip permissions offers Skip permissions first", p and p["kind"] == "plan"
      and p["options"][0]["label"].startswith("Yes, and switch to BYPASS PERMISSIONS") and p["options"][1]["label"] == "Yes, manually approve edits", p)

# ── Skip permissions after a plan, and the mode kept for a resume ──
import hub_data
calls, metas, panes = [], {}, {}
kept = hub_data.set_mode, hub_data.pane_of, hub_data.update_meta
hub_data.set_mode = lambda sid, body: (calls.append((sid, body["mode"])), panes.__setitem__(f"hub-{sid}", "⏵⏵ bypass permissions on")) and None
hub_data.pane_of = lambda target: panes.get(target, "")
hub_data.update_meta = lambda sid, change: change(metas[sid]) or metas[sid]


def settle(sid):
    for _ in range(60):
        if sid not in hub_data._restoring:
            return
        time.sleep(0.05)


try:
    def run(sid, saved, footers):
        metas[sid] = {"id": sid, "kind": "claude", "project": "web-shop", "mode": saved}
        for f in footers:
            panes[f"hub-{sid}"] = {"auto": "⏵⏵ auto mode on", "acceptEdits": "⏵⏵ accept edits on", "plan": "⏸ plan mode on", "manual": "manual mode on",
                                   "bypassPermissions": "⏵⏵ bypass permissions on"}[f]
            hub_data.follow_mode(metas[sid], f)
            settle(sid)
        return metas[sid]

    run("aa000001", "bypassPermissions", ["bypassPermissions", "plan", "auto"])
    check("a session in Skip permissions that a plan leaves in auto mode is switched back to Skip permissions", ("aa000001", "bypassPermissions") in calls, calls)
    run("aa000002", "bypassPermissions", ["plan", "acceptEdits"])
    check("... and one a plan leaves accepting edits", ("aa000002", "bypassPermissions") in calls, calls)
    m = run("aa000003", "bypassPermissions", ["plan", "manual", "manual"])
    check("one the person put in manually approve edits stays there, and that is kept for a resume", not any(c[0] == "aa000003" for c in calls) and m["mode"] == "manual", (calls, m))
    m = run("aa000004", "plan", ["plan", "bypassPermissions", "bypassPermissions"])
    check("a session started in Plan and approved into Skip permissions resumes in Skip permissions", m["mode"] == "bypassPermissions" and not any(c[0] == "aa000004" for c in calls), m)
    m = run("aa000005", "auto", ["plan", "auto", "auto"])
    check("a session saved in auto mode stays in auto after a plan: nothing is switched", not any(c[0] == "aa000005" for c in calls) and m["mode"] == "auto", (calls, m))
    m = run("aa000006", "bypassPermissions", ["bypassPermissions", "plan", "plan"])
    check("Plan is never saved over another mode", m["mode"] == "bypassPermissions", m)
    m = run("aa000007", "bypassPermissions", ["auto"])
    check("one reading alone changes nothing", m["mode"] == "bypassPermissions" and not any(c[0] == "aa000007" for c in calls), m)
    m = run("aa000008", "", ["auto", "auto"])
    hub_data.follow_mode({"id": "aa000009", "kind": "claude", "project": hub_data.HUB_PROJECT, "mode": ""}, "plan")
    check("a mode that two readings agree on is kept", m["mode"] == "auto", m)
finally:
    hub_data.set_mode, hub_data.pane_of, hub_data.update_meta = kept

# ── every project session carries the guard ──
hub_data.prepare()
plain = json.loads(hub_data.HOOKS.read_text())
entries = [e for e in plain["hooks"]["PreToolUse"] if "hub_handover.py" in json.dumps(e)]
check("prepare(): a project session's PreToolUse runs the guard on Bash, the edit tools and connectors, beside hub_event.py",
      len(entries) == 1 and entries[0]["matcher"] == "Bash|Write|Edit|MultiEdit|NotebookEdit|mcp__.*" and "hub_event.py" in json.dumps(plain["hooks"]["PreToolUse"]), plain["hooks"]["PreToolUse"])
hubwide = json.loads(hub_data.HUB_SETTINGS.read_text())
check("a hub-wide session's settings have no guard (it is no project session)", "hub_handover.py" not in json.dumps(hubwide))
print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
