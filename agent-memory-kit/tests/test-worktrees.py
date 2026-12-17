#!/usr/bin/env python3
"""Helpers in worktrees of their own, with the real Claude Code and a stand-in for the model: offline, at no cost.

  python3 tests/test-worktrees.py          (test-kit.sh runs it; CLAUDE names the claude to run, else the first on the PATH)

Every case builds throwaway repositories in a throwaway HOME, installs the kit with its own installer, and runs the real
`claude -p` against tests/standin/ (no network: see standin/README.md). An orchestrator launches a helper with the Agent
tool's `isolation: "worktree"` (or a session starts with `claude --worktree`), the helper runs a few commands, and the checks
read what really happened: what the helper RECEIVED (the recording), the output of its commands, the store, git.
Before the fix (settings from before the worktree keys) and after it, for each row:

  1. the helper gets ORG.md, the index and the memory protocol (the SubagentStart hook)
  2. its worktree has memory/, resolving to the store, and it can write there through memwrite
  3. with a remote whose default branch is behind, it starts from the orchestrator's commit
  4. the settings that do it, from the installer and from a sync of an existing project (a second sync changes nothing)

and: `claude --worktree`, a worktree made with `git worktree add` (the hub's way), a repo where the kit isn't committed,
the allow rule for the main checkout's memwrite.py (with no --allowedTools: the rule lets it through, another command is
denied, and without the rule it is denied too), --settings baseRef "head" (as every hub session has) winning over a repo
whose settings say "fresh", jj colocated and not, a no_vcs repo, and the PreToolUse hook that says what uncommitted work
the helper won't see.
Skipped with one line, not failed, when claude isn't installed.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "tests" / "standin"))
import standin  # noqa: E402

fails, last, began = 0, "the start, before any check", time.time()


def ok(label):
    global last
    last = label
    print(f"PASS  {label}", flush=True)


def no(label, extra=""):
    global fails, last
    last = label
    fails += 1
    print(f"FAIL  {label}" + (f"  [{str(extra)[:600]}]" if extra else ""), flush=True)


def check(label, cond, extra=""):
    ok(label) if cond else no(label, extra)


CLAUDE = standin.find_claude()
if not CLAUDE:
    print("SKIP  helpers in worktrees: claude is not installed, so the real-Claude worktree checks did not run")
    print("--- worktrees: skipped (no claude)")
    sys.exit(0)
VERSION = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
JJ = shutil.which("jj") or os.environ.get("JJ") or ""

T = Path(os.path.realpath(tempfile.mkdtemp(prefix="kit-worktrees.")))
HOME = T / "home"
HOME.mkdir()
PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
ENV = {"HOME": str(HOME), "PATH": PATH, "AGENT_KIT_NO_SCHEDULE": "1", "AGENT_MEMORY_LAUNCHCTL": "none", "LANG": "en_US.UTF-8"}


def sh(*args, cwd=None, env=None, check_=False):
    done = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, env={**ENV, **(env or {})})
    if check_ and done.returncode != 0:
        raise RuntimeError(f"{args} failed: {done.stdout}{done.stderr}")
    return done


def git(repo, *args):
    return sh("git", "-C", repo, *args).stdout.strip()


for key, value in (("user.name", "test"), ("user.email", "t@t"), ("init.defaultBranch", "main")):
    sh("git", "config", "--global", key, value)
(HOME / ".config" / "jj").mkdir(parents=True)
(HOME / ".config" / "jj" / "config.toml").write_text('[user]\nname = "test"\nemail = "t@t"\n')


def strip_worktree_keys(repo: Path):
    """The repo's settings as they were before the kit wrote the worktree keys: a project synced by an older kit."""
    path = repo / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data.pop("worktree", None)
    path.write_text(json.dumps(data, indent=2) + "\n")


def mark_org(store: Path, marker: str):
    """ORG.md with a line of the person's, so a start loads it (the shipped template is not loaded)."""
    sh("chflags", "nouchg", store / "ORG.md")
    (store / "ORG.md").write_text(f"# ORG\n- Principle: {marker} keeps this small.\n")


