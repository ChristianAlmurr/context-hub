#!/usr/bin/env python3
"""Offline checks of the Dream Catcher: no Claude session and no server but one this script runs in itself.

- Its verdicts and its changes to ORG.md and Steering are read by one function each (catcher_verdicts.parse and
  parse_changes) for the session's check and for the hub, and what the person keeps (a secret value, a need that takes
  a credential, a login or a payment) allows only "leave". Everything else is the catcher's to decide.
- The kit's guard still stops every person command in an ordinary session: approve, reject, dismiss, withdraw, forget,
  apply --yours. The catcher's session runs under the same guard.
- The hub carries out a finished run's verdicts through its own functions (a tick, the kit's approve, reject and done, an
  inbox file taken out and an ORG.md change made through the kit's memwrite, the kit's own pass over the ticked ORG.md
  items with the lock lifted and set again), writes each down as it goes with who decided and why, never does one twice,
  carries on after a crash, leaves a store a dream holds alone, and with the switch off only recommends until the person
  accepts. A proposal is applied only when no item in it waits on the person, and dismissed when every item was decided
  no; the apply session, the fixer, the session for what waits and the dismissal are stubbed here.
- The routes are the person's: refused without the owner's login.
- dream-catcher-install.sh makes a store through the kit's installer (in a temporary home).
The store is a throwaway project (tests/instance.py), removed at the end.
Run: /usr/bin/python3 tests/catcher_check.py (with the six HUB_* variables of a second instance, as for the other tests)
"""
import asyncio, http.client, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from instance import HOME, KIT, NAME, quiet_alert, remove_project, sweep, write_dream  # noqa: E402  (refuses the installed hub)
import catcher_verdicts as verdicts  # noqa: E402
import hub_catcher as catcher  # noqa: E402
import hub_data as hub  # noqa: E402

fails = 0
APP = Path(__file__).resolve().parent.parent


def refused(work) -> bool:
    try:
        work()
    except hub.Refused:
        return True
    return False


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    fails += 0 if ok else 1


# ── verdicts: one reader, and what only the person decides ──
item = lambda **kw: {"kind": "proposal", "text": "", "details": [], "file": "project/gotchas.md", "action": "add", "section_kind": "", **kw}
cases = [
    ("an ordinary added line", item(text='1. project/gotchas.md — add — "- [2026-11-20] Builds need the lock"'), ""),
    ("ORG.md is the catcher's to decide now", item(file="ORG.md", section_kind="yours", action="edit"), ""),
    ("so is Steering", item(file="Steering", section_kind="yours"), ""),
    ("an unchecked fact", item(section_kind="unchecked"), ""),
    ("a deletion", item(action="delete"), ""),
    ("a decision", item(file="project/decisions.md", text="Decision: ship on Tuesdays"), ""),
    ("a line about where a credential lives", item(text="The deploy token lives in the keychain"), ""),
    ("a line about money", item(text="The invoice export rounds to cents"), ""),
    ("a line holding a secret value", item(text="The key is sk-abcdefghijklmnopqrstuv"), "it holds what looks like a secret value"),
    ("a need only the person can meet: a credential", {"kind": "need", "who": "you", "text": "The deploy key has expired · yours: a credential", "details": []},
     "only you can: it needs a credential, a login or a payment"),
    ("a need only the person can meet: a payment", {"kind": "need", "who": "you", "text": "The domain renewal payment failed", "details": []},
     "only you can: it needs a credential, a login or a payment"),
    ("a need marked yours that needs no credential", {"kind": "need", "who": "you", "text": "Playwright's browsers need reinstalling · yours: system settings", "details": []}, ""),
    ("a need an agent can fix", {"kind": "need", "who": "agent", "text": "The README names a script that is gone", "details": []}, ""),
    ("an inbox proposal for ORG.md", {"kind": "inbox", "text": "Propose: ORG.md should say X", "details": []}, ""),
    ("an inbox file holding a secret value", {"kind": "inbox", "text": "token ghp_abcdefghijklmnopqrstuvwxyz", "details": []}, "it holds what looks like a secret value"),
]
for label, it, want in cases:
    check(f"held back: {label}", verdicts.held_back(it) == want, verdicts.held_back(it))
check("a need may be done, an inbox file only accepted or rejected", verdicts.allowed({"kind": "need"}) == ["approve", "reject", "done", "leave"]
      and verdicts.allowed({"kind": "inbox"}) == ["approve", "reject", "leave"] and verdicts.allowed({"kind": "left", "held": "x"}) == ["leave"])

manifest = {"items": [{"key": "a", "kind": "proposal", "held": ""}, {"key": "b", "kind": "need", "held": "only you can: it needs a credential, a login or a payment"},
                      {"key": "c", "kind": "need", "held": ""}], "stores": [{"name": "s1"}]}
