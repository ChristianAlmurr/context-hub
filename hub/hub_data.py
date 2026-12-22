"""Everything Context Hub knows, read from the files and tools that already hold it. What it knows of the agent memory
kit comes through hub_kit.py and from nowhere else."""
import base64, collections, contextlib, copy, hashlib, json, os, re, secrets, shlex, shutil, struct, subprocess, threading, time
from datetime import datetime
from urllib.parse import unquote
from pathlib import Path

from collections import Counter

import hub_agents as agents
import hub_codemap as codemap
import hub_settings as settings
import hub_status as status
import hub_kit as kit
import hub_worktrees as worktrees
from hub_base import APP, CONFIG, ENV, HOME, HUB_PROJECT, KIT, NO_VCS, PORT, PROJECTS, SOCKET_NAME, STATE, STORES, BadInstance, Malformed, Refused, damaged, listed, number_in, off_limits, pasteable, read_instance, run, text_in

META = STATE / "sessions"
EVENTS = STATE / "events"
PROFILES = STATE / "projects"
GROUPS = STATE / "folders.json"  # folders of projects in the sidebar and on Home: a view only, the stores stay where they are
READS = STATE / "reads.json"  # which finished turns you have read, on any device: session id -> the mark of what it said then
BOARDS = STATE / "boards.json"  # saved splits, named: a view only, like folders
UPLOADS = STATE / "uploads"
RECORDS = STATE / "records"  # a copy of each closed session's transcript: Claude Code deletes its own after 30 days
HOOKS = STATE / "claude-hooks.json"
HUB_SETTINGS = STATE / "hub-session-settings.json"  # a hub session's hooks, plus the kit's guard and deny rules for every store
ACTIONS = STATE / "person-actions.jsonl"  # what was done through this hub that only the person may do, one line each
CLAUDE_SESSIONS = HOME / ".claude" / "sessions"
TMUX = shutil.which("tmux", path=ENV["PATH"]) or "tmux"
CLAUDE = shutil.which("claude", path=ENV["PATH"]) or str(HOME / ".local" / "bin" / "claude")
SOCKET = ["-L", SOCKET_NAME, "-f", str(APP / "tmux.conf")]
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
SESSION_ID = re.compile(r"^[a-f0-9]{8}\Z")
write_lock = threading.Lock()
MODES = ("plan", "manual", "acceptEdits", "auto", "bypassPermissions")
# The models a session can start with: Claude Code's --model aliases, and the name its /model menu shows for each.
# Keep this in step with MODELS in ui/app.js, which holds what the picker says about each.
MODELS = {"opus": "Opus", "fable": "Fable", "sonnet": "Sonnet", "haiku": "Haiku"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODE_FOOTER = (("plan mode on", "plan"), ("auto mode on", "auto"), ("manual mode on", "manual"), ("accept edits on", "acceptEdits"),
               ("bypass permissions on", "bypassPermissions"))


_version = ""  # set when the server starts (prepare)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def tmux(*args):
    return run(TMUX, *SOCKET, *args)


def prepare():
    global _version
    _version = _built()
    for folder in (META, EVENTS, PROFILES, UPLOADS, RECORDS):
        folder.mkdir(parents=True, exist_ok=True)
    hook = [{"hooks": [{"type": "command", "command": f"/usr/bin/python3 {shlex.quote(str(APP / 'hub_event.py'))}"}]}]
    names = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "PreCompact", "PostCompact", "PermissionRequest", "Stop", "StopFailure", "SessionEnd", "Notification", "SubagentStart", "SubagentStop", "PostToolBatch")
    # A session may set its own title (hub_title.py) without asking; nothing else is allowed here.
    titles = {"permissions": {"allow": [f"Bash(/usr/bin/python3 {shlex.quote(str(APP / 'hub_title.py'))} *)"]}}
    # A helper Claude Code starts in a worktree of its own gets the project's memory/ link and starts from the session's
    # commit, also in a repo whose settings the kit hasn't reached yet: Claude Code turns git hooks off for its worktrees,
    # so the kit's post-checkout link never runs there, and by default branches them from the remote's default branch.
    # An orchestrator is a hub session, and its helpers must start from its commit. The list is added to the repo's own
    # (Claude Code merges lists and the worktree object); baseRef here wins over the repo's, for hub sessions only (these
    # settings come before the project's). Sessions started outside the hub keep the repo's own baseRef.
    tree = {"worktree": {"symlinkDirectories": ["memory"], "baseRef": "head"}}
    # Roles are the person's settings (beside this instance's config): no session the hub starts may change them, by any
    # tool. Absolute rules start with // (Claude Code reads a single / as relative to the settings file). Edit rules
    # cover every file-editing tool; Claude Code 2.1.351 ignores Write(path) rules, and warns of each at every start.
    roles_dir = Path(os.path.realpath(CONFIG)).parent / "roles"
    roles_deny = [f"Edit(/{roles_dir}/**)"]
    # The orchestrator's and the roles' own files under the state folder (an approved plan, a role's text) are the hub's.
    roles_deny += [f"Edit(/{path}/orch/**)" for path in dict.fromkeys((str(STATE), os.path.realpath(STATE)))]
    # Their keys and records: the keys are never read, the records never written, by any session the hub starts.
    roles_deny += [rule for path in dict.fromkeys((str(STATE), os.path.realpath(STATE))) for rule in (
        f"Read(/{path}/roles-key)", f"Edit(/{path}/roles-key)", f"Edit(/{path}/roles-ledger.json)",
        f"Read(/{path}/orch-key)", f"Edit(/{path}/orch-key)", f"Edit(/{path}/orch-ledger/**)", f"Edit(/{path}/access/**)")]  # access: paired devices
    # Push to the iPhone (hub_apns.py): its registry is the hub's, and the APNs key the config names is never read by a session.
    roles_deny += [f"Edit(/{path}/push/**)" for path in dict.fromkeys((str(STATE), os.path.realpath(STATE)))]
    import hub_apns
    roles_deny += [rule for key in hub_apns.key_paths() for rule in (f"Read(/{key})", f"Edit(/{key})")]
    titles["permissions"]["deny"] = roles_deny
    # Skip permissions with a safety net (hub_handover.py): in bypassPermissions only, it asks before what can't be undone.
    # Orchestrator and pull request sessions build on this file, so they carry it too; a hub-wide session doesn't.
    guard = {"matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit|mcp__.*",
             "hooks": [{"type": "command", "command": shlex.join(["/usr/bin/python3", "-S", str(APP / "hub_handover.py"), *(w for repo in NO_VCS for w in ("--no-vcs", str(repo)))]), "timeout": 30}]}
    hooks = {name: hook + [guard] if name == "PreToolUse" else hook for name in names}
    text = json.dumps({**titles, **tree, "hooks": hooks})
    if not HOOKS.exists() or HOOKS.read_text() != text:  # running sessions read this file, so it is never seen half written
        spare = HOOKS.with_suffix(".tmp")
        spare.write_text(text)
        os.replace(spare, HOOKS)
    # A hub session runs in no repo, so no repo's settings guard the stores for it: it carries the kit's own guard and the
    # deny rules the kit gives every repo for the stores in ~/agent-memory. These hold with permissions skipped.
    try:
        snippet = json.loads((KIT / "settings.snippet.json").read_text())
        deny = [rule for rule in snippet.get("permissions", {}).get("deny", []) if "~/agent-memory/" in rule or rule.startswith("Bash(chflags")]
    except (OSError, ValueError):
        deny = []
    deny = deny or ["Edit(~/agent-memory/*/ORG.md)", "Edit(~/agent-memory/*/STEERING.md)", "Edit(~/agent-memory/*/INDEX.md)", "Edit(~/agent-memory/*/CHANGELOG.md)",
                    "Edit(~/agent-memory/*/project/**)", "Edit(~/agent-memory/*/dreams/*-applied.json)", "Bash(chflags *)"]
    guard = {"matcher": "Bash", "hooks": [{"type": "command", "command": f"python3 {shlex.quote(str(KIT / 'scripts' / 'guard_memory.py'))}"}]}
    hub_text = json.dumps({"permissions": {"deny": deny + roles_deny}, **tree, "hooks": {name: hook + ([guard] if name == "PreToolUse" else []) for name in names}})
    if not HUB_SETTINGS.exists() or HUB_SETTINGS.read_text() != hub_text:
        spare = HUB_SETTINGS.with_suffix(".tmp")
        spare.write_text(hub_text)
        os.replace(spare, HUB_SETTINGS)
    # An orchestrator session's settings: these, plus its gate hooks and the deny rules that keep sessions out of the
    # person's decisions (hub_orch.session_settings). Written only while the feature is on; a plain session never has them.
    import hub_orch
    hub_orch.wire()
    if hub_orch.available():
        hub_orch.write_settings(json.loads(text))


# ── the person's tier: what only the person may do, done through this hub ──
def the_person(action: str):
    """The one place that decides whether a request for something only the person may do comes from the person.

    Today it decides nothing more than the server already has: the request carried the owner's login, the app's Host
    and its Origin. That keeps other people on the tailnet and other sites in the browser out. It does not tell the
    person from a program running as them on this Mac, which can read the same three values and send them. A real
    proof of a person (a password, Touch ID) belongs here and nowhere else: raise Refused when it fails.
    """
    return None


def version() -> str:
    """Which build of the hub this server runs: the interface and the code it was started with. A page loaded from an
    earlier build asks to be reloaded when this changes."""
    return _version


def _built() -> str:
    seen = hashlib.sha256()
    for path in sorted([*APP.glob("*.py"), *(APP / "ui").glob("app.*"), APP / "ui" / "index.html"]):
        seen.update(path.read_bytes())
    return seen.hexdigest()[:12]


CATCHER = "dream-catcher"  # who acted, in the log, when the Dream Catcher's verdict was carried out (hub_catcher.py)
WHO_NAMES = {"human": "you", "dreamer": "dream", CATCHER: "Dream Catcher"}  # a writer in the log as the Memory page names it, in History and a file's Changes alike


def record_action(name: str, action: str, what: str, by: str = "", why: str = ""):
    """Write down that something only the person may do was done through this hub, with the store's commit it left.
    The store's own history says that it happened; this says by which door, so a call the person didn't make shows.
    `by` is the person's delegate that decided it (the Dream Catcher), with its reason; empty when the person did."""
    head = run("git", "-C", STORES / name, "rev-parse", "HEAD").stdout.strip()
    ACTIONS.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": int(time.time()), "project": name, "action": action, "what": what[:300], "commit": head, **({"by": by, "why": why[:300]} if by else {})}
    with write_lock, open(ACTIONS, "a") as log:
        log.write(json.dumps(row) + "\n")


PERSON_COMMITS = (("memory(human): ", "Principles edited"), ("needs: what ", None), ("proposal: dismissed ", "Dismissed"), ("proposal: a declined item may be proposed again", "Allowed a declined item again"))
WITHDRAWN = re.compile(r"^proposal: (.+) of (\S+-proposal\.md) was withdrawn$")


def recent_actions(name: str, store: Path) -> list:
    """The last things done to this memory that only the person may do: newest first, from the store's own history
    (so it holds whichever way they were done), each marked when it came through this hub. Giving up a dream leaves
    no commit, so those come from the hub's own list."""
    mine = []
    for line in (ACTIONS.read_text().splitlines() if ACTIONS.exists() else []):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("project") == name:
            mine.append(row)
    through = {row.get("commit") for row in mine if row.get("action") != "release"}
    caught = {row.get("commit"): row.get("why", "") for row in mine if row.get("by") == CATCHER and row.get("action") != "tick"}
    found = []
    for row in run("git", "-C", store, "log", "-200", "--format=%H%x09%ct%x09%s").stdout.splitlines():
        commit, _, rest = row.partition("\t")
        when, _, subject = rest.partition("\t")
        said = next((f"{words} {subject[len(start):]}".strip() if start.endswith("dismissed ") else words or need_words(subject) for start, words in PERSON_COMMITS if subject.startswith(start)), None)
        taken = WITHDRAWN.match(subject)
        if taken:
            said = f"Took back {taken[1]} of {taken[2]}"
        if said and when.isdigit():
            found.append({"at": int(when), "what": said, "hub": commit in through, **({"by": CATCHER, "why": caught[commit]} if commit in caught else {})})
    found += [{"at": row["at"], "what": "Gave up a dream that was running", "hub": True} for row in mine if row.get("action") == "release" and isinstance(row.get("at"), int)]
    # A tick leaves no commit (the proposal is committed when it is applied), so the Dream Catcher's are listed from the hub's own log.
    found += [{"at": row["at"], "what": f"Ticked {row.get('what', '')}", "hub": True, "by": CATCHER, "why": row.get("why", "")}
              for row in mine if row.get("by") == CATCHER and row.get("action") == "tick" and isinstance(row.get("at"), int)]
    return sorted(found, key=lambda row: row["at"], reverse=True)[:12]


# ── projects ──
def store_of(name: str) -> Path:
    if not NAME.match(name or ""):
        raise Refused("That isn't a project name.")
    store = STORES / name
    if not (store / "ORG.md").exists():
        raise Refused("There's no project with that name.")
    return store


def repos_of(store: Path) -> list:
    listed = store / "roots.txt"
    lines = listed.read_text().splitlines() if listed.exists() else []
    return [line for line in lines if line.strip() and Path(line).is_dir()]


def entries(path: Path) -> int:
    return sum(1 for line in path.read_text(errors="ignore").splitlines() if line.startswith("- ")) if path.exists() else 0


def steering_of(repo: str):
    dream = Path(repo) / ".claude" / "commands" / "dream.md"
    text = dream.read_text() if dream.exists() else ""
    return text.split("\n## Steering", 1)[1].split("\n", 1)[1].strip() if "\n## Steering" in text else None


def trusted(repo: str) -> bool:
    try:
        return bool(_claude_json().get("projects", {}).get(repo, {}).get("hasTrustDialogAccepted"))
    except (OSError, ValueError):
        return True


_claude_cache = (0, {})


def _claude_json():
    global _claude_cache
    path = HOME / ".claude.json"
    mtime = path.stat().st_mtime
    if mtime != _claude_cache[0]:
        _claude_cache = (mtime, json.loads(path.read_text()))
    return _claude_cache[1]


def notes_carried(store: Path) -> bool:
    """Whether the newest dream already lists Claude's own notes, so what is left is to apply it and turn them off."""
    known = kit.record_of(store)["proposals"]
    path = store / "dreams" / known[-1]["name"] if known else None
    return bool(path and path.is_file()) and any(section_kind(line[3:].strip()) == "own-notes" for line in path.read_text(errors="ignore").splitlines() if line.startswith("## "))


def setup_of(name: str, store: Path, repos: list) -> list:
    """Only what's still undone, so a finished project shows nothing."""
    todo = []
    if (store / "ORG.md").read_text() == kit.untouched_principles():
        todo.append({"key": "org", "text": "Write your principles", "go": "memory/ORG.md"})
    steering = steering_of(repos[0]) if repos else None
    if steering is None or "<e.g." in steering or "<!-- default" in steering:
        todo.append({"key": "steering", "text": "Tell dreaming what matters", "go": "memory/steering"})
    if entries(store / "project" / "gotchas.md") < 3:
        todo.append({"key": "gotchas", "text": "Note 3 traps you already know", "go": "sessions"})
    for repo in repos:
        short = Path(repo).name
        if not trusted(repo):
            todo.append({"key": "trust", "text": f"Trust {short}: start a session and accept", "go": "sessions"})
        if not off_limits(repo) and not run("git", "-C", repo, "ls-files", "scripts/memwrite.py").stdout.strip() and run("git", "-C", repo, "check-ignore", "-q", "scripts/memwrite.py").returncode != 0:  # a repo off limits, or one that ignores it, keeps its kit untracked
            todo.append({"key": "commit", "text": f"Commit the kit in {short}", "go": "commit", "repo": repo})
    if repos and kit.keeps_own_notes(store, repos):
        todo.append({"key": "own-notes", "text": "Move Claude's own notes into memory", "go": "dreams", "carried": notes_carried(store),
                     "then": kit.retire_command(name)})
    return todo


def stores() -> list:
    """Every project: a folder in ~/agent-memory whose name a project can have, holding its principles."""
    return [s for s in sorted(STORES.iterdir()) if NAME.match(s.name) and (s / "ORG.md").exists()] if STORES.exists() else []


def own_repos() -> set:
    """This hub's own repository: the folder above hub/, and when that is a git worktree, the checkout it belongs to too
    (read from its .git file, no git run), so a worktree of the hub finds the same home project as the hub itself."""
    top = APP.parent
    own = {top.resolve()}
    try:
        marker = (top / ".git").read_text(errors="ignore").strip() if (top / ".git").is_file() else ""
    except OSError:
        marker = ""
    if marker.startswith("gitdir:"):
        gitdir = Path(marker[len("gitdir:"):].strip())  # <checkout>/.git/worktrees/<name>
        if gitdir.parent.name == "worktrees":
            own.add(gitdir.parent.parent.parent.resolve())
    return own


OWN_REPOS = own_repos()
HOME_DISPLAY = "Context Hub"  # the home project's name until its person names it in Project settings
_home = {"at": 0.0, "name": None}


def home_store():
    """The hub's home project, where the page shows hub-wide sessions (README, "Hub sessions"): the first store, by name,
    whose roots.txt lists this hub's own repository. None when no store does (another person's install): the page then
    keeps hub-wide sessions in a row of their own. Read again every few seconds, so a store made or changed shows soon."""
    if time.time() - _home["at"] > 5:
        _home["name"] = next((s.name for s in stores() if any(Path(r).resolve() in OWN_REPOS for r in repos_of(s))), None)
        _home["at"] = time.time()
    return _home["name"]


def owner_of(path: Path):
    """The project whose roots.txt lists this folder, or None."""
    for store in STORES.iterdir() if STORES.is_dir() else []:
        if store.is_dir() and str(path) in repos_of(store):
            return store.name
    return None


def folders() -> dict:
    """What the New project page offers: the git folders in the projects folder that no project has yet, and the names
    of everything else there, so the page can say ahead of Create that the folder a name would make is already there.
    A projects folder or a ~/agent-memory that isn't there yet (a fresh Mac) is an empty list, never a failure."""
    used = set()
    for store in STORES.iterdir() if STORES.is_dir() else []:
        if store.is_dir():
            used.update(repos_of(store))
    found = [p for p in PROJECTS.iterdir() if not p.name.startswith(".")] if PROJECTS.is_dir() else []
    free = sorted(p.name for p in found if (p / ".git").exists() and str(p) not in used)
    plain = sorted(p.name for p in found if p.is_dir() and not p.is_symlink() and not (p / ".git").exists() and str(p) not in used)  # can be picked too: Create makes it a repo
    return {"root": pasteable(PROJECTS), "folders": free, "plain": plain, "taken": sorted(p.name for p in found if p.name not in free), "stores": pasteable(STORES), "schedules": kit.SCHEDULES, "graphify": codemap.tool()}


def slug_of(text: str) -> str:
    """The id a project's name gives: its store, its new folder, its URL. Lowercase ASCII letters, digits and single
    dashes: accents come off (Café is cafe), spaces, underscores and anything else become one dash, and none is left at
    either end. "" when nothing usable is left. ui/app.js slugOf is the same rule, for the hint under the field."""
    import unicodedata
    bare = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.category(c).startswith("M")).lower()
    return re.sub(r"[^a-z0-9]+", "-", bare).strip("-")[:41].rstrip("-")


_creating = threading.Lock()  # one New project at a time: two presses of the same name must not both make it
_step = {"name": "", "step": "", "plan": []}  # how far the create that runs now has got, for the page: folder, memory, commit
_last = {}  # how the last create ended, kept LAST_FOR seconds: a phone that lost the long POST's answer still learns it
LAST_FOR = 600
STEP_ORDER = ("folder", "memory", "commit")


def create_plan(name: str, chosen: list) -> list:
    """What a create of `name` in the folders `chosen` will do, line by line, each with the step of the progress it is
    part of: the page's own list (ui/app.js pageNew, steps()) for the parts the hub does, in the same words, so a
    phone that shows it says what the desk says. The lines the page adds after these (Steering, principles, the map)
    are the page's own saves, made after the create: the hub never knows of them."""
    root, stores_at = pasteable(PROJECTS), pasteable(STORES)
    at = f"{root}/{name}"
    there = not chosen and (PROJECTS / name).exists()
    fresh = not chosen and not there
    plain = [f for f in chosen if (PROJECTS / f).is_dir() and not (PROJECTS / f / ".git").exists()]
    lines = [("folder", f"Use {', '.join(chosen)}, where {'they are' if len(chosen) > 1 else 'it is'}" if chosen else
              f"Use {at}, which is already there, if you say so" if there else f"Make the folder {at}, a new git repository")]
    if plain:
        lines.append(("folder", f"Make {', '.join(plain)} a git repository. Your files stay, uncommitted"))
    lines.append(("memory", f"Make its memory, {stores_at}/{name}{', and start a dream by itself when one is due, which uses your Claude plan' if kit.SCHEDULES else ''}"))
    if fresh:
        lines.append(("commit", "Add the memory kit to the folder: CLAUDE.md, scripts/ and .claude/, and commit it"))
    else:
        lines.append(("memory", f"Add the memory kit to {'each folder' if len(chosen) > 1 else 'the folder'}: scripts/, .claude/, a link named memory, and a git hook that gives new worktrees that link"))
        lines.append(("memory", "Add a section to CLAUDE.md and entries to .claude/settings.json. What is there stays, and you commit it"))
    return [{"key": key, "text": text} for key, text in lines]


def create_progress() -> dict:
    """GET /api/projects/progress: the create that runs now (`name`, its `step`, its `plan` and the steps `done`), and
    `last`, how the one before ended (its outcome, or the refusal in the hub's words with what came with it), for
    LAST_FOR seconds. The page asks it every 250 ms while its own create runs and reads only name and step."""
    now = dict(_step, plan=list(_step["plan"]))
    step = now["step"]
    now["done"] = list(STEP_ORDER[:STEP_ORDER.index(step)]) if step in STEP_ORDER else []
    last = dict(_last)
    now["last"] = last if last and time.time() - last.get("at", 0) < LAST_FOR else None
    return now


def _create_ended(name: str, display: str, plan: list, done: list, **outcome):
    _last.clear()
    _last.update({"name": name, "display": display, "at": time.time(), "plan": plan, "done": done, **outcome})


def create_project(body: dict):
    """A project from the name its person typed. The name is shown as typed (its profile's display); the id that the
    store, the new folder and URLs need is its slug. With no folder picked a new one is made in the projects folder,
    named by the id; if that folder is already there the person is asked (use_existing) before it is used. A create
    that fails takes back what it made, so a second try starts clean."""
    display = " ".join(str(body.get("name", "")).split())
    if not display:
        raise Refused("Give the project a name.")
    if len(display) > 40:
        raise Refused("Keep the name to 40 characters.")
    name = slug_of(display)
    if not NAME.match(name):
        raise Refused("Use at least one letter or number.")
    chosen = [str(f) for f in body.get("folders", [])]
    with _creating:
        plan = create_plan(name, chosen)
        try:
            _step.update(name=name, step="folder", plan=plan)
            made = _create(name, display, chosen, body.get("use_existing") is True)
        except Refused as refused:
            _create_ended(name, display, plan, create_progress()["done"], ok=False, error=str(refused), **refused.more)
            raise
        except Exception:
            _create_ended(name, display, plan, create_progress()["done"], ok=False, error="Something went wrong.")
            raise
        finally:
            _step.update(name="", step="", plan=[])
        _create_ended(name, display, plan, [key for key in STEP_ORDER if any(line["key"] == key for line in plan)], ok=True, fresh=made.get("fresh"))
        return made


def _create(name: str, display: str, chosen: list, use_existing: bool):
    if (STORES / name).exists():
        had = profile_of(name)["display"]
        raise Refused(f"There's already a project called {had}." if had.lower() == display.lower()
                      else f"{display} would have the id {name}, and {had} has it already. Pick another name.")
    clash = next((s.name for s in stores() if profile_of(s.name)["display"].lower() == display.lower()), None)
    if clash:
        raise Refused(f"There's already a project called {display}.")
    repos = []
    for folder in chosen:
        path = (PROJECTS / folder).resolve()
        if path.parent != PROJECTS.resolve() or not path.is_dir():
            raise Refused(f"{folder} isn't a folder in {pasteable(PROJECTS)}.")
        repos.append(path)
    made_folder = fresh = False
    made_git = [path for path in repos if not (path / ".git").exists()]  # folders this create makes a git repository
    if not repos:
        path = PROJECTS / name
        if path.exists() or path.is_symlink():
            if not path.is_dir() or path.is_symlink():
                raise Refused(f"{pasteable(path)} is already there and isn't a folder. Pick another name.")
            owner = owner_of(path)
            if owner:
                raise Refused(f"{pasteable(path)} already belongs to {profile_of(owner)['display']}. Pick another name.")
            if not use_existing:
                raise Refused(f"{pasteable(path)} is already there.", folder=pasteable(path), git=(path / ".git").exists())
            made_git = [] if (path / ".git").exists() else [path]
        else:
            PROJECTS.mkdir(parents=True, exist_ok=True)
            path.mkdir()
            made_folder = True
            run("git", "init", "-q", "-b", "main", path)
            run("git", "-C", path, "commit", "-q", "--allow-empty", "-m", "Start")
            fresh = True
        repos = [path]
    for path in repos:
        if kit.replaces(path):
            _stop(f"{pasteable(path)} has a /dream command of its own (.claude/commands/dream.md), and the kit would write over it. Rename that file, then press Create again. Nothing was changed.")
        theirs = kit.clashes(path)
        if theirs:
            _stop(f"{pasteable(path)} has {'a file' if len(theirs) == 1 else 'files'} of its own with a name the memory kit needs: {', '.join(theirs[:5])}{f' and {len(theirs) - 5} more' if len(theirs) > 5 else ''}. Rename {'it' if len(theirs) == 1 else 'them'}, then press Create again. Nothing was changed.")
    for path in made_git:
        run("git", "init", "-q", "-b", "main", path)
        run("git", "-C", path, "commit", "-q", "--allow-empty", "-m", "Start")  # nothing of yours is added: the kit stays for you to commit
    before = [_as_it_is(r) for r in repos]
    try:
        _step["step"] = "memory"
        result = kit.install(name, repos)
        if result.returncode != 0:
            raise Refused(result.stderr.strip()[-300:] or "The install failed.")
        if fresh:  # a brand-new repo has nobody else's work on it, so the kit goes straight onto main
            _step["step"] = "commit"
            commit_paths(str(repos[0]))
    except Exception as error:
        whole = _take_back(name, repos, before, made_folder, made_git)
        if not isinstance(error, Refused):
            raise
        plain = f"The project wasn't made. {'Everything is back as it was.' if whole else 'Not every file could be put back: look at git status in the folder.'} {_why(str(error))}"
        raise Refused(f"{plain} The kit said: {error}", plain=plain, detail=str(error))
    if display != name:
        PROFILES.mkdir(parents=True, exist_ok=True)
        (PROFILES / f"{name}.json").write_text(json.dumps({"display": display, "icon": None}))
    return {"name": name, "display": display, "fresh": str(repos[0]) if fresh else None}