def world(name: str, *, remote=True, committed=True, fixed=True) -> dict:
    """A repo with the kit installed: cloned from a bare remote whose default branch stays at `base` while the work moves on
    on branch `work` (remote=True), the kit committed there or left untracked, and its settings with or without the worktree keys."""
    root = T / name
    root.mkdir()
    repo = root / "repo"
    if remote:
        sh("git", "init", "-q", "--bare", root / "remote.git", check_=True)
        sh("git", "clone", "-q", root / "remote.git", repo, check_=True)
    else:
        repo.mkdir()
        sh("git", "init", "-q", cwd=repo, check_=True)
    (repo / "a.txt").write_text("one\n")
    (repo / "CLAUDE.md").write_text("# Repo\n")
    sh("git", "add", "-A", cwd=repo, check_=True)
    sh("git", "commit", "-qm", "base", cwd=repo, check_=True)
    base = git(repo, "rev-parse", "HEAD")
    if remote:
        sh("git", "push", "-q", "origin", "main", cwd=repo, check_=True)
        sh("git", "remote", "set-head", "origin", "main", cwd=repo, check_=True)
        sh("git", "checkout", "-q", "-b", "work", cwd=repo, check_=True)
    installed = sh("sh", KIT / "install-store.sh", name, repo)
    if installed.returncode != 0:
        raise RuntimeError(installed.stdout + installed.stderr)
    if not fixed:
        strip_worktree_keys(repo)
    if committed:
        sh("git", "add", "-A", cwd=repo, check_=True)
        sh("git", "commit", "-qm", "kit", cwd=repo, check_=True)
        (repo / "b.txt").write_text("two\n")
        sh("git", "add", "b.txt", cwd=repo, check_=True)
        sh("git", "commit", "-qm", "work ahead of the remote", cwd=repo, check_=True)
    store = HOME / "agent-memory" / name
    mark_org(store, f"ORG-{name.upper()}")
    standin.trust(str(HOME), str(repo))
    return {"repo": repo, "store": store, "base": base, "head": git(repo, "rev-parse", "HEAD"), "name": name}


LOOK = ("pwd; git rev-parse HEAD; ls -ld memory scripts 2>&1; "
        "python3 -c 'import os; print(\"REAL=\" + os.path.realpath(\"memory\")); print(\"ORG=\" + str(os.path.isfile(\"memory/ORG.md\")))'")


def memwrite(agent: str, marker: str, script: str = "scripts/memwrite.py") -> str:
    return (f"python3 {script} write memory/agents/{agent}/scratch.md --expect new --agent {agent} --why 'a test' <<'MEMWRITE'\n"
            f"- {marker}\nMEMWRITE")


def helper_scenario(key: str, commands: list, isolation=True, background=False) -> dict:
    """The orchestrator (first user text holds ORCH-<key>) launches one helper (HELPER-<key>) that runs `commands`, one per turn."""
    agent = {"description": "Look around", "prompt": f"HELPER-{key}: run what you are given and report.", "subagent_type": "general-purpose",
             "run_in_background": background}
    if isolation:
        agent["isolation"] = "worktree"
    rules = [{"name": "orchestrator launches the helper", "when": {"user": f"ORCH-{key}", "turn": 0},
              "reply": [{"text": "Launching a helper."}, {"tool": "Agent", "input": agent}]}]
    for turn, command in enumerate(commands):
        rules.append({"name": f"helper step {turn + 1}", "when": {"user": f"HELPER-{key}", "turn": turn},
                      "reply": [{"tool": "Bash", "input": {"command": command, "description": f"step {turn + 1}"}}]})
    rules.append({"name": "helper ends", "when": {"user": f"HELPER-{key}", "turn": len(commands)}, "reply": [{"text": f"HELPER-{key} DONE"}]})
    rules.append({"name": "orchestrator ends", "when": {"user": f"ORCH-{key}", "turn": 1}, "reply": [{"text": f"ORCH-{key} DONE"}]})
    return {"rules": rules}


def session_scenario(key: str, commands: list) -> dict:
    """One session (WT-<key>) that runs `commands`, one per turn: for `claude --worktree` and a session in a hub-made worktree."""
    rules = [{"name": f"step {turn + 1}", "when": {"user": f"WT-{key}", "turn": turn},
              "reply": [{"tool": "Bash", "input": {"command": command, "description": f"step {turn + 1}"}}]} for turn, command in enumerate(commands)]
    rules.append({"name": "ends", "when": {"user": f"WT-{key}", "turn": len(commands)}, "reply": [{"text": f"WT-{key} DONE"}]})
    return {"rules": rules}


