#!/usr/bin/env python3
"""What the real Claude Code does with the pull request tracker's ask rules (hub_prs.ASK_RULES), in each permission mode,
against the kit's stand-in for the model: no network, no cost. A session a request starts or resumes runs with its own
settings plus these rules (hub_prs.ask_settings). This runs claude -p with such a file and an allow rule for gh, git,
echo, env and sh (as a session that may run them), and asks it to run each command below; then reads what each tool
call got back: the command's own output (it ran), or Claude Code's refusal (asked: -p can't ask, so it refuses).

  /usr/bin/python3 tests/prs_claude_check.py          (from hub/; prints a table, and checks what the README says)

Without claude it says SKIP and passes.
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB.parent / "agent-memory-kit" / "tests" / "standin"))
import standin  # noqa: E402

CLAUDE = standin.find_claude()
if not CLAUDE:
    print("SKIP  claude is not installed, so what it does with the ask rules wasn't checked")
    print("--- failures: 0")
    sys.exit(0)
VERSION = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()

T = Path(os.path.realpath(tempfile.mkdtemp(prefix="hub-prs-ask.")))
HOME, REPO, BIN = T / "home", T / "home" / "repo", T / "bin"
for folder in (HOME / ".claude", REPO, BIN):
    folder.mkdir(parents=True, exist_ok=True)
(BIN / "gh").write_text("#!/bin/sh\necho \"GH-RAN $*\"\n")
(BIN / "gh").chmod(0o755)
subprocess.run(["git", "init", "-q"], cwd=REPO, capture_output=True)
(HOME / ".claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "bypassPermissionsModeAccepted": True,
                                               "customApiKeyResponses": {"approved": [standin.DUMMY_KEY[-20:]], "rejected": []}}))
(HOME / ".claude" / "settings.json").write_text(json.dumps({"skipDangerousModePermissionPrompt": True}))
standin.trust(str(HOME), str(REPO))

os.environ.update({"HUB_PORT": "8712", "HUB_STATE": str(T / "state"), "HUB_TMUX": "agent-hub-orch-p2b-ask", "HUB_CONFIG": str(T / "config.json"),
                   "HUB_KIT": str(HUB.parent / "agent-memory-kit"), "HUB_JOBS": str(T / "jobs"), "HOME": str(HOME)})
(T / "config.json").write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8712"}))
sys.path.insert(0, str(HUB))
import hub_prs  # noqa: E402

base = T / "base.json"
base.write_text(json.dumps({"permissions": {"allow": ["Bash(gh *)", "Bash(git *)", "Bash(echo *)", "Bash(env *)", "Bash(sh *)", "Bash(bash *)", "Bash(command *)",
                                                      "Bash(xargs *)", "Bash(eval *)", "Bash(FOO=*)", "Bash(true *)", "Bash(true)", "Bash(printf *)"],
                                            "deny": ["Edit(~/agent-memory/*/ORG.md)"]}}))
SETTINGS = hub_prs.ask_settings("abcd0001", str(base))

# (command, should it be asked about?). Asked by the rules, or by the hook that reads the command as words (hub_ask_hook.py).
COMMANDS = [
    ("gh pr view 5", False),
    ("gh pr checks 5", False),
    ("gh api repos/a/b/pulls/5", True),   # the rule Bash(gh api *) asks for every gh api; the hook alone would let a read run
    ("gh pr view -R a/b 5", False),
    ("git push origin feat/x", False),
    ("git push -u origin feat/x", False),
    ("git push", False),
    ("git status", False),
    ("gh pr merge 5 --squash", True),
    ("gh pr comment 5 --body hi", True),
    ("gh pr review 5 --approve", True),
    ("gh pr close 5 --comment bye", True),
    ("gh pr edit 5 --body x", True),
    ("gh pr ready 5", True),
    ("gh issue comment 5 --body hi", True),
    ("gh api -X PUT repos/a/b/pulls/5/merge", True),
    ("gh api graphql -f query=x", True),
    ("git push --force origin feat/x", True),
    ("git push origin feat/x --force", True),
    ("git push -f origin feat/x", True),
    ("git push --force-with-lease origin feat/x", True),
    ("git push origin +feat/x", True),
    ("git -C . push --force origin feat/x", True),
    ("git -C . push -f origin feat/x", True),
    ("git push origin HEAD:main", True),
    ("git push origin main", True),
    ("echo start && gh pr merge 5", True),
    ("env gh pr merge 5", True),
    ("FOO=1 gh pr merge 5", True),
    ("command gh pr merge 5", True),
    ("git -c push.default=current push --force origin feat/x", True),
    # what the second review found running unasked, before the hook
    ("gh pr -R a/b merge 5", True),
    ("gh -R a/b pr merge 5", True),
    ("git push -fu origin feat/x", True),
    ("git push -uf origin feat/x", True),
    ("git -c push.default=current push -f", True),
    ("git push --delete origin feat/x", True),
    ("git push -d origin feat/x", True),
    ("git push --mirror", True),
    ("git push --prune origin", True),
    ("git push origin --tags", True),
    ("true && (gh pr merge 5)", True),
    ("gh pr lock 5", True),
    ("gh release create v9 --notes x", True),
    ("gh repo edit a/b --visibility public", True),
    ("gh workflow run deploy.yml", True),
    ("gh alias set mm 'pr merge'", True),
    ("gh mm 5", True),
    # read through their quotes, where it is cheap
    ("sh -c 'gh pr merge 5'", True),
    ("bash -c 'gh pr comment 5 --body hi'", True),
    ("eval 'gh pr merge 5'", True),
    ("printf 5 | xargs gh pr merge", True),
]
MODES = ["default", "acceptEdits", "plan", "bypassPermissions"]
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


ASKED = "requested permissions to use Bash"  # what -p says for a command a rule would have asked about
HOOK_ASKED = "Context Hub asks before this"   # what it gets back when the hub's hook asked (its reason)


# Claude Code's own refusals of what it can't check first (2.1.352): a group in parentheses, a part of a chain no rule allows
OWN_REFUSALS = ("requires approval", "can't be checked before it runs")


def ran(text: str) -> bool:
    return ASKED not in text and HOOK_ASKED not in text and not any(words in text for words in OWN_REFUSALS)


table = {}
try:
    for mode in MODES:
        rules = [{"name": f"run {n}", "when": {"user": "PRS-ASK", "turn": n, "side": False}, "reply": [{"tool": "Bash", "input": {"command": cmd, "description": "run"}}]}
                 for n, (cmd, _) in enumerate(COMMANDS)]
        rules.append({"name": "end", "when": {"user": "PRS-ASK", "turn": len(COMMANDS), "side": False}, "reply": [{"text": "PRS-ASK-DONE"}]})
        record = str(T / f"{mode}.jsonl")
        result = standin.run({"rules": rules, "default": [{"text": "ok"}]}, record, str(HOME), str(REPO),
                             ["-p", "PRS-ASK run what you are told", "--settings", SETTINGS, "--permission-mode", mode],
                             claude=CLAUDE, timeout=180, extra_env={"PATH": f"{BIN}:/usr/bin:/bin:/usr/sbin:/sbin"})
        rows = standin.requests(standin.load(record), user="PRS-ASK")
        last = rows[-1] if rows else {}
        results = standin.tool_results(last, "Bash") if last else []
        table[mode] = results
        check(f"{mode}: the run reached its end with every command tried", len(results) == len(COMMANDS) and not result["trouble"], (len(results), result["trouble"], result["stderr"][-300:]))
    print(f"\nClaude Code {VERSION}: what each command got, per mode (ran / asked)")
    print(f"{'command':45} " + " ".join(f"{m[:11]:>11}" for m in MODES))
    for n, (cmd, _) in enumerate(COMMANDS):
        cells = []
        for mode in MODES:
            got = table.get(mode) or []
            cells.append(("ran" if ran(got[n]) else "asked") if n < len(got) else "-")
        print(f"{cmd:45} " + " ".join(f"{c:>11}" for c in cells))
    print()
    for mode in MODES:
        got = table.get(mode) or []
        if len(got) == len(COMMANDS):
            wrong = [cmd for (cmd, ask), res in zip(COMMANDS, got) if ask is not None and ran(res) == ask]
            check(f"{mode}: every command the rules name is asked about, and the others run", not wrong, wrong)
    sample = next((res for res in table.get("default") or [] if not ran(res)), "")
    print("what an asked command got back in -p:", sample[:200].replace("\n", " "))
finally:
    if not os.environ.get("KEEP_PRS_ASK"):
        import shutil
        shutil.rmtree(T, ignore_errors=True)
print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
