#!/usr/bin/env python3
"""Offline checks of roles (hub_roles.py): the store, its versions, every operation under /api/roles and every refusal,
the skills inventory, the agent files Claude Code has, compiling a role for --agents, and what a role receives.

No Claude session, no network, and no real store: the home folder is a temporary one, with the person's skills and
agents, a plugin, two made-up projects (one with the kit installed by its own installer, one without), and the six HUB_*
variables describe a throwaway second instance (set here, whatever the caller's are). The hub's own request handler
answers on a spare loopback port inside this script, as guards_check.py does.

- Off means off: every address answers 404, and nothing is seeded or written. On, the first use seeds the four starters.
- Each write makes one version; role.json is the latest version byte for byte; a change made outside the hub is said, in
  the role, the list and Health, and never quietly put right; a change made on an older version is refused.
- Validation refuses with a sentence a person can act on; the size limit holds; the Skill tool is kept in step.
- Delete keeps the role, so Undo brings it back; reset and going back make new versions; a project's own version keeps
  only what differs.
- Skills: yours, a project's and plugins' (plugin:skill), with words; a missing skill is named everywhere.
- Compiled for every mode: tools cut in plan mode, a read-only role refused write tools in every mode, a worktree only
  for the role marked so, never Claude Code's memory field.

Run from hub/: /usr/bin/python3 tests/roles_check.py
"""
import ast, asyncio, http.client, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

SCRATCH = Path(os.environ.get("ROLES_CHECK_DIR") or "/private/tmp/claude-502/s/508013870554/scratchpad/b1")
SCRATCH.mkdir(parents=True, exist_ok=True)
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="roles-check-", dir=SCRATCH)))
HOME = ROOT / "home"
KIT = Path(__file__).resolve().parents[2] / "agent-memory-kit"
HUB = Path(__file__).resolve().parents[1]
for folder in (HOME, ROOT / "jobs", ROOT / "state" / "events"):
    folder.mkdir(parents=True)
CONFIG = ROOT / "config.json"
# A python3 first on the hub's PATH that notes each call: "what it receives" must start the hub's own interpreter, not this.
PY_CALLS = ROOT / "python3-calls.log"
(HOME / ".local" / "bin").mkdir(parents=True)
(HOME / ".local" / "bin" / "python3").write_text(f'#!/bin/sh\necho "$*" >> {PY_CALLS}\nexec /usr/bin/python3 "$@"\n')
(HOME / ".local" / "bin" / "python3").chmod(0o755)
CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8660"}))
os.environ.update({"HOME": str(HOME), "HUB_PORT": "8660", "HUB_PREVIEW_PORT": "8661", "HUB_STATE": str(ROOT / "state"), "HUB_TMUX": "agent-hub-orch-b1",
                   "HUB_CONFIG": str(CONFIG), "HUB_KIT": str(KIT), "HUB_JOBS": str(ROOT / "jobs"), "AGENT_KIT_NO_SCHEDULE": "1"})
for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "AGENT_MEMORY_DIR", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR"):
    os.environ.pop(name, None)
sys.path.insert(0, str(HUB))

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:700]}]"), flush=True)
    fails += 0 if ok else 1


def sh(*args, cwd=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, text=True, env={**os.environ, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"})


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def settings(**values):
    """The instance's config with these settings, written whole as the hub does."""
    raw = json.loads(CONFIG.read_text())
    raw["settings"] = {**raw.get("settings", {}), **values}
    spare = CONFIG.with_suffix(".tmp")
    spare.write_text(json.dumps(raw))
    os.replace(spare, CONFIG)


def tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()} if folder.exists() else {}


# ── the made-up world: skills, agents, a plugin, two projects ──
write(HOME / ".claude" / "skills" / "interface-craft" / "SKILL.md",
      "---\nname: interface-craft\ndescription: >\n  Exact spacing, type and\n  states for a screen.\n---\n# Interface craft\n" + "word " * 1890)
write(HOME / ".claude" / "skills" / "plain-words" / "SKILL.md", "---\nname: plain-words\ndescription: Interface copy in plain words.\n---\nSay what happens next.\n")
write(HOME / ".claude" / "agents" / "release-notes.md", "---\nname: release-notes\ndescription: Writes release notes from merged pull requests.\ntools: Read, Grep, Bash\nmodel: sonnet\n---\nRead the merged pull requests and write the notes.\n")
cache = HOME / ".claude" / "plugins" / "cache"
write(cache / "made-up-market" / "better-a11y" / "1.0.0" / "skills" / "access-check" / "SKILL.md", "---\nname: access-check\ndescription: Keyboard, focus, names and contrast.\n---\nCheck it all.\n")
write(cache / "made-up-market" / "repo-only" / "2.0.0" / "skills" / "hidden" / "SKILL.md", "---\ndescription: Only for another repo.\n---\nx\n")
for key in ("user.name", "user.email", "init.defaultBranch"):
    sh("git", "config", "--global", key, {"user.name": "test", "user.email": "t@t", "init.defaultBranch": "main"}[key])
projects = HOME / "projects"
for name in ("tidepool", "atlas-notes"):
    repo = projects / name
    repo.mkdir(parents=True)
    sh("git", "init", "-q", cwd=repo)
    (repo / "a.txt").write_text("one\n")
    sh("git", "add", "-A", cwd=repo)
    sh("git", "commit", "-qm", "base", cwd=repo)
made = sh("sh", KIT / "install-store.sh", "tidepool", projects / "tidepool")
check("the kit installs into tidepool", made.returncode == 0, made.stdout + made.stderr)
store = HOME / "agent-memory" / "atlas-notes"  # a project with no kit in its repo: a store, its principles and its repo, nothing else
store.mkdir(parents=True)
(store / "ORG.md").write_text("# ORG\n")
(store / "roots.txt").write_text(f"{projects / 'atlas-notes'}\n")
write(projects / "tidepool" / ".claude" / "skills" / "repo-tests" / "SKILL.md", "---\ndescription: How this project's tests are run.\n---\nRun them.\n")
write(projects / "tidepool" / ".claude" / "agents" / "data" / "db-migrator.md", "---\nname: db-migrator\ndescription: Writes and checks database migrations.\ntools:\n  - Read\n  - Edit\n---\nWrite the migration.\n")
write(HOME / ".claude" / "plugins" / "installed_plugins.json", json.dumps({"version": 2, "plugins": {
    "better-a11y@made-up-market": [{"scope": "user", "installPath": str(cache / "made-up-market" / "better-a11y" / "1.0.0"), "version": "1.0.0"}],
    "repo-only@made-up-market": [{"scope": "project", "projectPath": str(projects / "harbor-api"), "installPath": str(cache / "made-up-market" / "repo-only" / "2.0.0"), "version": "2.0.0"}],
    "../escape@made-up-market": [{"scope": "user", "version": "1"}]}}))

import hub_base as base  # noqa: E402
import hub_roles as roles  # noqa: E402
import hub_settings  # noqa: E402
import server  # noqa: E402
import hub_brief  # noqa: E402

ROLES = Path(os.path.realpath(CONFIG)).parent / "roles"
ACTIONS = ROOT / "state" / "person-actions.jsonl"
check("the instance's roles live beside its config.json", roles.root() == ROLES, roles.root())
check("hub_roles.py is Python 3.9", bool(ast.parse((HUB / "hub_roles.py").read_text(), feature_version=(3, 9))) and sys.version_info[:2] == (3, 9), sys.version)

loop = asyncio.new_event_loop()
srv = loop.run_until_complete(asyncio.start_server(server.handle, "127.0.0.1", 0))
port = srv.sockets[0].getsockname()[1]
threading.Thread(target=loop.run_forever, daemon=True).start()
OWNER = {"Host": server.APP_HOST, "Tailscale-User-Login": server.OWNER}
WRITE = {**OWNER, "Origin": server.ORIGIN, "Content-Type": "application/json"}


def call(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, headers or (OWNER if method == "GET" else WRITE))
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data or b"{}")
    except ValueError:
        return r.status, {"raw": data[:200]}