def _stop(plain: str):
    raise Refused(plain, plain=plain)  # `plain`: the page says it beside Create, as the name isn't what is wrong


def _why(said: str) -> str:
    """What stopped the kit's install, in words for the person: its own go beside them, behind a fold."""
    if "/memory already exists" in said:
        return "The folder has something of its own named memory, where the kit puts its link. Rename it and try again."
    if "post-checkout" in said:
        return "The folder has a post-checkout git hook of its own (Git LFS adds one), and the kit needs that place for itself: its updates write the whole hook again. A folder that needs its own hook there can't be a project yet."
    if "JSONDecodeError" in said:
        return "A settings file in the folder's .claude isn't valid JSON. Put it right and try again."
    if "scripts" in said and "File exists" in said:
        return "The folder has a file named scripts, where the kit needs a folder. Rename it and try again."
    return "The memory kit couldn't be added to the folder."


def _as_it_is(repo) -> dict:
    """What the kit's install may change in a folder, as it is before: each file's bytes and mode (None: not there),
    the folders that aren't there yet, and which of it and its worktrees have no memory yet."""
    common = run("git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip() or str(Path(repo) / ".git")
    trees = [line[9:] for line in run("git", "-C", repo, "worktree", "list", "--porcelain").stdout.splitlines() if line.startswith("worktree ")] or [str(repo)]
    files, folders = {}, set()
    for path in kit.writes(repo, trees, common):
        files[path] = (path.read_bytes(), path.stat().st_mode) if path.is_file() else None
        folders.update(p for p in path.parents if not p.exists())
    return {"files": files, "folders": folders, "unlinked": [Path(tree) / "memory" for tree in trees if not os.path.lexists(Path(tree) / "memory")]}


def _take_back(name: str, repos: list, before: list, made_folder: bool, made_git: list):
    """Undo a create that failed part way: the store it made, the memory links it put in folders, what the kit wrote in
    them (a file of yours it added to gets its own text back), the folder or the .git it made. Only what this create
    made: the store didn't exist before it (it was checked), and _as_it_is says what the folders held. True when every file could be put back."""
    store, whole = STORES / name, True
    kit.unschedule(name, repos[0])  # while its memory link still says which store it is
    for had in before:
        for link in had["unlinked"]:
            if link.is_symlink() and os.path.realpath(link) == os.path.realpath(store):
                link.unlink()
        for path, was in had["files"].items():
            try:
                if was is None:
                    if path.is_file():
                        path.unlink()
                elif not path.is_file() or path.read_bytes() != was[0]:
                    path.write_bytes(was[0])
                    path.chmod(was[1] & 0o7777)
            except OSError as error:  # the rest is still put back
                whole = False
                print(f"error: {path} could not be put back: {error}", flush=True)
        for folder in sorted(had["folders"], key=lambda p: -len(p.parts)):
            try:
                folder.rmdir()  # only one that is empty goes
            except OSError:
                pass
    if store.is_dir():
        subprocess.run(["chflags", "-R", "nouchg", str(store)], capture_output=True)  # ORG.md is locked against every route
        shutil.rmtree(store, ignore_errors=True)
    if made_folder:
        shutil.rmtree(repos[0], ignore_errors=True)
    for path in made_git:
        shutil.rmtree(Path(path) / ".git", ignore_errors=True)
    return whole


def commit_paths(repo: str) -> list:
    """Commit the kit's files and nothing else, and give the ones git ignores, which stay as they are. Once they are in, a later commit holds a change to them (Steering, a newer kit)."""
    paths = [path for path in kit.committed() if (Path(repo) / path).exists()]  # an older kit has fewer
    ignored = run("git", "-C", repo, "check-ignore", "--", *paths).stdout.splitlines()  # by the repo's .gitignore or yours: git would refuse the whole commit over one of them
    paths = [path for path in paths if path not in ignored]
    if not paths:
        return ignored
    had = run("git", "-C", repo, "ls-files", "scripts/memwrite.py").stdout.strip()
    run("git", "-C", repo, "add", "--", *paths)
    if ignored and run("git", "-C", repo, "diff", "--cached", "--quiet", "--", *paths).returncode == 0:
        return ignored  # what changed is ignored
    result = run("git", "-C", repo, "commit", "-q", "-m", "Update the agent memory kit" if had else "Add the agent memory kit", "--", *paths)
    if result.returncode != 0:
        raise Refused(result.stderr.strip()[:200] or "Nothing to commit.")
    return ignored


def commit_kit(name: str, body: dict):
    store = store_of(name)
    repo = str(body.get("repo", ""))
    if repo not in repos_of(store):
        raise Refused("That folder isn't part of this project.")
    if off_limits(repo):
        raise Refused(f"The hub never commits in {Path(repo).name}: its kit files stay untracked there.")
    if (Path(repo) / ".jj").exists():
        raise Refused("This repo uses jj, so commit the kit there with jj.")
    return {"ok": True, "ignored": commit_paths(repo)}


def set_map(name: str, body: dict):
    """The code map's switch (hub_codemap.py). Downloading Graphify is the person's to agree to."""
    store_of(name)
    if body.get("install"):
        the_person("install Graphify")
    return codemap.set_on(name, body)


def map_page(name: str):
    store_of(name)
    return codemap.page(name)


def map_find(name: str, asked):
    store_of(name)
    return codemap.find(name, asked)


def map_graph(name: str, asked, at):
    store_of(name)
    return codemap.graph(name, asked, at)


def retry_map(name: str, body: dict):
    store_of(name)
    return codemap.retry(name)


def has_code(repos: list) -> bool:
    """Whether a project has files of its own yet, beside the kit's: its first session then starts by reading them."""
    ours = set(kit.committed())
    return any(path not in ours and not path.startswith(".claude/") for repo in repos for path in run("git", "-C", repo, "ls-files").stdout.splitlines())


# ── memory ──
TIERS = {"ORG.md": "yours", "STEERING.md": "yours", "INDEX.md": "generated", "CHANGELOG.md": "log"}


def memory_files(name: str) -> list:
    store = store_of(name)
    paths = [store / f for f in TIERS] + sorted((store / "project").glob("*.md")) + sorted((store / "inbox").glob("*.md")) \
        + sorted(p for p in (store / "agents").glob("*/scratch.md") if p.parent.name != "_template")
    out = []
    for p in paths:
        if p.exists():
            rel = str(p.relative_to(store))
            out.append({"path": rel, "tier": TIERS.get(rel, "agents"), "lines": len(p.read_text(errors="ignore").splitlines()), "at": p.stat().st_mtime})
    return out


def safe_path(store: Path, rel: str) -> Path:
    path = (store / rel).resolve()
    if path.suffix != ".md" or store.resolve() not in path.parents or ".git" in path.parts or "dreams" in path.relative_to(store.resolve()).parts:
        raise Refused("That file isn't part of this memory.")
    if not path.exists():
        raise Refused("That file doesn't exist.")
    return path


def read_memory(name: str, rel: str) -> dict:
    store = store_of(name)
    repos = repos_of(store)
    if rel == "steering":
        text = (steering_of(repos[0]) if repos else "") or ""
        return {"path": rel, "content": text, "hash": sha(text), "editable": True, "history": []}
    path = safe_path(store, rel)
    text = path.read_text(errors="ignore")
    # Newest first. An edit carries the line before and after, a removal the line that went: the kit's log says which.
    history = [{**{key: row[key] for key in ("when", "agent", "session", "why", "was", "now")}, "who": WHO_NAMES.get(row["agent"], row["agent"])} for row in reversed(kit.log_rows(store)) if row["file"] == rel] if rel != "CHANGELOG.md" else []
    return {"path": rel, "content": text, "hash": sha(text), "editable": rel == "ORG.md", "history": history[:30]}


def write_memory(name: str, body: dict):
    store = store_of(name)
    rel, content, expect = body.get("path"), str(body.get("content", "")), body.get("expect")
    if len(content) > 100_000:
        raise Refused("That's too long for memory.")
    with write_lock:
        if rel == "steering":
            save_steering(repos_of(store), content, expect)
            return {"ok": True}
        if rel != "ORG.md":
            raise Refused("Only your principles are edited here. Agents write the rest.")
        the_person("save ORG.md")
        pinned = lambda text: sorted(line.rstrip() for line in text.splitlines() if line.rstrip().endswith(PIN))
        if pinned(content) != pinned((store / "ORG.md").read_text(errors="ignore")):
            raise Refused("A pin is added or taken off only by a dream's edit that you tick. Nothing was saved.")
        save_principles(store, content.rstrip("\n") + "\n", expect)
    record_action(name, "principles", "ORG.md saved")
    return {"ok": True}


def save_steering(repos: list, content: str, expect: str):
    """Steering lives in every repo of a store, in .claude/commands/dream.md, and must be the same block in each. A save
    writes all of them or none: every file is read and checked first (it is there, its block is the one you opened, and
    every repo's block is the same), the new files are written beside the old ones, then each is swapped in; if a swap
    fails, the ones already swapped go back to what they held."""
    if not repos:
        raise Refused("This project has no folder, so it has no Steering.")
    paths = [Path(repo) / ".claude" / "commands" / "dream.md" for repo in repos]
    missing = [str(p.parent.parent.parent).replace(str(HOME), "~", 1) for p in paths if not p.is_file()]
    if missing:
        raise Refused(f"{', '.join(missing)} has no .claude/commands/dream.md, so Steering can't be saved in every folder. Nothing was saved.")
    before = [p.read_text() for p in paths]
    blocks = [text.split("\n## Steering", 1)[1].split("\n", 1)[1].strip() if "\n## Steering" in text else "" for text in before]
    if len(set(blocks)) > 1:
        raise Refused("Steering isn't the same in every folder of this project, so a save would overwrite one of them. Nothing was saved.")
    if sha(blocks[0]) != expect:
        raise Refused("It changed since you opened it. Reload and try again.")
    after = [text.split("\n## Steering", 1)[0] + "\n## Steering (edit per project)\n" + content.strip() + "\n" for text in before]
    temps = []
    try:
        for path, text in zip(paths, after):
            tmp = path.with_name(path.name + ".hub-tmp")
            tmp.write_text(text)
            temps.append(tmp)
    except OSError as error:
        for tmp in temps:
            tmp.unlink(missing_ok=True)
        raise Refused(f"Steering wasn't saved: {error}. Nothing was changed.")
    swapped = []
    try:
        for path, tmp in zip(paths, temps):
            os.replace(tmp, path)
            swapped.append(path)
    except OSError as error:
        for path in swapped:
            path.write_text(before[paths.index(path)])
        for tmp in temps:
            tmp.unlink(missing_ok=True)
        raise Refused(f"Steering wasn't saved: {error}. Every folder is as it was.")


def locked_write(path: Path, text: str):
    """Write the person's tier: the lock comes off for the write and goes back on whatever happens to it."""
    run("chflags", "nouchg", path)
    try:
        path.write_text(text)
    finally:
        run("chflags", "uchg", path)


def save_principles(store: Path, text: str, expect: str):
    """Save ORG.md and have the kit seal it: its memcheck.py --seal writes the log row and commits, under the store's
    lock, so a save here is versioned exactly like one made by hand. If the kit can't seal it (git is busy, another
    writer holds the memory, the kit doesn't answer) the file goes back to what it held and the person is told, so the
    store is never left changed and unversioned. Whatever happens, the file is locked again."""
    path, log = store / "ORG.md", store / "CHANGELOG.md"
    before = path.read_text()
    if sha(before) != expect:
        raise Refused("It changed since you opened it. Reload and try again.")
    if text == before:
        return
    rows = log.read_bytes() if log.exists() else b""
    locked_write(path, text)
    try:
        trouble = kit.seal(store)
    except Refused as quiet:
        trouble = str(quiet)
    if trouble:
        locked_write(path, before)
        after = log.read_bytes() if log.exists() else b""
        added = after[len(rows):].decode(errors="ignore")
        if after.startswith(rows) and added.count("\n") == 1 and " | ORG.md | human | " in added:
            log.write_bytes(rows)  # the row the kit wrote for a change that is not there any more, and only that row
        raise Refused(f"Your principles were not saved, and ORG.md is as it was. {trouble}")


def search_memory(name: str, query: str) -> list:
    needle = query.lower().strip()
    if len(needle) < 2:
        return []
    store = store_of(name)
    hits = []
    for item in memory_files(name):
        for number, line in enumerate((store / item["path"]).read_text(errors="ignore").splitlines(), 1):
            if needle in line.lower():
                hits.append({"path": item["path"], "line": number, "text": line.strip()[:220]})
                if len(hits) >= 80:
                    return hits
    return hits


# ── memory as lessons ──
# The store's lines, read the way the kit writes them (its memory-template/ and build_index.py): one list item per lesson,
# `- [date] text (checked: how)`, pinned when its first line ends ` (pin)`. A line's kind is what its own words say
# (`Decision:`, `Rule:`), else what its file is for. Nothing else is worked out: a line in neither shape, a paragraph or
# a table is passed on whole, as "note". Read only: lessons are written by the kit's guarded commands, never from here.
LESSON = re.compile(r"^[-*]\s+(?:\[(\d{4}-\d{2}-\d{2})\]\s*)?(\S.*)$")
EVIDENCE = re.compile(r"\s*\(((?:checked:|by\s)(?:[^()]|\([^()]*\))*)\)\.?$")  # the kit's own rule for how a line says it is known
FILE_KINDS = {"decisions.md": "decision", "gotchas.md": "trap", "architecture.md": "fits"}
SHAPES = (("Decision: ", ". Why: "), ("Rule: ", ". Because "))


def lesson_of(first: str, rest: list, file: str) -> dict:
    """One list item as its parts: every word of it is in one of them, or is the date, the pin or the shape's own label."""
    date, text = LESSON.match(first).groups()
    pinned = text.endswith(PIN)
    text = text[:-len(PIN)].rstrip() if pinned else text
    tail = EVIDENCE.search(text)
    body, how = (text[:tail.start()], tail[1]) if tail else (text, "")
    name, kind, why = file.rsplit("/", 1)[-1], "", ""
    for label, turn in SHAPES:
        if body.startswith(label):
            kind = "decision" if label == "Decision: " else "fits" if name == "architecture.md" else "works"
            body, _, why = body[len(label):].partition(turn)
            break
    else:
        kind = FILE_KINDS.get(name, "note")
        if kind == "trap" and " → " in body:
            body, _, why = body.partition(" → ")
    return {"kind": kind, "text": body, "why": why, "how": how, "date": date or "", "pinned": pinned, "more": "\n".join(rest)}


def lessons_in(text: str, file: str) -> list:
    """Every part of a file that says something, in the file's order: its lessons, and whatever isn't one as it is.
    Headings aren't entries (an entry names the one it stands under), and neither are comments, which are the kit's hints."""
    out, under, fence, comment, current = [], "", False, False, None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not fence:
            if comment or line.lstrip().startswith("<!--"):
                comment = "-->" not in line
                after = "" if comment else line.split("-->", 1)[1].strip()
                if not after:
                    continue
                line = after
            if not line:
                if current and current["loose"]:
                    current = None
                continue
            heading = re.match(r"^#{1,6}\s+(.*)$", line)
            if heading:
                under, current = (heading[1] if line.startswith("##") else ""), None
                continue
        item = not fence and LESSON.match(line)
        if item or current is None or (not current["loose"] and not line.startswith((" ", "\t")) and not fence):
            current = {"line": number, "under": under, "first": line, "rest": [], "loose": not item}
            out.append(current)
        else:
            current["rest"].append(line)
        if line.lstrip().startswith("```"):
            fence = not fence
    found = []
    for at in out:
        one = {"kind": "note", "text": "\n".join([at["first"], *at["rest"]]), "why": "", "how": "", "date": "", "pinned": False, "more": "", "as_is": True} if at["loose"] \
            else lesson_of(at["first"], at["rest"], file)
        found.append({**one, "file": file, "line": at["line"], "under": at["under"]})
    return found


def unfilled(text: str) -> str:
    """The person's file without the lines that are still the kit's to fill in: what is shown when the kit can't say what it loads."""
    shipped = {"".join(line.split()) for line in kit.untouched_principles().splitlines()}
    return "\n".join(line for line in text.splitlines() if "".join(line.split()) not in shipped and "<e.g." not in line)


def lessons_of(name: str) -> dict:
    """Memory as a person reads it: your rules (ORG.md, then Steering, as sessions are given them, so without a line number in their file) and every line of project/*.md,
    with what each session starts with. `start` is None when the kit can't say it."""
    store = store_of(name)
    repos = repos_of(store)
    start = kit.start_of(store, repos)
    org = start["rules"] if start else unfilled((store / "ORG.md").read_text(errors="ignore"))
    steer = start["steering"].partition("\n")[2] if start else unfilled((steering_of(repos[0]) if repos else "") or "")  # its first line is the kit's own lead-in
    rules = [{**one, "kind": "rule", "line": 0} for one in lessons_in(org, "ORG.md") + lessons_in(steer, (start or {}).get("steering_file") or "steering")]
    lines = [one for path in sorted((store / "project").glob("*.md")) for one in lessons_in(path.read_text(errors="ignore"), f"project/{path.name}")]
    others = [p for p in memory_files(name) if p["path"].startswith(("inbox/", "agents/"))]
    return {"rules": rules, "written": {"org": bool(org.strip()), "steering": bool(steer.strip())}, "lessons": lines, "notes": len(others), "folder": bool(repos),
            "start": {key: start[key] for key in ("limit", "wanted", "used", "titles")} if start else None}


# ── dreams ──
ITEM = re.compile(r"^- \[([ xX])\] (.*)$")
MOVES = re.compile(r"^(\S+\.md): (.+)$")  # under a split: one new file and the lines that move there
NOT_CARRIED = re.compile(r"^- Not carried over: (.+)$")
NUMBERED = re.compile(r'^(\d+)\.\s+(.+?)\s+—\s+([^—]+?)(?:\s+—\s+(.*))?$')


# The two sections a person has to know apart: text only they can change, and notes Claude Code kept outside memory.
SECTION_KINDS = (("Roles", "roles"), ("ORG.md and Steering", "yours"), ("Claude's own notes", "own-notes"), ("Unchecked facts", "unchecked"), ("Needs you", "needs"))
NEED_LINE = re.compile(r"^- (?!\[[ xX]\] )(.+)$")  # a plain line under "Needs you": no tick box, never memory
RESOLVED = "resolved: "  # how the kit's dream says a need it said before has been put right


def section_kind(name: str) -> str:
    plain = name.replace("\u2019", "'")
    return next((kind for start, kind in SECTION_KINDS if plain.startswith(start)), "")


def detail(item: dict, row: str):
    """One of the indented lines under an item, as the kit's dream writes them (.claude/commands/dream.md).

    `replaces:` is taken whole, because the line it quotes can hold anything, " · " included: for an edit it is the
    current line, for a merge the opening words of each line it stands for, separated by " ; ". Under a split, a
    line that starts with a file names the lines that move there. Every other line is facts separated by " · ".
    """
    if row.startswith("replaces:"):
        value = row[len("replaces:"):].strip()
        if item["action"].startswith("merge"):
            item["stands_for"] = [part.strip() for part in value.split(" ; ") if part.strip()]
        else:
            item["replaces"] = value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value
    elif item["action"].startswith("split") and MOVES.match(row):
        item["moves"].append({"file": MOVES.match(row)[1], "lines": [part.strip() for part in MOVES.match(row)[2].split(" ; ") if part.strip()]})
    else:
        for part in row.split(" · "):
            if ": " in part:
                key, value = part.split(": ", 1)
                item["details"][key.strip()] = value.strip()


PIN = " (pin)"  # how a pinned entry's first line ends. Only the dreamer's applied edit adds or removes it


def pin_change(item: dict) -> str:
    """"pin" or "unpin" for an edit item whose new line and the line it replaces differ only by the pin suffix, else empty."""
    new, old = item["quote"], item["replaces"]
    if item["action"] != "edit" or not new or not old:
        return ""
    return "pin" if new == old + PIN else "unpin" if old == new + PIN else ""


def pins_of(store: Path) -> list:
    """The pinned entries of a store, file by file: each line of project/*.md that ends with the pin suffix, as a title
    without its date or the suffix. Read only: the hub never writes the suffix."""
    out = []
    for path in sorted((store / "project").glob("*.md")):
        for number, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
            if line.rstrip().endswith(PIN):
                title = re.sub(r"^- (\[[^\]]*\] )?", "", line.rstrip()[:-len(PIN)]).strip()
                out.append({"file": f"project/{path.name}", "line": number, "title": title if len(title) <= 160 else title[:159].rstrip() + "…"})
    return out


def parse_proposal(text: str) -> dict:
    title, sections, current, group = "", [], None, ""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            current = {"name": line[3:].strip(), "groups": [], "text": [], "skipped": [], "needs": []}
            sections.append(current)
            group = ""
        elif current is None:
            continue
        elif line.startswith("### "):
            group = line[4:].strip()
        elif current["name"].startswith("Needs you") and NEED_LINE.match(line):
            said = NEED_LINE.match(line)[1].strip()
            current["needs"].append({"text": said[len(RESOLVED):] if said.startswith(RESOLVED) else said, "resolved": said.startswith(RESOLVED)})
        elif ITEM.match(line) and not current["name"].startswith("Needs you"):  # the kit reads no tick line there as an item
            m = ITEM.match(line)
            item = {"line": index, "checked": m[1] != " ", "group": group, "text": m[2], "n": None, "file": "", "action": "", "quote": "", "details": {},
                    "replaces": "", "stands_for": [], "moves": [], "facts": [], "pin": ""}
            found = NUMBERED.match(m[2])
            if found:
                item.update(n=int(found[1]), file=found[2], action=found[3].strip(), quote=(found[4] or "").strip().strip('"'))
            j, under = index + 1, []
            while j < len(lines) and lines[j].startswith("      "):
                under.append(lines[j].strip())
                fact = kit.FACT.match(under[-1]) if item["action"] == kit.CARRY else None
                if fact:  # one checked fact of a carry item: "+" carries it, "-" leaves it out
                    item["facts"].append({"line": j, "sign": fact[1], "file": fact[2], "text": fact[3], "machine": fact[4]})
                else:
                    detail(item, under[-1])
                j += 1
            item["pin"] = pin_change(item)
            item["id"] = kit.item_id(m[2], under)  # the kit's name for this item: its apply record and what it carries on use it
            current["groups"].append(item)
        elif NOT_CARRIED.match(line) and len(NOT_CARRIED.match(line)[1].split(" — ")) >= 3:
            file, *subject, reason = NOT_CARRIED.match(line)[1].split(" — ")
            current["skipped"].append({"file": file.strip(), "subject": " — ".join(subject).strip(), "reason": reason.strip()})
        elif not line.startswith("      "):
            current["text"].append(line)
    out = {"title": title, "sections": [{"name": s["name"], "kind": section_kind(s["name"]), "items": s["groups"], "skipped": s["skipped"], "needs": s["needs"], "text": "\n".join(s["text"]).strip()} for s in sections]}
    return out


PROPOSAL_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}(-\d+)?-proposal\.md$")
CLOSED_WHY = {"applied": "This proposal was applied", "dismissed": "This proposal was dismissed", "earlier": "This proposal is from before the kit kept a record of proposals"}


def proposal_summary(store: Path, record: dict) -> dict:
    """One proposal for a list: what the kit's record says of it, and what its file holds. A closed proposal's file can be gone."""
    path = store / "dreams" / record["name"]
    text = path.read_text(errors="ignore") if path.is_file() else ""
    items = [m for m in map(ITEM.match, text.splitlines()) if m]
    return {"file": record["name"], "title": text.splitlines()[0].lstrip("# ").strip() if text else record["name"], "gone": not path.is_file(),
            "total": len(items), "changes": sum(1 for m in items if NUMBERED.match(m[2])), "ticked": sum(1 for m in items if m[1] != " "),
            "state": record["state"], "written": record["written"], "closed": record["closed"]}


def known_proposal(store: Path, file: str) -> dict:
    """The record of one proposal the store knows. A file in dreams/ that the kit's record doesn't know is not a proposal."""
    if not PROPOSAL_FILE.match(file or ""):
        raise Refused("That isn't a dream.")
    found = kit.record_of(store)
    if found["problem"]:
        raise Refused(found["problem"])
    record = next((p for p in found["proposals"] if p["name"] == file), None)
    if record is None and file in earlier_proposals(store, found["proposals"]):
        return {"name": file, "state": "earlier", "written": None, "closed": None}
    if record is None:
        raise Refused("That dream doesn't exist.")
    return record


