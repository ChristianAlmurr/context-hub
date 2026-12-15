#!/usr/bin/env python3
"""Does the memory help? The same five tasks with it and without it, graded by code.

  python3 eval/memory_proof.py                      a dry run: checks the proof itself, says what a run would do and cost at most
  python3 eval/memory_proof.py --run --budget 10    the real thing: starts Claude, and SPENDS MONEY, up to the budget given

One small repo (shop/), one store (memory.json) and five tasks (tasks.json). Four tasks each turn on one thing that only
the store says: a decision, a rule, a way that worked. The fifth needs nothing from it, so memory should make no
difference there: if it does, something else is being measured. Every session sees the whole store, not just the line it
needs, so finding the line is part of the test.

Two arms. "without" is the repo alone. "with" is the repo as a project has it: the kit installed, the store's lines
written through memwrite.py. Each session gets its own copy of the repo and its own empty home folder, so nothing of
yours (settings, memory, other projects) is in either arm, and nothing of yours is touched. checks.py grades what the
session left in the repo, and no model has a say in it.

The dry run starts no Claude. It proves that the proof could tell a difference: each check fails on the repo as it is and
passes on a right answer (solutions/), the line each task needs does reach a session by the kit's own start hook or is in
the file its index names, and neither the repo nor the prompt gives it away.

Five tasks and a few runs show a large effect or none. They don't measure a small one: read the report's counts as counts.
"""
import argparse, json, os, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
ARMS = ("without", "with")
TOOLS = "Read,Edit,Write,Glob,Grep,Bash(python3:*),Bash(grep:*),Bash(ls:*)"
TIMEOUT = 900
STORE = "shop"
SIGN_IN = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")  # a home folder of its own has no sign-in: it has to come from here


def load(name: str):
    return json.loads((HERE / name).read_text())


def home_env(home: Path) -> dict:
    """The environment of everything run here: a home folder of its own, and none of what this shell carries."""
    return {"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "en_US.UTF-8", "TMPDIR": os.environ.get("TMPDIR", "/tmp"), "AGENT_KIT_NO_SCHEDULE": "1",
            "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}


def ran(command, env, cwd=None, given=None):
    done = subprocess.run(list(map(str, command)), env=env, cwd=cwd, input=given, capture_output=True, text=True, timeout=180)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(map(str, command[:4]))} failed: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout


def prepare(space: Path, arm: str) -> tuple:
    """A home folder with the shop repo in it, as this arm has it. Gives (repo, environment)."""
    home = space / "home"
    repo = home / "projects" / STORE
    shutil.copytree(HERE / "shop", repo, ignore=shutil.ignore_patterns("__pycache__"))
    (home / ".gitconfig").write_text("[user]\n\tname = Proof\n\temail = proof@example.invalid\n[init]\n\tdefaultBranch = main\n")
    env = home_env(home)
    ran(["git", "init", "-q"], env, repo)
    ran(["git", "add", "-A"], env, repo)
    ran(["git", "commit", "-qm", "The shop"], env, repo)
    if arm == "with":
        ran(["sh", KIT / "install-store.sh", STORE, repo], env)
        for target, lines in load("memory.json").items():
            seen = ran([sys.executable, "scripts/memwrite.py", "read", target], env, repo)
            mark = next(word for line in seen.splitlines() if "HASH" in line for word in reversed(line.replace(":", " ").split()) if word != "HASH")
            ran([sys.executable, "scripts/memwrite.py", "write", target, "--expect", mark, "--agent", "main", "--why", "what earlier sessions learned", "--append"], env, repo, "\n".join(lines) + "\n")
        ran(["git", "add", "-A"], env, repo)
        ran(["git", "commit", "-qm", "Add the agent memory kit"], env, repo)
    return repo, env


def passes(task: str, repo: Path) -> tuple:
    done = subprocess.run([sys.executable, "-I", "-B", str(HERE / "checks.py"), task, str(repo)], capture_output=True, text=True, timeout=60)
    return done.returncode == 0, (done.stdout or done.stderr).strip().splitlines()[-1:] or [""]


def command(task: dict, args) -> list:
    out = ["claude", "-p", task["prompt"], "--output-format", "json", "--permission-mode", "acceptEdits", "--allowedTools", TOOLS,
           "--setting-sources", "user,project", "--no-session-persistence", "--max-budget-usd", f"{args.each:g}"]
    return out + (["--model", args.model] if args.model else [])