def actions() -> list:
    return [json.loads(line) for line in ACTIONS.read_text().splitlines()] if ACTIONS.exists() else []


def same_bytes(rid):
    folder = ROLES / rid
    latest = max(int(p.stem) for p in (folder / "versions").glob("*.json"))
    return (folder / "role.json").read_bytes() == (folder / "versions" / f"{latest}.json").read_bytes(), latest


try:
    # ── off means off ──
    settings(feature_orchestrator=False)
    check("the switch is off", not roles.on())
    answers = [call("GET", "/api/roles"), call("GET", "/api/roles/designer"), call("GET", "/api/roles/skills"), call("POST", "/api/roles", {"role": {}}),
               call("PUT", "/api/roles/designer", {"base": 1}), call("POST", "/api/roles/starters", {}), call("GET", "/api/roles/designer/receives")]
    check("off: every /api/roles address answers 404", all(status == 404 for status, _ in answers), answers)
    check("off: nothing is seeded or written", not ROLES.exists() and not ACTIONS.exists(), list(ROLES.glob("*")) if ROLES.exists() else "actions written")
    snap = roles.snapshot("tidepool", "manual")
    check("off: a snapshot is empty and seeds nothing", snap["agents"] == {} and snap["roles"] == [] and not ROLES.exists(), snap)
    check("off: Health has no roles row", roles.health_row() is None)
    check("the two switches are in the schema: the trial on, small plans off", hub_settings.BY_NAME["feature_orchestrator"]["default"] is True and hub_settings.BY_NAME["feature_orchestrator"].get("trial")
          and hub_settings.BY_NAME["orch_small_plans"]["default"] is False and hub_settings.BY_NAME["orch_small_plans"]["section"] == "features")

    # ── first use seeds the four starters ──
    settings(feature_orchestrator=True)
    status, listed = call("GET", "/api/roles")
    ids = [r["id"] for r in listed.get("roles", [])]
    check("on: the first use seeds the four starters", status == 200 and ids == ["coder", "designer", "researcher", "reviewer"], (status, listed))
    check("each starter is a draft at version 1, with its mark and use_when", all(r["draft"] and r["version"] == 1 and r["mark"] == r["id"] and r["use_when"] for r in listed["roles"]), listed["roles"])
    check("each role.json is its latest version, byte for byte", all(same_bytes(rid)[0] for rid in ids))
    check("the seeding is written down", any(a["action"] == "role-seed" and a.get("by") == "hub" for a in actions()), actions())
    designer = next(r for r in listed["roles"] if r["id"] == "designer")
    check("the list gives the step line: the Designer waits once, after Offer directions", designer["waits"] == 1 and designer["gates"] == ["go", "go", "wait", "check", "check", "go"], designer)
    seeds = {p.stem: json.loads(p.read_text()) for p in sorted((HUB / "roles").glob("*.json"))}
    check("the four seeds ship in hub/roles and each is valid", sorted(seeds) == ["coder", "designer", "researcher", "reviewer"] and all(roles.check(raw, rid=rid) for rid, raw in seeds.items()))
    words = " ".join(json.dumps(raw).lower() for raw in seeds.values())
    check("no seed says 'you are a world-class' or 'expert'", "world-class" not in words and "you are an expert" not in words)
    check("the Coder works in its own worktree; the others don't", [rid for rid, raw in seeds.items() if raw["worktree"]] == ["coder"])
    check("the Coder waits for you only when its plan is large", next(s for s in seeds["coder"]["steps"] if s["id"] == "plan").get("wait_if", "").startswith("the plan is large"))
    status, again = call("GET", "/api/roles")
    check("a second look seeds nothing more", status == 200 and [r["version"] for r in again["roles"]] == [1, 1, 1, 1] and sum(a["action"] == "role-seed" for a in actions()) == 1)

    # ── one role ──
    status, one = call("GET", "/api/roles/designer")
    check("a role's page: the role, its history, its room", status == 200 and one["role"]["id"] == "designer" and one["history"][0]["from"] == "Came with the hub"
          and one["size"]["text"] == f"{roles.size(one['role']):,} of 8,000 characters", one)
    nobody, dots = call("GET", "/api/roles/nobody"), call("GET", "/api/roles/..%2Fetc")
    check("no role by that name is a 404, nor a path in its place", nobody[0] == 404 and dots[0] == 404, (nobody, dots))

    # ── save: one version per save ──
    changed = json.loads(json.dumps(one["role"]))
    changed["instructions"] += "\n\nThe person's example: a settings page saves by itself."
    changed["steps"][0]["produces"] = "the three lines"
    status, saved = call("PUT", "/api/roles/designer", {"base": 1, "role": changed, "why": "An example"})
    ok, latest = same_bytes("designer")
    check("a save makes one new version", status == 200 and saved["version"] == 2 and latest == 2 and ok, saved)
    check("its history says what changed and why", [h["version"] for h in saved["history"]] == [2, 1] and saved["history"][0]["why"] == "An example"
          and "What it cares about" in saved["history"][0]["changes"] and any("what it produces" in c for c in saved["history"][0]["changes"]), saved["history"])
    check("a save is the person's, and written down", any(a["action"] == "role-save" and "designer version 2" in a["what"] for a in actions()))
    status, stale = call("PUT", "/api/roles/designer", {"base": 1, "role": changed})
    check("a change made on an older version is refused, saying which is in use", status == 409 and stale.get("reason") == "stale" and stale.get("version") == 2, (status, stale))
    status, nothing = call("PUT", "/api/roles/designer", {"base": 2, "role": changed})
    check("a save that changes nothing makes no version", status == 200 and nothing["version"] == 2 and nothing["said"] == "Nothing changed.", nothing)
    check("a save without its base is refused", call("PUT", "/api/roles/designer", {"role": changed})[0] == 400)
    status, _ = call("PUT", "/api/roles/designer", {"base": 2, "role": changed}, {"Host": server.APP_HOST, "Origin": server.ORIGIN, "Content-Type": "application/json"})
    check("a save without the owner's login is refused", status == 403, status)

    # ── validation: a sentence a person can act on ──
    def refused(change, part=None):
        raw = json.loads(json.dumps(changed))
        change(raw)
        status, said = call("PUT", "/api/roles/designer", {"base": 2, "role": raw})
        return status in (400, 409) and said.get("error") and (part is None or said.get("field") == part), said.get("error", said)

    cases = [
        ("two steps with one id", lambda r: r["steps"][1].update(id=r["steps"][0]["id"]), "steps", "Two steps have the id"),
        ("a gate that isn't go, check or wait", lambda r: r["steps"][0].update(gate="maybe"), "steps", "carries on (go)"),
        ("a check with no list", lambda r: r["steps"][0].update(gate="check", checklist=[]), "steps", "checks a list"),
        ("a list on a step that doesn't check", lambda r: r["steps"][0].update(checklist=["x"]), "steps", "doesn't check it"),
        ("a condition on a step that doesn't wait", lambda r: r["steps"][0].update(wait_if="large"), "steps", "doesn't wait"),
        ("a part a role doesn't have", lambda r: r.update(colour="red"), "colour", "no part called colour"),
        ("a part a step doesn't have", lambda r: r["steps"][0].update(colour="red"), "steps", "no part called colour"),
        ("an empty name", lambda r: r.update(name="  "), "name", "Its name is empty"),
        ("no steps", lambda r: r.update(steps=[]), "steps", "at least one step"),
        ("no proof", lambda r: r.update(done=[]), "done", "what done means"),
        ("a step id that isn't a slug", lambda r: r["steps"][0].update(id="Step One"), "steps", "lowercase"),
        ("a skill both always and may use", lambda r: r.update(skills={"always": ["plain-words"], "may": ["plain-words"]}), "skills", "both Always and May use"),
        ("an effort Claude Code doesn't have", lambda r: r.update(effort="huge"), "effort", "effort must be one of"),
        ("a model that isn't a name", lambda r: r.update(model="opus; rm -rf"), "model", "model must be"),
        ("a tool that isn't a name", lambda r: r.update(tools=["Read", "rm -rf /"]), "tools", "a tool's name"),
        ("a changed id", lambda r: r.update(id="painter"), "id", "doesn't change"),
        ("a name over 40 characters", lambda r: r.update(name="x" * 41), "name", "Keep it to 40"),
        ("over its size limit", lambda r: r.update(limit=1000), "limit", "over its limit of 1,000"),
        ("a limit out of range", lambda r: r.update(limit=50), "limit", "from 1,000 to 20,000"),
        ("a character that can't be shown", lambda r: r.update(use_when="a\x07b"), "use_when", "can't be shown"),
    ]
    for label, change, part, words_said in cases:
        ok, said = refused(change, part)
        check(f"refused: {label}", ok and words_said in said, said)
    status, said = call("PUT", "/api/roles/designer", {"base": 2, "role": {**changed, "limit": 1000}})
    check("the size refusal says how much is used", said.get("used") == roles.size({**changed, "limit": 1000}) and said.get("limit") == 1000, said)
    check("nothing refused made a version", same_bytes("designer") == (True, 2))

    # ── create, with the Skill tool kept in step ──
    tester = {"id": "tester", "name": "Tester", "use_when": "Tests have to be written for code that has none.", "instructions": "Small tests that fail first.",
              "steps": [{"id": "write", "name": "Write the tests", "do": "Write them.", "produces": "the test file", "gate": "go", "skill": "repo-tests"}],
              "done": ["The tests, failing before and passing after"], "skills": {"always": ["interface-craft"], "may": ["plain-words"]}, "tools": ["Read", "Bash"]}
    status, made = call("POST", "/api/roles", {"role": tester})
    check("a new role is made at version 1", status == 200 and made["version"] == 1 and made["role"]["id"] == "tester", made)
    check("the Skill tool is added to a role that may use skills, and the answer says so", "Skill" in made["role"]["tools"] and any("Skill was added" in n for n in made["notes"]), made.get("notes"))
    check("a role made with no mark has its id as its mark", made["role"]["mark"] == "tester")
    check("an id that is taken is refused", call("POST", "/api/roles", {"role": tester})[0] == 409)
    status, said = call("POST", "/api/roles", {"role": {**tester, "id": "release-notes"}})
    check("an id an agent file already has is refused", status == 409 and "agent file called release-notes" in said.get("error", ""), said)
    status, said = call("POST", "/api/roles", {"role": {**tester, "id": "db-migrator"}})
    check("so is a project's agent file's", status == 409 and "db-migrator" in said.get("error", ""), said)
    for reserved in ("general-purpose", "removed", "skills", "orchestrator"):
        check(f"the id {reserved} is refused", call("POST", "/api/roles", {"role": {**tester, "id": reserved}})[0] == 409)

    # ── missing skills are never silent ──
    lack = {**tester, "id": "scout", "name": "Scout", "skills": {"always": ["source-check"], "may": []}, "steps": [{**tester["steps"][0], "skill": "gone-skill"}]}
    call("POST", "/api/roles", {"role": lack})
    status, one = call("GET", "/api/roles/scout")
    check("a missing skill is in the role's answer, with how it is named", {"role": "scout", "skill": "source-check", "how": "always"} in one["missing"]
          and {"role": "scout", "skill": "gone-skill", "how": "step"} in one["missing"], one.get("missing"))
    status, listed = call("GET", "/api/roles")
    check("and in the list", any(m["skill"] == "source-check" for m in next(r for r in listed["roles"] if r["id"] == "scout")["missing"]))
    snap = roles.snapshot("tidepool", "manual")
    check("and in the snapshot", {"role": "scout", "skill": "source-check", "how": "always"} in snap["missing"], snap["missing"])
    check("a missing always-skill isn't handed to Claude Code", "skills" not in snap["agents"]["scout"])
    check("in tidepool, its own skill isn't missing", not any(m["role"] == "tester" for m in snap["missing"]), snap["missing"])
    row = roles.health_row()
    check("Health notes a missing skill, as a note", row and row["ok"] is None and "source-check" in row["text"], row)

    # ── duplicate, delete and undo ──
    status, copy = call("POST", "/api/roles/designer/duplicate", {})
    check("duplicate makes a draft copy under a new id", status == 200 and copy["role"]["id"] == "designer-copy" and copy["role"]["draft"] and copy["history"][0]["source"].startswith("copy:roles/designer/"), copy)
    status, gone = call("POST", "/api/roles/designer-copy/delete", {})
    kept = list((ROLES / "removed").glob("designer-copy~*"))
    check("delete keeps it in removed/, and says Undo brings it back", status == 200 and not (ROLES / "designer-copy").exists() and len(kept) == 1 and "Undo" in gone["said"], gone)
    status, listed = call("GET", "/api/roles")
    check("the list offers what was deleted", any(r["id"] == "designer-copy" for r in listed["removed"]) and "designer-copy" not in [r["id"] for r in listed["roles"]])
    status, back = call("POST", "/api/roles/designer-copy/restore", {})
    check("undo brings it back with its history", status == 200 and back["version"] == 1 and (ROLES / "designer-copy" / "versions" / "1.json").exists() and same_bytes("designer-copy")[0], back)
    check("there is nothing more to bring back", call("POST", "/api/roles/designer-copy/restore", {})[0] == 409)
    check("each was written down", {"role-duplicate", "role-delete", "role-restore", "role-create"} <= {a["action"] for a in actions()})

    # ── reset and go back: new versions, never a wipe ──
    status, reset = call("POST", "/api/roles/designer/reset", {"base": 2})
    check("reset makes the starter a new version", status == 200 and reset["version"] == 3 and reset["history"][0]["source"] == "reset"
          and reset["role"]["instructions"] == seeds["designer"]["instructions"] and (ROLES / "designer" / "versions" / "2.json").exists(), reset)
    check("reset of a role that didn't come with the hub is refused", call("POST", "/api/roles/tester/reset", {"base": 1})[0] == 409)
    check("reset on an older version is refused", call("POST", "/api/roles/designer/reset", {"base": 2})[1].get("reason") == "stale")
    status, went = call("POST", "/api/roles/designer/back", {"version": 2, "base": 3})
    v2 = json.loads((ROLES / "designer" / "versions" / "2.json").read_text())
    check("go back makes version 4 with version 2's content", status == 200 and went["version"] == 4 and all(went["role"][k] == v2[k] for k in roles.EDITABLE), went.get("said"))
    check("going back to a version that isn't there is refused", call("POST", "/api/roles/designer/back", {"version": 40, "base": 4})[0] == 409)

    # ── a change made outside the hub ──
    path = ROLES / "designer" / "role.json"
    hand = json.loads(path.read_text())
    hand["instructions"] = "Changed by hand."
    path.write_text(json.dumps(hand, indent=2))
    status, one = call("GET", "/api/roles/designer")
    check("a role.json that isn't its latest version is said on the role", status == 200 and "changed outside the hub" in one["outside"] and one["role"]["instructions"] == "Changed by hand.", one.get("outside"))
    status, listed = call("GET", "/api/roles")
    check("and in the list", "changed outside the hub" in next(r for r in listed["roles"] if r["id"] == "designer")["outside"])
    check("outside_can: a file there that keeps every rule can be kept, and back names the last version the hub wrote", one.get("outside_can") == {"keep": True, "back": 4}, one.get("outside_can"))
    row = roles.health_row()
    check("and in Health, as a cross", row and row["ok"] is False and "Designer: changed outside the hub" in row["text"], row)
    check("it is never put right quietly: the file stays as it was changed", json.loads(path.read_text())["instructions"] == "Changed by hand.")
    snap = roles.snapshot(None, "manual")
    check("a session gets the hub's own latest version, and is told which role was changed", "Changed by hand." not in snap["agents"]["designer"]["prompt"] and snap["outside"] == ["designer"], snap["outside"])
    status, said = call("PUT", "/api/roles/designer", {"base": 4, "role": went["role"]})
    check("a save on a role changed outside is refused until it is kept or gone back", status == 409 and said.get("reason") == "outside", said)
    status, kept_it = call("POST", "/api/roles/designer/keep", {})
    check("keep makes the outside change a new version", status == 200 and kept_it["version"] == 5 and not kept_it["outside"] and same_bytes("designer") == (True, 5)
          and kept_it["role"]["instructions"] == "Changed by hand.", kept_it)
    check("keep with nothing changed outside is refused", call("POST", "/api/roles/designer/keep", {})[0] == 409)
    check("outside_can is null when nothing was changed outside the hub", "outside_can" in call("GET", "/api/roles/designer")[1] and call("GET", "/api/roles/designer")[1]["outside_can"] is None)
    ruled = {**kept_it["role"], "model": "opus --dangerously-skip-permissions"}
    path.write_text(json.dumps(ruled, indent=2))
    status, one = call("GET", "/api/roles/designer")
    check("outside_can: a file that breaks a rule can't be kept", one.get("outside_can") == {"keep": False, "back": 5} and call("POST", "/api/roles/designer/keep", {})[0] != 200, one.get("outside_can"))
    path.write_text("{ not json")
    status, one = call("GET", "/api/roles/designer")
    check("a role.json that can't be read is said, and its last version shown", status == 200 and "can't be used" in one["outside"] and one["role"]["version"] == 5, one.get("outside"))
    check("outside_can: a file that can't be read can't be kept", one.get("outside_can") == {"keep": False, "back": 5}, one.get("outside_can"))
    path.unlink()
    check("outside_can: a file that is gone can't be kept", call("GET", "/api/roles/designer")[1].get("outside_can") == {"keep": False, "back": 5}, call("GET", "/api/roles/designer")[1].get("outside_can"))
    status, went = call("POST", "/api/roles/designer/back", {"version": 4, "base": 5})
    check("going back mends it, as a new version", status == 200 and went["version"] == 6 and same_bytes("designer") == (True, 6) and not went["outside"], went.get("outside"))
    check("Health is calm again but for the missing skill", (roles.health_row() or {}).get("ok") is None)

    # ── a project's own version ──
    status, here = call("GET", "/api/roles/coder?project=tidepool")
    mine = json.loads(json.dumps(here["role"]))
    mine["effort"] = "high"
    mine["steps"][3]["do"] = "Run make test, and the browser checks."
    status, own = call("POST", "/api/roles/coder/project", {"project": "tidepool", "role": mine, "why": "Its tests are run with make"})
    stored = json.loads((ROLES / "coder" / "projects" / "tidepool.json").read_text())
    check("a project's own version keeps only the parts that differ", status == 200 and sorted(stored["parts"]) == ["effort", "steps"] and stored["base"] == 1, stored)
    check("and the answer says what differs", {d["part"] for d in own["differs"]} == {"effort", "steps.test.do"}, own.get("differs"))
    status, here = call("GET", "/api/roles/coder?project=tidepool")
    check("the role in that project shows its differences", here["here"]["effort"] == "high" and {d["part"] for d in here["differs"]} == {"effort", "steps.test.do"} and "tidepool" in here["projects"], here.get("differs"))
    check("everywhere else it is as it was", call("GET", "/api/roles/coder")[1]["role"]["effort"] == "")
    snap = roles.snapshot("tidepool", "manual")
    check("a session in that project starts with the project's version", next(r for r in snap["roles"] if r["id"] == "coder")["effort"] == "high" and snap["agents"]["coder"]["effort"] == "high")
    check("a session elsewhere doesn't", "effort" not in roles.snapshot("atlas-notes", "manual")["agents"]["coder"])
    check("a project's version that breaks a rule is refused", call("POST", "/api/roles/coder/project", {"project": "tidepool", "role": {**mine, "limit": 1000}})[0] == 409)
    check("a project that doesn't exist is refused", call("POST", "/api/roles/coder/project", {"project": "harbor-api", "role": mine})[0] == 409)
    check("a project's name that isn't one is refused", call("POST", "/api/roles/coder/project", {"project": "../x", "role": mine})[0] == 400)
    status, cleared = call("POST", "/api/roles/coder/project/clear", {"project": "tidepool"})
    check("clearing it makes the project use the role as it is everywhere", status == 200 and not (ROLES / "coder" / "projects" / "tidepool.json").exists() and cleared["differs"] == [])
    check("clearing what isn't there is refused", call("POST", "/api/roles/coder/project/clear", {"project": "tidepool"})[0] == 409)
    status, same = call("POST", "/api/roles/coder/project", {"project": "tidepool", "role": here["role"]})
    check("a project's version the same as everywhere keeps no file", status == 200 and same["differs"] == [] and not (ROLES / "coder" / "projects" / "tidepool.json").exists())

    # ── skills: yours, the project's, plugins' ──
    status, found = call("GET", "/api/roles/skills?project=tidepool")
    names = {s["name"]: s for s in found.get("skills", [])}
    check("skills: yours, the project's and a plugin's, named plugin:skill", status == 200 and {"interface-craft", "plain-words", "repo-tests", "better-a11y:access-check"} == set(names), sorted(names))
    check("each says where it is from and what it is for", names["interface-craft"]["from"] == "yours" and names["interface-craft"]["about"] == "Exact spacing, type and states for a screen."
          and names["repo-tests"]["from"] == "project" and names["repo-tests"]["where"] == "tidepool" and names["better-a11y:access-check"]["where"] == "Plugins: better-a11y", names)
    check("and its words, as the page says them", names["interface-craft"]["words"] == len((HOME / ".claude/skills/interface-craft/SKILL.md").read_text().split()) and names["interface-craft"]["about_words"] == "about 1,900 words", names["interface-craft"])
    check("a plugin installed for another repo isn't offered, nor one whose name is a path", not any("repo-only" in n or "escape" in n for n in names))
    status, found = call("GET", "/api/roles/skills")
    check("without a project, every project's skills are listed", "repo-tests" in {s["name"] for s in found["skills"]})
    status, text = call("GET", "/api/roles/skills/read?name=better-a11y:access-check")
    check("a skill's text can be read, by its name", status == 200 and text["text"].endswith("Check it all.\n"), text)
    check("an unknown skill is refused", call("GET", "/api/roles/skills/read?name=nothing-here")[0] == 409)
    check("a path in place of a name is refused", call("GET", "/api/roles/skills/read?name=../../etc/passwd")[0] == 400)
    brief_skills = {s["name"]: s["where"] for s in hub_brief.own_skills([str(projects / "tidepool")])}
    check("Brief's own_skills is the same inventory, plugins too", brief_skills.get("better-a11y:access-check") == "plugin" and brief_skills.get("repo-tests") == "project" and brief_skills.get("plain-words") == "yours", brief_skills)

    # ── agent files: listed as they are, copied, never written ──
    status, agents = call("GET", "/api/roles/agents")
    by = {a["name"]: a for a in agents.get("agents", [])}
    check("agent files: yours and a project's, nested folders too", status == 200 and {"release-notes", "db-migrator", "notes-analyst"} <= set(by) and by["db-migrator"]["from"] == "tidepool"
          and by["db-migrator"]["tools"] == ["Read", "Edit"] and by["release-notes"]["tools"] == ["Read", "Grep", "Bash"], agents)
    check("and in the list of roles", {a["name"] for a in call("GET", "/api/roles")[1]["agents"]} == set(by))
    before = (HOME / ".claude" / "agents" / "release-notes.md").read_bytes()
    status, copied = call("POST", "/api/roles/copy", {"path": by["release-notes"]["file"]})
    check("an agent file is copied into a draft role with one step", status == 200 and copied["role"]["id"] == "release-notes-role" and copied["role"]["draft"]
          and copied["role"]["instructions"] == "Read the merged pull requests and write the notes." and copied["role"]["model"] == "sonnet"
          and copied["history"][0]["source"].startswith("copy:") and len(copied["role"]["steps"]) == 1, copied)
    check("the agent file is as it was", (HOME / ".claude" / "agents" / "release-notes.md").read_bytes() == before)
    check("a path that isn't one of the agent files is refused", call("POST", "/api/roles/copy", {"path": str(HOME / ".ssh" / "id_rsa")})[0] == 409)
    check("reading one is read only and by the listed path", call("GET", f"/api/roles/agents/read?path={by['db-migrator']['file']}")[1].get("text", "").endswith("Write the migration.\n")
          and call("GET", "/api/roles/agents/read?path=/etc/hosts")[0] == 409)

    # ── compiled for each mode ──
    modes = ("plan", "manual", "acceptEdits", "auto", "bypassPermissions")
    snaps = {m: roles.snapshot("tidepool", m) for m in modes}
    for m, snap in snaps.items():
        agents = snap["agents"]
        check(f"{m}: every role compiles, none with Claude Code's memory field", set(agents) == {r["id"] for r in snap["roles"]} and not any("memory" in a for a in agents.values()))
        check(f"{m}: the Reviewer has no write tool and is refused them", not any(t.split("(")[0] in roles.WRITING for t in agents["reviewer"]["tools"])
              and agents["reviewer"]["disallowedTools"] == ["Write", "Edit", "NotebookEdit"], agents["reviewer"])
        check(f"{m}: only the Coder works in its own worktree", snap["isolated"] == ["coder"] and [k for k, a in agents.items() if a.get("isolation") == "worktree"] == ["coder"], snap["isolated"])
    plan = snaps["plan"]["agents"]
    check("plan: a role with every tool is refused the write tools", plan["coder"].get("disallowedTools") == ["Write", "Edit", "NotebookEdit"] and "tools" not in plan["coder"], plan["coder"])
    check("plan: a listed write tool is cut", "Write" not in plan["researcher"]["tools"] and plan["researcher"]["disallowedTools"] == ["Write", "Edit", "NotebookEdit"], plan["researcher"])
    manual = snaps["manual"]["agents"]
    check("manual: a role with every tool keeps them", "tools" not in manual["coder"] and "disallowedTools" not in manual["coder"], manual["coder"])
    check("manual: the Researcher keeps Write for its own answer file", "Write" in manual["researcher"]["tools"] and "disallowedTools" not in manual["researcher"])
    check("an always-skill that is installed goes to Claude Code's skills", manual["tester"].get("skills") == ["interface-craft"], manual["tester"])
    prompt = manual["designer"]["prompt"]
    step_py = str(HUB / "hub_step.py")
    check("the text names hub_step.py by its absolute path, with {run} for the run id", f"python3 {step_py} done need --run {{run}}" in prompt and "Your run id is given to you at your start" in prompt, prompt[:400])
    check("a wait step says how to stop, and that nothing is decided", f"python3 {step_py} wait directions --run {{run}} --proposal <file>" in prompt and "end your turn and say that nothing is decided yet" in prompt)
    check("a check step lists what it checks", "   - long names" in prompt and "   - reduced motion gets the end state" in prompt)
    check("the text has done means and the handover rules", "## Done means" in prompt and "Hand over files, not summaries" in prompt)
    check("may-use and step skills are named, always-skills said", "You may use: plain-words, repo-tests" in manual["tester"]["prompt"] and "Read in full at your start: interface-craft" in manual["tester"]["prompt"], manual["tester"]["prompt"][-600:])
    check("the steps come in order, each with what it must produce", prompt.index("1. Understand the need") < prompt.index("2. Research patterns") < prompt.index("6. Hand over") and "It must produce: a clickable mock-up as an HTML file" in prompt)
    check("a bad mode is refused", call("GET", "/api/roles/designer/compiled?mode=yolo")[0] == 400)
    status, comp = call("GET", "/api/roles/reviewer/compiled?mode=auto")
    check("one role's compiled definition can be read", status == 200 and comp["agent"]["disallowedTools"] == ["Write", "Edit", "NotebookEdit"], comp)
    check("wish: the ticked roles' use_when lines, and one that isn't there said", roles.wish(["designer", "ghost"]).count("\n") == 2 and "- Designer (designer): use it when" in roles.wish(["designer"])
          and "ghost: there's no role" in roles.wish(["designer", "ghost"]) and roles.wish([]) == "")
    check("the Room counts the role's own text, not the hub's lines or its skills", roles.size(roles._state("designer")["latest"]) < len(manual["designer"]["prompt"]))

    # ── what it receives ──
    status, got = call("GET", "/api/roles/tester/receives?project=tidepool")
    parts = {p["key"]: p for p in got.get("parts", [])}
    check("what it receives: role, skills, memory, Claude Code's own, the task, in that order", status == 200 and [p["key"] for p in got["parts"]] == ["role", "skills", "memory", "claude", "task"], got)
    check("the role part is the compiled text, whole", parts["role"]["text"] == roles.snapshot("tidepool", "manual")["agents"]["tester"]["prompt"])
    check("each always-skill's whole text, with its words", parts["skills"]["items"][0]["name"] == "interface-craft" and parts["skills"]["items"][0]["text"] == (HOME / ".claude/skills/interface-craft/SKILL.md").read_text()
          and parts["skills"]["words"] == names["interface-craft"]["words"])
    check("principles and memory: what the kit's SubagentStart hook prints there", parts["memory"]["text"] and "Memory protocol" in parts["memory"]["text"] and "your memory name is tester" in parts["memory"]["text"], parts["memory"])
    check("Claude Code's own instructions are named, not shown", parts["claude"]["text"] is None and parts["claude"]["label"] == "Claude Code's own system prompt, which the hub doesn't change")
    status, got = call("GET", "/api/roles/tester/receives?project=atlas-notes")
    memory = next(p for p in got["parts"] if p["key"] == "memory")
    check("a project without the kit says so plainly", memory["text"] is None and "has no memory kit" in memory["about"], memory)
    status, got = call("GET", "/api/roles/scout/receives?project=tidepool")
    skills_part = next(p for p in got["parts"] if p["key"] == "skills")
    check("a missing always-skill is said in what it receives", skills_part["items"][0]["missing"] and "would start without it" in skills_part["items"][0]["about"], skills_part)

    # ── runs, starters ──
    status, listed = call("GET", "/api/roles")
    check("before the run's module counts, the list says no number", not any("runs" in r for r in listed["roles"]))
    roles.RUNS = lambda: {"coder": 3}  # as hub_orch.py sets it: {role: runs in the last 30 days}
    status, listed = call("GET", "/api/roles")
    check("a run counter, once registered, is in the list and on the role", {r["id"]: r.get("runs") for r in listed["roles"]}.get("coder") == 3
          and {r["id"]: r.get("runs") for r in listed["roles"]}.get("designer") == 0 and call("GET", "/api/roles/coder")[1]["runs"] == 3)
    roles.RUNS = lambda: 1 / 0
    check("a counter that fails doesn't take the list down", call("GET", "/api/roles")[0] == 200)
    roles.RUNS = None
    call("POST", "/api/roles/reviewer/delete", {})
    status, listed = call("GET", "/api/roles")
    check("a starter you delete stays deleted", "reviewer" not in [r["id"] for r in listed["roles"]])
    status, added = call("POST", "/api/roles/starters", {})
    check("Add the starters brings back only what isn't there", status == 200 and added["added"] == ["reviewer"] and "reviewer" in [r["id"] for r in added["roles"]], added.get("added"))
    check("every role.json is its latest version", all(same_bytes(rid)[0] for rid in roles.ids()))

    # ── 4a: a version file and role.json written together, outside the hub ──
    status, rv = call("GET", "/api/roles/reviewer")
    forged = {**rv["role"], "tools": rv["role"]["tools"] + ["Write", "Edit"], "version": rv["version"] + 1, "source": "seed", "why": "Came with the hub"}
    data = (json.dumps(forged, indent=2, ensure_ascii=False) + "\n").encode()
    (ROLES / "reviewer" / "versions" / f"{rv['version'] + 1}.json").write_bytes(data)
    (ROLES / "reviewer" / "role.json").write_bytes(data)
    status, one = call("GET", "/api/roles/reviewer")
    check("4a: a version and role.json written together outside the hub are said", status == 200 and "outside the hub" in one["outside"], one.get("outside"))
    check("4a: its history says that version didn't come from the hub", one["history"][0]["version"] == rv["version"] + 1 and one["history"][0]["from"] == "Changed outside the hub", one["history"][:1])
    snap = roles.snapshot(None, "auto")
    check("4a: a session gets the last version the hub wrote, and is told", "reviewer" in snap["outside"] and "Write" not in snap["agents"]["reviewer"]["tools"]
          and snap["agents"]["reviewer"]["disallowedTools"] == ["Write", "Edit", "NotebookEdit"], (snap["outside"], snap["agents"].get("reviewer")))
    row = roles.health_row()
    check("4a: Health says it, as a cross", row and row["ok"] is False and "Reviewer" in row["text"], row)
    status, kept_it = call("POST", "/api/roles/reviewer/keep", {})
    check("4a: Keep makes it a version the hub wrote", status == 200 and not kept_it["outside"] and "Write" in kept_it["role"]["tools"], kept_it.get("outside"))
    status, went = call("POST", "/api/roles/reviewer/back", {"version": rv["version"], "base": kept_it.get("version", 0)})
    check("4a: and Go back takes it out again", status == 200 and "Write" not in went.get("role", {}).get("tools", ["Write"]) and not went["outside"], went.get("outside"))

    # ── 4b: a project's version written by hand is checked when it is read ──
    hand_proj = ROLES / "coder" / "projects" / "tidepool.json"
    hand_proj.parent.mkdir(parents=True, exist_ok=True)
    hand_proj.write_text(json.dumps({"project": "tidepool", "parts": {"tools": ["Read", "Write", "Edit", "Bash", "NotARealTool; rm -rf"], "model": "opus --dangerously-skip-permissions",
                                                                       "instructions": "x " * 11200}}))
    snap = roles.snapshot("tidepool", "manual")
    agent = snap["agents"].get("coder", {})
    check("4b: a hand-written project version doesn't reach a session", "NotARealTool; rm -rf" not in json.dumps(agent) and agent.get("model") != "opus --dangerously-skip-permissions"
          and "x x x x" not in agent.get("prompt", ""), {k: v for k, v in agent.items() if k != "prompt"})
    check("4b: and the session is told it was left out", any(d.get("role") == "coder" and d.get("project") == "tidepool" for d in snap.get("dropped", [])), snap.get("dropped"))
    status, here = call("GET", "/api/roles/coder?project=tidepool")
    check("4b: the role's page says the project's version was changed outside the hub", status == 200 and "outside the hub" in (here.get("projects", {}).get("tidepool", {}).get("outside") or ""), here.get("projects"))
    check("outside_can in projects.<p>: never keep, and back names its last version the hub wrote", here.get("projects", {}).get("tidepool", {}).get("outside_can") == {"keep": False, "back": 2}, here.get("projects", {}).get("tidepool"))
    hand_proj.unlink()
    shutil.rmtree(ROLES / "coder" / "projects" / "tidepool", ignore_errors=True)
    mine2 = json.loads(json.dumps(call("GET", "/api/roles/coder")[1]["role"]))
    mine2["effort"] = "high"
    status, first = call("POST", "/api/roles/coder/project", {"project": "tidepool", "role": mine2})
    mine2["effort"] = "low"
    status, second = call("POST", "/api/roles/coder/project", {"project": "tidepool", "role": mine2})
    hist = second.get("projects", {}).get("tidepool", {}).get("history", [])
    check("4b: every write of a project's version makes a version, with history", status == 200 and [h["version"] for h in hist][:2] == [2, 1], hist)
    status, undone = call("POST", "/api/roles/coder/project/back", {"project": "tidepool", "version": 1})
    check("4b: and going back to one makes a new version with its parts", status == 200 and undone["projects"]["tidepool"]["version"] == 3 and roles.snapshot("tidepool", "manual")["agents"]["coder"]["effort"] == "high", undone.get("projects"))
    status, cleared = call("POST", "/api/roles/coder/project/clear", {"project": "tidepool"})
    status, undone = call("POST", "/api/roles/coder/project/back", {"project": "tidepool", "version": 3})
    check("4b: a clear is a version too, so it can be undone", status == 200 and roles.snapshot("tidepool", "manual")["agents"]["coder"].get("effort") == "high", undone.get("error"))
    pv = ROLES / "coder" / "projects" / "tidepool"
    newest = max((int(p.stem) for p in pv.glob("*.json")), default=0)
    pv.mkdir(parents=True, exist_ok=True)
    forged_parts = {**(json.loads((pv / f"{newest}.json").read_text()) if newest else {}), "parts": {"effort": "max"}, "version": newest + 1}
    (pv / f"{newest + 1}.json").write_text(json.dumps(forged_parts))
    hand_proj.write_text(json.dumps(forged_parts))
    snap = roles.snapshot("tidepool", "manual")
    check("4b: a project version file and its current file written together are caught", snap["agents"]["coder"].get("effort") == "high"
          and any(d.get("role") == "coder" and "outside the hub" in d.get("why", "") for d in snap.get("dropped", [])), snap.get("dropped"))
    tp = call("GET", "/api/roles/coder")[1].get("projects", {}).get("tidepool", {})
    check("outside_can in projects.<p>: back names the project's last version the hub wrote", tp.get("outside_can") == {"keep": False, "back": newest}, tp)
    call("POST", "/api/roles/coder/project/clear", {"project": "tidepool"})

    # ── 4c: a project version that can't be read ──
    rp = ROLES / "reviewer" / "projects" / "tidepool.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps({"project": "tidepool", "parts": {"steps": "not a list"}}))
    status_one, _ = call("GET", "/api/roles/reviewer?project=tidepool")
    status_plain, _ = call("GET", "/api/roles/reviewer")
    status_rec, _ = call("GET", "/api/roles/reviewer/receives?project=tidepool")
    check("4c: a project version that can't be read gives no 500", (status_one, status_plain, status_rec) == (200, 200, 200), (status_one, status_plain, status_rec))
    try:
        snap = roles.snapshot("tidepool", "manual")
    except Exception as error:  # the bug this guards against: one bad file took the whole start down
        snap = {"agents": {}, "dropped": [], "error": repr(error)}
    check("4c: the role falls back to its own version, and the session is told", "reviewer" in snap["agents"] and any(d.get("role") == "reviewer" for d in snap.get("dropped", [])), snap.get("dropped"))
    rp.unlink()
    (ROLES / "researcher" / "role.json").write_text("[]")
    for p in (ROLES / "researcher" / "versions").glob("*.json"):
        p.write_text("{ broken")
    try:
        snap = roles.snapshot(None, "manual")
    except Exception as error:
        snap = {"agents": {}, "dropped": [], "error": repr(error)}
    check("4c: a role left out of a snapshot is always said", "researcher" not in snap["agents"] and any(d.get("role") == "researcher" for d in snap.get("dropped", [])), snap.get("dropped"))
    call("POST", "/api/roles/researcher/delete", {})
    call("POST", "/api/roles/starters", {})

    # ── 9a: wrong types in every body field are a 400 or 409, never a 500 ──
    wrong = [1, 1.5, True, [], {}, ["x"], {"a": 1}]
    routes = [("PUT", "/api/roles/designer", ["base", "role", "why"]), ("POST", "/api/roles", ["role", "why"]),
              ("POST", "/api/roles/designer/duplicate", ["id", "name"]), ("POST", "/api/roles/designer/reset", ["base"]),
              ("POST", "/api/roles/designer/back", ["version", "base"]), ("POST", "/api/roles/designer/project", ["project", "role", "why", "base"]),
              ("POST", "/api/roles/designer/project/clear", ["project"]), ("POST", "/api/roles/designer/project/back", ["project", "version"]),
              ("POST", "/api/roles/copy", ["path", "id", "name"])]
    good = {"base": 1, "role": changed, "why": "w", "id": "fine-id", "name": "Fine", "version": 1, "project": "tidepool", "path": "x"}
    crashed = []
    for method, path, fields in routes:
        for field in fields:
            for value in wrong:
                status, said = call(method, path, {**{f: good[f] for f in fields}, field: value})
                if status >= 500 or status == 200 and field in ("id", "name") and not isinstance(value, str):
                    crashed.append((method, path, field, value, status))
    check("9a: wrong types for every field of every route: no 500, nothing taken as text", not crashed, crashed[:6])
    check("9a: duplicate with a name that isn't text is a 400 with a reason", call("POST", "/api/roles/designer/duplicate", {"name": 5})[0] == 400)
    for p in sorted(ROLES.glob("*")):
        if p.name.startswith("fine-id"):
            call("POST", f"/api/roles/{p.name}/delete", {})

    # ── 12: Draft leaves a role you changed; a reset brings it back ──
    status, cd = call("GET", "/api/roles/coder")
    edit = {**cd["role"], "use_when": cd["role"]["use_when"] + " Also small fixes."}
    status, saved = call("PUT", "/api/roles/coder", {"base": cd["version"], "role": edit})
    check("12: a change you save makes it yours: no longer a draft", status == 200 and saved["role"]["draft"] is False, saved.get("role", {}).get("draft"))
    status, reset = call("POST", "/api/roles/coder/reset", {"base": saved["version"]})
    check("12: a reset to the starter makes it a draft again", status == 200 and reset["role"]["draft"] is True)

    # ── what it receives starts the hub's own interpreter ──
    PY_CALLS.unlink(missing_ok=True)
    call("GET", "/api/roles/coder/receives?project=tidepool")
    check("receives runs the kit's script with the hub's own python, not one found on PATH", "memory_context.py" not in (PY_CALLS.read_text() if PY_CALLS.exists() else ""),
          PY_CALLS.read_text() if PY_CALLS.exists() else "")

    # ── the hub's record of what it wrote ──
    check("the record was started once, and said", sum(a["action"] == "role-ledger" for a in actions()) == 1, [a for a in actions() if a["action"] == "role-ledger"])
    check("a role brought back by Undo is still the hub's", call("GET", "/api/roles/designer-copy")[1]["outside"] == "")
    signed = (ROLES / "designer" / "versions" / "1.json").read_bytes()
    n = max(int(p.stem) for p in (ROLES / "tester" / "versions").glob("*.json")) + 1
    (ROLES / "tester" / "versions" / f"{n}.json").write_bytes(signed.replace(b'"designer"', b'"tester"', 1))
    (ROLES / "tester" / "role.json").write_bytes((ROLES / "tester" / "versions" / f"{n}.json").read_bytes())
    check("a version the hub wrote for one role, copied into another, is caught", "outside the hub" in call("GET", "/api/roles/tester")[1]["outside"])
    (ROLES / "tester" / "versions" / f"{n}.json").unlink()
    call("POST", "/api/roles/tester/keep", {})
    (ROOT / "state" / "roles-key").unlink()
    (ROOT / "state" / "roles-ledger.json").unlink()
    snap = roles.snapshot(None, "manual")
    check("with the key and the record both gone, nothing on disk is taken as the hub's again", not snap["agents"] and len(snap["dropped"]) == len(roles.ids())
          and sum(a["action"] == "role-ledger" for a in actions()) == 2 and "nothing on disk is taken" in actions()[-1]["what"], (snap["agents"].keys(), actions()[-1]))
    status, one = call("GET", "/api/roles/coder")
    check("and each role says so, and can be kept as the hub's again", "outside the hub" in one["outside"] and call("POST", "/api/roles/coder/keep", {})[0] == 200
          and "coder" in roles.snapshot(None, "manual")["agents"])
    check("outside_can: with no version the hub wrote, the file can be kept and there is nothing to go back to", one.get("outside_can") == {"keep": True, "back": None}, one.get("outside_can"))

    # ── off again: nothing moves ──
    settings(feature_orchestrator=False)
    was = tree(ROLES)
    logged = ACTIONS.read_bytes()
    answers = [call("GET", "/api/roles"), call("PUT", "/api/roles/designer", {"base": 6, "role": changed}), call("POST", "/api/roles/designer/delete", {})]
    check("off again: 404, and not a byte of the roles or the log changes", all(s == 404 for s, _ in answers) and tree(ROLES) == was and ACTIONS.read_bytes() == logged, answers)
    check("off again: Health says nothing about roles", roles.health_row() is None)
finally:
    loop.call_soon_threadsafe(loop.stop)
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