def earlier_proposals(store: Path, known: list) -> list:
    """Proposals from before the kit kept a record: files the store's history holds and the record doesn't know. They can
    be read, and nothing else. A file git doesn't track is not one of these: no dream finished it, and the kit's check says so."""
    names = {p["name"] for p in known}
    tracked = run("git", "-C", store, "ls-files", "--", "dreams").stdout.splitlines()
    return sorted((Path(row).name for row in tracked if PROPOSAL_FILE.match(Path(row).name) and Path(row).name not in names and (store / row).is_file()), reverse=True)


def proposal_path(store: Path, file: str) -> Path:
    known_proposal(store, file)
    path = store / "dreams" / file
    if not path.is_file():
        raise Refused("That dream's file is gone.")
    return path


def open_only(store: Path, file: str, doing: str) -> Path:
    """The kit's rule: a store has one open proposal at most, and only that one is ticked and applied."""
    record = known_proposal(store, file)
    if record["state"] != "open":
        raise Refused(f"{CLOSED_WHY[record['state']]}, so nothing in it can be {doing}. Only an open proposal can.")
    return proposal_path(store, file)


def dream_repo(name: str, repos: list) -> str:
    """The folder a project's dreams run in: where its dream job runs, else its first folder. Steering is that folder's own."""
    schedule = kit.schedule_of(name)
    return schedule["cwd"] if schedule and schedule.get("cwd") in repos else repos[0]


PART_RESULTS = ("applied", "already applied", "refused", "left out")


def parts_of(row: dict) -> list:
    """What the kit's apply did with each fact of a carry item, as its record holds them. Parts not in the kit's shape are not shown."""
    parts = row.get("parts")
    if not isinstance(parts, list):
        return []
    return [{key: part[key] for key in ("sign", "file", "line", "result", "reason")} for part in parts
            if isinstance(part, dict) and part.get("sign") in ("+", "-") and all(isinstance(part.get(key), str) for key in ("file", "line", "reason")) and part.get("result") in PART_RESULTS]


def fates_of(store: Path, name: str, record: dict, ids: list) -> dict:
    """What became of each ticked item once it was applied, from the kit's record, joined to the proposal's items by id.

    `fates` is by the item's id: an item rewritten after it was applied is another item and has none. `unread`
    holds the rows that belong to no item of the proposal as it stands, among them the ticked lines the kit could
    not read as items: nothing ticked may vanish. `yours` is there while ORG.md or Steering items wait for the person.
    """
    file = record["name"]
    found = kit.apply_record(store, file)
    if found is None:
        return {"fates": {}, "unread": [], "yours": None, "record_problem": ""}
    fate = lambda row: {"result": row["result"], "reason": row["reason"], "commits": row["commits"], "kind": row["kind"], "parts": parts_of(row)}
    # While the proposal is open its record says what is the person's. Once it is closed the kit carries those items,
    # and one that was done or taken back no longer waits.
    waiting = sum(1 for row in found["rows"] if row["result"] == "yours" and row.get("kind") != "role") if record["state"] == "open" \
        else sum(1 for entry in kit.record_of(store)["left"] if entry["from"] == file and entry["waiting"] == "you")
    repos = repos_of(store)
    return {"fates": {row["key"]: fate(row) for row in found["rows"] if row["key"] in ids},
            "unread": [{"text": row["target"], **fate(row)} for row in found["rows"] if row["key"] not in ids],
            "yours": {**kit.yours_commands(store, dream_repo(name, repos)), "waiting": waiting} if waiting and repos else None,
            "record_problem": found["problem"]}


NOTE_COUNTS = re.compile(r"^(.+?) — (facts: \d+(?: · [a-z ]+: \d+)*)(?: · nothing here because: (.+))?$")


def side_notes(store: Path, file: str):
    """What the dream read and did not propose, from the file it writes beside the proposal (<stem>-notes.md), or None
    for a proposal from before there were such files. Read only: the dream writes it and the kit commits it with the proposal.
    {"file", "sections": [{"name", "lines": [...], "notes": [{"note", "counts": [[word, n]], "because"}]}]}"""
    path = store / "dreams" / (file[:-len("-proposal.md")] + "-notes.md")
    if not path.is_file():
        return None
    sections, current = [], None
    for line in path.read_text(errors="ignore").splitlines():
        if line.startswith("## "):
            current = {"name": line[3:].strip(), "lines": [], "notes": []}
            sections.append(current)
        elif current is None or not line.strip():
            continue
        elif current["name"].startswith("Claude's own notes") and NOTE_COUNTS.match(line[2:] if line.startswith("- ") else ""):
            m = NOTE_COUNTS.match(line[2:])
            counts = [[word, int(n)] for word, n in (part.rsplit(": ", 1) for part in m[2].split(" · "))]
            current["notes"].append({"note": m[1].strip(), "counts": counts, "because": (m[3] or "").strip()})
        else:
            current["lines"].append(line[2:] if line.startswith("- ") else line.strip())
    return {"file": path.name, "sections": [s for s in sections if s["lines"] or s["notes"]]}


def read_dream(name: str, file: str) -> dict:
    store = store_of(name)
    record = known_proposal(store, file)
    if not (store / "dreams" / file).is_file():  # a closed proposal whose file was removed: say so; there is nothing to read
        return {"title": file, "sections": [], "file": file, "hash": "", "gone": True, "state": record["state"], "written": record["written"], "closed": record["closed"],
                "fates": {}, "unread": [], "yours": None, "record_problem": "", "notes": side_notes(store, file)}
    text = proposal_path(store, file).read_text(errors="ignore")
    parsed = parse_proposal(text)
    ids = [item["id"] for section in parsed["sections"] for item in section["items"]]
    return {**parsed, "file": file, "hash": sha(text), "gone": False, "state": record["state"], "written": record["written"], "closed": record["closed"],
            "notes": side_notes(store, file), **fates_of(store, name, record, ids)}


ITEM_PARTS = re.compile(r'^(.+?)\s+—\s+([^—]+?)(?:\s+—\s+(.*))?$')  # <file> — <action> — "<line>", as after an item's number


def sentence(way: str) -> str:
    """The kit's words on what gets a waiting item done, as a sentence of their own. Where the kit points at its own
    command for clearing a dead end, the hub has a button, and says that."""
    if way.startswith(kit.DEAD_END) and way.endswith(kit.DEAD_END_TAIL):
        way = way[:-len(kit.DEAD_END_TAIL)] + ". Take it back to clear it"
    return way[:1].upper() + way[1:] + ("" if not way or way.endswith(".") else ".")


def carried_item(entry: dict, ways: dict, declined: list) -> dict:
    """An item a closed proposal left, as the kit's record carries it, read like a proposal's item.

    `waiting` is the kit's word and the only thing that sorts it: "you" or "a session" means the person approved it
    and it is not done yet; null means it goes to the next dream, or is declined when the kit lists it as declined
    (`declined`, the kit's own list: how often and how long ago are the kit's numbers).
    `ticked` only says it was ticked. It is named by `from` and `id`: `number` can be missing and repeats across
    proposals. `way` is the kit's own sentence on what gets a waiting item done, or why nothing can any more.
    """
    item = {"action": "", "details": {}, "replaces": "", "stands_for": [], "moves": []}
    found = ITEM_PARTS.match(entry["item"])
    item.update(file=found[1] if found else "", action=found[2].strip() if found else "", quote=(found[3] or "").strip().strip('"') if found else entry["item"])
    for row in entry["detail"]:
        detail(item, row)
    way = ways.get((entry["item"], entry["from"]), "") if entry["waiting"] else ""
    return {"id": entry["id"], "from": entry["from"], "item": entry["item"], "number": entry["number"], "at": entry["at"],
            "file": item["file"], "action": item["action"], "quote": item["quote"] or item["file"], "why": item["details"].get("why", ""), "replaces": item["replaces"],
            "ticked": entry["ticked"], "left": entry["left"], "waiting": entry["waiting"], "declined": not entry["waiting"] and entry["item"] in declined,
            "way": sentence(way), "dead": way.startswith(kit.DEAD_END)}


def dream_metrics(store: Path) -> list:
    history = store / "dreams" / "metrics.jsonl"
    return [json.loads(line) for line in history.read_text().splitlines() if line.strip()] if history.exists() else []


def need_words(subject: str) -> str:
    """What a commit of the kit's needs.py says the person did, or None for one the fixer made."""
    if subject.endswith(" is closed"):
        return "Closed something that needed you"
    if subject.endswith(" for the fixer"):
        return "Approved a fix"
    if subject.endswith(" is rejected"):
        return "Rejected something a dream said needs you"
    return None


NEED = {"text": str, "from": str, "last": str, "said": int}
NEED_STATES = ("open", "approved", "fixing", "fixed", "stopped", "rejected")
NEED_RESULT = {"summary": str, "branch": str, "merged": str, "kept": str}


def needs_of(store: Path) -> dict:
    """What dreams said needs the person and nobody has closed, oldest first, from the kit's dreams/needs.json. Not
    memory, and the hub never writes the file: the person decides one through the kit's `approve`, `reject` and `done`.
    {"open": [{"text", "from", "last", "at", "said", "who", "repo", "change", "why", "state", "result"}], "problem": ""}.
    `who` is "agent", "you" or None (a need from before lines said who can put it right: unsorted); `state` is the kit's,
    open when the file has none; `result` is what the fixer's run said, for one fixed or stopped. Rejected needs are
    left out: the person has said no, and only the next dream is told. A store with no file has none."""
    path = store / "dreams" / "needs.json"
    if not path.exists():
        return {"open": [], "problem": ""}
    try:
        found = json.loads(path.read_text())["needs"]
        good = isinstance(found, list) and all(isinstance(e, dict) and all(type(e.get(k)) is t for k, t in NEED.items()) and isinstance(e.get("at"), (int, float))
                                               and e.get("who") in (None, "agent", "you") and e.get("state", "open") in NEED_STATES
                                               and all(e.get(k) is None or isinstance(e[k], str) for k in ("repo", "change", "why"))
                                               and (e.get("result") is None or (isinstance(e["result"], dict) and all(isinstance(e["result"].get(k), t) for k, t in NEED_RESULT.items())))
                                               for e in found)
    except (OSError, ValueError, KeyError, TypeError):
        good = False
    if not good:
        damaged(path, "it isn't what scripts/needs.py writes")
        return {"open": [], "problem": f"The kit's list of what needs you can't be read. Look at {str(path).replace(str(HOME), '~', 1)}."}
    shown = [e for e in sorted(found, key=lambda e: e["at"]) if e.get("state", "open") != "rejected"]
    return {"open": [{**{k: e[k] for k in ("text", "from", "last", "at", "said")}, "who": e.get("who"), "repo": e.get("repo"), "change": e.get("change"), "why": e.get("why"),
                      "state": e.get("state", "open"), "result": {k: e["result"][k] for k in NEED_RESULT} if e.get("result") else None} for e in shown], "problem": ""}


def waits_for_person(store: Path) -> int:
    """How many needs the person has something to decide about: open, or stopped by the fixer."""
    return sum(1 for e in needs_of(store)["open"] if e["state"] in ("open", "stopped"))


def asks_of(store: Path, most: int = 3) -> tuple:
    """How many dream questions the person has to decide (open, or stopped by the fixer), and the first few, oldest
    first, as one sentence each: what Home, a project's Overview and the Dream Catcher show before you open Dreams."""
    waiting = [e for e in needs_of(store)["open"] if e["state"] in ("open", "stopped")]
    return len(waiting), [{"text": e["text"].split(" · evidence: ")[0][:240], "at": e["at"], "who": e["who"], "state": e["state"],
                           "words": e["text"], "repo": e["repo"], "change": e["change"], "why": e["why"], "result": (e["result"] or {}).get("summary")} for e in waiting[:most]]


def dreams_of(name: str) -> dict:
    """The Dreams page: the proposals the kit knows, newest first, then the ones from before it kept a record; what waits;
    who is dreaming; what the kit's check finds; and what was last done here that only the person may do.

    Each answer is the kit's. When the kit doesn't answer one of them in time, that is said once as the page's problem
    and the rest is still shown."""
    store = store_of(name)
    found = kit.record_of(store)
    problem = found["problem"]

    def asked(question, otherwise):
        nonlocal problem
        try:
            return question()
        except Refused as quiet:
            problem = problem or str(quiet)
            return otherwise

    ways = asked(lambda: kit.said_bare(store)["ways"], {}) if any(entry["waiting"] for entry in found["left"]) else {}
    declined = asked(lambda: kit.declined(store), []) if any(not entry["waiting"] for entry in found["left"]) else []
    held, checks = asked(lambda: kit.dreamer(store), ""), asked(lambda: kit.problems(store), [])
    return {"dreams": [proposal_summary(store, p) for p in reversed(found["proposals"])], "earlier": earlier_proposals(store, found["proposals"]),
            "metrics": dream_metrics(store), "problem": problem, "left": [carried_item(entry, ways, declined) for entry in found["left"]],
            "held": held, "checks": checks, "actions": recent_actions(name, store), "needs": {**needs_of(store), "fix_hour": kit.fix_hour_of(name), "fix_before_dream": kit.on_scheduler(name) is not None, "fixing": fix_running(name, tmux_sessions())},
            "pins": pins_of(store)}


def tick(name: str, body: dict):
    store = store_of(name)
    file, index = text_in(body, "file", "which proposal"), number_in(body, "line", "The line", 0, 10_000_000)
    if not isinstance(body.get("expect"), str) or not isinstance(body.get("checked"), bool):
        raise Malformed("Say whether the box is ticked, and which version of the proposal you saw.")
    path = open_only(store, file, "ticked")
    with write_lock:
        text = path.read_text()
        if sha(text) != body.get("expect"):
            raise Refused("The proposal changed. Reload and try again.")
        lines = text.split("\n")
        if not index < len(lines) or not ITEM.match(lines[index]):
            raise Refused("That isn't a change in this proposal.")
        heading = next((line for line in reversed(lines[:index]) if line.startswith("## ")), "")
        if section_kind(heading[3:]) == "roles":
            raise Refused("A change to a role is answered on the role's page, in Settings › Roles.")
        lines[index] = re.sub(r"^- \[[ xX]\]", "- [x]" if body.get("checked") else "- [ ]", lines[index], count=1)
        new = "\n".join(lines)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(new)
        os.replace(tmp, path)
    return {"hash": sha(new)}


def fact_sign(name: str, body: dict):
    """The person carries one fact of a carry item, or leaves it out: the sign at the start of its line becomes "+" or
    "-", and nothing else in the proposal changes. Open proposals only, and only if the file is the one the person saw."""
    store = store_of(name)
    file, index = text_in(body, "file", "which proposal"), number_in(body, "line", "The line", 0, 10_000_000)
    if not isinstance(body.get("expect"), str) or not isinstance(body.get("carry"), bool):
        raise Malformed("Say whether the fact is carried, and which version of the proposal you saw.")
    path = open_only(store, file, "changed")
    with write_lock:
        text = path.read_text()
        if sha(text) != body.get("expect"):
            raise Refused("The proposal changed. Reload and try again.")
        lines = text.split("\n")
        owner = next((i for i in range(min(index, len(lines)) - 1, -1, -1) if not lines[i].startswith("      ")), None)
        head = ITEM.match(lines[owner]) if owner is not None else None
        if not (index < len(lines) and lines[index].startswith("      ") and kit.FACT.match(lines[index].strip()) and head and f" — {kit.CARRY} — " in head[2]):
            raise Refused("That isn't a fact of a carry item in this proposal.")
        at = len(lines[index]) - len(lines[index].lstrip())
        lines[index] = lines[index][:at] + ("+" if body["carry"] else "-") + lines[index][at + 1:]
        new = "\n".join(lines)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(new)
        os.replace(tmp, path)
    return {"hash": sha(new)}


def close_need(name: str, body: dict, by: str = "", why: str = ""):
    """The person closes one thing a dream said needs them: dealt with, or not wanted. The kit's `done` finds it by words
    only it holds, writes its list and commits; the hub shows what it said. `by` and `why` are the Dream Catcher's, when
    it put the need right (or found it right) and the hub closes it as the person's delegate."""
    store, words = store_of(name), text_in(body, "words", "which one")
    the_person("close something that needs you")
    said = kit.done(store, words)
    record_action(name, "done", said, by, why)
    return {"said": said}


def decide_need(name: str, body: dict, verdict: str, by: str = "", why: str = ""):
    """The person approves one need for the fixer, or rejects it. The kit's `approve` or `reject` finds it by words only it
    holds, writes its list and commits; the hub shows what it said. `by` and `why` are the Dream Catcher's, when the
    hub carries out its verdict as the person's delegate."""
    store, words = store_of(name), text_in(body, "words", "which one")
    the_person("approve a fix" if verdict == "approve" else "reject something that needs you")
    said = kit.decide(store, verdict, words)
    record_action(name, verdict, said, by, why)
    return {"said": said}


def approve_need(name: str, body: dict):
    return decide_need(name, body, "approve")


def reject_need(name: str, body: dict):
    return decide_need(name, body, "reject")


def fix_session(name: str) -> str:
    return f"hub-fix-{name}"


def fix_running(name: str, sessions: set) -> bool:
    return fix_session(name) in sessions or kit.fix_job_running(name)


def start_fix(name: str):
    """Run the fixer by hand, for what is approved now. Its run shows in the needs' states, and a run that goes wrong alerts."""
    store = store_of(name)
    the_person("run the fixer")
    if fix_running(name, tmux_sessions()):
        raise Refused("The fixer is already running.")
    if not any(e["state"] == "approved" for e in needs_of(store)["open"]):
        raise Refused("Nothing is approved for the fixer.")
    repos = repos_of(store)
    if not repos:
        raise Refused("This project has no folder.")
    held = kit.dreamer(store)
    if held:
        raise Refused(f"{held} The fixer waits until the dream has finished.")
    cwd = dream_repo(name, repos)
    result = tmux("new-session", "-d", "-s", fix_session(name), "-c", cwd, "-e", f"PATH={ENV['PATH']}", kit.fix_command(cwd))
    if result.returncode != 0:
        raise Refused("The fixer didn't start: " + result.stderr.strip()[:200])
    return {"ok": True}


def dream_session(name: str) -> str:
    return f"hub-dream-{name}"


def dream_running(name: str, sessions: set) -> bool:
    return dream_session(name) in sessions or kit.job_running(name)


def start_dream(name: str):
    """Start a dream by hand. The kit turns one away while another is alive or a proposal is open, with a sentence that
    would pass unseen inside tmux, so the same two questions are asked here first and the answer is shown."""
    store = store_of(name)
    if dream_running(name, tmux_sessions()):
        raise Refused("It's already dreaming.")
    repos = repos_of(store)
    if not repos:
        raise Refused("This project has no folder.")
    held = kit.dreamer(store)
    if held:
        raise Refused(held, held=True)
    waiting = kit.open_proposal(store)
    if waiting:
        raise Refused(waiting)
    cwd = dream_repo(name, repos)
    result = tmux("new-session", "-d", "-s", dream_session(name), "-c", cwd, "-e", f"PATH={ENV['PATH']}", kit.dream_command(cwd))
    if result.returncode != 0:
        raise Refused("The dream didn't start: " + result.stderr.strip()[:200])
    return {"ok": True}


def release_dream(name: str, body: dict):
    """The person gives up the dream that holds the project. What the kit says it discarded is shown."""
    store = store_of(name)
    the_person("give up a dream")
    said = kit.release(store)
    record_action(name, "release", said)
    return {"said": said}


def set_schedule(name: str, body: dict):
    store = store_of(name)
    repos = repos_of(store)
    if not repos:
        raise Refused("This project has no folder.")
    if not isinstance(body.get("on"), bool):
        raise Malformed("Say whether automatic dreams are on or off.")
    # No hour: the kit puts the store on its one hourly scheduler. An hour is passed only when the person chose one (a daily job of its own).
    hour = number_in(body, "hour", "The hour", 0, 23) if body["on"] and body.get("hour") is not None else None
    kit.set_schedule((kit.schedule_of(name) or {}).get("cwd") or repos[0], body["on"], hour)
    return {"ok": True}


def apply_dream(name: str, body: dict):
    store = store_of(name)
    path = open_only(store, text_in(body, "file", "which proposal"), "applied")
    if not any(m and m[1] != " " for m in map(ITEM.match, path.read_text(errors="ignore").splitlines())):
        raise Refused("Nothing is ticked, so there is nothing to apply. To close it without applying, dismiss it.")
    repos = repos_of(store)
    return start_sessions({"project": name, "repo": dream_repo(name, repos), "tasks": [kit.SESSION_PASS], "isolate": False,
                           "titles": [f"Apply dream {path.name[:-len('-proposal.md')]}"]})


def yours_waiting(store: Path) -> int:
    """How many ORG.md and Steering changes the kit's own pass would offer the person: what closed proposals left waiting
    for them, and what the apply record of the open proposal calls theirs. The kit's --yours covers both."""
    found = kit.record_of(store)
    held = next((p for p in found["proposals"] if p["state"] == "open"), None)
    rows = (kit.apply_record(store, held["name"]) or {}).get("rows", []) if held else []
    return sum(1 for entry in found["left"] if entry["waiting"] == "you") + sum(1 for row in rows if row["result"] == "yours")


def yours_session(name: str, body: dict):
    """A terminal for the person's pass over the ticked ORG.md and Steering items: the kit's own script, which shows each
    change and asks for a typed yes. The hub starts it and shows what it says. It never lifts the lock on ORG.md: while
    the lock is on, the script says so and how to lift it, and the terminal stays open for the person to do that."""
    store = store_of(name)
    repos = repos_of(store)
    if not repos:
        raise Refused("This project has no folder.")
    if not yours_waiting(store):
        raise Refused("No ORG.md or Steering change is waiting for you.")
    sid, folder, title = secrets.token_hex(4), dream_repo(name, repos), "Apply your ORG.md and Steering changes"
    result = tmux("new-session", "-d", "-s", f"hub-{sid}", "-x", "120", "-y", "36", "-c", folder, *session_env(sid), f"{kit.YOURS_PASS}; exec /bin/zsh -l")
    if result.returncode != 0:
        raise Refused("The terminal didn't start: " + result.stderr.strip()[:200])
    (META / f"{sid}.json").write_text(json.dumps({"id": sid, "project": name, "repo": folder, "title": title, "kind": "shell", "isolate": False, "created": time.time(),
                                                   "task": kit.YOURS_PASS, "folder": folder, "mode": "", "model": "", "effort": "", "agent": ""}))
    return {"ids": [sid]}


def waiting_session(name: str, body: dict):
    """A session for what the person approved and only a session can do (a skill to write, a scratchpad to condense, an
    inbox item to accept): `/dream apply` does them and reports each, whether or not a proposal is open."""
    store = store_of(name)
    repos = repos_of(store)
    if not any(entry["waiting"] == "a session" for entry in kit.record_of(store)["left"]):
        raise Refused("Nothing approved is waiting for a session.")
    return start_sessions({"project": name, "repo": dream_repo(name, repos), "tasks": [kit.SESSION_PASS], "isolate": False, "titles": ["Do what waits for a session"]})


def withdraw_item(name: str, body: dict):
    """The person takes back an approval nobody has carried out. The kit finds the item by words only it holds: the whole item is that."""
    store, item = store_of(name), text_in(body, "item", "which item")  # an empty one would fit every item
    the_person("take back an approval")
    said = kit.withdraw(store, item)
    record_action(name, "withdraw", said)
    return {"said": said}


def dismiss_dream(name: str, body: dict, by: str = "", why: str = ""):
    """The person closes the open proposal without applying it: its items go to the next dream, and none counts as a no.
    `by` and `why` are the Dream Catcher's, when it decided every item no and the hub closes the proposal for the person."""
    store = store_of(name)
    file = text_in(body, "file", "which proposal")
    open_only(store, file, "dismissed")
    the_person("dismiss a proposal")
    said = kit.dismiss(store, file)
    record_action(name, "dismiss", said, by, why)
    return {"said": said}


def forget_item(name: str, body: dict):
    """The person lets a declined item be proposed again. The kit finds it by words only it holds: the whole item is that."""
    store, item = store_of(name), text_in(body, "item", "which item")  # an empty one would fit every item
    the_person("allow a declined item again")
    said = kit.forget(store, item)
    record_action(name, "forget", said)
    return {"said": said}


# ── sessions ──
def tmux_sessions() -> set:
    result = tmux("list-sessions", "-F", "#{session_name}")
    return set(result.stdout.split()) if result.returncode == 0 else set()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:32] or "agent"


def title_from(task: str, project: str) -> str:
    words = task.split()
    return " ".join(words[:5]) + ("…" if len(words) > 5 else "") if words else project


def claude_name(project: str, title: str) -> str:
    """A session's name, in the hub and wherever Claude shows one (Remote Control list, /resume picker, terminal title):
    `<project> · <title>`, so sessions from different projects can be told apart anywhere. The sidebar, under the project's
    own heading, leaves the project out (bareTitle in app.js)."""
    owner = "Hub" if project == HUB_PROJECT else " ".join(profile_of(project)["display"].split())
    title = " ".join(str(title).split())
    lead = [n for n in {owner, project, "Hub" if project == HUB_PROJECT else ""} if n]
    if any(re.match(re.escape(n) + r"(\s|[·:,]|$)", title, re.I) for n in lead):
        name = title  # it already says whose it is, e.g. "my-app 9484"
    else:
        name = f"{owner} · {title}" if title else owner
        if len(name) > 60:
            room = 60 - len(owner) - 4
            name = f"{owner} · {title[:max(room, 8)].rstrip()}…"
    name = name[:60].lstrip("- ")  # passed as a flag value, so it must not look like a flag
    return name or "session"