RUNS = []
PROTOCOL = "Memory protocol (all agents, including subagents)"  # the kit's CLAUDE.md block, as Claude Code passes it on


def claude(case: str, scenario: dict, cwd: Path, *args, allow_bash=True) -> dict:
    """Run claude -p once against the stand-in; returns the run with its record and timing. Every run must be clean of trouble.
    allow_bash=False leaves Bash to the settings' own rules: in -p nobody can be asked, so a command no rule allows is denied."""
    record = T / "records" / f"{case}.jsonl"
    result = standin.run(scenario, str(record), str(HOME), str(cwd), ["-p", *args, *(["--allowedTools", "Bash"] if allow_bash else [])], claude=CLAUDE, timeout=120,
                         extra_env={"AGENT_KIT_NO_SCHEDULE": "1"})
    result["rows"] = standin.load(str(record))
    RUNS.append((case, result["seconds"]))
    if result["trouble"] or result["code"] != 0:
        no(f"{case}: claude ran against the stand-in with nothing foreign, unmatched or failed", (result["code"], result["trouble"], result["stderr"][-400:]))
    return result


def helper_said(result: dict, key: str) -> list:
    """The output of each command the helper ran, as the helper received it."""
    asked = standin.requests(result["rows"], user=f"HELPER-{key}")
    return standin.tool_results(asked[-1], "Bash") if asked else []


def lines_of(text: str) -> dict:
    """KEY=value lines of a command's output."""
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith(" "))