def dry(tasks: list, args) -> int:
    wrong = 0

    def said(ok: bool, text: str):
        nonlocal wrong
        wrong += 0 if ok else 1
        print(("ok    " if ok else "WRONG ") + text)

    with tempfile.TemporaryDirectory(prefix="memory-proof.") as made:
        space = Path(os.path.realpath(made))
        try:
            plain, _ = prepare(space / "without", "without")
            repo, env = prepare(space / "with", "with")
            start = json.loads(ran([sys.executable, "scripts/memory_context.py"], env, repo, '{"hook_event_name": "SessionStart"}'))["hookSpecificOutput"]["additionalContext"]
            store = "\n".join(p.read_text() for p in sorted((space / "with/home/agent-memory" / STORE / "project").glob("*.md")))
            bare = "\n".join(p.read_text(errors="replace") for p in sorted(plain.rglob("*")) if p.is_file() and ".git" not in p.relative_to(plain).parts)
            said(not (space / "without/home/agent-memory").exists() and not (plain / "CLAUDE.md").exists(), "the arm without memory has no store and no kit")
            for task in tasks:
                name, tell = task["id"], task["tell"]
                said(not passes(name, plain)[0], f"{name}: the check fails on the repo as it is")
                answer = space / f"answer-{name}"
                shutil.copytree(plain, answer)
                shutil.copytree(HERE / "solutions" / name, answer, dirs_exist_ok=True)
                good, why = passes(name, answer)
                said(good, f"{name}: and passes on a right answer" + ("" if good else f" ({why[0]})"))
                if tell:
                    said(tell in store and task["title"] in start, f"{name}: its line is in the store, and a session starts with its title")
                    said(tell not in bare and tell not in task["prompt"], f"{name}: neither the repo nor the prompt gives it away")
        finally:
            subprocess.run(["chflags", "-R", "nouchg", str(space)], capture_output=True)  # ORG.md is locked, even here
    count = len(tasks) * len(ARMS) * args.runs
    print(f"\nA run would start {count} Claude sessions: {len(tasks)} tasks, {len(ARMS)} arms, {args.runs} time{'s' if args.runs != 1 else ''} each, at most ${args.each:g} a session, so ${count * args.each:g} at most.")
    print("Each in its own copy of the repo and its own home folder, with a command like this:\n")
    print("  " + shlex.join(command(tasks[0], args)))
    print(f"\nTo run it: python3 eval/memory_proof.py --run --budget {count * args.each:g}, from agent-memory-kit/, with {' or '.join(SIGN_IN)} set.")
    print("Dry run: no Claude was started and nothing was spent." + (f" {wrong} of the proof's own checks are WRONG: fix those first." if wrong else ""))
    return 1 if wrong else 0


def live(tasks: list, args) -> int:
    count = len(tasks) * len(ARMS) * args.runs
    if args.budget is None or count * args.each > args.budget:
        raise SystemExit(f"This would start {count} sessions at up to ${args.each:g} each, ${count * args.each:g} in all. Say --budget {count * args.each:g} to allow that, or lower --runs or --each. Nothing was started.")
    if not any(os.environ.get(key) for key in SIGN_IN):
        raise SystemExit(f"Each session has a home folder of its own, where Claude isn't signed in: set {' or '.join(SIGN_IN)}. Nothing was started.")
    if not shutil.which("claude"):
        raise SystemExit("claude isn't on the PATH. Nothing was started.")
    rows, spent = [], 0.0
    for turn in range(args.runs):
        for task in tasks:
            for arm in ARMS if turn % 2 == 0 else ARMS[::-1]:  # neither arm is always first
                space = Path(os.path.realpath(tempfile.mkdtemp(prefix="memory-proof.")))
                try:
                    repo, env = prepare(space, arm)
                    env.update({key: os.environ[key] for key in SIGN_IN if os.environ.get(key)})
                    began, row = time.time(), {"task": task["id"], "arm": arm, "run": turn + 1}
                    try:
                        done = subprocess.run(command(task, args), cwd=repo, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)
                        said = json.loads(done.stdout)
                        row.update(ended=not said.get("is_error") and done.returncode == 0, cost=float(said.get("total_cost_usd") or 0), turns=said.get("num_turns"))
                    except (subprocess.TimeoutExpired, ValueError, AttributeError, TypeError) as error:
                        row.update(ended=False, cost=args.each, why=type(error).__name__)  # what it spent isn't known: counted as all it could
                    row["seconds"] = round(time.time() - began)
                    row["passed"] = passes(task["id"], repo)[0]
                finally:
                    subprocess.run(["chflags", "-R", "nouchg", str(space)], capture_output=True)
                    shutil.rmtree(space, ignore_errors=True)
                rows.append(row)
                spent += row["cost"]
                print(f"{row['task']:<18} {arm:<8} {'passed' if row['passed'] else 'failed'}{'' if row['ended'] else ' (the session did not end well)'}  ${row['cost']:.2f}", flush=True)
                if not rows[0]["ended"] and len(rows) == 1:
                    raise SystemExit("The first session didn't end well, so the rest were not started. Run its command by hand to see why.")
    print(f"\n{'task':<18} {'without':>8} {'with':>8}")
    for task in [*tasks, None]:
        of = [[r for r in rows if r["arm"] == arm and (not task or r["task"] == task["id"])] for arm in ARMS]
        print(f"{task['id'] if task else 'all':<18} " + " ".join(f"{sum(r['passed'] for r in some)}/{len(some)}".rjust(8) for some in of))
    print(f"\nSpent about ${spent:.2f}. These are counts of a few runs, not a measure of a small effect.")
    if args.out:
        Path(args.out).write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "model": args.model, "rows": rows}, indent=1) + "\n")
        print(f"Every session's row is in {args.out}.")
    return 0


def main() -> int:
    ask = argparse.ArgumentParser(description="The same tasks with and without the memory. A dry run unless --run is given.")
    ask.add_argument("--run", action="store_true", help="start Claude and spend money (needs --budget)")
    ask.add_argument("--budget", type=float, help="the most the whole run may cost, in dollars")
    ask.add_argument("--each", type=float, default=0.5, help="the most one session may cost, in dollars (0.5)")
    ask.add_argument("--runs", type=int, default=3, help="times each task runs in each arm (3)")
    ask.add_argument("--model", help="the model, else Claude Code's default")
    ask.add_argument("--task", action="append", help="only this task (may be given again)")
    ask.add_argument("--out", help="write every session's row to this file")
    args = ask.parse_args()
    tasks = [t for t in load("tasks.json") if not args.task or t["id"] in args.task]
    if not tasks or args.runs < 1 or args.each <= 0:
        ask.error("no task of that name" if not tasks else "--runs and --each have to be above 0")
    return live(tasks, args) if args.run else dry(tasks, args)


if __name__ == "__main__":
    sys.exit(main())