def make_worktree(repo: str, name: str, project: str = "") -> str:
    """Plain `git worktree add`, so the kit's post-checkout hook links memory/. Inside the repo, so its trust carries over,
    unless the worktree_path setting places it elsewhere (hub_worktrees.placement checks where)."""
    path, _ = worktrees.placement(repo, project, name)
    if path is None or path.exists():  # a template that can't be used for this repo keeps today's place
        path = Path(repo) / ".claude" / "worktrees" / name
    common = run("git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    exclude = Path(common) / "info" / "exclude"
    current = exclude.read_text() if exclude.exists() else ""
    inside = os.path.realpath(path).startswith(os.path.realpath(repo).rstrip("/") + "/")
    rule = "/" + str(Path(os.path.realpath(path)).parent.relative_to(os.path.realpath(repo))) + "/" if inside else ""
    if rule and rule not in current.split("\n"):
        exclude.write_text(current.rstrip("\n") + ("\n" if current else "") + rule + "\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    result = run("git", "-C", repo, "worktree", "add", "-q", "-b", f"hub/{name}", path, "HEAD")
    if result.returncode != 0:
        raise Refused("The worktree wasn't created: " + result.stderr.strip()[:200])
    return str(path)


def session_env(sid: str, code: bool = False) -> list:
    """What a session's shell is told: which session it is, which hub's state folder its hook writes to, whether Claude
    starts in Code Mode, and that its --settings start helpers in worktrees from its commit (HUB_WORKTREE_BASE: the kit's
    worktree_context.py hook can't read --settings, so this is how it knows what to tell the session)."""
    return ["-e", f"HUB_SESSION={sid}", "-e", f"HUB_STATE={STATE}", "-e", f"PATH={ENV['PATH']}", "-e", "FORCE_HYPERLINK=1",
            "-e", "HUB_WORKTREE_BASE=head", *(["-e", f"{CODE_MODE}=1"] if code else [])]


# Code Mode (https://code.claude.com/docs/en/code-mode): Claude writes JavaScript that calls its tools. Experimental, and
# turned on only by this variable. It refuses to start with Remote Control, so a Code Mode session has no phone link, and
# Claude resumes it only with the variable set, so it is kept in the session's meta. The first one asks once to confirm.
CODE_MODE = "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE"


def remote_control(name: str, code: bool) -> list:
    return [] if code else ["--remote-control", name]


# The folders your settings say no command may run git or jj in (no_vcs), said to a hub session as a rule.
NO_VCS_RULE = "".join(f"- Never run git or jj in {str(p).replace(str(HOME), '~', 1)}.\n" for p in NO_VCS)
HUB_BRIEF = f"""You are a hub-wide session started from Context Hub, in the home folder. You belong to no single project: you work across every
memory store in {STORES}, one folder per project (`{KIT}/bin/amk status` lists them), usually to apply memory changes the person
asks for. The projects' code is in {PROJECTS}; the kit itself is {KIT}.
Permissions are skipped, so these rules are yours to keep:
- Name a store's files by their whole path (~/agent-memory/<store>/...), never relative to a cd.
- Write a store's memory only through the kit, never with Edit or Write: AGENT_MEMORY_DIR={STORES}/<store> {KIT}/bin/amk read|write|edit|delete ...
  (`amk help` has the verbs; memory text goes on stdin through a quoted heredoc). Each write is versioned and logged.
- ORG.md, INDEX.md, CHANGELOG.md, reject.txt, roots.txt and notify.sh are not yours. Never lift the lock on ORG.md (chflags).
  When ORG.md or Steering should change, say exactly what to change and let the person do it.
{NO_VCS_RULE}- Say which store each change went to, and what you left alone."""


def hub_flags() -> list:
    """What makes a hub-wide session: no permission prompts and its rules. No --add-dir: with permissions skipped it reaches
    the kit and the projects anyway, and each added folder would ask to be trusted every time the session starts."""
    return ["--dangerously-skip-permissions", "--append-system-prompt", HUB_BRIEF]


CATCHER_BRIEF = APP / "dream_catcher.md"  # the Dream Catcher's own instructions, appended to a hub session's


def catcher_flags() -> list:
    """What makes a Dream Catcher session (hub_catcher.py): a hub session's rules, then its own. The same at start and on resume."""
    return ["--dangerously-skip-permissions", "--append-system-prompt", HUB_BRIEF + "\n\n" + CATCHER_BRIEF.read_text()]


ALLOW_BYPASS = "--allow-dangerously-skip-permissions"  # every project session can be put in "Skip permissions", at start or
                                                     # later through Shift+Tab; it only starts there when that mode is chosen


HUB_HOME = HOME  # where a hub session starts. Not in ~/agent-memory: the kit's guard knows a store by `agent-memory/<store>` in
                 # a path, and from inside that folder a path like my-app/ORG.md wouldn't say so.


def start_sessions(body: dict, ask=False) -> dict:
    """`ask` (never from a request's body: only the pull request tracker passes it, as the pull request's id) gives the
    session the tracker's ask rules (hub_prs.ask_settings): it asks before it merges, force-pushes or speaks on GitHub,
    now and on every resume, and may read what requests for that pull request attached."""
    project = str(body.get("project", ""))
    hubwide = project == HUB_PROJECT
    if hubwide:
        if not STORES.is_dir():
            raise Refused(f"There's no {STORES} folder yet.")
        repos = [str(HUB_HOME)]
    else:
        repos = repos_of(store_of(project))
    repo = body.get("repo") or (repos[0] if repos else "")
    if repo not in repos:
        raise Refused("That folder isn't part of this project.")
    kind = "shell" if body.get("kind") == "shell" else "claude"
    tasks = [t.strip() for t in body.get("tasks", []) if t.strip()][:8] or [""]
    titles = body.get("titles") or []
    isolate = bool(body.get("isolate")) and kind == "claude" and not hubwide
    if isolate and off_limits(repo):
        raise Refused(f"A session of its own needs a git worktree, and the hub never runs git in {Path(repo).name}. Start it without one.")
    mode, model, effort, agent = (str(body.get(key) or "") for key in ("mode", "model", "effort", "agent"))
    # A start that doesn't say (a phone's Open Claude, a script) takes the hub's own defaults from Settings.
    mode, model, effort = (str(settings.value(f"default_{key}")) if key not in body else now for key, now in (("mode", mode), ("model", model), ("effort", effort)))
    # "Run as" a hub role (and the role page's Try it): a normal session with the role's text appended (hub_orch.py).
    # While roles are off the field is ignored, as any field this hub doesn't know.
    import hub_orch
    run_as = None
    if "role" in body and body.get("role") not in (None, "") and hub_orch.available():
        if hubwide or kind != "claude" or body.get("agent") or body.get("orchestrator"):
            raise Refused("A role runs as one Claude session in a project, not with an agent file or as an orchestrator.")
        run_as = hub_orch.role_for(project, body.get("role"), mode)
        held = run_as["agent"]  # the role's model and effort are the session's, unless the start says otherwise
        if "model" not in body and held.get("model") in settings.model_ids():
            model = held["model"]
        if "effort" not in body and held.get("effort") in EFFORTS:
            effort = held["effort"]
    code = body.get("code", False)
    if not isinstance(code, bool):
        raise Refused("Code Mode is either on or off.")
    code = code and kind == "claude" and not hubwide  # a hub session keeps the ordinary tools its rules are written for
    if mode and mode not in MODES:
        raise Refused("That isn't a mode.")
    if model and model not in settings.model_ids():
        raise Refused("That isn't a model.")
    if effort and effort not in EFFORTS:
        raise Refused("That isn't an effort level.")
    if agent and agent not in {a["name"] for a in agents.definitions(repos)}:
        raise Refused("That agent doesn't exist in this project.")
    if hubwide:
        mode = ""  # permissions are skipped: no mode applies
    orch = body.get("orchestrator", False)
    if not isinstance(orch, bool):
        raise Refused("An orchestrator is either on or off.")
    if orch:  # a normal session, plus the orchestrator's text, its roles and its hooks (hub_orch.py)
        import hub_orch
        if not hub_orch.available():
            raise Refused("The orchestrator is switched off in Settings › Features.")
        if hubwide or kind != "claude" or agent or len(tasks) != 1:
            raise Refused("An orchestrator is one Claude session in a project, without Run as.")
    if kind == "claude" and (mode == "bypassPermissions" or hubwide):
        import hub_app
        hub_app.confirm_skip()  # from the iPhone app, whatever route started it: only with the person's yes (D37)
    made, missing = [], []
    for index, task in enumerate(tasks):
        sid = secrets.token_hex(4)
        title = str(titles[index]) if index < len(titles) else title_from(task, "hub" if hubwide else project) if task else f"{'Hub' if hubwide else project} {sid[:4]}"
        title = title.lstrip("- ")[:80] or project  # a title is passed as a flag value, so it must not look like a flag
        title = claude_name(project, title)  # the hub and Claude call it the same: `<project> · <title>`
        origin = worktrees.origin_of(repo) if isolate else {}  # what the worktree's branch is measured against later
        folder = make_worktree(repo, f"{slug(title)}-{sid[:4]}", project) if isolate else repo
        started = hub_orch.begin(sid, project, repo, folder, task, mode, body) if orch else hub_orch.begin_role(sid, run_as) if run_as else {}
        if kind == "shell":
            command = "exec /bin/zsh -l"
        else:
            cmd = [CLAUDE]
            if task:
                cmd.append(" " + task if task.startswith("-") else task)
            name = title
            chosen = started.get("settings") or str(HUB_SETTINGS if hubwide else HOOKS)
            if ask:
                import hub_prs
                chosen = hub_prs.ask_settings(sid, chosen, ask if isinstance(ask, str) else None)
            cmd += ["--settings", chosen, "--name", name, *remote_control(name, code)]
            cmd += hub_flags() if hubwide else [ALLOW_BYPASS]
            cmd += ["--permission-mode", mode] if mode else []
            cmd += ["--model", model] if model else []
            cmd += ["--effort", effort] if effort else []
            cmd += ["--agent", agent] if agent else []
            command = f"{shlex.join(cmd)}{started.get('tail', '')}; exec /bin/zsh -l"
        missing += started.get("missing") or []
        outside = started.get("said") or ""
        result = tmux("new-session", "-d", "-s", f"hub-{sid}", "-x", "120", "-y", "36", "-c", folder, *session_env(sid, code), *started.get("env", []), command)
        if result.returncode != 0:
            if orch or run_as:
                hub_orch.abandon(sid)  # what begin() wrote for a session that never started
            raise Refused("The session didn't start: " + result.stderr.strip()[:200])
        (META / f"{sid}.json").write_text(json.dumps({"id": sid, "project": project, "repo": repo, "title": title, "kind": kind,
                                                       "isolate": isolate, "created": time.time(), "task": task[:400], "folder": folder,
                                                       "mode": mode, "model": model, "effort": effort, "agent": agent, "code": code, "named": index < len(titles),
                                                       **({"orch": True} if orch else {}), **({"role": started["role"]} if run_as else {}), **({"prs_ask": ask if isinstance(ask, str) else True} if ask and kind == "claude" else {}),
                                                       **({"tree": {**origin, "branch": f"hub/{Path(folder).name}", **({"placed": True} if Path(folder).parent != Path(repo) / ".claude" / "worktrees" else {})}} if isolate else {})}))
        made.append(sid)
    if made and kind == "claude" and (mode == "bypassPermissions" or hubwide):  # from the iPhone app: who chose it, in the action log
        import hub_app
        hub_app.note_skip(project)
    return {"ids": made, **({"missing": missing, "outside": outside, "dropped": started.get("dropped") or []} if orch else {}), **({"missing": missing, "role": started["role"]} if run_as else {})}


def session_meta(sid: str) -> dict:
    if not SESSION_ID.match(sid or ""):
        raise Refused("That isn't a session.")
    path = META / f"{sid}.json"
    if not path.exists():
        raise Refused("That session doesn't exist.")
    return json.loads(path.read_text())


# ── names in step with Claude (Settings › Features › Names in step with Claude) ──
# The hub tells Claude a new name with /rename. When it can't (something is typed in Claude's input), the rename waits in
# the session's meta (renamePending) and goes as soon as the input is empty and no dialog is open. The other way: Claude
# writes its name into the transcript ("custom-title"); when that changes and isn't the hub's own doing, the hub takes it.
_renaming = set()


def _update_meta(sid: str, **changes) -> dict:
    """Change a session's meta in place, keeping its time: the sidebar orders by it."""
    path = META / f"{sid}.json"
    with write_lock:
        meta = json.loads(path.read_text())
        meta.update(changes)
        spare = path.with_suffix(".tmp")
        spare.write_text(json.dumps(meta))
        os.utime(spare, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns))
        os.replace(spare, path)
    return meta


def take_title(meta: dict, row: dict):
    """The title a session gave itself (hub_title.py), unless the person named it. Claude's own copy of the name follows
    with the next message (hub_event.py), so nothing is typed into its input."""
    sid, left = meta["id"], EVENTS / f"{meta['id']}.title"
    if "named" not in meta:  # from before sessions titled themselves: one still called by its first words is nobody's choice
        project, task = meta.get("project", ""), str(meta.get("task") or "")
        first = title_from(task, "hub" if project == HUB_PROJECT else project) if task else f"{'Hub' if project == HUB_PROJECT else project} {sid[:4]}"
        meta.update(_update_meta(sid, named=meta.get("title") != claude_name(project, first)))
    if left.exists():
        try:
            short = " ".join(str(json.loads(left.read_text()).get("title", "")).split())[:48]
        except (OSError, ValueError, AttributeError):
            short = ""
        left.unlink(missing_ok=True)
        if short and not meta["named"] and not meta.get("catcher") and hub_setting("feature_auto_title", True) is not False:
            meta.update(_update_meta(sid, short=short, title=claude_name(meta.get("project", ""), short), titled=True))
    row.update(title=meta["title"], named=meta["named"], short=meta.get("short", ""))


def keep_title(sid: str, body: dict) -> dict:
    """Let a session keep its own title current again, after you named it, or stop that."""
    meta = session_meta(sid)
    on = (body or {}).get("on")
    if not isinstance(on, bool):
        raise Refused("Say whether the title follows the work.")
    if meta.get("kind") != "claude":
        raise Refused("Only a Claude session can keep its title current.")
    _update_meta(sid, named=not on, titled=bool(on and meta.get("titled")))
    return {"ok": True, "named": not on}


def sync_title(meta: dict, claude_title: str, row: dict):
    sid = meta["id"]
    claude_title = " ".join(str(claude_title or "").split())[:80]
    if claude_title and claude_title != meta.get("claudeTitle"):
        changes = {"claudeTitle": claude_title}
        if claude_title == meta.get("title"):
            changes["renamePending"] = False
        elif meta.get("claudeTitle") is not None and not meta.get("renamePending"):
            changes["title"] = row["title"] = claude_title  # renamed in Claude itself
            changes.update(named=True, short="")
            row.update(named=True, short="")
        meta.update(_update_meta(sid, **changes))
    if meta.get("renamePending") and row.get("alive") and row.get("state") not in ("needs", "closing") and sid not in _renaming:
        _renaming.add(sid)

        def send():
            try:
                if rename_live(meta):
                    _update_meta(sid, renamePending=False)
            except (OSError, ValueError):
                pass
            finally:
                _renaming.discard(sid)
        threading.Thread(target=send, daemon=True).start()


def rename_session(sid: str, body: dict):
    project = session_meta(sid).get("project", "")
    title = " ".join(str((body or {}).get("title", "")).split())[:80]
    if not title:
        raise Refused("Give the session a name.")
    title = claude_name(project, title)  # a new name keeps saying whose session it is
    path = META / f"{sid}.json"
    with write_lock:
        meta = json.loads(path.read_text())
        meta.update(title=title, named=True, short="")  # yours from now on: the session no longer changes it
        spare = path.with_suffix(".tmp")
        spare.write_text(json.dumps(meta))
        os.utime(spare, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns))  # the sidebar orders by this
        os.replace(spare, path)
    live = rename_live(meta)
    if not live and meta.get("kind") == "claude" and hub_setting("feature_title_sync", True) is not False and f"hub-{sid}" in tmux_sessions():
        _update_meta(sid, renamePending=True)  # sent once Claude's input is empty (sync_title)
        return {"ok": True, "title": title, "live": False, "pending": True}
    return {"ok": True, "title": title, "live": live}


def pin_session(sid: str, body: dict):
    """Keep a session at the top of every list, or stop. It is kept with the session, so every device agrees and a deleted one leaves nothing behind."""
    session_meta(sid)
    on = (body or {}).get("on")
    if not isinstance(on, bool):
        raise Refused("Say whether to pin it.")
    _update_meta(sid, pinned=time.time() if on else None)
    return {"ok": True, "pinned": on}


def rename_live(meta: dict) -> bool:
    """Tell a running Claude session its new name with /rename, which Claude runs at once, even mid-turn. Not when something is
    typed in its input: the command would land on the end of it."""
    target = f"hub-{meta['id']}"
    if meta.get("kind") != "claude" or target not in tmux_sessions() or typed_now(target):
        return False
    tmux("send-keys", "-t", target, "-l", f"/rename {claude_name(meta.get('project', ''), meta['title'])}")
    time.sleep(0.3)
    tmux("send-keys", "-t", target, "Enter")
    return True


def stop_session(sid: str):
    session_meta(sid)
    tmux("kill-session", "-t", f"hub-{sid}")
    return {"ok": True}


def dismiss_session(sid: str):
    session_meta(sid)
    tmux("kill-session", "-t", f"hub-{sid}")
    (META / f"{sid}.json").unlink(missing_ok=True)
    (EVENTS / f"{sid}.json").unlink(missing_ok=True)
    shutil.rmtree(UPLOADS / sid, ignore_errors=True)
    shutil.rmtree(RECORDS / sid, ignore_errors=True)
    agents.forget(sid)
    status.forget(sid)
    forget_record(sid)
    return {"ok": True}


# ── deleting: the session leaves the hub, and its conversation goes to the Trash, where Finder can still get it back ──
TRASH = HOME / ".Trash"
CLAUDE_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def transcripts_of(sid: str, meta: dict) -> list:
    """The session's own transcripts in Claude Code's folder, each a file `<projects>/<one folder>/<uuid>.jsonl`.
    Read from where the hub itself recorded them (the hook's event file, the record of a close), never from a request,
    and only kept when the path really resolves to such a file: no links, nothing outside ~/.claude/projects."""
    root = (HOME / ".claude" / "projects").resolve()
    named = []
    try:
        named.append(json.loads((EVENTS / f"{sid}.json").read_text()).get("transcript", ""))
    except (OSError, ValueError, AttributeError):
        pass
    named.append(meta.get("transcript", ""))
    found = []
    for value in named:
        if not isinstance(value, str) or not value:
            continue
        path = Path(value)
        if path.is_symlink() or not path.is_file():
            continue
        real = path.resolve()
        if real.parent.parent != root or not real.name.endswith(".jsonl") or not CLAUDE_ID.match(real.stem) or real in found:
            continue
        found.append(real)
    return found


def side_folder(transcript: Path):
    """The folder Claude Code keeps beside a transcript (its subagents and tool results), when there is one."""
    folder = transcript.with_suffix("")
    return folder if folder.is_dir() and not folder.is_symlink() else None


def size_words(size: int) -> str:
    for unit, step in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= step:
            return f"{size / step:.1f} {unit}"
    return f"{size} bytes"


def delete_check(sid: str) -> dict:
    """Everything the delete dialog says, asked before the person confirms: the session, whether it runs, what moves to
    the Trash, and whether the memory kit has read it, in the kit's own record."""
    meta = session_meta(sid)
    target = f"hub-{sid}"
    alive = target in tmux_sessions()
    files = transcripts_of(sid, meta) if meta.get("kind") == "claude" else []
    kept = RECORDS / sid / "transcript.jsonl"
    size = sum(p.stat().st_size for p in files) or (kept.stat().st_size if kept.exists() else 0)
    times = [p.stat().st_mtime for p in files] + ([kept.stat().st_mtime] if kept.exists() else [])
    closed = (meta.get("closed") or {}).get("at")
    last = max(times + [t for t in (closed, meta.get("resumed"), meta.get("created")) if isinstance(t, (int, float))] or [0])
    uploads = [p for p in (UPLOADS / sid).iterdir() if p.is_file()] if (UPLOADS / sid).is_dir() else []
    out = {"title": meta["title"], "project": meta["project"], "kind": meta.get("kind"), "alive": alive,
           "working": alive and status.working_in(pane_of(target)), "closing": bool(meta.get("closing")),
           "created": meta.get("created"), "last": last or None, "size": size_words(size) if size else "",
           "transcripts": len(files), "record": kept.exists(), "uploads": len(uploads), "kit": None}
    if meta.get("kind") == "claude":
        claude_id = files[0].stem if files else meta.get("claude_session", "")
        dreamed = None if meta["project"] == HUB_PROJECT else kit.dreamed_until(meta["project"])
        started = meta.get("created") or last
        # The kit reads a moment from its second on (slim.within), so anything in the second of the last dream is still unread.
        read = "none" if dreamed is None else "all" if int(last) < int(dreamed) else "part" if int(started) < int(dreamed) else "none"
        out["kit"] = {"read": read, "dreamed": dreamed, "archive": kit.archive_copy(meta["project"], claude_id) if claude_id and meta["project"] != HUB_PROJECT else "",
                      "keep_days": kit.ARCHIVE_KEEP_DAYS}
    return out


def _trash_folder(meta: dict) -> Path:
    """A new folder in the Trash for this one session, with a name nothing else there has."""
    stem = f"Context Hub session {slug(meta.get('title', ''))} {meta['id']} {time.strftime('%Y-%m-%d %H.%M.%S')}"
    for n in range(1, 100):
        folder = TRASH / (stem if n == 1 else f"{stem} {n}")
        try:
            folder.mkdir(parents=False)
            return folder
        except FileExistsError:
            continue
    raise Refused("The Trash already has folders of that name, so nothing was deleted.")


def _ended(pids: set, seconds: float = 6) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        alive = set()
        for pid in pids:
            try:
                os.kill(pid, 0)
                alive.add(pid)
            except ProcessLookupError:
                pass
            except PermissionError:
                alive.add(pid)
        if not alive:
            return True
        pids = alive
        time.sleep(0.2)
    return False


def delete_session(sid: str):
    """Remove a session from the hub for good: end it if it still runs (its own tmux session, by exact name, and
    nothing else), move its conversation and what the hub kept of it to one new folder in the Trash, and forget the
    rest. The kit's archive is never touched."""
    meta = session_meta(sid)
    if meta.get("closing"):
        raise Refused("This session is closing now. Delete it once it has closed.")
    if not TRASH.is_dir():
        raise Refused("There is no Trash folder in your home folder, so nothing was deleted.")
    target = f"hub-{sid}"
    stopped = False
    if target in tmux_sessions():
        panes = tmux("list-panes", "-t", f"={target}", "-F", "#{pane_pid}").stdout.split()
        children = status.processes()
        pids = set()
        for pane in panes:
            if pane.isdigit():
                pids |= status.tree_of(int(pane), children)
        result = tmux("kill-session", "-t", f"={target}")
        if result.returncode != 0 and target in tmux_sessions():
            raise Refused("The session couldn't be stopped, so nothing was deleted.")
        stopped = True
        if pids and not _ended(pids):
            raise Refused("The session was stopped, but Claude hasn't finished exiting, so nothing was deleted yet. Try again in a moment.")
    files = transcripts_of(sid, meta) if meta.get("kind") == "claude" else []
    try:
        folder = _trash_folder(meta)
    except OSError as error:
        raise Refused(f"The Trash can't be written to ({error.strerror or error}), so nothing was deleted.")
    moved, where = [], []
    try:
        for transcript in files:
            shutil.move(str(transcript), str(folder / transcript.name))
            moved.append(transcript.name); where.append(f"{transcript.name}  was  {transcript}")
            side = side_folder(transcript)
            if side is not None:
                shutil.move(str(side), str(folder / side.name))
                moved.append(side.name + "/"); where.append(f"{side.name}/  was  {side}")
        for name, source in (("hub record", RECORDS / sid), ("uploads", UPLOADS / sid)):
            if source.is_dir() and not source.is_symlink():
                shutil.move(str(source), str(folder / name))
                moved.append(name + "/"); where.append(f"{name}/  was  {source}")
        shutil.move(str(META / f"{sid}.json"), str(folder / "hub session.json"))
        where.append(f"hub session.json  was  {META / f'{sid}.json'}")
    except OSError as error:
        raise Refused(f"Deleting stopped part way ({error.strerror or error}). Moved to the Trash so far: {', '.join(moved) or 'nothing'}, in {folder.name}.")
    (folder / "Where these came from.txt").write_text(
        f"Context Hub session “{meta.get('title', '')}” ({sid}) of {meta.get('project', '')}, deleted {time.strftime('%Y-%m-%d %H:%M:%S')}.\n"
        "To undo, move each item back to where it was:\n\n" + "\n".join(where) + "\n")
    (EVENTS / f"{sid}.json").unlink(missing_ok=True)
    agents.forget(sid)
    status.forget(sid)
    forget_record(sid)
    # A poll that had already read the session may have copied its transcript again, or a hook written once more.
    shutil.rmtree(RECORDS / sid, ignore_errors=True)
    (EVENTS / f"{sid}.json").unlink(missing_ok=True)
    return {"ok": True, "stopped": stopped, "trash": str(folder).replace(str(HOME), "~", 1), "moved": moved}


# ── closing and resuming: a closed session ends its process and keeps a record that can be read or resumed ──
HANDOFF_MARK = "[Context Hub] This session is closing."
HANDOFF_MARKS = (HANDOFF_MARK, "[Dream" + " Hub] This session is closing.", "[Agent" + " Hub] This session is closing.")  # this hub's, and the ones older records carry
said_closing = lambda text: any(mark in text for mark in HANDOFF_MARKS)
def commit_ask(folder: str, hint: str = "") -> str:
    """What the handoff prompt asks first when the person ticked "Commit them first": Claude's own work, and only its own."""
    hint = re.sub(r"\s+", " ", hint or "").strip()[:200]
    return ("First commit your own work in this repo, if you changed anything in this session. "
            f"Run git status in {folder} and stage only the files you changed in this session, each by name: never git add -A or git add . "
            "Never stage secrets: no .env files, keys, tokens or credentials. "
            "Read git log first and follow the repo's commit conventions; let its hooks run, never use --no-verify. "
            "Write a clear message saying what changed and why. "
            + (f"The person suggests this for the message: \u201c{hint}\u201d. " if hint else "")
            + "Never push, never amend or rewrite a commit, and never touch commits or changes that aren't yours. "
            "If none of the changes are yours, you aren't sure which are, a hook fails, or this mode doesn't let you run git, don't commit: leave the changes as they are and say why in the handoff. ")