try:
    # ══ rows 1–4: an orchestrator's helper in a worktree of its own, before the fix and after it ══
    for arm, fixed in (("before", False), ("after", True)):
        w = world(f"wt-{arm}", fixed=fixed)
        key = f"R-{arm.upper()}"
        run = claude(f"rows-{arm}", helper_scenario(key, [LOOK, memwrite(f"helper-{arm}", f"HELPER-WROTE-{arm.upper()}")]), w["repo"], f"ORCH-{key} go")
        asked = standin.requests(run["rows"], user=f"HELPER-{key}")
        said = helper_said(run, key)
        look = said[0] if said else ""
        where = look.splitlines()[0] if look else ""
        head = look.splitlines()[1] if len(look.splitlines()) > 1 else ""
        real = lines_of(look).get("REAL", "")
        context = "\n".join(standin.context(r) + standin.first_user(r) for r in asked[:1])
        check(f"{arm}, row 1: the helper started, and was given ORG.md, the index and the memory protocol",
              bool(asked) and f"ORG-WT-{arm.upper()}" in context and "Memory index" in context and PROTOCOL in json.dumps(asked[0]["messages"]), context[:300])
        check(f"{arm}: the helper worked in a worktree of its own, under .claude/worktrees", where.startswith(str(w["repo"] / ".claude" / "worktrees") + "/"), where)
        if not fixed:
            check("before, row 2: the helper's worktree has no memory/ (the gap)", "memory: No such file or directory" in look and real != os.path.realpath(w["store"]), look)
            check("before, row 2: so its memwrite fails, and nothing reaches the store", len(said) > 1 and "HELPER-WROTE" not in "".join(p.read_text() for p in w["store"].glob("agents/*/scratch.md")), said[1:] )
            check("before, row 3: with the remote's default branch behind, it starts from the remote's commit, not the orchestrator's (the gap)",
                  head == w["base"] and head != w["head"], (head, w["base"], w["head"]))
            # row 4: an existing project gets the keys from a sync, and a second sync changes nothing
            synced = sh("sh", KIT / "sync-kit.sh", w["name"])
            settings = json.loads((w["repo"] / ".claude" / "settings.json").read_text())
            first = (w["repo"] / ".claude" / "settings.json").read_bytes()
            sh("sh", KIT / "sync-kit.sh", w["name"])
            check("before, row 4: a sync of the existing project writes the worktree keys, and a second sync changes nothing",
                  synced.returncode == 0 and settings.get("worktree") == {"symlinkDirectories": ["memory"], "baseRef": "head"}
                  and (w["repo"] / ".claude" / "settings.json").read_bytes() == first, (synced.stderr, settings.get("worktree")))
            sh("git", "commit", "-qam", "sync", cwd=w["repo"])
            w["head"] = git(w["repo"], "rev-parse", "HEAD")
            run = claude("rows-before-synced", helper_scenario(key + "S", [LOOK]), w["repo"], f"ORCH-{key}S go")
            look = (helper_said(run, key + "S") or [""])[0]
            check("before, row 4: after that sync the same project's helper has memory/ and the orchestrator's commit",
                  lines_of(look).get("REAL") == os.path.realpath(w["store"]) and w["head"] in look, look)
        else:
            check("after, row 2: the helper's worktree has memory/, and it resolves to the store", real == os.path.realpath(w["store"]) and lines_of(look).get("ORG") == "True", look)
            check("after, row 2: and its memwrite reaches the store", (w["store"] / "agents" / "helper-after" / "scratch.md").is_file()
                  and "HELPER-WROTE-AFTER" in (w["store"] / "agents" / "helper-after" / "scratch.md").read_text(), said[1:])
            check("after, row 3: it starts from the orchestrator's commit, though the remote's default branch is behind", head == w["head"] and head != w["base"], (head, w["head"]))
            settings = json.loads((w["repo"] / ".claude" / "settings.json").read_text())
            check("after, row 4: the installer wrote the keys into the new project's settings", settings.get("worktree") == {"symlinkDirectories": ["memory"], "baseRef": "head"}, settings.get("worktree"))
            AFTER = w

    # ══ a repo's own worktree settings are kept by a sync ══
    w = world("own-keys", remote=False)
    path = w["repo"] / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["worktree"] = {"symlinkDirectories": ["node_modules"], "baseRef": "fresh", "sparsePaths": ["src"]}
    data["model"] = "haiku"
    path.write_text(json.dumps(data, indent=2))
    sh("sh", KIT / "sync-kit.sh", "own-keys")
    data = json.loads(path.read_text())
    check("a sync keeps a repo's own worktree settings (its directories, its baseRef, the rest) and only adds memory",
          data["worktree"] == {"symlinkDirectories": ["node_modules", "memory"], "baseRef": "fresh", "sparsePaths": ["src"]} and data["model"] == "haiku", data["worktree"])
    status = sh(KIT / "bin" / "amk", "status", "own-keys").stdout
    check("amk status says that repo's helpers start from the remote's default branch, and that it is the repo's own choice",
          "worktree.baseRef to \"fresh\"" in status and "the repo's own choice" in status, status)

    # ══ the settings a hub session starts with (--settings) win over the repo's own baseRef ══
    w = world("hub-base")
    path = w["repo"] / ".claude" / "settings.json"
    data = json.loads(path.read_text())
    data["worktree"]["baseRef"] = "fresh"  # the repo's own choice, which a sync keeps
    path.write_text(json.dumps(data, indent=2))
    sh("git", "commit", "-qam", "this repo chooses fresh", cwd=w["repo"])
    w["head"] = git(w["repo"], "rev-parse", "HEAD")
    hub_like = T / "hub-session-settings.json"  # what hub_data.prepare() writes for every hub session (hub/tests/worktree_health_check.py checks it)
    hub_like.write_text(json.dumps({"worktree": {"symlinkDirectories": ["memory"], "baseRef": "head"}}))
    run = claude("repo-fresh", helper_scenario("BF", [LOOK]), w["repo"], "ORCH-BF go")
    look = (helper_said(run, "BF") or [""])[0]
    check("a repo whose settings say baseRef fresh: its helper starts from the remote's commit (the repo's choice, outside the hub)",
          w["base"] in look and w["head"] not in look, look)
    run = claude("hub-settings-head", helper_scenario("BH", [LOOK]), w["repo"], "ORCH-BH go", "--settings", str(hub_like))
    look = (helper_said(run, "BH") or [""])[0]
    check("the same repo with --settings baseRef head, as a hub session: its helper starts from the orchestrator's commit (--settings wins)",
          w["head"] in look and w["base"] not in look and lines_of(look).get("REAL") == os.path.realpath(w["store"]), look)

    # ══ claude --worktree ══
    for arm, fixed in (("before", False), ("after", True)):
        w = world(f"flag-{arm}", fixed=fixed)
        run = claude(f"flag-{arm}", session_scenario(f"F-{arm}", [LOOK]), w["repo"], f"WT-F-{arm} go", "--worktree", f"f-{arm}")
        look = (standin.tool_results(standin.requests(run["rows"], user=f"WT-F-{arm}")[-1], "Bash") or [""])[0]
        where = look.splitlines()[0] if look else ""
        check(f"claude --worktree, {arm}: the session works in .claude/worktrees/f-{arm}", where == str(w["repo"] / ".claude" / "worktrees" / f"f-{arm}"), where)
        if fixed:
            check("claude --worktree, after: memory/ resolves to the store and it starts from your commit",
                  lines_of(look).get("REAL") == os.path.realpath(w["store"]) and w["head"] in look, look)
        else:
            check("claude --worktree, before: no memory/, and the remote's commit (the gap)", "memory: No such file or directory" in look and w["base"] in look, look)
        status = sh(KIT / "bin" / "amk", "status", f"flag-{arm}").stdout
        if fixed:
            check("amk status: with the fix, no worktree problem", "a worktree of its own" not in status and ", a worktree of " not in status, status)
        else:
            check("amk status, before: the settings that lack the fix and the worktree with no link are problems, with the sync to run",
                  "can't reach memory" in status and "starts from the remote's default branch" in status and f"f-{arm}, a worktree of" in status
                  and f"sync-kit.sh flag-{arm}" in status, status)

    # ══ a worktree made with git worktree add (the hub's way): the post-checkout hook links it, as before ══
    w = AFTER
    tree = w["repo"] / ".claude" / "worktrees" / "hub-made"
    sh("git", "-C", w["repo"], "worktree", "add", "-q", "-b", "hub/hub-made", tree, "HEAD", check_=True)
    check("git worktree add: the post-checkout hook links memory/ and writes the worktree's local settings",
          os.path.realpath(tree / "memory") == os.path.realpath(w["store"]) and (tree / ".claude" / "settings.local.json").is_file())
    standin.trust(str(HOME), str(tree))
    run = claude("hub-made", session_scenario("H", [LOOK, memwrite("hub-made", "HUB-MADE-WROTE")]), tree, "WT-H go")
    asked = standin.requests(run["rows"], user="WT-H")
    check("a session in that worktree is given ORG.md and the index, and writes the store",
          "ORG-WT-AFTER" in standin.context(asked[0]) and "HUB-MADE-WROTE" in (w["store"] / "agents" / "hub-made" / "scratch.md").read_text())

    # ══ the PreToolUse hook: what a helper in a worktree won't see ══
    w = AFTER
    (w["repo"] / "a.txt").write_text("changed, not committed\n")
    (w["repo"] / "draft.md").write_text("new, untracked\n")
    (w["repo"] / ".env.local").write_text("SECRET=x\n")
    for n in range(7):
        (w["repo"] / f"more-{n}.txt").write_text("x\n")
    run = claude("dirty", helper_scenario("D", ["ls a.txt draft.md 2>&1; cat a.txt"]), w["repo"], "ORCH-D go")
    final = standin.requests(run["rows"], user="ORCH-D")[-1]
    # only the hook's own sentence: Claude Code passes the session a git status of its own, names and all
    told = next((t for m in final["messages"] for t in standin.texts(m.get("content")) if t.startswith("From the memory kit")), "")
    if not told:
        whole = json.dumps(final["messages"])
        start = whole.find("From the memory kit")
        told = whole[start:whole.find("tell it what is missing", start) + 24] if start >= 0 else ""
    check("hook: the orchestrator is told how many changed and untracked paths the helper won't see, the first few by name, and its commit",
          "won't see the 10 changed or untracked paths here" in told and "`a.txt`" in told and "`draft.md`" in told and w["head"][:7] in told
          and "this checkout's last commit" in told, told or json.dumps(final["messages"])[-1500:])
    check("hook: a name that looks like a secret's is counted and never named, and no file's contents are passed",
          ".env.local" not in told and "SECRET=x" not in told and "not named because its name looks like a secret's" in told and "changed, not committed" not in told, told)
    check("hook: it doesn't block: the helper ran, and saw the committed a.txt, not the change", "No such file" in (helper_said(run, "D") or [""])[0]
          and "one" in (helper_said(run, "D") or [""])[0])
    for name in ["draft.md", ".env.local"] + [f"more-{n}.txt" for n in range(7)]:
        (w["repo"] / name).unlink()
    sh("git", "checkout", "--", "a.txt", cwd=w["repo"])
    run = claude("clean", helper_scenario("C", ["true"]), w["repo"], "ORCH-C go")
    final = standin.requests(run["rows"], user="ORCH-C")[-1]
    check("hook: silent when the tree is clean", "From the memory kit" not in json.dumps(final["messages"]))
    run = claude("not-isolated", helper_scenario("N", ["true"], isolation=False), w["repo"], "ORCH-N go")
    (w["repo"] / "draft.md").write_text("x\n")
    run = claude("not-isolated-dirty", helper_scenario("N2", ["true"], isolation=False), w["repo"], "ORCH-N2 go")
    final = standin.requests(run["rows"], user="ORCH-N2")[-1]
    check("hook: silent for a helper that shares the checkout", "From the memory kit" not in json.dumps(final["messages"]))
    # where Claude Code puts the hook's context: measured, so a later version that moves it shows here
    run = claude("where", helper_scenario("W", ["true"]), w["repo"], "ORCH-W go")
    final = standin.requests(run["rows"], user="ORCH-W")[-1]
    roles = [(m["role"], "From the memory kit" in json.dumps(m), any(isinstance(b, dict) and b.get("type") == "tool_result" for b in (m.get("content") or []))) for m in final["messages"]]
    first_seen = [r for r in standin.requests(run["rows"], user="ORCH-W") if "From the memory kit" in json.dumps(r["messages"])]
    helper_first = standin.requests(run["rows"], user="HELPER-W")
    check("hook: the context reaches the orchestrator with the Agent call's result, in its next request (after a foreground helper is done)",
          bool(first_seen) and first_seen[0]["turn"] == 1 and helper_first and helper_first[0]["n"] < first_seen[0]["n"]
          and "From the memory kit" not in json.dumps(helper_first[0]["messages"]), roles)
    (w["repo"] / "draft.md").unlink()

    # ══ the kit not committed: what a helper has and lacks, and the start note that sends it to this checkout's scripts ══
    w = world("uncommitted", remote=False, committed=False)
    key = "U"
    main_memwrite = str(w["repo"] / "scripts" / "memwrite.py")
    run = claude("uncommitted", helper_scenario(key, [LOOK, memwrite("helper-u", "UNCOMMITTED-WROTE", main_memwrite)]), w["repo"], f"ORCH-{key} go")
    asked = standin.requests(run["rows"], user=f"HELPER-{key}")
    said = helper_said(run, key)
    look = said[0] if said else ""
    note = standin.context(asked[0]) if asked else ""
    check("kit not committed: the helper has memory/ (the settings are read in the main checkout) but no scripts/",
          lines_of(look).get("REAL") == os.path.realpath(w["store"]) and "scripts: No such file or directory" in look, look)
    check("kit not committed: it is still given ORG.md, the index and the protocol (from the main session)",
          "ORG-UNCOMMITTED" in note and PROTOCOL in json.dumps(asked[0]["messages"]), note[:300])
    check("kit not committed: its start note sends it to the main checkout's memwrite.py", f"python3 {main_memwrite} …" in note, note[:900])
    check("kit not committed: and by that path its write reaches the store", "UNCOMMITTED-WROTE" in (w["store"] / "agents" / "helper-u" / "scratch.md").read_text()
          if (w["store"] / "agents" / "helper-u" / "scratch.md").exists() else False, said[1:])
    local = json.loads((w["repo"] / ".claude" / "settings.local.json").read_text())
    check("kit not committed: that spelling has its allow rule in the machine's local settings", f"Bash(python3 {main_memwrite} *)" in local["permissions"]["allow"], local)
    run = claude("uncommitted-flag", session_scenario("UF", [LOOK]), w["repo"], "WT-UF go", "--worktree", "uf")
    asked = standin.requests(run["rows"], user="WT-UF")
    look = (standin.tool_results(asked[-1], "Bash") or [""])[0]
    check("kit not committed, claude --worktree: the session has memory/ and nothing else of the kit (no index, no protocol, no scripts)",
          lines_of(look).get("REAL") == os.path.realpath(w["store"]) and "Memory index" not in json.dumps(asked[0]["messages"]) and "scripts: No such file" in look, look)

    # ══ the allow rule for the main checkout's memwrite.py, with no --allowedTools: only the settings decide ══
    w = world("rule", remote=False, committed=False)
    main_memwrite = str(w["repo"] / "scripts" / "memwrite.py")
    denied_marker = "DENIED-MARKER"
    steps = [memwrite("helper-r", "RULE-WROTE", main_memwrite), f"touch {denied_marker}.txt"]
    run = claude("rule-on", helper_scenario("AR", steps), w["repo"], "ORCH-AR go", allow_bash=False)
    said = helper_said(run, "AR")
    scratch = w["store"] / "agents" / "helper-r" / "scratch.md"
    check("allow rule: with no --allowedTools, the helper's memwrite by the main checkout's path runs, and writes the store",
          scratch.is_file() and "RULE-WROTE" in scratch.read_text(), said)
    trees = list((w["repo"] / ".claude" / "worktrees").glob("*"))
    check("allow rule: and a command no rule allows is denied (nothing made)", len(said) > 1 and "approval" in said[1]
          and not any((t / f"{denied_marker}.txt").exists() for t in trees) and not (w["repo"] / f"{denied_marker}.txt").exists(), said[1:])
    TOUCHED = said[1][:400] if len(said) > 1 else ""
    local = w["repo"] / ".claude" / "settings.local.json"
    data = json.loads(local.read_text())
    rule = f"Bash(python3 {main_memwrite} *)"
    data["permissions"]["allow"] = [a for a in data["permissions"]["allow"] if a != rule]
    local.write_text(json.dumps(data, indent=2))
    run = claude("rule-off", helper_scenario("AO", [memwrite("helper-o", "NO-RULE-WROTE", main_memwrite)]), w["repo"], "ORCH-AO go", allow_bash=False)
    said = helper_said(run, "AO")
    check("allow rule: the same memwrite with that one rule taken out is denied, so the rule is what lets it through",
          not (w["store"] / "agents" / "helper-o" / "scratch.md").exists() and bool(said) and "requires approval" in said[0], said)
    DENIAL = said[0][:200] if said else ""

    # ══ jj ══
    if JJ:
        jenv = {"PATH": f"{Path(JJ).parent}:{PATH}"}
        for arm, fixed in (("before", False), ("after", True)):
            root = T / f"jj-{arm}"
            repo = root / "colo"
            repo.mkdir(parents=True)
            sh(JJ, "git", "init", "--colocate", cwd=repo, env=jenv, check_=True)
            (repo / "a.txt").write_text("one\n")
            sh(JJ, "commit", "-m", "base", cwd=repo, env=jenv, check_=True)
            made = sh("sh", KIT / "install-store.sh", f"jj-{arm}", repo, env=jenv)
            if not fixed:
                strip_worktree_keys(repo)
            sh(JJ, "commit", "-m", "kit", cwd=repo, env=jenv, check_=True)
            (repo / "wip.txt").write_text("jj keeps this in @, git sees it as untracked\n")
            mark_org(HOME / "agent-memory" / f"jj-{arm}", f"ORG-JJ-{arm.upper()}")
            standin.trust(str(HOME), str(repo))
            githeads = git(repo, "rev-parse", "HEAD")
            run = claude(f"jj-colocated-{arm}", helper_scenario(f"J{arm}", [LOOK]), repo, f"ORCH-J{arm} go")
            look = (helper_said(run, f"J{arm}") or [""])[0]
            store = HOME / "agent-memory" / f"jj-{arm}"
            if fixed:
                check("jj colocated, after: the helper's git worktree has memory/ and starts at git's HEAD (jj's @-)",
                      made.returncode == 0 and lines_of(look).get("REAL") == os.path.realpath(store) and githeads in look, look)
                final = standin.requests(run["rows"], user=f"ORCH-J{arm}")[-1]
                check("jj colocated: the hook names what is in @ and not in git's HEAD", "`wip.txt`" in json.dumps(final["messages"]))
            else:
                check("jj colocated, before: no memory/ in the helper's worktree (the gap)", "memory: No such file or directory" in look, look)
        # not colocated: no .git, and Claude Code makes no worktree at all
        repo = T / "jj-nc" / "repo"
        repo.mkdir(parents=True)
        sh(JJ, "git", "init", "--no-colocate", cwd=repo, env=jenv, check_=True)
        shutil.copytree(AFTER["repo"] / ".claude", repo / ".claude", ignore=shutil.ignore_patterns("worktrees", "settings.local.json"))
        shutil.copytree(AFTER["repo"] / "scripts", repo / "scripts")
        os.symlink(AFTER["store"], repo / "memory")
        (repo / "a.txt").write_text("one\n")
        sh(JJ, "commit", "-m", "base", cwd=repo, env=jenv, check_=True)
        standin.trust(str(HOME), str(repo))
        run = claude("jj-not-colocated", helper_scenario("JN", ["pwd"]), repo, "ORCH-JN go")
        final = standin.requests(run["rows"], user="ORCH-JN")[-1]
        refused = standin.tool_results(final, "Agent")
        check("jj not colocated: Claude Code refuses the worktree, so no helper starts and the orchestrator is told why",
              not standin.requests(run["rows"], user="HELPER-JN") and refused and "Cannot create agent worktree: not in a git repository" in refused[0], refused)
        check("jj not colocated: the kit's installer can't install there either (it needs git)",
              sh("sh", KIT / "install-store.sh", "jj-nc", repo, env=jenv).returncode != 0)
    else:
        print("SKIP  jj: not installed, so the jj worktree checks did not run")

    # ══ no_vcs: the hook says nothing and starts no git ══
    w = world("novcs", remote=False)
    (w["repo"] / "draft.md").write_text("untracked\n")
    config = T / "hub-config.json"
    config.write_text(json.dumps({"no_vcs": [str(w["repo"])]}))
    fake = T / "fakegit"
    fake.mkdir()
    calls = T / "git-calls.log"
    (fake / "git").write_text(f"#!/bin/sh\necho \"$*\" >> {calls}\nexec /usr/bin/git \"$@\"\n")
    (fake / "git").chmod(0o755)
    event = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"prompt": "x", "isolation": "worktree"}, "cwd": str(w["repo"])})
    hook = w["repo"] / "scripts" / "worktree_context.py"
    quiet = sh("python3", hook, env={"HUB_CONFIG": str(config), "PATH": f"{fake}:{PATH}"}, cwd=w["repo"]) if False else \
        subprocess.run(["python3", str(hook)], input=event, capture_output=True, text=True, cwd=w["repo"], env={**ENV, "HUB_CONFIG": str(config), "PATH": f"{fake}:{PATH}"})
    check("no_vcs: the hook says nothing there", quiet.returncode == 0 and quiet.stdout == "", quiet.stdout + quiet.stderr)
    check("no_vcs: and starts no git", not calls.exists(), calls.read_text() if calls.exists() else "")
    loud = subprocess.run(["python3", str(hook)], input=event, capture_output=True, text=True, cwd=w["repo"], env={**ENV, "PATH": f"{fake}:{PATH}"})
    check("the same repo off the no_vcs list: the hook speaks, with one git call", "draft.md" in loud.stdout and calls.exists() and len(calls.read_text().splitlines()) == 1,
          (loud.stdout, calls.read_text() if calls.exists() else ""))
    times = []
    for _ in range(5):
        started = time.monotonic()
        subprocess.run(["/usr/bin/python3", str(hook)], input=event, capture_output=True, text=True, cwd=w["repo"], env=ENV)
        times.append(time.monotonic() - started)
    check(f"the hook is fast: {min(times) * 1000:.0f} ms at best of 5 (under 200)", min(times) < 0.2, times)
    broken = subprocess.run(["python3", str(hook)], input="not json", capture_output=True, text=True, cwd=w["repo"], env=ENV)
    check("the hook is silent on input it can't read", broken.returncode == 0 and broken.stdout == "" and broken.stderr == "")
finally:
    subprocess.run(["chflags", "-R", "nouchg", str(T)], capture_output=True)
    if os.environ.get("KEEP_WORKTREES_TEST"):  # to read the records after a failure
        print(f"kept: {T}")
    else:
        shutil.rmtree(T, ignore_errors=True)

took = time.time() - began
if "DENIAL" in globals():
    print(f"--- what a denied command returns to the helper: memwrite without its rule {DENIAL!r}; touch {TOUCHED!r}")
print(f"--- worktrees: claude {VERSION}, {len(RUNS)} runs against the stand-in in {sum(s for _, s in RUNS):.1f} s, {took:.0f} s in all; failures: {fails}")
sys.exit(1 if fails else 0)