line = lambda key, verdict, reason="It is true and useful.", evidence="read gotchas.md:3": json.dumps({"key": key, "verdict": verdict, "reason": reason, "evidence": evidence})
found, problems = verdicts.parse(manifest, "\n".join([line("a", "approve"), line("b", "leave"), line("c", "done")]))
check("a full set of verdicts reads with no problem", problems == [] and {k: v["verdict"] for k, v in found.items()} == {"a": "approve", "b": "leave", "c": "done"}, str(problems))
for label, text, words in (
        ("an item held for the person can only be left", "\n".join([line("a", "approve"), line("b", "done"), line("c", "reject")]), "can only be left for the person"),
        ("done on a proposal item", "\n".join([line("a", "done"), line("b", "leave"), line("c", "reject")]), "must be one of approve, reject, leave"),
        ("an unknown key", "\n".join([line("a", "approve"), line("b", "leave"), line("c", "reject"), line("zz", "approve")]), "isn't the key of an item"),
        ("an item said twice", "\n".join([line("a", "approve"), line("a", "reject"), line("b", "leave"), line("c", "reject")]), "has a verdict already"),
        ("a missing item", "\n".join([line("a", "approve"), line("b", "leave")]), "1 items have no verdict yet: c"),
        ("a reason over two lines", "\n".join([line("a", "approve", "one\ntwo"), line("b", "leave"), line("c", "reject")]), "reason must be one line"),
        ("no evidence", "\n".join([line("a", "approve", evidence=""), line("b", "leave"), line("c", "reject")]), "evidence must be one line"),
        ("a verdict that isn't one", "\n".join([line("a", "approve"), line("b", "leave"), line("c", "tick")]), "must be one of approve, reject, done, leave"),
        ("a line that isn't JSON", "\n".join(["{nope", line("a", "approve"), line("b", "leave"), line("c", "reject")]), "isn't JSON")):
    check(f"refused: {label}", any(words in p for p in verdicts.parse(manifest, text)[1]), str(verdicts.parse(manifest, text)[1]))

change = lambda **kw: json.dumps({"store": "s1", "file": "ORG.md", "action": "add", "line": "- Keep it short.", "reason": "The owner said so twice.", "evidence": "s-1, s-4", **kw})
found, problems = verdicts.parse_changes(manifest, "\n".join([change(), change(file="STEERING.md", action="edit", old="- Old.", line="- New."), change(action="delete", old="- Gone.", line=None)]))
check("changes to ORG.md and Steering read with no problem, each with a key", problems == [] and [c["key"] for c in found] == ["c:s1:1", "c:s1:2", "c:s1:3"], str(problems))
for label, text, words in (
        ("a store that isn't in the run", change(store="elsewhere"), "store must be the name of a store"),
        ("a file that isn't ORG.md or STEERING.md", change(file="project/gotchas.md"), "file must be one of ORG.md, STEERING.md"),
        ("an edit with no old entry", change(action="edit"), "old is missing"),
        ("a line that isn't an entry", change(line="Keep it short."), "must be one entry"),
        ("two entries at once", change(line="- One.\n- Two."), "must be one entry"),
        ("a secret value", change(line="- The key is sk-abcdefghijklmnopqrstuv"), "secret value"),
        ("no evidence", change(evidence=""), "evidence must be one line")):
    check(f"a change refused: {label}", any(words in p for p in verdicts.parse_changes(manifest, text)[1]), str(verdicts.parse_changes(manifest, text)[1]))