def handoff_prompt(folder: str, commit: bool = False, hint: str = "") -> str:
    """Sent as one line: the tidy-up stays inside this session's own folders and leaves shared things alone. With commit,
    Claude first commits what it changed itself, and the handoff gets a fifth line saying what it committed."""
    lines = ("five" if commit else "four")
    return (HANDOFF_MARK + " "
            + (commit_ask(folder, hint) + "Then tidy up after yourself. " if commit else "First tidy up after yourself. ")
            + "Stop local servers, watchers and background processes you started in this session. "
            "Never stop launchd services, Docker containers, or anything you didn't start. "
            "If you wait for a process to exit, wait on its PID or use pgrep -x, never pgrep -f. "
            f"Delete only test files, screenshots and build output you created, and only inside your own session temp folder "
            f"(/private/tmp/claude-{os.getuid()}/…) or this project folder ({folder}). "
            "Never delete anything elsewhere: not ~/Library/Caches, not the npm, pip, Homebrew or other shared caches. "
            "Never delete work, commits, the user's files or anything you aren't sure about. "
            "If this mode doesn't let you run commands, skip the tidy-up. "
            f"Then reply with a handoff in exactly {lines} short lines and nothing else: "
            "Done: what this session finished / Open: what is unfinished or uncertain / "
            "Next: the first thing to do when it resumes / Cleaned: what you stopped or removed, or nothing"
            + (" / Committed: the short hash and subject of each commit you made, or nothing and why" if commit else "")
            + ". Put each on its own line.")


SCRIPT_RUNNERS = re.compile(r"^(node|bun|deno|ruby|java|php|python\d*(\.\d+)?|Python)$")


def server_name(args: str, command: str) -> str:
    """What to call a server: the script a runtime is running (vite, server.py, http.server), else the program."""
    words = args.split()
    exe = Path(words[0]).name if words else command
    if not SCRIPT_RUNNERS.match(exe):
        return exe or command
    for index, word in enumerate(words[1:], 1):
        if words[index - 1] == "-m":
            return word
        if not word.startswith("-"):
            name = Path(word).name
            return re.sub(r"\.(c|m)?js$", "", name) or exe
    return exe


def still_running(folder: str) -> list:
    """Servers still listening that were started from this folder: shown, never stopped. Launchd jobs and processes
    inside a running hub session are left out, since those are meant to be running."""
    if not folder or not Path(folder).is_dir():
        return []
    root = str(Path(folder).resolve())
    listing = run("lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpcn", timeout=10)
    ports, names, pid = {}, {}, None
    for line in listing.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("c") and pid:
            names[pid] = line[1:]
        elif line.startswith("n") and pid:
            port = line.rsplit(":", 1)[-1]
            if port.isdigit():
                ports.setdefault(pid, set()).add(int(port))
    if not ports:
        return []
    cwd, pid = {}, None
    for line in run("lsof", "-a", "-d", "cwd", "-Fn", "-p", ",".join(map(str, ports)), timeout=10).stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid:
            cwd[pid] = line[1:]
    inside = [p for p, path in cwd.items() if path == root or path.startswith(root + "/")]
    if not inside:
        return []
    managed = {int(row.split()[0]) for row in run("launchctl", "list", timeout=10).stdout.splitlines()[1:] if row.split() and row.split()[0].isdigit()}
    children, keep = process_tree(), set()
    stack = [int(p) for p in tmux("list-panes", "-a", "-F", "#{pane_pid}").stdout.split() if p.isdigit()]
    while stack:  # everything under a hub session that is still running belongs to that session
        p = stack.pop()
        if p not in keep:
            keep.add(p)
            stack += children.get(p, [])
    found = []
    shown = [p for p in inside if p not in managed and p not in keep and p != os.getpid()]
    details = run("ps", "-o", "pid=,etime=,args=", "-p", ",".join(map(str, shown)), timeout=10).stdout.splitlines() if shown else []
    for row in details:
        parts = row.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue
        p, elapsed, args = int(parts[0]), parts[1], parts[2]
        days, _, clock = elapsed.rpartition("-")
        units = [int(x) for x in clock.split(":")]
        seconds = (int(days) if days else 0) * 86400 + sum(u * 60 ** i for i, u in enumerate(reversed(units)))
        found.append({"pid": p, "name": server_name(args, names.get(p, "")), "ports": sorted(ports[p]),
                      "since": time.time() - seconds, "folder": cwd[p].replace(str(HOME), "~", 1)})
    return sorted(found, key=lambda s: s["ports"][0])
HANDOFF_WAIT = 600  # tidying up can take a few minutes
_closing = set()  # sessions a thread is closing right now
_close_lock = threading.Lock()


def update_meta(sid: str, change) -> dict:
    """Read, change and write a session's record in one step, keeping its place in the sidebar."""
    path = META / f"{sid}.json"
    with write_lock:
        meta = json.loads(path.read_text())
        change(meta)
        spare = path.with_suffix(".tmp")
        spare.write_text(json.dumps(meta))
        os.utime(spare, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns))
        os.replace(spare, path)
    return meta


def snapshot(sid: str):
    """Copy the transcript and its subagents into the hub, whole or not at all. Returns Claude's session id."""
    live = live_transcript(sid)
    if live is None:
        return None
    target, spare = RECORDS / sid, RECORDS / f".{sid}.{os.getpid()}"
    shutil.rmtree(spare, ignore_errors=True)
    spare.mkdir(parents=True)
    shutil.copy2(live, spare / "transcript.jsonl")
    subagents = live.with_suffix("") / "subagents"
    if subagents.is_dir():
        shutil.copytree(subagents, spare / "transcript" / "subagents")
    old = RECORDS / f".{sid}.old"
    shutil.rmtree(old, ignore_errors=True)
    if target.exists():
        os.replace(target, old)
    os.replace(spare, target)
    shutil.rmtree(old, ignore_errors=True)
    update_meta(sid, lambda m: m.update(claude_session=live.stem, transcript=str(live)))
    return live.stem


def folder_status(folder: str):
    """The uncommitted files in a folder, as git status lists them, or None when it isn't a git folder (or is one the hub never runs git in)."""
    if not folder or not Path(folder).is_dir() or off_limits(folder):
        return None
    result = run("git", "-C", folder, "status", "--porcelain", "--untracked-files=all", timeout=10)
    if result.returncode != 0:
        return None
    return [line[3:].split(" -> ")[-1].strip('"') for line in result.stdout.splitlines() if len(line) > 3]


def folder_changes(folder: str) -> int:
    return len(folder_status(folder) or [])


def can_commit(meta: dict, folder: str, files) -> str:
    """Why Claude can't be asked to commit before it closes, or "" when it can."""
    if meta.get("project") == HUB_PROJECT:
        return "A hub session changes memory stores, which commit their own way."
    if folder and off_limits(folder):
        return "The hub never runs git in this folder (no_vcs in its settings)."
    if files is None:
        return "Its folder isn't a git folder."
    if not files:
        return "Nothing is uncommitted."
    if meta.get("_mode") == "plan":
        return "It's in Plan mode, which can't run git. Switch its mode to commit first."
    return ""


def close_check(sid: str) -> dict:
    """What closing would leave behind, asked before the person confirms: the uncommitted files, and whether Claude can commit them first."""
    meta = session_meta(sid)
    folder = meta.get("folder") or meta.get("repo") or ""
    target = f"hub-{sid}"
    alive = target in tmux_sessions()
    pane = pane_of(target) if alive else ""
    files = folder_status(folder)
    why = can_commit({**meta, "_mode": mode_in(pane) or meta.get("mode", "")}, folder, files)
    return {"changes": len(files or []), "files": (files or [])[:12], "folder": folder.replace(str(HOME), "~", 1), "alive": alive,
            "working": status.working_in(pane), "typed": bool(typed_now(target)) if alive else False,
            "git": files is not None, "noVcs": bool(folder) and off_limits(folder), "commit": not why and alive, "commitWhy": why,
            "tree": worktrees.session_tree(meta)}


def commits_since(folder: str, since: float) -> list:
    """Commits made in a folder's current branch since a moment: what a closing session committed."""
    if not folder or not Path(folder).is_dir() or off_limits(folder):
        return []
    result = run("git", "-C", folder, "log", "-n", "8", f"--since=@{int(since) - 2}", "--format=%h%x09%s", timeout=10)
    if result.returncode != 0:
        return []
    return [{"hash": line.split("\t", 1)[0], "subject": line.split("\t", 1)[-1][:200]} for line in result.stdout.splitlines() if line.strip()]


def close_result(closed: dict) -> dict:
    """What a finished close says to the person: whether it was asked to commit, what it committed, what is left uncommitted."""
    return {"commit": bool(closed.get("commit")), "commits": closed.get("commits") or [], "left": closed.get("left") or 0, "handoff": bool(closed.get("handoff")),
            "tree": closed.get("tree") or None}


def finish_close(sid: str, note: str = "", tree: bool = False):
    try:
        meta = session_meta(sid)
    except Refused:
        return
    if meta.get("kind") == "claude":
        try:
            snapshot(sid)
        except OSError as error:  # the transcript stays where Claude keeps it; closing still goes ahead
            print(f"error: snapshot {sid}: {error}", flush=True)
    tmux("kill-session", "-t", f"hub-{sid}")
    # What the close left: the commits made while it closed, and what is still uncommitted. Said to the person when it ends.
    folder = meta.get("folder") or meta.get("repo") or ""
    closing = meta.get("closing") if isinstance(meta.get("closing"), dict) else {}
    asked = bool(closing.get("commit"))
    try:
        commits = commits_since(folder, float(closing["at"])) if asked else []
        left = folder_changes(folder) if meta.get("project") != HUB_PROJECT else 0
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        commits, left = [], 0
    # Asked to remove its worktree checkout: done once the commit step is over, and only when nothing is uncommitted.
    removed = {}
    if tree or closing.get("tree"):
        try:
            removed = worktrees.after_close(meta)
        except (OSError, subprocess.SubprocessError) as error:
            removed = {"kept": True, "why": "The checkout couldn't be checked, so it was kept."}
            print(f"error: worktree after close {sid}: {error}", flush=True)
    update_meta(sid, lambda m: (m.pop("closing", None), m.update(closed={"at": time.time(), "note": note.strip()[:2000],
                                                                       "commit": asked, "commits": commits, "left": left, "handoff": bool(note.strip()),
                                                                       **({"tree": removed} if removed else {})})))
    return removed


def handoff_reply(sid: str) -> str:
    """Claude's last words after the handoff prompt. The Stop hook can fire before they reach the transcript, so this is read, not assumed."""
    transcript = live_transcript(sid)
    if transcript is None:
        return ""
    reply = None
    for raw in transcript_lines(transcript.read_text(errors="ignore")):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if entry.get("isMeta") or entry.get("isSidechain") or entry.get("type") not in ("user", "assistant"):
            continue
        content = (entry.get("message") or {}).get("content")
        text = _text_of(content).strip()
        if entry["type"] == "user" and said_closing(text):
            reply = ""
        elif entry["type"] == "assistant" and reply is not None and text:
            reply = text
    return reply or ""


def _wait_for_handoff(sid: str, asked_at: float):
    note = ""
    try:
        deadline = asked_at + HANDOFF_WAIT
        while time.time() < deadline:
            time.sleep(2)
            if f"hub-{sid}" not in tmux_sessions():
                break
            try:
                event = json.loads((EVENTS / f"{sid}.json").read_text())
            except (OSError, ValueError):
                continue
            if event.get("state") == "finished" and float(event.get("at", 0)) > asked_at + 0.5:
                note = handoff_reply(sid)
                if note:
                    break
    finally:
        finish_close(sid, note)
        with _close_lock:
            _closing.discard(sid)


def paste_prompt(target: str, text: str, buffer: str):
    """Give Claude a prompt the way a person would paste one, then press Enter. Typed keys this long arrive as a paste
    and Claude keeps only the tail, so it goes in as one bracketed paste through a tmux buffer. Enter waits until the
    paste is seen in Claude's input, and is pressed again only while the text is still sitting there well after:
    Claude can drop an Enter that comes right behind a paste."""
    tmux("set-buffer", "-b", buffer, text)
    tmux("paste-buffer", "-p", "-d", "-b", buffer, "-t", target)
    end = time.time() + 3
    time.sleep(0.3)
    while time.time() < end and not typed_now(target):
        time.sleep(0.15)
    for _ in range(3):
        time.sleep(0.5)
        tmux("send-keys", "-t", target, "Enter")
        gone = time.time() + 2.5
        while time.time() < gone and typed_now(target):
            time.sleep(0.2)
        if not typed_now(target):
            return


def close_session(sid: str, body: dict):
    meta = session_meta(sid)
    forget_record(sid)  # its chat is read from the kept copy from now on
    if meta.get("closed"):
        return {"ok": True}
    if meta.get("closing"):
        raise Refused("This session is already closing.")
    target = f"hub-{sid}"
    alive = target in tmux_sessions()
    if meta.get("kind") != "claude":
        tmux("kill-session", "-t", target)
        return {"ok": True}
    tree = (body or {}).get("removeTree") is True and bool(meta.get("isolate"))  # remove its worktree checkout once closed, if clean
    if not (body or {}).get("note") or not alive:
        removed = finish_close(sid, tree=tree)
        return {"ok": True, **({"tree": removed} if removed else {})}
    pane = pane_of(target)
    deadline = time.time() + 2  # Claude's Stop hook can land a moment before it redraws its footer: a turn that just ended
    while status.working_in(pane) and time.time() < deadline:  # still shows "esc to interrupt" for a few hundred ms
        time.sleep(0.2)
        pane = pane_of(target)
    if status.working_in(pane):
        raise Refused("Claude is working. Close it when it stops, or close it now without a handoff.")
    if typed_now(target):
        raise Refused("Send or clear what's typed in this session first.")
    folder = meta.get("folder") or meta.get("repo") or ""
    # Commit first only when the person asked and Claude can: a git folder the hub may touch, with changes, not in Plan mode.
    commit = (body or {}).get("commit") is True and not can_commit({**meta, "_mode": mode_in(pane) or meta.get("mode", "")}, folder, folder_status(folder))
    hint = (body or {}).get("hint") if commit else ""
    hint = hint if isinstance(hint, str) else ""
    with _close_lock:
        if sid in _closing:
            raise Refused("This session is already closing.")
        _closing.add(sid)
    asked_at = time.time()
    update_meta(sid, lambda m: m.update(closing={"at": asked_at, "commit": commit, **({"tree": True} if tree else {})}))
    paste_prompt(target, handoff_prompt(folder, commit, hint), f"hub-close-{sid}")
    threading.Thread(target=_wait_for_handoff, args=(sid, asked_at), daemon=True).start()
    return {"ok": True, "closing": True, "commit": commit}


def recover_closing(meta: dict):
    """A close the hub was waiting on when it restarted: finish it, without the note it never got."""
    sid = meta["id"]
    with _close_lock:
        if sid in _closing:
            return
        _closing.add(sid)

    def finish():
        try:
            finish_close(sid)
        finally:
            with _close_lock:
                _closing.discard(sid)
    threading.Thread(target=finish, daemon=True).start()


def left_shell(target: str) -> bool:
    """Whether all that is left of a session is the empty shell its terminal ends in: Claude has gone and nothing runs there."""
    pid = tmux("list-panes", "-t", target, "-F", "#{pane_pid}").stdout.split()
    if len(pid) != 1 or not pid[0].isdigit():
        return False
    pid, children = int(pid[0]), status.processes()
    command = (status.commands_of([pid]).get(pid, "").split() or [""])
    shell = Path(command[0].lstrip("-")).name in ("zsh", "bash", "sh") and "-c" not in command
    return shell and not children.get(pid) and claude_info(pid, children) is None


def resume_session(sid: str, ask=False):
    """`ask`: resumed by a request of the pull request tracker (the pull request's id), which gives it the ask rules from
    now on (start_sessions)."""
    meta = session_meta(sid)
    target = f"hub-{sid}"
    if meta.get("kind") != "claude":
        raise Refused("Only Claude sessions can be resumed.")
    leftover = target in tmux_sessions()
    if leftover and not left_shell(target):
        raise Refused("This session is still running.")
    folder = meta.get("folder") or meta.get("repo")
    if not folder or not Path(folder).is_dir():
        raise Refused("Its folder isn't there any more, so it can't be resumed.")
    live = live_transcript(sid)
    claude_id = live.stem if live else meta.get("claude_session")
    if not claude_id or not re.match(r"^[0-9a-f-]{36}$", claude_id):
        raise Refused("There's no conversation to resume.")
    if live is None:  # Claude has cleaned its copy away: put the hub's back where Claude looks for it
        kept, home = RECORDS / sid / "transcript.jsonl", Path(meta.get("transcript", ""))
        if not kept.exists() or (HOME / ".claude" / "projects").resolve() not in home.resolve().parents or home.name != f"{claude_id}.jsonl":
            raise Refused("There's no conversation to resume.")
        home.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kept, home)
        if (RECORDS / sid / "transcript" / "subagents").is_dir():
            shutil.copytree(RECORDS / sid / "transcript" / "subagents", home.with_suffix("") / "subagents", dirs_exist_ok=True)
    hubwide, catching = meta.get("project") == HUB_PROJECT, bool(meta.get("catcher"))
    skips = resume_skips(meta)
    if skips:
        import hub_app
        hub_app.confirm_skip()  # from the iPhone app: a session saved in Skip permissions resumes in it, so it needs the yes too (D37)
    name = claude_name(meta.get("project", ""), meta["title"])
    code = meta.get("code") is True  # Claude refuses to resume a Code Mode session without it
    import hub_orch
    again = hub_orch.resume_parts(meta) or hub_orch.role_resume_parts(meta) or {}  # an orchestrator, or a role, gets the same files as at its start (plain while the feature is off)
    chosen = again.get("settings") or str(HUB_SETTINGS if hubwide or catching else HOOKS)
    if (ask or meta.get("prs_ask")) and not hubwide and not catching:
        import hub_prs
        scope = ask if isinstance(ask, str) else meta.get("prs_ask") if isinstance(meta.get("prs_ask"), str) else None
        chosen = hub_prs.ask_settings(sid, chosen, scope)
    cmd = [CLAUDE, "--resume", claude_id, "--settings", chosen, "--name", name, *remote_control(name, code)]
    cmd += catcher_flags() if catching else hub_flags() if hubwide else [ALLOW_BYPASS]
    cmd += ["--permission-mode", meta["mode"]] if meta.get("mode") in MODES else []
    cmd += ["--model", meta["model"]] if meta.get("model") in MODELS or meta.get("model") in settings.model_ids() else []
    cmd += ["--effort", meta["effort"]] if meta.get("effort") in EFFORTS else []
    cmd += ["--agent", meta["agent"]] if meta.get("agent") else []
    if leftover:
        tmux("kill-session", "-t", target)  # Claude left it: the resumed one takes its place
    result = tmux("new-session", "-d", "-s", target, "-x", "120", "-y", "36", "-c", folder, *session_env(sid, code), *again.get("env", []), f"{shlex.join(cmd)}{again.get('tail', '')}; exec /bin/zsh -l")
    if result.returncode != 0:
        raise Refused("The session didn't start: " + result.stderr.strip()[:200])
    update_meta(sid, lambda m: (m.pop("closed", None), m.pop("closing", None), m.update(resumed=time.time(), **({"prs_ask": ask if isinstance(ask, str) else True} if ask and not hubwide and not catching else {}))))
    if skips:
        import hub_app
        hub_app.note_skip(meta.get("project", ""))
    return {"ok": True}


def resume_skips(meta: dict) -> bool:
    """Whether a resume runs with permissions skipped: a hub-wide session or the Dream Catcher always does, any other in
    the mode it was saved in."""
    return meta.get("kind") == "claude" and (meta.get("project") == HUB_PROJECT or bool(meta.get("catcher")) or meta.get("mode") == "bypassPermissions")


PASTED = re.compile(r"</?pasted_content[^>]*>")


def _text_of(content) -> str:
    """A message's text, with pasted blocks unwrapped: Claude Code stores a paste inside <pasted_content> tags."""
    if isinstance(content, str):
        return PASTED.sub("", content).strip()
    return PASTED.sub("", "\n".join(str(b.get("text", "")) for b in content or [] if isinstance(b, dict) and b.get("type") == "text")).strip()


_record_cache = collections.OrderedDict()  # sid -> _RecordRead, newest use last: each transcript read once, then as it grows
RECORD_READERS, RECORD_IDLE = 10, 1800  # at most 10 sessions' readers kept, none unused for over 30 minutes
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}  # the steps that change one file, named in the record's step as its `path`
def as_said(entry):
    """A transcript entry as something said. A message you send while Claude works is taken at its next pause, and Claude
    Code writes it only as an `attachment` (`queued_command`), never as a `user` entry: here it becomes one. What others
    put in that queue (a task's notice, a subagent's report) stays an attachment, which nobody shows."""
    held = entry.get("attachment") if isinstance(entry, dict) and entry.get("type") == "attachment" else None
    if not isinstance(held, dict) or held.get("type") != "queued_command" or held.get("commandMode") != "prompt" or held.get("isMeta"):
        return entry
    origin = held.get("origin")
    if origin is not None and (origin.get("kind") if isinstance(origin, dict) else origin) != "human":
        return entry
    return {**entry, "type": "user", "message": {"role": "user", "content": held.get("prompt")}}


IMAGE_MARK = re.compile(r"\s*\[Image #\d+\]")  # how Claude Code marks a pasted picture in the words; the picture itself is shown


def _base64_image(source) -> dict:
    """A picture carried in the record itself, as a blob reference's facts: its pixel size, read from its first bytes
    (from all of them when its header is further in, as a JPEG's after a large EXIF block), and its size in bytes,
    counted from the base64 without decoding it."""
    if not isinstance(source, dict) or source.get("type") != "base64":
        return None
    data = str(source.get("data", ""))
    try:
        size = pixel_size(base64.b64decode(data[:87_380]))
        if not size and len(data) > 87_380:
            size = pixel_size(base64.b64decode(data))
    except ValueError:
        size = None
    facts = {"w": size[0], "h": size[1]} if size else {}
    facts["size"] = len(data.rstrip("=")) * 3 // 4
    return facts


def _subagents_of(transcript) -> list:
    if transcript is None:
        return []
    try:
        return sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))
    except OSError:
        return []


def _asked(given, at: str):
    """A question Claude asked with AskUserQuestion, as the chat shows it where it was asked: each question with its
    header and options. Its answers join it once they come back (_answered); until then it is open."""
    questions = given.get("questions") if isinstance(given, dict) else None
    out = []
    for q in questions if isinstance(questions, list) else []:
        if not isinstance(q, dict) or not str(q.get("question", "")).strip():
            continue
        options = [o for o in q.get("options") or [] if isinstance(o, dict) and str(o.get("label", "")).strip()]
        out.append({"header": str(q.get("header", ""))[:40], "question": str(q["question"]).strip()[:1000], "multi": q.get("multiSelect") is True,
                    "options": [{"label": str(o["label"]).strip()[:200], "description": str(o.get("description", "")).strip()[:400]} for o in options[:8]]})
    return {"kind": "ask", "at": at, "questions": out[:6]} if out else None


def _answered(item: dict, block: dict, result) -> None:
    """The answers to a question, from Claude Code's own record of them (toolUseResult.answers, by question), else
    from the words of the tool's result. A question waved off (Esc, or "Chat about this") is declined."""
    answers = result.get("answers") if isinstance(result, dict) else None
    if not isinstance(answers, dict):
        answers = dict(re.findall(r'"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"', _text_of(block.get("content"))))
    item["answers"] = [str(answers.get(q["question"], ""))[:1000] or None for q in item["questions"]]
    if block.get("is_error") or not any(item["answers"]):
        item["declined"] = True


class _RecordRead:
    """One session's transcript, read as it grows. Claude Code only ever appends to it, so each read takes the lines
    added since the last (a line still being written waits for the next read) and keeps where every run of steps,
    question and Read stands. A chat with agents at work changes every second or two: reading a 200 MB transcript and
    its subagents' again each time took 3 to 5 s (2026-12-20). A file that shrank, was replaced or no longer ends with
    what was read is read again from the start.

    A tool's media is looked for once its result is in, so a file a Write or a command makes exists by then. Line
    numbers are counted as str.splitlines counts them, which blob_of uses to find a picture again."""

    TAIL = 64  # bytes before the offset that must still be there, else the file was rewritten

    def __init__(self, path: Path, meta: dict):
        self.lock = threading.Lock()  # this session's reads only: another chat's first read never waits on it
        self.used = time.monotonic()
        self.reset(path, meta)

    def reset(self, path: Path, meta: dict):
        """Back to nothing read, for a file that isn't the one read so far."""
        self.path, self.folder = str(path), meta.get("folder") or meta.get("repo")
        self.offset, self.number, self.tail, self.ident, self.open_tail = 0, 0, b"", None, False
        self.items, self.tools, self.hiding = [], None, False
        self.by_tool, self.by_agent, self.read_names, self.asks, self.waiting = {}, {}, {}, {}, {}
        self.media = _media_finder(meta)
        self.subs = {}  # subagent path -> _SubagentRead

    def fits(self, path: Path, meta: dict) -> bool:
        return self.path == str(path) and self.folder == (meta.get("folder") or meta.get("repo"))

    def grow(self) -> bool:
        """Reads what was added. False when the file isn't the one read so far (start again)."""
        lines = _new_lines(self)
        if lines is None:
            return False
        if lines:
            self.media.known.clear()  # a file named or missing a moment ago may be there now
            for raw in lines:
                self._entry(self.number, raw)
                self.number += 1
        return True

    def _resolve(self, use_id):
        """A tool's media, now that its result is in (or the next prompt came first)."""
        held = self.waiting.pop(use_id, None)
        if held is None:
            return
        tools, tool, given, at = held
        made = self.media.of_tool(tool, given, at)
        if made:
            tools.setdefault("media", []).extend(made)
            if tool == "Read":
                tools.setdefault("_by_path", set()).add(use_id)  # its pixels come back too; the file is the better thing to show

    def _entry(self, number: int, raw: str):
        try:
            entry = json.loads(raw)
        except ValueError:
            return
        entry = as_said(entry)
        if not isinstance(entry, dict) or entry.get("isMeta") or entry.get("isSidechain") or entry.get("type") not in ("user", "assistant"):
            return
        items, media = self.items, self.media
        at, message = str(entry.get("timestamp", "")), entry.get("message") or {}
        content = message.get("content")
        said = _text_of(content).strip()
        if entry["type"] == "user" and said_closing(said):
            self.hiding, self.tools = True, None  # the tidy-up and the handoff are shown as the note
            return
        if self.hiding:
            if entry["type"] == "user" and said and not said.startswith("<"):
                self.hiding = False  # you wrote again after resuming
            else:
                return
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content if isinstance(content, list) else []
        you = None  # what you said in this entry: a picture you pasted shows inside it
        for index, block in enumerate(blocks):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text":
                text = PASTED.sub("", str(block.get("text", ""))).strip()
                if not text or text.startswith("<") or said_closing(text):
                    continue
                self.tools = None
                if entry["type"] == "user":
                    for use_id in list(self.waiting):  # a tool that never answered: look for its media now
                        self._resolve(use_id)
                item = {"kind": "you" if entry["type"] == "user" else "claude", "id": f"{number}.{index}", "text": text[:20000], "at": at}
                found = media.of_text(text)
                if found:
                    item["media"] = found
                items.append(item)
                if entry["type"] == "user":
                    you = item
            elif kind == "image" and entry["type"] == "user" and (block.get("source") or {}).get("type") == "base64":
                self.tools = None
                if you is None:
                    you = {"kind": "you", "id": f"{number}.{index}", "text": "", "at": at}
                    items.append(you)
                you.setdefault("media", []).append({"kind": "image", "blob": f"{number}.{index}", "name": "Pasted image", **(_base64_image(block.get("source")) or {})})
            elif kind == "tool_use" and block.get("name") == "AskUserQuestion":
                self.tools = None  # a question is a turn of its own, where it was asked: the steps before and after stay apart
                item = _asked(block.get("input"), at)
                if item:
                    item["id"] = f"{number}.{index}"
                    items.append(item)
                    self.asks[block.get("id")] = item
            elif kind == "tool_result" and block.get("tool_use_id") in self.asks:
                _answered(self.asks.pop(block["tool_use_id"]), block, entry.get("toolUseResult"))
            elif kind == "tool_use":
                tool, given = str(block.get("name", "")), block.get("input") or {}
                tools = self.tools
                if tools is None:
                    tools = self.tools = {"kind": "tools", "id": f"{number}.{index}", "steps": [], "count": 0, "errors": 0, "at": at}
                    items.append(tools)
                tools["count"] += 1
                self.by_tool[block.get("id")] = tools
                if len(tools["steps"]) < 60:
                    step = {"id": block.get("id"), "n": tools["count"], "k": agents.KINDS.get(tool, "m"), "what": agents.phrase(tool, given)}
                    changed = given.get("file_path") or given.get("notebook_path") if tool in EDITS and isinstance(given, dict) else None
                    if changed:
                        step["path"] = str(changed)[:1000]  # the file a step changed, so Changes can point back at it
                    tools["steps"].append(step)
                if tool == "Read":
                    self.read_names[block.get("id")] = Path(str((given if isinstance(given, dict) else {}).get("file_path", "") or "")).name
                self.waiting[block.get("id")] = (tools, tool, given, at)
            elif kind == "tool_result":
                self._resolve(block.get("tool_use_id"))
                tools = self.tools
                if tools is None:
                    continue
                agent = (entry.get("toolUseResult") or {}).get("agentId") if isinstance(entry.get("toolUseResult"), dict) else None
                if agent and block.get("tool_use_id") in self.by_tool:
                    self.by_agent[str(agent)] = self.by_tool[block["tool_use_id"]]
                if block.get("is_error"):
                    tools["errors"] += 1
                    for step in tools["steps"]:
                        if step["id"] == block.get("tool_use_id"):
                            step["k"] = "!"
                elif isinstance(block.get("content"), list) and block.get("tool_use_id") not in tools.get("_by_path", ()):
                    for inner, part in enumerate(block["content"]):  # a screenshot a tool took, which Claude looked at
                        facts = _base64_image(part.get("source")) if isinstance(part, dict) and part.get("type") == "image" else None
                        if facts is not None:
                            name = self.read_names.get(block.get("tool_use_id")) or "Screenshot"
                            tools.setdefault("media", []).append({"kind": "image", "blob": f"{number}.{index}.{inner}", "name": name, **facts})
        if you is not None and you.get("media") and any(m.get("blob") for m in you["media"]):
            you["text"] = IMAGE_MARK.sub("", you["text"]).strip()

    def items_now(self, subagent_files: list, count: int = 1500) -> list:
        """The items as the record shows them: copies, with what each subagent saw or made under the step that started
        it, and each file once in each exchange. What was read stays as it was, for the next lines.

        Only the newest `count` are asked for, so a subagent whose step is in an earlier exchange than the first of
        them isn't read until they are: it can't change them. A first read of a session with 78 subagents (1.2 GB)
        read them all for a phone's newest 60 (2026-12-20)."""
        place = {id(item): i for i, item in enumerate(self.items)}
        start = max(0, len(self.items) - count)
        while start > 0 and self.items[start]["kind"] != "you":
            start -= 1  # the exchange the first asked-for item is in: a file shows once in it
        copies, twin = [], {}
        for item in self.items:
            one = dict(item)
            if "media" in item:
                one["media"] = list(item["media"])
            if "steps" in item:
                one["steps"] = [{k: v for k, v in step.items() if k != "id"} for step in item["steps"]]
            one.pop("_by_path", None)
            twin[id(item)] = one
            copies.append(one)
        self.media.known.clear()
        for tools, tool, given, at in self.waiting.values():  # a tool still at work: what it made so far, looked for again next time
            made = self.media.of_tool(tool, given, at)
            if made:
                twin[id(tools)].setdefault("media", []).extend(made)
        for path in subagent_files:  # what a subagent saw or made shows under the step that started it
            sub = self.subs.get(str(path))
            if sub is None:
                sub = _SubagentRead(path, self.media)
                home = self.by_tool.get(sub.use()) or self.by_agent.get(sub.by)
                if home is None or place[id(home)] < start:
                    continue  # nowhere to show, or before the asked-for items: read when it matters
                self.subs[str(path)] = sub
                sub.grow()
            elif not sub.grow():
                sub = self.subs[str(path)] = _SubagentRead(path, self.media)
                sub.grow()
            home = self.by_tool.get(sub.use()) or self.by_agent.get(sub.by)
            found = sub.found()
            if home is not None and found:
                twin[id(home)].setdefault("media", []).extend(found)
        # A file is shown once in each exchange (from what you said to what you say next): where Claude's words name it, or
        # else under the first run of steps that made, read or sent it. So a picture made, read and then named shows once.
        def once(group):
            shown = set()
            for one in group:
                kept = []
                for m in one.get("media", []):
                    key = m.get("path") or m.get("url") or m.get("blob")
                    if key not in shown:
                        shown.add(key)
                        kept.append(m)
                if kept:
                    one["media"] = kept[-24:]
                else:
                    one.pop("media", None)

        exchange = []
        for item in copies + [{"kind": "you"}]:
            if item["kind"] == "you":
                once(sorted(exchange, key=lambda i: i["kind"] != "claude"))  # stable: Claude's words first, then the steps, each in order
                once([item])
                exchange = []
            else:
                exchange.append(item)
        return copies


class _SubagentRead:
    """What one subagent saw or made (a file it wrote, read or sent, a screenshot a tool gave it, a file its replies
    name), read as its transcript grows, as _RecordRead reads the session's."""
    TAIL = _RecordRead.TAIL

    def __init__(self, path: Path, media):
        self.path, self.by, self.media = str(path), path.stem[len("agent-"):], media
        self.offset, self.number, self.tail, self.ident, self.open_tail = 0, 0, b"", None, False
        self.out, self.by_path, self.waiting, self._use = [], set(), {}, None

    def use(self):
        """The tool call that started it, from its .meta.json (which may come a moment after the transcript)."""
        if self._use is None:
            try:
                self._use = json.loads(Path(self.path).with_suffix(".meta.json").read_text()).get("toolUseId") or ""
            except (OSError, ValueError, AttributeError):
                return None
        return self._use or None

    def found(self) -> list:
        """Its newest 24, a tool still at work included (looked for again each time, until its result is in)."""
        out = list(self.out)
        for held in self.waiting.values():
            out += self.media.of_tool(*held)
        return out[-24:]

    def grow(self) -> bool:
        lines = _new_lines(self)
        if lines is None:
            return False
        for raw in lines:
            if '"role":"user"' in raw and '"image"' not in raw:
                # A tool's result with no picture in it, often a whole file: only which tool it answers matters here,
                # so it isn't parsed (most of a subagent's bytes, and most of a first read's time).
                for use_id in _RESULT_OF.findall(raw):
                    self._resolve(use_id)
            else:
                self._entry(self.number, raw)
            self.number += 1
        del self.out[:-24]
        return True

    def _resolve(self, use_id):
        held = self.waiting.pop(use_id, None)
        if held is not None:
            made = self.media.of_tool(*held)
            self.out += made
            if made and held[0] == "Read":
                self.by_path.add(use_id)

    def _entry(self, number: int, raw: str):
        try:
            entry = json.loads(raw)
        except ValueError:
            return
        message = (entry.get("message") or {}) if isinstance(entry, dict) else {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            return
        at = str(entry.get("timestamp", ""))
        for index, block in enumerate(content):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text" and message.get("role") == "assistant":
                self.out += self.media.files_in(str(block.get("text", "")))
            elif kind == "tool_use":
                self.waiting[block.get("id")] = (str(block.get("name", "")), block.get("input") or {}, at)
            elif kind == "tool_result":
                self._resolve(block.get("tool_use_id"))
                if block.get("tool_use_id") not in self.by_path and isinstance(block.get("content"), list):
                    for inner, part in enumerate(block["content"]):
                        facts = _base64_image(part.get("source")) if isinstance(part, dict) and part.get("type") == "image" else None
                        if facts is not None:
                            self.out.append({"kind": "image", "blob": f"{self.by}:{number}.{index}.{inner}", "name": "Screenshot", **facts})


_RESULT_OF = re.compile(r'"tool_use_id":"([^"\\]+)"')  # as Claude Code writes it, with no spaces; never inside a string, where its quotes are escaped


def transcript_lines(text: str) -> list:
    """A transcript's lines, numbered as str.splitlines numbers them, since picture links hold those numbers. splitlines
    also cuts at U+2028 and the like, which Claude Code writes unescaped inside a line's JSON, and neither half parses:
    here such a line stays whole at its first number, and the numbers its other pieces took are left empty."""
    rows, out = text.split("\n"), []
    if not rows[-1]:
        rows.pop()
    for row in rows:
        pieces = len(row.splitlines())
        out.append(row)
        if pieces > 1:
            out.extend([""] * (pieces - 1))
    return out


def _new_lines(reader):
    """The whole lines added to a reader's file since it last read, as str.splitlines numbers them; [] for none, None
    when the file isn't the one it read (shrunk, replaced, or rewritten under the offset)."""
    try:
        with open(reader.path, "rb") as handle:
            facts = os.fstat(handle.fileno())
            ident = (facts.st_dev, facts.st_ino)
            if reader.ident is not None and (ident != reader.ident or facts.st_size < reader.offset):
                return None
            reader.ident = ident
            if reader.tail:
                handle.seek(reader.offset - len(reader.tail))
                if handle.read(len(reader.tail)) != reader.tail:
                    return None
            if facts.st_size == reader.offset:
                return []
            handle.seek(reader.offset)
            chunk = handle.read(facts.st_size - reader.offset)
    except OSError:
        return [] if reader.ident is not None else None
    start = 0
    if reader.open_tail and chunk.startswith(b"\n"):
        start = 1  # the end of a line read before its newline came
    reader.open_tail = False
    end = chunk.rfind(b"\n") + 1
    rest = chunk[end:]
    if rest.strip():
        # A last line with no newline yet: taken once it is whole JSON (a transcript may end without one).
        try:
            json.loads(rest)
            end, reader.open_tail = len(chunk), True
        except ValueError:
            pass
    if end <= start:
        return []
    taken = chunk[start:end]
    reader.offset += end
    reader.tail = (reader.tail + chunk[:end])[-reader.TAIL:]
    return transcript_lines(taken.decode(errors="ignore"))


_record_windows = {}  # sid -> [(sign, [(id, digest), …]), …]: the last few answers' items, for a phone's `delta`


def _digest(item: dict) -> bytes:
    return hashlib.sha1(json.dumps(item, sort_keys=True, default=str).encode()).digest()[:10]


def _delta(sid: str, sign: str, have: str, window: list):
    """What changed since the answer signed `have`, as (after, items): keep your items up to and including the one with
    id `after`, then add `items`. None when the hub no longer has that answer or the change starts at its first item."""
    marks = [(item.get("id"), _digest(item)) for item in window]
    with _record_lock:
        if sid not in _record_cache:
            return None  # forgotten (closed, deleted, evicted) while this was read
        kept = _record_windows.setdefault(sid, [])
        before = next((m for s, m in kept if s == have), None) if have else None
        kept[:] = [(s, m) for s, m in kept if s != sign][-5:] + [(sign, marks)]
    if not before or not marks:
        return None
    ids = [i for i, _ in before]
    if marks[0][0] not in ids:
        return None
    k, j = ids.index(marks[0][0]), 0
    while j < len(marks) and k + j < len(before) and marks[j] == before[k + j]:
        j += 1
    if j == 0:
        return None
    return marks[j - 1][0], window[j:]


_record_lock = threading.Lock()  # the two tables above only; each reader has its own lock for its reads


def forget_record(sid: str):
    """A session closed, deleted or dismissed: its reader and the answers kept for its deltas go."""
    with _record_lock:
        _record_cache.pop(sid, None)
        _record_windows.pop(sid, None)


def _reader_of(sid: str, transcript: Path, meta: dict):
    """The session's reader, made when there is none or it reads another file. Readers unused for RECORD_IDLE go,
    and the least recently used past RECORD_READERS: each holds every item of a transcript that may be 200 MB."""
    now = time.monotonic()
    with _record_lock:
        for key in [k for k, r in _record_cache.items() if now - getattr(r, "used", now) > RECORD_IDLE and k != sid]:
            del _record_cache[key]
        reader = _record_cache.get(sid)
        if not isinstance(reader, _RecordRead) or not reader.fits(transcript, meta):
            reader = _record_cache[sid] = _RecordRead(transcript, meta)
        reader.used = now
        _record_cache.move_to_end(sid)
        while len(_record_cache) > RECORD_READERS:
            _record_cache.popitem(last=False)
        for key in [k for k in _record_windows if k not in _record_cache]:
            del _record_windows[key]
        return reader


def session_record(sid: str, count: str = "", have: str = "", delta: str = "") -> dict:
    """The conversation as something to read: what you asked, what Claude said, and what it did in between.
    What a turn shows besides its words is under `media` (see _media_finder), at the point it was shared, each file and
    pasted picture with its `size` in bytes. Every item has an `id`, `<line>.<block>` of the transcript entry it starts
    at, which stays as it is while the transcript grows; a step has `n`, its place in its run (from 1), and a step that
    changed one file (EDITS) its `path`, so a file in Changes or Artifacts can point back to where it was made.
    A chat on screen asks every few seconds, often from a phone: it asks for its newest `count` turns and says which
    answer it has (`have`, the `sign` of the last one), and an unchanged conversation answers {"same": true}.
    With `delta=1` a changed one answers only what changed since `have` when the hub still has that answer:
    {"delta": true, "after": <id>, "first": <id>, "items": [...]}: keep your items up to `after`, add these, and start
    at `first`. Without `delta`, or when the hub can't say, the whole answer (api.md §4.1)."""
    meta = session_meta(sid)
    count = min(max(int(count), 20), 1500) if str(count).isdecimal() else 1500
    transcript = transcript_of(sid)
    subagent_files = _subagents_of(transcript)
    try:
        stamp = (str(transcript), transcript.stat().st_mtime_ns, transcript.stat().st_size, tuple(p.stat().st_mtime_ns for p in subagent_files)) if transcript is not None else None
    except OSError:
        stamp = None
    sign = hashlib.sha1(repr((stamp, count, meta.get("closed"), meta.get("title"))).encode()).hexdigest()[:16] if stamp else ""
    if sign and have == sign:
        return {"same": True, "sign": sign}
    window, total = [], 0
    if transcript is not None:
        reader = _reader_of(sid, transcript, meta)
        with reader.lock:
            if not reader.grow():
                reader.reset(transcript, meta)
                reader.grow()
            items = reader.items_now(subagent_files, count)
            # What is sent is its own: nothing in it is shared with the reader, which another poll may grow meanwhile.
            window, total = copy.deepcopy(items[-count:]), len(items)
        window = _with_changes(sid, window)  # before the delta, so a prompt whose changes grew is sent again
    closed = meta.get("closed") or {}
    out = {"title": meta["title"], "note": closed.get("note", ""), "closedAt": closed.get("at"), "closeResult": close_result(closed) if closed else None, "created": meta.get("created"),
           "folder": (meta.get("folder") or meta.get("repo") or "").replace(str(HOME), "~", 1), "kept": (RECORDS / sid / "transcript.jsonl").exists(),
           "running": still_running(meta.get("folder") or meta.get("repo") or "") if f"hub-{sid}" not in tmux_sessions() and meta.get("project") != HUB_PROJECT else [],  # every server runs somewhere under home
           "items": window, "earlier": max(0, total - count), "sign": sign}
    if sign:
        changed = _delta(sid, sign, have if delta == "1" else "", window)
        if changed is not None:
            out.update({"delta": True, "after": changed[0], "first": window[0]["id"], "items": changed[1]})
    return out


def _with_changes(sid: str, items: list) -> list:
    """Each prompt of yours that changed files carries what it changed (hub_agents.changed), found by its time: the chat
    draws it as one quiet line under the prompt. Copies, so the kept record stays as read."""
    if not settings.value("feature_prompt_changes"):
        return items
    transcript = transcript_of(sid)
    made = agents.changed(sid, transcript) if transcript is not None else {}
    if not made:
        return items
    by_ts = {p["ts"]: p["n"] for p in agents.digest_of(sid, transcript)["prompts"] if p.get("ts") and p["n"] in made}
    out, seen = [], set()
    for item in items:
        n = by_ts.get(item.get("at")) if item.get("kind") == "you" else None
        if n and n not in seen:
            seen.add(n)
            item = {**item, "changed": {**made[n], "n": n}}
        out.append(item)
    return out


def session_turn(sid: str, n) -> dict:
    """What one prompt changed, file by file with each edit's diff (hub_turns.py). Read from the transcript only."""
    import hub_diff
    import hub_turns as turns
    if not settings.value("feature_prompt_changes"):
        raise Refused("What each prompt changed is off in Settings › Features.")
    meta = session_meta(sid)
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise Refused("That isn't a prompt of this session.")
    prompt, edits, shell = agents.turn_edits(sid, transcript_of(sid), n)
    if prompt is None:
        raise Refused("That prompt isn't in this session's transcript any more.")
    root = str(Path(meta.get("folder") or meta.get("repo") or "").expanduser()) if (meta.get("folder") or meta.get("repo")) else ""
    files = turns.diff_of(edits, root, hub_diff.hidden)
    return {"n": n, "text": prompt["text"][:600], "kind": prompt["kind"], "at": prompt["at"], "shell": shell, "files": files,
            "added": sum(f["added"] for f in files), "removed": sum(f["removed"] for f in files), "folder": root.replace(str(HOME), "~", 1)}


def _seconds(stamp: str) -> float:
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


class _media_finder:
    """What a turn shows besides its words: the pictures, video, recordings, PDFs and links it names or a tool made.
    A path counts only when it's a file this session may share (resolve_shared's rule); a link only when it's on the web.
    Paths are found as the hub's own path pattern finds them, and also: in `code` with spaces in them, as the target of
    a markdown link or picture, as a file:// address, and as a bare file name in the session's folder."""
    SHOWN = {"image", "video", "audio", "pdf"}
    MADE_BY = {"Write", "NotebookEdit"}
    SENT_BY = {"SendUserFile"}  # Claude Code's own way of handing the person files: {"files": [paths]}
    READ_SHOWN = {"image", "pdf"}  # what a Read can be of that is worth showing: Claude looked at it
    CODE = re.compile(r"`([^`\n]{3,400})`")
    TARGET = re.compile(r"\]\(\s*<?([^)<>\n]+?)>?\s*\)")

    def __init__(self, meta: dict):
        self.meta, self.roots, self.known = meta, None, {}

    def file(self, text: str):
        text = str(text or "").strip()
        if text in self.known:
            return self.known[text]
        found = None
        if self.roots is None:
            self.roots = allowed_roots(self.meta)
        raw = re.sub(r"^file://(localhost)?", "", text)
        try:
            base = Path(self.meta.get("folder") or self.meta["repo"])
            tries = [raw, unquote(raw)] if "%" in raw else [raw]
            for one in tries:
                path = (Path(one).expanduser() if one.startswith(("/", "~")) else base / one).resolve()
                kind = kind_of(path.name)
                if kind in self.SHOWN and not (NEVER_SERVED & set(path.parts)) and any(r == path or r in path.parents for r in self.roots) and path.is_file():
                    upload = UPLOADS.resolve() in path.parents  # save_upload names a file <4 hex>-<its name>; the name is what was sent
                    found = {"kind": kind, "path": str(path), "name": re.sub(r"^[0-9a-f]{4}-", "", path.name) if upload else path.name, "size": path.stat().st_size}
                    if kind == "image":
                        try:
                            with open(path, "rb") as f:
                                size = pixel_size(f.read(64 * 1024))
                        except OSError:
                            size = None
                        if size:
                            found["w"], found["h"] = size
                    break
        except (OSError, ValueError, RuntimeError, KeyError):
            found = None
        self.known[text] = found
        return found

    def files_in(self, text: str) -> list:
        """The shareable media files a piece of text names, in the order it names them."""
        plain = URL_TEXT.sub(" ", text)
        named = [(m.start(), m.group(0)) for m in PATH_TEXT.finditer(plain)]
        named += [(m.start(1), m.group(1).strip()) for m in self.CODE.finditer(text) if " " in m.group(1).strip()]
        named += [(m.start(1), m.group(1).strip()) for m in self.TARGET.finditer(text) if not re.match(r"https?://", m.group(1).strip(), re.I)]
        named += [(m.start(), m.group(0)) for m in BARE_MEDIA.finditer(plain)]
        out = []
        for _, name in sorted(named):
            found = self.file(name)
            if found:
                out.append(found)
        return out

    def of_text(self, text: str) -> list:
        out = []
        for url in URL_TEXT.findall(text):
            url = url.rstrip(".,;:!?*_")
            if not url.startswith("https://claude.ai/code/session_"):
                out.append({"kind": "link", "url": url})
        out += self.files_in(text)
        return out[:24]

    def of_tool(self, tool: str, given: dict, at: str = "") -> list:
        given = given if isinstance(given, dict) else {}
        path = str(given.get("file_path", "") or "")
        if tool in self.MADE_BY and path:
            return [f for f in [self.file(path)] if f]
        if tool == "Read" and path and kind_of(path) in self.READ_SHOWN:
            return [f for f in [self.file(path)] if f]
        if tool in self.SENT_BY:
            files = given.get("files") or given.get("paths") or [given.get("file") or given.get("path") or ""]
            return [f for f in (self.file(str(p)) for p in (files if isinstance(files, list) else [files])[:24]) if f]
        if tool == "Bash" and at:  # a file the command made: named in it, and changed since the command started
            since = _seconds(at) - 2
            return [f for f in self.files_in(str(given.get("command", ""))[:4000]) if self._changed_since(f["path"], since)][:12]
        return []

    @staticmethod
    def _changed_since(path: str, since: float) -> bool:
        try:
            return since > 0 and os.stat(path).st_mtime >= since
        except OSError:
            return False

    def of_subagent(self, path: Path, by: str) -> list:
        """What a subagent saw or made: a file it wrote, read or sent, a screenshot a tool gave it, a file its replies name."""
        out, by_path = [], set()
        try:
            lines = transcript_lines(path.read_text(errors="ignore"))
        except OSError:
            return out
        for number, raw in enumerate(lines):
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            message = entry.get("message") or {}
            content = message.get("content")
            if not isinstance(content, list):
                continue
            at = str(entry.get("timestamp", ""))
            for index, block in enumerate(content):
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text" and message.get("role") == "assistant":
                    out += self.files_in(str(block.get("text", "")))
                elif kind == "tool_use":
                    made = self.of_tool(str(block.get("name", "")), block.get("input") or {}, at)
                    out += made
                    if made and block.get("name") == "Read":
                        by_path.add(block.get("id"))
                elif kind == "tool_result" and block.get("tool_use_id") not in by_path and isinstance(block.get("content"), list):
                    for inner, part in enumerate(block["content"]):
                        facts = _base64_image(part.get("source")) if isinstance(part, dict) and part.get("type") == "image" else None
                        if facts is not None:
                            out.append({"kind": "image", "blob": f"{by}:{number}.{index}.{inner}", "name": "Screenshot", **facts})
        return out[-24:]


def connect_phone(sid: str):
    meta = session_meta(sid)
    target = f"hub-{sid}"
    if target not in tmux_sessions():
        raise Refused("That session has ended.")
    if meta.get("code"):
        raise Refused("A Code Mode session can't use Remote Control, so it can't connect a phone.")
    tmux("send-keys", "-t", target, "-l", f"/remote-control {claude_name(meta.get('project', ''), meta['title'])}")
    tmux("send-keys", "-t", target, "Enter")
    return {"ok": True}


def live_claude(sid: str):
    meta = session_meta(sid)
    target = f"hub-{sid}"
    if meta.get("kind") != "claude" or target not in tmux_sessions():
        raise Refused("That session has ended.")
    return meta, target


def pane_of(target: str) -> str:
    return tmux("capture-pane", "-p", "-t", target).stdout


def mode_in(pane: str) -> str:
    return next((mode for text, mode in MODE_FOOTER if text in pane), "")


def typed_draft(pane: str) -> str:
    """Text sitting unsent in Claude's input, which a slash command would be added to."""
    for line in reversed(pane.splitlines()):
        row = line.strip()
        if row.startswith("❯"):
            rest = row[1:].strip()
            return "" if rest.startswith('Try "') else rest
    return ""


SGR = re.compile(r"\x1b\[([0-9;]*)m")
OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def _ghost(style: dict) -> bool:
    """Text drawn dim or grey: Claude's suggestion of what to type next, which isn't typed until Tab takes it."""
    return style["dim"] or style["fg"] in ("90", "2") or (style["fg"] or "").startswith("38;5;") and 236 <= int(style["fg"][5:] or 0) <= 250


def typed_now(target: str) -> str:
    """What sits unsent in Claude's input right now, read with its colours so a suggestion in grey isn't taken for it."""
    raw = tmux("capture-pane", "-p", "-e", "-t", target).stdout
    for line in reversed(raw.splitlines()):
        line = OSC.sub("", line)
        if not SGR.sub("", line).strip().startswith("❯"):
            continue
        style, seen, text, ghost = {"fg": None, "dim": False}, False, "", None
        parts = SGR.split(line)
        for index, part in enumerate(parts):
            if index % 2:  # an SGR code
                codes = part.split(";") if part else ["0"]
                at = 0
                while at < len(codes):
                    code = codes[at]
                    if code in ("", "0"):
                        style = {"fg": None, "dim": False}
                    elif code == "2":
                        style["dim"] = True
                    elif code == "22":
                        style["dim"] = False
                    elif code == "39":
                        style["fg"] = None
                    elif code == "38" and at + 2 < len(codes) and codes[at + 1] == "5":
                        style["fg"] = f"38;5;{codes[at + 2]}"; at += 2
                    elif code == "38" and at + 4 < len(codes) and codes[at + 1] == "2":
                        at += 4
                        style["fg"] = "rgb"
                    elif code.isdigit() and (30 <= int(code) <= 37 or 90 <= int(code) <= 97):
                        style["fg"] = code
                    at += 1
                continue
            for char in part:
                if not seen:
                    seen = char == "❯"
                    continue
                if ghost is None and not char.isspace():
                    ghost = _ghost(style)
                text += char
        rest = text.replace("\xa0", " ").strip()
        return "" if ghost or rest.startswith('Try "') else rest
    return ""


def refused_in(target: str, why: str) -> Refused:
    """A refusal for a menu or footer that never showed: if the session went away meanwhile, that is what to say, since its
    pane then reads empty. (Seen in a lab: another instance on the same tmux socket ended the server mid-change.)"""
    return Refused(why if target in tmux_sessions() else "That session has ended.")


def set_mode(sid: str, body: dict):
    meta, target = live_claude(sid)
    wanted = body.get("mode")
    if wanted not in MODES:
        raise Refused("That isn't a mode.")
    def landed():
        meta["mode"] = wanted
        (META / f"{sid}.json").write_text(json.dumps(meta))
        if wanted == "bypassPermissions":  # from the iPhone app: who chose it, in the action log
            import hub_app
            hub_app.note_skip(meta.get("project", ""))
        return {"mode": wanted}

    # Shift+Tab steps through the modes and the footer says where it landed. The steps stop when the round is back where
    # it began, so a mode this session doesn't offer leaves it in the mode it had (six blind steps left it in another).
    began = mode_in(pane_of(target))
    if not began:
        raise refused_in(target, "The session isn't showing its mode right now. Try again when it's idle.")
    for step in range(8):
        now = mode_in(pane_of(target))
        if now == wanted:
            return landed()
        if step and now == began:
            break
        tmux("send-keys", "-t", target, "BTab")
        time.sleep(0.45)
    if wanted == "plan":  # Claude Code 2.1.352 keeps Plan out of the round unless the session started in it
        raise Refused("This session can't switch to Plan. Type /plan and what to plan, or start a new session in Plan.")
    raise refused_in(target, "That mode isn't available in this session.")


_footers = {}  # session id -> the last mode its footer showed (the sessions loop's own reading)
_restoring = set()


def follow_mode(meta: dict, footer: str):
    """The mode a running session is in, kept in its record so a resume comes back in it, and Skip permissions taken back
    after a plan. Claude Code's plan dialog can leave a session that was in Skip permissions in auto mode or accepting
    edits (its "clear context" choice, offered when the context is full, never offers Skip). When the footer goes from
    Plan to one of those in a session saved in Skip permissions, the hub switches it back (Shift+Tab, as set_mode).
    "Yes, manually approve edits" is the person's own choice to be asked again, and it is kept. Plan itself is never
    saved over another mode: it is a step on the way. A mode is saved once two readings agree."""
    sid = meta.get("id", "")
    before = _footers.get(sid)
    _footers[sid] = footer
    saved = meta.get("mode", "")
    if footer == "plan" or meta.get("kind") != "claude" or meta.get("project") == HUB_PROJECT or meta.get("catcher"):
        return
    if before == "plan" and saved == "bypassPermissions" and footer in ("auto", "acceptEdits"):
        if sid not in _restoring:
            _restoring.add(sid)
            threading.Thread(target=_back_to_skip, args=(sid,), daemon=True).start()
        return
    if before == footer and footer != saved and footer in MODES and sid not in _restoring:
        with contextlib.suppress(OSError, ValueError):
            update_meta(sid, lambda m: m.update(mode=footer))


def _back_to_skip(sid: str):
    """Skip permissions again after a plan (follow_mode): once no dialog is open, through the footer's round."""
    try:
        target = f"hub-{sid}"
        for _ in range(20):
            pane = pane_of(target)
            if not status.dialog_in(pane) and mode_in(pane):
                break
            time.sleep(0.5)
        if mode_in(pane_of(target)) in ("auto", "acceptEdits"):
            set_mode(sid, {"mode": "bypassPermissions"})
            print(f"skip permissions again after a plan: {sid}", flush=True)
    except Exception as error:  # a session that went away meanwhile, a footer that never showed
        print(f"error: skip permissions after a plan {sid}: {type(error).__name__}: {error}", flush=True)
    finally:
        _footers[sid] = mode_in(pane_of(f"hub-{sid}")) or _footers.get(sid, "")
        _restoring.discard(sid)


def set_model(sid: str, body: dict):
    """Through the /model menu with its "this session only" key: `/model <name>` would change the default for every new session."""
    meta, target = live_claude(sid)
    wanted = body.get("model")
    if wanted not in MODELS:
        raise Refused("Switch to a model of your own list with /model in the terminal." if wanted in settings.model_ids() else "That isn't a model.")
    pane = pane_of(target)
    if typed_now(target):
        raise Refused("Send or clear what's typed in this session first.")
    if status.working_in(pane):
        raise Refused("Claude is working. Change the model when it stops.")
    tmux("send-keys", "-t", target, "-l", "/model")
    time.sleep(0.7)
    tmux("send-keys", "-t", target, "Enter")
    row = re.compile(r"^\s*([❯↓↑]\s*)?\d+\.\s+" + MODELS[wanted] + r"\b")  # in a short terminal the list scrolls and marks its edges
    for _ in range(24):
        time.sleep(0.25)
        lines = pane_of(target).splitlines()
        target_row = next((i for i, line in enumerate(lines) if row.match(line)), None)
        cursor = next((i for i, line in enumerate(lines) if re.match(r"^\s*❯\s*\d+\.", line)), None)
        if target_row is not None and cursor is not None:
            break
    else:
        tmux("send-keys", "-t", target, "Escape")
        raise refused_in(target, "The model menu didn't open.")
    for _ in range(abs(target_row - cursor)):
        tmux("send-keys", "-t", target, "Down" if target_row > cursor else "Up")
        time.sleep(0.08)
    tmux("send-keys", "-t", target, "s")
    for _ in range(10):  # mid-conversation, Claude confirms the switch because the cached history has to be re-read
        time.sleep(0.25)
        pane = pane_of(target)
        if "Switch model?" in pane:
            tmux("send-keys", "-t", target, "Enter")
            break
        if "Select model" not in pane:
            break
    meta["model"] = wanted
    (META / f"{sid}.json").write_text(json.dumps(meta))
    return {"model": wanted}


def session_agents(sid: str) -> list:
    session_meta(sid)
    return agents.subagents(sid, transcript_of(sid), f"hub-{sid}" in tmux_sessions())


def session_crew(sid: str) -> dict:
    """What Claude runs beside itself in this session, and your prompts in order (hub_agents.crew)."""
    session_meta(sid)
    return agents.crew(sid, transcript_of(sid), f"hub-{sid}" in tmux_sessions())


def project_agents(name: str) -> list:
    return agents.definitions(repos_of(store_of(name)))


def process_tree() -> dict:
    children = {}
    for row in run("ps", "-axo", "pid=,ppid=").stdout.splitlines():
        parts = row.split()
        if len(parts) == 2:
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    return children


def claude_info(pane: int, children: dict):
    stack = [pane]
    while stack:
        pid = stack.pop()
        path = CLAUDE_SESSIONS / f"{pid}.json"
        if path.exists():
            try:
                return json.loads(path.read_text())
            except ValueError:
                return {"pid": pid}
        stack += children.get(pid, [])
    return None


QUESTION_FENCE = re.compile(r"```.*?```", re.S)
OPTION_LINE = re.compile(r"^(?:[-*\u2022]|\d+[.)]|[A-Za-z][.)])\s")


def question_in(text: str) -> str:
    """The question a finished reply leaves open, or nothing. Options listed after the question don't hide it."""
    lines = [line.strip() for line in QUESTION_FENCE.sub("", text or "").splitlines() if line.strip()]
    while len(lines) > 1 and OPTION_LINE.match(lines[-1]):
        lines.pop()
    if not lines:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"[*_`#>]+", "", lines[-1]).strip())
    return next((s for s in reversed(sentences[-2:]) if s.endswith("?")), "")[:200]