run_dir = Path(tempfile.mkdtemp(prefix="catcher-run.", dir=f"/private/tmp/claude-{os.getuid()}"))
try:
    (run_dir / "manifest.json").write_text(json.dumps(manifest))
    (run_dir / "verdicts.jsonl").write_text("\n".join([line("a", "approve"), line("b", "leave")]))
    (run_dir / "changes.jsonl").write_text(change(file="README.md") + "\n")
    ran = subprocess.run(["/usr/bin/python3", str(APP / "catcher_verdicts.py"), "check", str(run_dir)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    check("the session's check names what is wrong and doesn't finish", ran.returncode == 1 and "no verdict yet: c" in ran.stdout and "report.md is missing" in ran.stdout
          and "changes.jsonl line 1" in ran.stdout and not (run_dir / "finished.json").exists(), ran.stdout)
    (run_dir / "verdicts.jsonl").write_text("\n".join([line("a", "approve"), line("b", "leave"), line("c", "reject")]) + "\n")
    (run_dir / "changes.jsonl").write_text(change() + "\n")
    (run_dir / "report.md").write_text("1 approved, 1 rejected, 1 left for you.\n")
    ran = subprocess.run(["/usr/bin/python3", str(APP / "catcher_verdicts.py"), "check", str(run_dir)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    done = json.loads((run_dir / "finished.json").read_text()) if (run_dir / "finished.json").exists() else {}
    check("with everything right, the check finishes the run, with nothing of the hub's loaded", ran.returncode == 0 and "finished" in ran.stdout and done.get("verdicts") == 3 and done.get("changes") == 1, ran.stdout + ran.stderr)
finally:
    shutil.rmtree(run_dir, ignore_errors=True)

# ── the kit's guard still stops the person's commands in an ordinary session ──
guard = KIT / "scripts" / "guard_memory.py"
for command in ("python3 scripts/dream_proposal.py approve 'old.sh'", "python3 scripts/dream_proposal.py reject 'old.sh'", "amk proposal dismiss 2026-11-20-proposal.md",
                "python3 scripts/dream_proposal.py dismiss 2026-11-20-proposal.md", "python3 scripts/dream_proposal.py withdraw 'x'", "python3 scripts/dream_proposal.py forget 'x'",
                "python3 scripts/dream_apply.py --yours", "cd ~/agent-memory/x && python3 ~/tools/agent-memory-kit/scripts/dream_proposal.py approve x",
                "chflags nouchg ~/agent-memory/x/ORG.md"):
    ran = subprocess.run(["python3", str(guard)], input=json.dumps({"tool_input": {"command": command}, "cwd": str(HOME)}), capture_output=True, text=True)
    check(f"the guard stops: {command}", ran.returncode == 2 and "Blocked" in ran.stderr, f"{ran.returncode} {ran.stderr[:200]}")
ran = subprocess.run(["python3", str(guard)], input=json.dumps({"tool_input": {"command": f"/usr/bin/python3 {APP / 'catcher_verdicts.py'} check /tmp/x"}, "cwd": str(HOME)}), capture_output=True, text=True)
check("and lets the catcher's own check through", ran.returncode == 0, ran.stderr)
settings = json.loads(hub.HUB_SETTINGS.read_text()) if hub.HUB_SETTINGS.exists() else None
flags = hub.catcher_flags()
check("a catcher session carries the hub session's guard and its own rules", flags[0] == "--dangerously-skip-permissions" and "You are the Dream Catcher" in flags[2] and hub.HUB_BRIEF in flags[2]
      and "changes.jsonl" in flags[2] and (settings is None or any("guard_memory.py" in h["command"] for e in settings["hooks"]["PreToolUse"] for h in e["hooks"])))

# ── carrying out verdicts, in a throwaway project ──
sweep()
repo, store = HOME / "projects" / NAME, HOME / "agent-memory" / NAME
real = {"scope": catcher.scope, "auto": catcher.auto, "apply": hub.apply_dream, "runs": catcher.RUNS, "own": catcher.own_store, "dreamer": hub.kit.dreamer,
        "fix": hub.start_fix, "session": hub.waiting_session, "dismiss": hub.dismiss_dream}
applied, fixed, sessions, dismissed = [], [], [], []
git = lambda *args: subprocess.run(["git", "-C", str(store), *args], capture_output=True, text=True).stdout
locked = lambda path: bool(os.stat(path).st_flags & 0x2)  # UF_IMMUTABLE
try:
    made = hub.create_project({"name": NAME})
    quiet_alert(NAME)
    check("a throwaway project is made", (store / "ORG.md").exists(), str(made))
    # The line the ORG.md item of the dream replaces, put in by hand as the person would, and committed.
    subprocess.run(["chflags", "nouchg", str(store / "ORG.md")], check=True)
    with open(store / "ORG.md", "a") as org:
        org.write("\n- Keys live in ~/.keys · never in a repo.\n")
    git("commit", "-q", "-m", "memory(human): principles edited by hand", "--", "ORG.md")
    subprocess.run(["chflags", "uchg", str(store / "ORG.md")], check=True)
    today = time.strftime("%Y-%m-%d")
    agent_need = f"The README names a script that is gone · evidence: s-1 · fix: {NAME} — drop the line about old.sh"
    yours_need = "The deploy key has expired · evidence: s-2 · yours: a credential"
    proposal = write_dream(repo, f"""# Dream {{DAY}} — 4 sessions, 4 proposed changes

## Summary
A dream written for this test.

## Needs you
- {agent_need}
- {yours_need}

## Proposed changes (tick to approve)
- [ ] 1. project/gotchas.md — add — "- [{today}] The export hangs on empty input → pass --allow-empty (checked: ran it)"
      why: two sessions lost time · seen: 2/4 sessions · cost: ~6 · evidence: a1b2c3d4
- [ ] 2. project/gotchas.md — add — "- [{today}] The importer is slow"
      why: one session said so · seen: 1/4 sessions · cost: ~1 · evidence: e5f6a7b8
- [ ] 3. project/decisions.md — add — "Decision: releases go out on Tuesdays. Why: the team is in. (by Sam)"
      why: the person decided it · seen: 1/4 sessions · cost: ~0 · evidence: c9d0e1f2

## ORG.md and Steering (yours to change)
- [ ] 4. ORG.md — edit — "- Keys live in the keychain, never in a repo."
      why: the folder the line names is gone · evidence: ls
      replaces: "- Keys live in ~/.keys · never in a repo."

## Trend
Nothing to compare.
""")
    (store / "inbox").mkdir(exist_ok=True)
    inbox = store / "inbox" / f"{today}-scout.md"
    inbox.write_text("The importer's fixtures belong in project/importer.md.\n")
    git("add", "inbox")
    git("commit", "-q", "-m", "memory: snapshot of scratchpads and inbox", "--", "inbox")
    catcher.scope = lambda: [store]
    catcher.own_store = lambda: None
    catcher.RUNS = Path(tempfile.mkdtemp(prefix="catcher-runs.", dir=f"/private/tmp/claude-{os.getuid()}"))
    hub.apply_dream = lambda name, body: applied.append((name, body["file"])) or {"ids": ["00000000"]}
    hub.start_fix = lambda name: fixed.append(name) or {"ok": True}
    hub.waiting_session = lambda name, body: sessions.append(name) or {"ids": ["11111111"]}
    found = catcher.gather()
    check("what waits is listed: four proposal items, two needs, one inbox file", sorted(i["kind"] for i in found["items"]) == ["inbox"] + ["need"] * 2 + ["proposal"] * 4, str([i["kind"] for i in found["items"]]))
    held = {i.get("n"): i["held"] for i in found["items"] if i["kind"] == "proposal"}
    check("no proposal item is held for the person: decisions and ORG.md are the catcher's to decide", held == {1: "", 2: "", 3: "", 4: ""}, str(held))
    check("the need that needs a credential is held, the agent's not", {i["who"]: i["held"] for i in found["items"] if i["kind"] == "need"} == {"agent": "", "you": "only you can: it needs a credential, a login or a payment"})

    def fake_run(found, said, auto, changes=()):
        """A finished run without a session: the manifest, the session's verdicts, changes and report, and the session's check."""
        catcher.auto = lambda: auto
        run = time.strftime("%Y%m%d-%H%M%S") + f"-{len(list(catcher.RUNS.iterdir()))}"
        folder = catcher.RUNS / run
        folder.mkdir()
        (folder / "manifest.json").write_text(json.dumps({**found, "run": run, "history": [], "acting": auto}))
        (folder / "run.json").write_text(json.dumps({"id": run, "started": time.time(), "sid": None}))
        (folder / "verdicts.jsonl").write_text("\n".join(json.dumps({"key": i["key"], "verdict": said(i), "reason": f"Because {i['kind']}.", "evidence": "read it"}) for i in found["items"]) + "\n")
        if changes:
            (folder / "changes.jsonl").write_text("\n".join(json.dumps({"store": NAME, "reason": "A test change.", "evidence": "the test", **c}) for c in changes) + "\n")
        (folder / "report.md").write_text("A report.\n")
        check("the run's check passes", verdicts.check(folder) == [], str(verdicts.check(folder)))
        return run, folder

    text_of = lambda: (store / "dreams" / proposal).read_text()
    ticked = lambda n: f"- [x] {n}." in text_of()
    need_state = lambda words: next((e.get("state", "open") for e in json.loads((store / "dreams" / "needs.json").read_text())["needs"] if words in e["text"]), "closed")
    org = lambda: (store / "ORG.md").read_text()

    # a run with the switch on: it decides everything but the credential, and asks for two ORG.md changes (one can't be made)
    choose = lambda i: "leave" if i["held"] else {1: "approve", 2: "reject", 3: "approve", 4: "approve"}.get(i.get("n"), "approve")
    run, folder = fake_run(found, choose, True, changes=[{"file": "ORG.md", "action": "add", "line": "- Answers stay short."},
                                                        {"file": "ORG.md", "action": "delete", "old": "- A line that is not there."}])
    acts_before = hub.ACTIONS.read_text().splitlines() if hub.ACTIONS.exists() else []
    commits_before = len(git("log", "--format=%H").split())
    catcher.settle(run)
    rows = catcher.results(folder)
    check("items 1, 3 and 4 are ticked, by the hub's own tick; 2 is not", ticked(1) and not ticked(2) and ticked(3) and ticked(4), text_of())
    check("the agent's need is approved for the fixer through the kit, and the fixer is started for it", need_state("old.sh") == "approved" and fixed == [NAME], str(fixed))
    check("the credential is left open", need_state("deploy key") == "open")
    check("the inbox file is taken out through the kit: logged in CHANGELOG.md and committed", not inbox.exists() and f"inbox/{inbox.name}" in (store / "CHANGELOG.md").read_text()
          and not git("status", "--porcelain", "--", "inbox").strip(), git("status", "--porcelain"))
    check("the approved ORG.md item went through the kit's own pass: written, and ORG.md locked again", "- Keys live in the keychain, never in a repo." in org()
          and "~/.keys" not in org() and locked(store / "ORG.md") and rows.get(f"yours:{NAME}", {}).get("result") == "done", str(rows.get(f"yours:{NAME}")))
    check("the ORG.md change it asked for is made, logged and committed, and ORG.md is locked again", "- Answers stay short." in org() and locked(store / "ORG.md")
          and rows[f"c:{NAME}:1"]["result"] == "done" and "| ORG.md | human | dream-catcher | Dream Catcher: A test change." in (store / "CHANGELOG.md").read_text(), str(rows.get(f"c:{NAME}:1")))
    check("a change that can't be made says why and changes nothing", rows[f"c:{NAME}:2"]["result"] == "failed" and rows[f"c:{NAME}:2"]["said"], str(rows.get(f"c:{NAME}:2")))
    check("nothing is left uncommitted in the store", not git("status", "--porcelain", "--", "ORG.md", "CHANGELOG.md", "INDEX.md", "project", "inbox").strip(), git("status", "--porcelain"))
    check("every item has its result, and only the credential waits", sorted(r["result"] for k, r in rows.items() if k[:2] in ("p:", "n:", "i:")) == ["done"] * 6 + ["left"]
          and json.loads((folder / "settled.json").read_text())["waiting"] == 1, str(rows))
    check("with every proposal item decided and some ticked, the proposal is applied", applied == [(NAME, proposal)], str(applied))
    new_acts = [json.loads(l) for l in hub.ACTIONS.read_text().splitlines()[len(acts_before):]]
    check("each act is logged as the Dream Catcher's, with its reason", {"approve", "tick", "inbox", "principles", "yours", "apply", "fix"} <= {a["action"] for a in new_acts}
          and all(a["by"] == "dream-catcher" for a in new_acts), str(sorted(a["action"] for a in new_acts)))
    recent = hub.recent_actions(NAME, store)
    check("and Done in your name says it was the Dream Catcher", any(r.get("by") == "dream-catcher" and r["what"] == "Approved a fix" for r in recent) and any(r.get("by") == "dream-catcher" and r["what"].startswith("Ticked") for r in recent), str(recent[:3]))
    report = (folder / "report.md").read_text()
    check("the report keeps the session's words and adds what the hub carried out, store by store", report.startswith("A report.") and catcher.HUB_REPORT in report and f"**{NAME}**" in report
          and "Answers stay short" in report, report[-600:])
    check("the store's history grew by one commit per change", len(git("log", "--format=%H").split()) > commits_before)
    before = (text_of(), (folder / "results.jsonl").read_text(), hub.ACTIONS.read_text(), org())
    (folder / "settled.json").unlink()
    catcher.settle(run)
    check("carrying out the same run again does nothing twice", (text_of(), (folder / "results.jsonl").read_text(), hub.ACTIONS.read_text(), org()) == before and applied == [(NAME, proposal)] and fixed == [NAME])

    # the switch off: a new inbox file and a change, only recommended until the person accepts; a crash halfway is carried on
    inbox2 = store / "inbox" / f"{today}-second.md"
    inbox2.write_text("The importer is slow on Mondays.\n")
    found = catcher.gather()
    check("what was decided is no longer listed: the credential and the new inbox file wait", sorted(i["kind"] for i in found["items"]) == ["inbox", "need"], str([(i["kind"], i.get("text", "")[:30]) for i in found["items"]]))
    run, folder = fake_run(found, lambda i: "leave" if i["held"] else "reject", False, changes=[{"file": "ORG.md", "action": "add", "line": "- Mondays are slow."}])
    first = next(i for i in found["items"] if i["kind"] == "inbox")
    (folder / "results.jsonl").write_text('{"key": "n:cut')
    catcher.settle(run)
    rows = catcher.results(folder)
    check("with the switch off nothing is done: the inbox file and the change are recommended, the credential left", inbox2.exists() and "Mondays are slow" not in org()
          and rows[first["key"]]["result"] == "recommended" and rows[f"c:{NAME}:1"]["result"] == "recommended" and sum(1 for r in rows.values() if r["result"] == "left") == 1, str(rows))
    said = catcher.accept({"run": run})
    rows = catcher.results(folder)
    check("Accept all recommended carries them out as the person's", said["said"].startswith("2 recommended") and not inbox2.exists() and "- Mondays are slow." in org()
          and rows[first["key"]]["by"] == "" and locked(store / "ORG.md"), str(said))
    yours = next(i["key"] for i in found["items"] if i["kind"] == "need")
    check("approving a need only the person can put right is refused", refused(lambda: catcher.decide({"run": run, "key": yours, "verdict": "approve"})))
    check("the person marks it done", catcher.decide({"run": run, "key": yours, "verdict": "done"})["result"] == "done" and "deploy key" not in (store / "dreams" / "needs.json").read_text())

    # what earlier proposals left waiting: listed, carried out after the pass, or taken back
    left = catcher.left_items(store, {"left": [{"from": "2026-01-01-proposal.md", "id": "abc", "item": "1. project/x.md — add — \"- y\"", "waiting": "a session", "detail": []},
                                               {"from": "2026-01-01-proposal.md", "id": "def", "item": "2. ORG.md — add — \"- z\"", "waiting": None, "detail": []}]})
    check("an approved item an earlier proposal left for a session is listed; one going to the next dream is not", [i["key"] for i in left] == [f"l:{NAME}:2026-01-01-proposal.md:abc"])
    folder3 = catcher.RUNS / "left"
    folder3.mkdir()
    catcher.note(folder3, left[0]["key"], "approve", "done", "x")
    catcher.sessions_ready(folder3, {"items": left}, "dream-catcher")
    catcher.sessions_ready(folder3, {"items": left}, "dream-catcher")
    check("and a session is started for it, once", sessions == [NAME], str(sessions))

    # a proposal whose every item was decided no, with nothing ticked, is dismissed: there is nothing to apply
    spare = store / "dreams" / "2026-01-02-proposal.md"
    spare.write_text("# Dream\n\n## Proposed changes (tick to approve)\n- [ ] 1. project/gotchas.md — add — \"- [2026-01-02] x\"\n      why: test\n")
    hub.dismiss_dream = lambda name, body, by="", why="": dismissed.append((name, body["file"], by)) or {"said": "Dismissed."}
    pid = hub.parse_proposal(spare.read_text())["sections"][0]["items"][0]["id"]
    folder4 = catcher.RUNS / "dismiss"
    folder4.mkdir()
    gone = {"items": [{"key": "p:x", "kind": "proposal", "store": NAME, "proposal": spare.name, "id": pid}]}
    catcher.note(folder4, "p:x", "reject", "done", "x")
    catcher.apply_ready(folder4, gone, "")
    check("Accept all doesn't dismiss a proposal: the person does that from Dreams", dismissed == [])
    catcher.apply_ready(folder4, gone, "dream-catcher")
    check("the catcher's pass dismisses it, once", dismissed == [(NAME, spare.name, "dream-catcher")] and catcher.results(folder4)[f"apply:{NAME}:{spare.name}"]["verdict"] == "dismiss")
    catcher.apply_ready(folder4, gone, "dream-catcher")
    check("and not twice", len(dismissed) == 1)
    folder5 = catcher.RUNS / "20270101-000002"
    folder5.mkdir()
    unlisted = {"items": [], "stores": [{"name": NAME, "proposal": spare.name}]}
    catcher.apply_ready(folder5, unlisted, "dream-catcher")
    check("an open proposal the manifest lists no item of is left alone while a line in it is undecided", catcher.results(folder5) == {}, str(catcher.results(folder5)))
    spare.write_text(spare.read_text().replace("- [ ]", "- [x]"))
    catcher.apply_ready(folder5, unlisted, "dream-catcher")
    check("and applied once every line in it is ticked", catcher.results(folder5).get(f"apply:{NAME}:{spare.name}", {}).get("verdict") == "apply", str(catcher.results(folder5)))
    spare.write_text("# Dream\n\nNothing to propose.\n")
    folder6 = catcher.RUNS / "20270101-000003"
    folder6.mkdir()
    catcher.apply_ready(folder6, unlisted, "dream-catcher")
    check("one that proposes nothing is dismissed", catcher.results(folder6).get(f"apply:{NAME}:{spare.name}", {}).get("verdict") == "dismiss", str(catcher.results(folder6)))
    spare.unlink()

    # a store a dream holds is left alone, at the start and when a verdict would be carried out
    hub.kit.dreamer = lambda s: "A dream (test) holds this memory."
    found = catcher.gather()
    check("a store a dream holds is skipped, with why", found["items"] == [] and found["skipped"] == [{"store": NAME, "why": "A dream (test) holds this memory."}], str(found["skipped"]))
    check("and a verdict for it waits", catcher.carry_out({"store": NAME, "kind": "need", "text": agent_need}, "reject", "dream-catcher", "x")[0] == "skipped" and need_state("old.sh") == "approved")
    hub.kit.dreamer = real["dreamer"]

    where = subprocess.run(["python3", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import dream_apply; print(dream_apply.DREAM_MD)", str(KIT / "scripts")],
                           cwd=repo, env=hub.kit.for_repo_env(store), capture_output=True, text=True)
    check("approved Steering goes into the project's own dream.md, never the kit's", where.stdout.strip() == str(repo / ".claude" / "commands" / "dream.md"), where.stdout + where.stderr[-300:])

    # its sessions close by themselves once their work is over, and only then
    keep = {k: getattr(hub, k) for k in ("tmux_sessions", "sessions_state", "typed_now", "finish_close", "transcript_of", "known_proposal", "dream_running")}
    keep_event, now, mine = hub.status.read_event, time.time(), {}
    closed, typed, live, events, rows_now = [], set(), set(), {}, {}
    runs_before, catcher.RUNS = catcher.RUNS, Path(tempfile.mkdtemp(prefix="catcher-close.", dir=f"/private/tmp/claude-{os.getuid()}"))
    try:
        hub.META.mkdir(parents=True, exist_ok=True)
        hub.tmux_sessions = lambda: set(live)
        hub.sessions_state = lambda: list(rows_now.values())
        hub.typed_now = lambda target: "half a thought" if target[4:] in typed else ""
        hub.transcript_of = lambda sid: None
        hub.known_proposal = lambda s, name: {"state": "open" if "open" in name else "applied"}
        hub.status.read_event = lambda sid: events.get(sid, {})

        def shut(sid, said="", tree=False):
            closed.append(sid)
            live.discard(f"hub-{sid}")
            mine[sid]["closed"] = {"at": time.time()}
            (hub.META / f"{sid}.json").write_text(json.dumps(mine[sid]))
        hub.finish_close = shut
        folder7 = catcher.RUNS / "20270102-000001"
        folder7.mkdir()
        (folder7 / "manifest.json").write_text(json.dumps({"items": []}))
        (folder7 / "report.md").write_text("A report.\n")

        def session(sid, step, ago=600, state="finished", alive=True, event="finished", prompts=1, running=0, asks=False, **meta):
            mine[sid] = {"id": sid, "kind": "claude", "title": "t", "project": NAME, "created": now - 90000, **meta}
            (hub.META / f"{sid}.json").write_text(json.dumps(mine[sid]))
            events[sid] = {"at": now - ago, "state": event}
            rows_now[sid] = {"id": sid, "state": state, "asks": asks, "agents": {"prompts": prompts, "running": running}}
            if alive:
                live.add(f"hub-{sid}")
            if step == "run":
                (folder7 / "run.json").write_text(json.dumps({"id": folder7.name, "started": now - 90000, "sid": sid}))
            else:
                catcher.note(folder7, step, "apply", "done", "A session is applying it.", sid=sid)
        a = lambda k, name="p": f"apply:{NAME}:{k}-{name}.md"
        session("c0000001", "run")
        session("c0000002", a(2)); session("c0000003", a(3), state="working", event="working"); session("c0000004", a(4), state="needs", event="needs")
        session("c0000005", a(5), state="error"); session("c0000006", a(6), ago=30); session("c0000007", a(7), prompts=2)
        session("c0000008", a(8), prompts=2, ago=4000); session("c0000009", a(9), asks=True); session("c000000a", a(10)); typed.add("c000000a")
        session("c000000b", a(11), alive=False); session("c000000c", a(12), alive=False, event="working"); session("c000000d", a(13, "open"))
        session("c000000e", a(14), resumed=now - 60); session("c000000f", a(15), running=1); session("c0000010", f"session:{NAME}")
        mine["c0000011"] = {"id": "c0000011", "kind": "claude", "title": "yours", "project": NAME, "created": now - 90000}
        (hub.META / "c0000011.json").write_text(json.dumps(mine["c0000011"])); live.add("hub-c0000011")
        did = catcher.tidy()
        check("its own session waits for the run to finish: quiet for ten minutes, it stays", "c0000001" not in did, str(did))
        check("done sessions it opened close: an apply, a session for what waits, one ended with the Mac", {"c0000002", "c0000010", "c000000b", "c000000d"} <= set(did), str(did))
        check("one that works, asks permission, stopped on an error, just finished or has an agent running stays", not {"c0000003", "c0000004", "c0000005", "c0000006", "c000000f"} & set(did), str(did))
        check("one you wrote in, resumed, are typing in or that asks something isn't closed under you", not {"c0000007", "c000000e", "c000000a", "c0000009"} & set(did), str(did))
        check("one you wrote in closes an hour after its last word", "c0000008" in did, str(did))
        check("one the Mac cut off mid-work is left to be resumed", "c000000c" not in did, str(did))
        check("a session the catcher didn't open is never touched", "c0000011" not in did)
        check("the run says what became of each", catcher.results(folder7)[a(2)]["said"].startswith("Applied.") and "still open" in catcher.results(folder7)[a(13, "open")]["said"]
              and "Applied. Its session closed by itself." in (folder7 / "report.md").read_text(), str(catcher.results(folder7)))
        (folder7 / "finished.json").write_text("{}")
        check("once the run has finished, its own session closes", catcher.tidy() == ["c0000001"])
        check("and nothing closes twice", catcher.tidy() == [])

        # and a run starts by itself when something new waits
        live.clear()
        hub.dream_running = lambda name, live_: False
        (folder7 / "settled.json").write_text(json.dumps({"at": 1, "waiting": 0}))
        waits = {"key": "n:new", "kind": "need", "held": ""}
        gather, catcher.gather = catcher.gather, lambda: {"stores": [], "items": [waits], "skipped": []}
        try:
            catcher.auto = lambda: True
            check("with something new waiting, a run is due", catcher.due())
            catcher.auto = lambda: False
            check("not while it may only recommend", not catcher.due())
            catcher.auto = lambda: True
            catcher.SETTINGS["dream_catcher_start"] = False
            check("nor when the config leaves starting to you", not catcher.due())
            catcher.SETTINGS.pop("dream_catcher_start")
            live.add("hub-c000000c")
            check("nor while a session of the last run is open", not catcher.due())
            live.clear()
            hub.dream_running = lambda name, live_: True
            check("nor while a project dreams", not catcher.due())
            hub.dream_running = lambda name, live_: False
            waits["held"] = "only you can"
            check("nor for what only you can do", not catcher.due())
            waits["held"] = ""
            catcher.note(folder7, "n:new", "leave", "left", "Left for you.")
            check("nor for what a run has looked at", not catcher.due())
            catcher.note(folder7, "n:new", "approve", "skipped", "Not done now.")
            check("but again for what a run had to skip", catcher.due())
            (folder7 / "run.json").write_text(json.dumps({"id": folder7.name, "started": time.time() - 3600, "sid": "c0000001"}))
            check("and never twice within 12 hours", not catcher.due())
        finally:
            catcher.gather = gather
    finally:
        for sid in mine:
            (hub.META / f"{sid}.json").unlink(missing_ok=True)
        for k, v in keep.items():
            setattr(hub, k, v)
        hub.status.read_event = keep_event
        shutil.rmtree(catcher.RUNS, ignore_errors=True)
        catcher.RUNS = runs_before

    # the summary the sidebar polls
    s = catcher.summary()
    check("the sidebar's summary names the latest run and what waits", s["run"] == run and s["phase"] == "settled" and isinstance(s["waiting"], int), str(s))
    listed = catcher.RUNS / run / "manifest.json"
    manifest = json.loads(listed.read_text())
    under = ['why: it holds · evidence: none', 'replaces: "- the line as it was"']
    listed.write_text(json.dumps({**manifest, "items": [{**manifest["items"][0], "details": under}, *manifest["items"][1:]]}))
    check("the page gets each item with the lines under it, which say what a change replaces", catcher.page()["run"]["items"][0]["details"] == under, str(catcher.page()["run"]["items"][0]))
    listed.write_text(json.dumps(manifest))
finally:
    catcher.scope, catcher.auto, hub.apply_dream, catcher.own_store, hub.kit.dreamer = real["scope"], real["auto"], real["apply"], real["own"], real["dreamer"]
    hub.start_fix, hub.waiting_session, hub.dismiss_dream = real["fix"], real["session"], real["dismiss"]
    if catcher.RUNS != real["runs"]:
        shutil.rmtree(catcher.RUNS, ignore_errors=True)
    catcher.RUNS = real["runs"]
    left = remove_project(NAME)
    check("the throwaway project is removed", not left, str(left))

# ── the routes are the person's ──
import server  # noqa: E402
loop = asyncio.new_event_loop()
try:
    srv = loop.run_until_complete(asyncio.start_server(server.handle, "127.0.0.1", 0))
    port = srv.sockets[0].getsockname()[1]
    threading.Thread(target=loop.run_forever, daemon=True).start()

    def call(method, path, headers, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")

    nobody = {"Host": server.APP_HOST, "Origin": server.ORIGIN, "Content-Type": "application/json"}
    for route in ("run", "accept", "decide", "auto"):
        check(f"/api/catcher/{route} without the owner's login is Not yours", call("POST", f"/api/catcher/{route}", nobody, {}) == (403, {"error": "Not yours."}))
    check("the page without the owner's login is Not yours", call("GET", "/api/catcher", {"Host": server.APP_HOST})[0] == 403)
    owner = {"Host": server.APP_HOST, "Tailscale-User-Login": server.OWNER} if server.OWNER else None
    if owner:
        status, page = call("GET", "/api/catcher", owner)
        check("the page answers the owner", status == 200 and "auto" in page and "own" in page, str(page)[:200])
        check("a run that doesn't exist is refused", call("POST", "/api/catcher/accept", {**owner, "Origin": server.ORIGIN, "Content-Type": "application/json"}, {"run": "../x"})[0] == 409)
finally:
    loop.call_soon_threadsafe(loop.stop)

# ── its own store, made by the kit's installer, in a temporary home ──
home = Path(tempfile.mkdtemp(prefix="catcher-home.", dir=f"/private/tmp/claude-{os.getuid()}"))
try:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "HUB_KIT": str(KIT), "AGENT_KIT_NO_SCHEDULE": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    ran = subprocess.run(["sh", str(APP / "dream-catcher-install.sh")], env=env, capture_output=True, text=True, timeout=120)
    made = home / "agent-memory" / "dream-catcher"
    check("the install script makes its folder and its store through the kit", ran.returncode == 0 and (made / "ORG.md").exists() and (made / "roots.txt").read_text().strip() == str(home / "projects" / "dream-catcher")
          and (home / "projects" / "dream-catcher" / "memory").is_symlink() and os.access(made / "notify.sh", os.X_OK), ran.stdout[-400:] + ran.stderr[-400:])
    again = subprocess.run(["sh", str(APP / "dream-catcher-install.sh")], env=env, capture_output=True, text=True, timeout=120)
    check("and running it again keeps them", again.returncode == 0 and (made / "ORG.md").exists(), again.stderr[-300:])
finally:
    subprocess.run(["chflags", "-R", "nouchg", str(home)], capture_output=True)
    shutil.rmtree(home, ignore_errors=True)

print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