def sessions_state() -> list:
    alive = tmux("list-panes", "-a", "-F", "#{session_name} #{pane_pid}")
    panes = dict(row.split() for row in alive.stdout.splitlines() if len(row.split()) == 2)
    children = status.processes()
    commands = status.commands_of(int(pid) for name, pid in panes.items() if name.startswith("hub-") and pid.isdigit())
    off = STATE / "auto-title-off"  # the hook reads this, as it can't read the settings
    if off.exists() != (hub_setting("feature_auto_title", True) is False):
        off.unlink() if off.exists() else off.write_text("")
    out, now, asks_needs = [], time.time(), hub_setting("asks_as_needs", False) is True
    for path in sorted(META.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            meta = json.loads(path.read_text())
        except ValueError:
            continue
        name = f"hub-{meta['id']}"
        row = {k: meta.get(k) for k in ("id", "project", "repo", "title", "kind", "created", "isolate", "mode", "model", "effort", "agent", "task", "code", "pinned")}
        row.update(state="ended", phone=None, connected=False, alive=name in panes, why="", asks=False)
        if meta.get("isolate") and meta.get("folder"):  # its own worktree, on the branch make_worktree named after the folder
            row["branch"] = f"hub/{Path(meta['folder']).name}"
        pane_pid, claude_pid, transcript, decided_ask = int(panes.get(name, 0) or 0), 0, None, None
        # One look at the screen per session: the mode in its footer, a first-run question, whether Claude says it works.
        screen = pane_of(name) if row["alive"] and meta["kind"] == "claude" else ""
        if meta["kind"] == "claude":
            transcript = transcript_of(meta["id"])
            digest = agents.digest_of(meta["id"], transcript)
            row.update(now=digest["now"], said=digest["said"], trace=digest["trace"][-agents.TRACE_LIMIT:], tally=dict(Counter(digest["trace"])), agents=agents.counts(meta["id"], transcript, row["alive"]), model=digest["model"] or meta.get("model", ""), ran=digest.get("ran", ""))
            footer = mode_in(screen) if row["alive"] else ""
            row["mode"] = footer or meta.get("mode", "")
            bottom = mode_in("\n".join(screen.rstrip().splitlines()[-3:])) if footer else ""  # the footer's own line, not a word of the chat
            if bottom:
                follow_mode(meta, bottom)
            take_title(meta, row)
        if meta["kind"] == "shell":
            row["state"] = "shell" if row["alive"] else "ended"
        elif row["alive"]:
            info = claude_info(pane_pid, children)
            event = status.read_event(meta["id"])
            # Claude runs under the pane's `zsh -c "claude …; exec zsh -l"`. Once the shell has taken the pane over, Claude is gone.
            starting = info is None and status.waiting_on_claude(commands.get(pane_pid, ""))
            if info is not None:
                claude_pid = int(info.get("pid") or 0)
                bridge = info.get("bridgeSessionId")
                row.update(connected=bool(bridge), phone=f"https://claude.ai/code/{bridge}" if bridge else None)
            decided = status.settle.report(meta["id"], status.decide(info, event, starting, screen, digest["last"], asks_needs), now)
            if decided.get("resolved") is not None:
                status.resolve_needs(meta["id"], decided["resolved"], str(info.get("status") or ""))
            row.update(state=decided["state"], why=decided["why"], asks=decided["asks"])
            if decided["state"] == "needs":
                decided_ask = status.ask_of(meta["id"], decided)
            row["live"] = {key: decided.get(key) for key in ("thinking", "retry", "background", "held")}  # for the orb, read by enrich
            if decided["error"]:
                row["error"] = decided["error"]
            if decided["asking"]:
                row["asking"] = decided["asking"]
        if meta["kind"] == "claude":
            closed = meta.get("closed")
            if meta.get("closing"):
                if row["state"] != "needs":  # a permission prompt during the tidy-up still needs you
                    row.update(state="closing", why="closing: writing a handoff", asks=False)
                with _close_lock:
                    orphaned = meta["id"] not in _closing
                if orphaned:
                    recover_closing(meta)
            elif closed and not row["alive"]:
                row.update(state="closed", closedAt=closed.get("at"), note=closed.get("note", ""), closeResult=close_result(closed), why="closed in the hub")
            if not row["alive"]:
                live = live_transcript(meta["id"])
                kept = RECORDS / meta["id"] / "transcript.jsonl"
                if live is not None and (not kept.exists() or live.stat().st_mtime > kept.stat().st_mtime + 1):
                    try:
                        snapshot(meta["id"])  # a session that ended on its own is kept too
                    except OSError as error:
                        print(f"error: snapshot {meta['id']}: {error}", flush=True)
                folder = meta.get("folder") or meta.get("repo")
                row["resumable"] = bool(folder and Path(folder).is_dir() and (live is not None or kept.exists()))
        if isinstance(meta.get("role"), dict):  # a session run as a hub role says which, and which version
            row["role"] = meta["role"]
        if meta.get("orch"):  # an orchestrator: its quiet line, and "needs you" while its plan or a role's gate waits (hub_orch.py)
            try:
                import hub_orch
                hub_orch.overlay(meta, row)
            except Exception as error:  # its files never cost the session its row
                print(f"error: orchestrator {meta['id']}: {type(error).__name__}: {error}", flush=True)
        if row["state"] != "error":
            row.pop("error", None)
        if row["state"] == "needs" and meta["kind"] == "claude":  # what waits, its sign, and whether a notice may answer it (api.md §8.3)
            waiting = ((row.get("orch") or {}).get("needs") or [{}])[0]
            if decided_ask is not None:
                row["ask"] = decided_ask
                if decided_ask.get("held"):  # Skip permissions' safety net waits for the person: notices and widgets only open the app
                    row["held"] = True
            elif waiting.get("kind") in ("plan", "gate"):  # an orchestrator's plan or a role's gate (hub_orch.overlay)
                row["ask"] = {"kind": waiting["kind"], "sign": status.sign_of({"kind": waiting["kind"], "question": waiting.get("asking"), "step": waiting.get("gate") or waiting.get("version")}), "answerable": False}
        status.enrich(row, meta, transcript, pane_pid, claude_pid, children)
        if meta["kind"] == "claude" and hub_setting("feature_title_sync", True) is not False:
            sync_title(meta, digest.get("title", ""), row)
        tree = worktrees.session_tree(meta, cached=True, alive=row["alive"]) if meta.get("isolate") else None
        if tree:
            row["tree"] = tree
        out.append(row)
    status.settle.forget_except({row["id"] for row in out})
    note_alive(out, now)
    return out


# ── what a setting in the config's "settings" key says (the Settings page writes them; the page reads the same names) ──
_settings = {"stamp": None, "values": {}}


def hub_setting(name: str, fallback):
    """One hub-wide setting from config.json's "settings", read again only when the file changes."""
    try:
        stamp = CONFIG.stat().st_mtime_ns
    except OSError:
        return fallback
    if stamp != _settings["stamp"]:
        try:
            found = json.loads(CONFIG.read_text()).get("settings")
        except (OSError, ValueError, AttributeError):
            found = None
        _settings.update(stamp=stamp, values=found if isinstance(found, dict) else {})
    value = _settings["values"].get(name)
    return fallback if value is None else value


# ── after the Mac restarts: which sessions were running, so they can all be resumed ──
# alive.json keeps, per session, when a poll last saw it running ("alive"), and the sessions a restart took ("lost").
# A session that stops while the Mac is up loses its stamp at the next poll. One whose stamp is older than the Mac's
# last start (or the tmux server's) was running when it went down.
ALIVE = STATE / "alive.json"
ALIVE_EVERY = 60  # a running session's stamp is written again after this many seconds, not on every poll
_alive_lock = threading.Lock()
_boot = []


def boot_time() -> float:
    if not _boot:
        found = re.search(r"sec = (\d+)", run("sysctl", "-n", "kern.boottime").stdout or "")
        _boot.append(float(found[1]) if found else 0.0)
    return _boot[0]


def tmux_started() -> float:
    found = tmux("display-message", "-p", "#{start_time}").stdout.strip()
    return float(found) if found.isdigit() else 0.0


def read_alive() -> dict:
    try:
        data = json.loads(ALIVE.read_text())
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"alive": data.get("alive") if isinstance(data.get("alive"), dict) else {}, "lost": data.get("lost") if isinstance(data.get("lost"), dict) else {}}


def write_alive(data: dict):
    tmp = ALIVE.with_name(f".alive.{os.getpid()}")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, ALIVE)


def note_alive(rows: list, now: float):
    """Stamps alive_at on running Claude sessions, and lost on the ones a restart took. Adds both to the rows."""
    with _alive_lock:
        data, changed, went_down = read_alive(), False, None
        ids = {row["id"] for row in rows}
        for row in rows:
            sid = row["id"]
            if row.get("kind") != "claude":
                continue
            if row["alive"]:
                if now - float(data["alive"].get(sid) or 0) >= ALIVE_EVERY:
                    data["alive"][sid], changed = now, True
                if data["lost"].pop(sid, None) is not None:
                    changed = True
            elif sid in data["alive"]:
                if went_down is None:
                    went_down = max(boot_time(), tmux_started())
                if float(data["alive"][sid] or 0) < went_down and row["state"] not in ("closed", "closing"):
                    data["lost"][sid] = {"at": data["alive"][sid]}
                del data["alive"][sid]
                changed = True
            elif sid in data["lost"] and row["state"] in ("closed", "closing"):
                del data["lost"][sid]
                changed = True
        for key in ("alive", "lost"):
            for sid in [s for s in data[key] if s not in ids]:
                del data[key][sid]
                changed = True
        if changed:
            write_alive(data)
    for row in rows:
        if row["id"] in data["alive"]:
            row["alive_at"] = data["alive"][row["id"]]
        lost = data["lost"].get(row["id"])
        if lost:
            row["lost"] = {"at": lost.get("at"), "error": lost.get("error", "")}


def resume_lost(body: dict):
    """Resume the sessions a restart took: the ones named, or all of them. One that can't be resumed keeps its error."""
    with _alive_lock:
        lost = read_alive()["lost"]
    wanted = body.get("ids") if isinstance(body, dict) and isinstance(body.get("ids"), list) else list(lost)
    for sid in [s for s in wanted if isinstance(s, str) and s in lost]:  # from the iPhone app: one in Skip permissions needs the yes, before any resumes
        try:
            meta = session_meta(sid)
        except (Refused, OSError, ValueError):
            continue
        if resume_skips(meta):
            import hub_app
            hub_app.confirm_skip()
    done, failed = [], {}
    for sid in [s for s in wanted if isinstance(s, str) and s in lost]:
        try:
            resume_session(sid)
            done.append(sid)
        except Refused as refused:
            failed[sid] = str(refused)
        except (OSError, ValueError) as error:
            failed[sid] = f"It didn't start: {error}"
    with _alive_lock:
        data = read_alive()
        for sid in done:
            data["lost"].pop(sid, None)
            data["alive"][sid] = time.time()
        for sid, error in failed.items():
            if sid in data["lost"]:
                data["lost"][sid]["error"] = error[:300]
        write_alive(data)
    return {"resumed": done, "failed": failed}


def dismiss_lost(body: dict):
    """Forget that these sessions were running when the Mac restarted. They stay where they are, ended, and resumable."""
    with _alive_lock:
        data = read_alive()
        wanted = body.get("ids") if isinstance(body, dict) and isinstance(body.get("ids"), list) else list(data["lost"])
        for sid in wanted:
            if isinstance(sid, str):
                data["lost"].pop(sid, None)
        write_alive(data)
    return {"ok": True}


# ── project identity: display name and icon. The store and its folders keep their names, so nothing else breaks. ──
ICON_TYPES = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg", b"RIFF": "webp"}


def profile_of(name: str) -> dict:
    path = PROFILES / f"{name}.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    return {"display": data.get("display") or (HOME_DISPLAY if name == home_store() else name), "icon": data.get("icon"), "site": site_of(data.get("site")), "start": start_of(name)}


SITE_MOST = 200


def site_of(value):
    """A project's website as the profile keeps it: an https address with a host, or None. Anything else reads as none."""
    text = str(value or "").strip()
    if not text or len(text) > SITE_MOST or any(c.isspace() or ord(c) < 32 for c in text):
        return None
    match = re.match(r"^https://([^/?#@\s]+)([/?#].*)?$", text, re.I)
    if not match or not re.match(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?$", match[1]) or "." not in match[1].split(":")[0]:
        return None
    return "https://" + match[1].lower() + (match[2] or "")


# What a project's sessions last started with (mode, model, effort, Code Mode), kept here so every device agrees.
# It wins over the hub's defaults in Settings; Settings can make every project forget it.
START_KEYS = {"mode": ("", *MODES), "effort": ("", *EFFORTS)}


def start_of(name: str):
    try:
        found = json.loads((PROFILES / f"{name}.start.json").read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def set_start(name: str, body: dict):
    store_of(name)
    kept = {}
    for key, allowed in START_KEYS.items():
        if body.get(key, "") not in allowed:
            raise Malformed(f"That isn't a {key}.")
        kept[key] = body.get(key, "")
    if body.get("model", "") not in ("", *settings.model_ids()):
        raise Malformed("That isn't a model.")
    if not isinstance(body.get("code", False), bool):
        raise Malformed("Code Mode is either on or off.")
    kept.update(model=body.get("model", ""), code=body.get("code", False))
    spare = PROFILES / f".{name}.start.{secrets.token_hex(4)}.tmp"  # two quick picks can be saved at once
    spare.write_text(json.dumps(kept))
    os.replace(spare, PROFILES / f"{name}.start.json")
    return {"start": kept}


def set_profile(name: str, body: dict):
    """Saves what the body gives. A field it leaves out keeps what was there, so a client that knows only the name and
    icon doesn't wipe the website; "site": "" or null takes the website away."""
    store_of(name)
    try:
        had = json.loads((PROFILES / f"{name}.json").read_text())
    except (OSError, ValueError):
        had = {}
    had = had if isinstance(had, dict) else {}
    display = " ".join(str(body.get("display", had.get("display") or "")).split())[:40] or name
    site = had.get("site")
    if "site" in body:
        raw = body.get("site")
        if raw is not None and not isinstance(raw, str):
            raise Refused("That isn't a web address.")
        site = None
        if (raw or "").strip():
            site = site_of(raw)
            if site is None:
                raise Refused("Use a web address that starts with https://, at most 200 characters.")
    icon = body.get("icon") if "icon" in body else had.get("icon")
    if "icon" in body and icon is not None:
        if not isinstance(icon, dict):
            raise Refused("That isn't an icon.")
        kind, value, color = icon.get("kind"), str(icon.get("value", "")), str(icon.get("color", "#7c7aff"))
        if kind == "glyph" and not re.match(r"^[a-z-]{1,24}$", value):
            raise Refused("That isn't an icon.")
        if kind == "emoji" and not 0 < len(value) <= 8:
            raise Refused("Use a single emoji.")
        if kind not in ("glyph", "emoji", "image", "letter") or not re.match(r"^#[0-9a-fA-F]{6}$", color):
            raise Refused("That isn't an icon.")
        icon = {"kind": kind, "value": value, "color": color}
    PROFILES.mkdir(parents=True, exist_ok=True)
    kept = {"display": display, "icon": icon}
    if site:
        kept["site"] = site
    spare = PROFILES / f".{name}.{secrets.token_hex(4)}.tmp"
    spare.write_text(json.dumps(kept))
    os.replace(spare, PROFILES / f"{name}.json")
    return {"ok": True}


def icon_file(name: str):
    store_of(name)
    for ext in ("png", "jpg", "webp"):
        path = PROFILES / f"{name}.{ext}"
        if path.exists():
            return path
    raise Refused("This project has no image.")


def save_icon(name: str, data: bytes):
    store_of(name)
    if len(data) > 2_000_000:
        raise Refused("Use an image under 2 MB.")
    ext = next((e for magic, e in ICON_TYPES.items() if data.startswith(magic)), None)
    if ext is None or (ext == "webp" and data[8:12] != b"WEBP"):
        raise Refused("Use a PNG, JPEG or WebP image.")
    for old in ("png", "jpg", "webp"):
        (PROFILES / f"{name}.{old}").unlink(missing_ok=True)
    (PROFILES / f"{name}.{ext}").write_bytes(data)
    return {"ok": True}


# ── homepage ──
def repo_overview(repo: str) -> dict:
    branch = run("git", "-C", repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    dirty = len(run("git", "-C", repo, "status", "--porcelain").stdout.splitlines())
    commits = []
    for row in run("git", "-C", repo, "log", "-8", "--format=%h%x1f%s%x1f%ct").stdout.splitlines():
        parts = row.split("\x1f")
        if len(parts) == 3:
            commits.append({"sha": parts[0], "text": parts[1], "at": int(parts[2])})
    if branch == "HEAD":
        # An unborn HEAD (a repo with no commits) also prints HEAD: it is on no branch yet, not detached.
        born = getattr(run("git", "-C", repo, "rev-parse", "-q", "--verify", "HEAD"), "returncode", 1) == 0
        branch = "detached" if born else ""
    return {"path": repo, "name": Path(repo).name, "branch": branch, "dirty": dirty, "commits": commits}


def pulse_of(repos: list, store: Path) -> dict:
    """Commits and memory writes per day for the last two weeks."""
    days = {time.strftime("%Y-%m-%d", time.localtime(time.time() - n * 86400)): 0 for n in range(13, -1, -1)}
    for repo in repos:
        for stamp in run("git", "-C", repo, "log", "--since=14.days", "--format=%ct").stdout.split():
            day = time.strftime("%Y-%m-%d", time.localtime(int(stamp)))
            if day in days:
                days[day] += 1
    log = store / "CHANGELOG.md"
    for line in (log.read_text(errors="ignore").splitlines() if log.exists() else []):
        match = re.match(r"^\| (\d{4}-\d{2}-\d{2})T", line)
        if match and match[1] in days:
            days[match[1]] += 1
    return days


def memory_activity(store: Path) -> list:
    """What was written to a project's memory, from the store's own log, as rows of What happened."""
    return [{"kind": "memory", "text": row["why"], "was": row["was"], "now": row["now"], "who": row["agent"], "at": time.mktime(time.strptime(row["when"], "%Y-%m-%dT%H:%M:%S"))}
            for row in kit.log_rows(store) if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$", row["when"])]


def day_of(name: str, day: str) -> dict:
    """One day of a project: its commits and memory writes, newest first. Home asks for it when you press that day's bar."""
    store = store_of(name)
    try:
        start = time.mktime(time.strptime(day, "%Y-%m-%d"))
    except (ValueError, OverflowError):
        raise Refused("That isn't a day.")
    on_day = lambda at: time.strftime("%Y-%m-%d", time.localtime(at)) == day
    activity = [row for row in memory_activity(store) if on_day(row["at"])]
    for repo in repos_of(store):
        for row in run("git", "-C", repo, "log", f"--since={int(start) - 3600}", f"--until={int(start) + 90000}", "--format=%s%x1f%ct").stdout.splitlines():
            text, _, at = row.rpartition("\x1f")
            if at.isdigit() and on_day(int(at)):
                activity.append({"kind": "commit", "text": text, "who": Path(repo).name, "at": int(at)})
    activity.sort(key=lambda a: a["at"], reverse=True)
    return {"day": day, "activity": activity[:200], "more": max(0, len(activity) - 200)}


def repo_web_url(repo) -> str:
    """The repository's https address from its origin remote, or None. Only a project's own page asks: Home's
    platform() reads every project and must not run one more git for each."""
    import hub_overview  # hub_overview imports this module
    return hub_overview.web_url(run("git", "-C", repo, "remote", "get-url", "origin").stdout)


def home_of(name: str, web: bool = False) -> dict:
    store = store_of(name)
    repos = [repo_overview(r) for r in repos_of(store)]
    if web:
        for repo in repos:
            url = repo_web_url(repo["path"])
            if url:
                repo["url"] = url
    activity = [{"kind": "commit", "text": c["text"], "who": r["name"], "at": c["at"]} for r in repos for c in r["commits"]]
    activity += memory_activity(store)
    activity.sort(key=lambda a: a["at"], reverse=True)
    # Only the numbers: the Dreams page asks the kit who is dreaming and what its check finds, and a homepage that is
    # redrawn every few seconds for every project must not.
    return {"repos": repos, "activity": activity[:40], "metrics": dream_metrics(store), "dreams": len(kit.record_of(store)["proposals"]),
            "files": len(memory_files(name)), "code": has_code(repos_of(store)), "store": str(store), "agents": project_agents(name),
            "pulse": [{"day": d, "n": n} for d, n in pulse_of(repos_of(store), store).items()]}


def platform() -> dict:
    """Home, for every project at once. Each project's two weeks and last day of work come out of what home_of reads anyway."""
    activity, metrics, projects = [], {}, {}
    for store in stores():
        data = home_of(store.name)
        projects[store.name] = {"days": [point["n"] for point in data["pulse"]], "last": data["activity"][0]["at"] if data["activity"] else None, "until": data["pulse"][-1]["day"]}
        activity += [{**a, "project": store.name} for a in data["activity"]]
        if data["metrics"]:
            metrics[store.name] = data["metrics"][-1]
    activity.sort(key=lambda a: a["at"], reverse=True)
    return {"activity": activity[:12], "metrics": metrics, "projects": projects}


# ── what was shared in a session: links, images, audio and files ──
IMAGE = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "avif": "image/avif", "svg": "image/svg+xml"}
AUDIO = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "wav": "audio/wav", "ogg": "audio/ogg", "flac": "audio/flac", "aac": "audio/aac"}
VIDEO = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
DOCUMENT = {"pdf": "application/pdf"}
TEXT = {"md", "txt", "json", "csv", "log", "py", "js", "ts", "tsx", "swift", "sh", "html", "css", "yml", "yaml", "toml"}
MEDIA = {**IMAGE, **AUDIO, **VIDEO, **DOCUMENT}
URL_TEXT = re.compile(r"https?://[^\s<>\"'`)\]}]+")
PATH_TEXT = re.compile(r"(?:~/|/|\.{1,2}/|[\w.-]+/)[\w./@%+-]*\.(?:" + "|".join(sorted({*MEDIA, *TEXT}, key=len, reverse=True)) + r")\b", re.I)
BARE_MEDIA = re.compile(r"(?<![\w./~%@+-])[\w][\w.@+-]*\.(?:" + "|".join(sorted(MEDIA, key=len, reverse=True)) + r")\b", re.I)  # a media file named alone, as `chart.png`
BLOB_REF = re.compile(r"^(?:([a-z0-9]{6,40}):)?(\d+)\.(\d+)(?:\.(\d+))?$")
# Folders whose files are never served or diffed, wherever they are; the config's "private_folders" adds names.
NEVER_SERVED = {".git", ".ssh", ".gnupg", ".aws", ".config", "Keychains", *listed("private_folders")}
_shared_cache = {}


def pixel_size(head: bytes):
    """Width and height from an image's first bytes, for PNG, GIF, JPEG and WebP. None when it can't tell."""
    try:
        if head.startswith(b"\x89PNG") and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", head[6:10])
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            chunk = head[12:16]
            if chunk == b"VP8X":
                return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
            if chunk == b"VP8L":
                bits = int.from_bytes(head[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if chunk == b"VP8 ":
                w, h = struct.unpack("<HH", head[26:30])
                return w & 0x3FFF, h & 0x3FFF
        if head[:2] == b"\xff\xd8":
            at = 2
            while at + 9 < len(head):
                if head[at] != 0xFF:
                    at += 1
                    continue
                marker = head[at + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", head[at + 5:at + 9])
                    return w, h
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    at += 2
                    continue
                at += 2 + struct.unpack(">H", head[at + 2:at + 4])[0]
    except struct.error:
        return None
    return None


def kind_of(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower()
    if ext in IMAGE:
        return "image"
    if ext in AUDIO:
        return "audio"
    if ext in VIDEO:
        return "video"
    if ext in DOCUMENT:
        return "pdf"
    return "text" if ext in TEXT else ""


def allowed_roots(meta: dict) -> list:
    store = STORES / meta["project"]
    roots = ([STORES, HUB_HOME / "projects"] if meta["project"] == HUB_PROJECT else [Path(r) for r in repos_of(store)]) + [HOME / "Downloads", HOME / "Desktop", UPLOADS / meta["id"], Path(f"/private/tmp/claude-{os.getuid()}")]
    if meta.get("folder") and meta["project"] != HUB_PROJECT:  # a hub session's folder is the home folder: only the stores and projects are its own
        roots.append(Path(meta["folder"]))
    return [r.resolve() for r in roots if r.exists()]


def resolve_shared(sid: str, raw: str) -> Path:
    """Only files a session could reasonably have shared: its project, its uploads, scratch space, Downloads and Desktop."""
    meta = session_meta(sid)
    text = str(raw or "")
    if text.startswith("file://"):
        text = text[7:]
    base = Path(meta.get("folder") or meta["repo"])
    path = (Path(text).expanduser() if text.startswith(("/", "~")) else base / text).resolve()
    if not kind_of(path.name) or NEVER_SERVED & set(path.parts) or path.name.startswith(".env") or path.suffix.lower() in (".pem", ".key"):
        raise Refused("That file can't be opened here.")
    if not any(root == path or root in path.parents for root in allowed_roots(meta)):
        raise Refused("That file is outside this session's folders.")
    if not path.is_file():
        raise Refused("That file isn't there any more.")
    return path


def mime_of(path: Path) -> str:
    return MEDIA.get(path.suffix.lower().lstrip("."), "application/octet-stream")


def preview(sid: str, raw: str) -> dict:
    path = resolve_shared(sid, raw)
    if kind_of(path.name) != "text":
        raise Refused("That file has no text to show.")
    with open(path, errors="replace") as f:
        return {"name": path.name, "path": str(path), "text": f.read(200_000)}


def live_transcript(sid: str):
    event = EVENTS / f"{sid}.json"
    try:
        value = json.loads(event.read_text()).get("transcript", "")
    except (OSError, ValueError):
        return None
    path = Path(value).resolve() if value else None
    return path if path and (HOME / ".claude" / "projects").resolve() in path.parents and path.exists() else None


def transcript_of(sid: str):
    """Claude's own transcript while it exists, then the hub's copy. The copy keeps the same layout, subagents beside it."""
    live = live_transcript(sid)
    if live is not None:
        return live
    kept = RECORDS / sid / "transcript.jsonl"
    return kept if kept.exists() else None


def shared_items(sid: str) -> list:
    session_meta(sid)
    transcript = transcript_of(sid)
    if transcript is None:
        return []
    subagent_files = sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))
    stamp = (transcript.stat().st_mtime, tuple(p.stat().st_mtime for p in subagent_files))
    cached = _shared_cache.get(sid)
    if cached and cached[0] == stamp:
        return cached[1]
    found, seen = [], set()

    def add(key, item, at):
        if key not in seen:
            seen.add(key)
            found.append({**item, "at": at})

    def add_path(text, at, by):
        try:
            path = resolve_shared(sid, text)
        except Refused:
            return False
        add(str(path), {"kind": kind_of(path.name), "path": str(path), "name": path.name, "by": by}, at)
        return True

    def scan(path: Path, by: str):
        prefix = f"{by}:" if by else ""
        shown_by_path = set()  # a Read of an image also returns its pixels; the file is the better thing to show
        for number, raw in enumerate(transcript_lines(path.read_text(errors="ignore"))):
            try:
                entry = as_said(json.loads(raw))
            except ValueError:
                continue
            # Only what was said in the chat: session context and tool announcements are logged as other entry types.
            if entry.get("isMeta") or (entry.get("isSidechain") and not by) or entry.get("type") not in ("user", "assistant"):
                continue
            at = str(entry.get("timestamp", ""))
            content = (entry.get("message") or {}).get("content")
            role = (entry.get("message") or {}).get("role")
            blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content if isinstance(content, list) else []
            for index, block in enumerate(blocks):
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text" and not str(block.get("text", "")).lstrip().startswith("<") and not (by and role == "user"):
                    text = str(block.get("text", ""))
                    for url in URL_TEXT.findall(text):
                        url = url.rstrip(".,;:!?*_")
                        if not url.startswith("https://claude.ai/code/session_"):
                            add(url, {"kind": "link", "url": url, "name": url.split("//", 1)[1], "by": by}, at)
                    for match in PATH_TEXT.findall(URL_TEXT.sub(" ", text)):
                        add_path(match, at, by)
                elif kind == "image" and role == "user" and (block.get("source") or {}).get("type") == "base64":
                    add(f"{prefix}{number}:{index}", {"kind": "image", "blob": f"{prefix}{number}.{index}", "name": "Pasted image", "by": by}, at)
                elif kind == "tool_use" and block.get("name") in ("Write", "Read"):
                    file_path = str((block.get("input") or {}).get("file_path", ""))
                    if block["name"] == "Write" or kind_of(file_path) in _media_finder.READ_SHOWN:
                        if add_path(file_path, at, by) and block["name"] == "Read":
                            shown_by_path.add(block.get("id"))
                elif kind == "tool_use" and block.get("name") in _media_finder.SENT_BY:
                    given = block.get("input") or {}
                    files = given.get("files") or given.get("paths") or [given.get("file") or given.get("path") or ""] if isinstance(given, dict) else []
                    for file_path in (files if isinstance(files, list) else [files])[:24]:
                        add_path(str(file_path), at, by)
                elif kind == "tool_result" and block.get("tool_use_id") not in shown_by_path and isinstance(block.get("content"), list):
                    for inner, part in enumerate(block["content"]):
                        if isinstance(part, dict) and part.get("type") == "image" and (part.get("source") or {}).get("type") == "base64":
                            add(f"{prefix}{number}:{index}:{inner}", {"kind": "image", "blob": f"{prefix}{number}.{index}.{inner}", "name": "Screenshot", "by": by}, at)

    scan(transcript, "")
    for path in subagent_files:
        scan(path, path.stem[len("agent-"):])
    found.sort(key=lambda item: item["at"], reverse=True)
    _shared_cache[sid] = (stamp, found[:150])
    return found[:150]


def blob_of(sid: str, ref: str):
    session_meta(sid)
    transcript = transcript_of(sid)
    match = BLOB_REF.match(ref or "")
    if transcript is None or match is None:
        raise Refused("That image isn't available.")
    by, number, index, inner = match.groups()
    path = transcript.with_suffix("") / "subagents" / f"agent-{by}.jsonl" if by else transcript
    try:
        block = as_said(json.loads(transcript_lines(path.read_text(errors="ignore"))[int(number)]))["message"]["content"][int(index)]
        source = (block["content"][int(inner)] if inner is not None else block)["source"]
        mime = source["media_type"]
        if mime not in IMAGE.values() or mime == "image/svg+xml":
            raise KeyError
        return base64.b64decode(source["data"]), mime
    except (OSError, IndexError, KeyError, TypeError, ValueError):
        raise Refused("That image isn't available.")


def save_upload(sid: str, name: str, data: bytes) -> dict:
    session_meta(sid)
    clean = re.sub(r"[^\w.-]+", "-", Path(str(name)).name).strip("-.") or "file"
    if not kind_of(clean):
        raise Refused("Share images, audio, video, PDFs or text files.")
    folder = UPLOADS / sid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{secrets.token_hex(2)}-{clean}"
    path.write_bytes(data)
    return {"path": str(path), "name": clean}


# ── folders of projects: how the person sorts them, nothing more. A store never moves. ──
def groups_of() -> dict:
    try:
        data = json.loads(GROUPS.read_text())
    except (OSError, ValueError):
        data = {}
    folders = [f for f in data.get("folders", []) if isinstance(f, dict) and isinstance(f.get("id"), str) and isinstance(f.get("name"), str)]
    known = {f["id"] for f in folders}
    of = {name: fid for name, fid in (data.get("of") or {}).items() if isinstance(name, str) and fid in known}
    return {"folders": folders, "of": of}


def set_groups(body: dict):
    """Create, rename, delete or move a folder, or put a project in one (or in none)."""
    body = body or {}
    op = body.get("op")
    with write_lock:
        data = groups_of()
        folders, of = data["folders"], data["of"]
        name = " ".join(str(body.get("name", "")).split())[:40]
        fid = body.get("id")
        found = next((f for f in folders if f["id"] == fid), None)
        if op in ("rename", "delete", "shift") and not found:
            raise Refused("That folder isn't there any more.")
        if op in ("create", "rename"):
            if not name:
                raise Refused("Give the folder a name.")
            if any(f["name"].lower() == name.lower() and f is not found for f in folders):
                raise Refused(f"There's already a folder called {name}.")
        if op == "create":
            found = {"id": secrets.token_hex(4), "name": name}
            folders.append(found)
            for project in body.get("projects") or []:
                if isinstance(project, str) and NAME.match(project):
                    of[project] = found["id"]
        elif op == "rename":
            found["name"] = name
        elif op == "delete":  # its projects go back to the top level
            folders.remove(found)
            of = {k: v for k, v in of.items() if v != fid}
        elif op == "shift":
            at = folders.index(found)
            to = max(0, min(len(folders) - 1, at + (1 if body.get("by") == 1 else -1)))
            folders.insert(to, folders.pop(at))
        elif op == "move":
            project = str(body.get("project", ""))
            store_of(project)
            if fid is None:
                of.pop(project, None)
            elif found:
                of[project] = fid
            else:
                raise Refused("That folder isn't there any more.")
        else:
            raise Refused("That isn't something a folder can do.")
        spare = GROUPS.with_suffix(".tmp")
        spare.write_text(json.dumps({"folders": folders, "of": of}))
        os.replace(spare, GROUPS)
    return {"ok": True, "id": found["id"] if found else None}


# ── Read marks: a finished turn is unread until you open it, on the phone or at the desk ──
# Done marks (feature_mark_done): a session you marked done keeps running but folds out of the way until it next needs
# you. A done mark is the time it was made, by this clock: a prompt or an error after it (`neededAt`, which the session's
# hooks keep) makes it stale, so a question that came and went while no page was open still brings the session back.
READ_MARK_MAX = 200
DONES = STATE / "dones.json"


def _marks_of(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {sid: mark for sid, mark in data.items() if isinstance(sid, str) and SESSION_ID.match(sid) and isinstance(mark, str)} if isinstance(data, dict) else {}


def _set_marks(path: Path, body: dict) -> dict:
    """Set marks (a string) or take them away (null). Marks of sessions that are gone are let go."""
    marks = (body or {}).get("marks")
    if not isinstance(marks, dict) or not marks or len(marks) > 500:
        raise Refused("Say which sessions to mark.")
    with write_lock:
        data = _marks_of(path)
        for sid, mark in marks.items():
            if not isinstance(sid, str) or not SESSION_ID.match(sid):
                raise Refused("That isn't a session.")
            if mark is None:
                data.pop(sid, None)
            elif isinstance(mark, str):
                data[sid] = mark[:READ_MARK_MAX]
            else:
                raise Refused("That isn't a mark.")
        data = {sid: mark for sid, mark in data.items() if (META / f"{sid}.json").exists()}
        spare = path.with_suffix(".tmp")
        spare.write_text(json.dumps(data))
        os.replace(spare, path)
    return data


def reads_of() -> dict:
    """Session id to the mark of the turn last read in it. The page keys a mark to what the session last said, so the
    next turn that finishes is unread again."""
    return _marks_of(READS)


def set_reads(body: dict):
    """Mark sessions read (a mark) or unread (null)."""
    return {"ok": True, "reads": _set_marks(READS, body)}


def dones_of() -> dict:
    """Session id to when it was marked done (seconds, as a string)."""
    return _marks_of(DONES)


def set_dones(body: dict):
    """Mark sessions done (any mark: the server stamps its own time on it) or bring them back (null)."""
    marks = (body or {}).get("marks")
    if isinstance(marks, dict):
        stamp = f"{time.time():.3f}"
        body = {**body, "marks": {sid: (stamp if isinstance(mark, str) else mark) for sid, mark in marks.items()}}
    return {"ok": True, "dones": _set_marks(DONES, body)}


# ── boards: a split you named, to open again from any browser. Only the layout is kept, never what runs in it. ──
BOARD_LAYOUT = re.compile(r"^(?=.*,)[0-9a-f(),hv]{17,200}\Z")  # two session ids or more, as the hash writes them
BOARD_LIMIT = 20


def board_sizes(value) -> list:
    """The shares of each split, as the page keeps them: lists of fractions. Anything else is dropped."""
    if not isinstance(value, list) or len(value) > 6:
        return []
    out = []
    for row in value:
        if not isinstance(row, list) or not 2 <= len(row) <= 6 or not all(isinstance(v, (int, float)) and 0 < v <= 1 for v in row):
            return []
        out.append([round(float(v), 4) for v in row])
    return out


def boards_of() -> list:
    try:
        data = json.loads(BOARDS.read_text())
    except (OSError, ValueError):
        data = []
    return [{"id": b["id"], "name": b["name"], "layout": b["layout"], "sizes": board_sizes(b.get("sizes"))} for b in data if isinstance(b, dict)
            and isinstance(b.get("id"), str) and isinstance(b.get("name"), str) and isinstance(b.get("layout"), str) and BOARD_LAYOUT.match(b["layout"])][:BOARD_LIMIT]


def set_boards(body: dict):
    """Save the split in front of you as a board, rename one, move it up or down, or delete it."""
    body = body or {}
    op = body.get("op")
    with write_lock:
        boards = boards_of()
        name = " ".join(str(body.get("name", "")).split())[:40]
        found = next((b for b in boards if b["id"] == body.get("id")), None)
        if op in ("rename", "delete", "shift", "update") and not found:
            raise Refused("That board isn't there any more.")
        if op in ("create", "rename"):
            if not name:
                raise Refused("Give the board a name.")
            if any(b["name"].lower() == name.lower() and b is not found for b in boards):
                raise Refused(f"There's already a board called {name}.")
        if op in ("create", "update"):
            layout = str(body.get("layout", ""))
            if not BOARD_LAYOUT.match(layout) or not all(SESSION_ID.match(part) for part in re.split(r"[(),]", re.sub(r"[hv]\(", "(", layout)) if part):
                raise Refused("Only a split of two sessions or more can be saved as a board.")
        if op == "create":
            if len(boards) >= BOARD_LIMIT:
                raise Refused(f"{BOARD_LIMIT} boards is the most the hub keeps. Delete one first.")
            found = {"id": secrets.token_hex(4), "name": name, "layout": layout, "sizes": board_sizes(body.get("sizes"))}
            boards.append(found)
        elif op == "update":
            found.update(layout=layout, sizes=board_sizes(body.get("sizes")))
        elif op == "rename":
            found["name"] = name
        elif op == "delete":
            boards.remove(found)
        elif op == "shift":
            at = boards.index(found)
            to = max(0, min(len(boards) - 1, at + (1 if body.get("by") == 1 else -1)))
            boards.insert(to, boards.pop(at))
        else:
            raise Refused("That isn't something a board can do.")
        spare = BOARDS.with_suffix(".tmp")
        spare.write_text(json.dumps(boards))
        os.replace(spare, BOARDS)
    return {"ok": True, "id": found["id"] if found else None}


def state() -> dict:
    read = time.time()  # when the projects in this answer were read: a file changed after this may not be in them yet
    live = tmux_sessions()
    projects = []
    for store in stores():
        try:
            projects.append(project_state(store, live))
        except FileNotFoundError:
            if store.is_dir() and (store / "ORG.md").is_file():
                raise
            # A store being made or removed while we read it (a test run's throwaway, a project just deleted) is left
            # out of this one answer rather than failing it; the next poll sees it whole, or not at all.
    sessions = sessions_state()
    try:  # each session's pull requests and the counts, from the tracker's records in memory (hub_prs.py); nothing while it is off
        import hub_prs
        followed = hub_prs.state_part(sessions)
    except Exception as error:  # its files never cost the state its answer
        print(f"error: pull requests: {type(error).__name__}: {error}", flush=True)
        followed = {}
    import hub_models
    return {"projects": projects, "model_names": hub_models.names(), "groups": groups_of(), "boards": boards_of(), "hubwide": {"folder": str(HUB_HOME), "stores": str(STORES), "home": home_store()}, "sessions": sessions, "at": time.time(), "projects_read": read, "version": version(), **followed}


def project_state(store: Path, live) -> dict:
    """One project as the page shows it: its store, repos, dreams and what is left for its person."""
    name = store.name
    repos = repos_of(store)
    known = kit.record_of(store)
    latest = proposal_summary(store, known["proposals"][-1]) if known["proposals"] else None
    needs, asks = asks_of(store)
    return {"name": name, **profile_of(name), "repos": repos, "map": codemap.summary(name), "schedule": kit.schedule_of(name), "check": kit.dream_check_of(name), "dreaming": dream_running(name, live),
                     "batch": len(list((store / "dreams" / "_batch").glob("[!_]*.md"))) if (store / "dreams" / "_batch").exists() else 0,
                     "latest": latest, "setup": setup_of(name, store, repos), "lessons": sum(entries(p) for p in (store / "project").glob("*.md")),
                     "waits": {who: sum(1 for entry in known["left"] if entry["waiting"] == who) for who in ("you", "a session")}, "needs": needs, "asks": asks}
