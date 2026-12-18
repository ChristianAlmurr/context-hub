#!/usr/bin/env python3
"""Templates in a browser (hub/ui/templates.js, the hooks in brief.js and app.js): every state of Brief › Templates, a
proposal (y, n, Edit first, Undo), a template's page (typing saves, Delete with Undo, sharing), a template picked into
Brief, the quiet matching line, Home's row, Go to, New session's link and g t; the shared checks of tests/browser_kit.py;
320 and 390 wide; the switch off. Runs on a clean lab only (a second instance under a throwaway HOME, made-up data:
projects tidepool, harbor-api, atlas-notes), with a stand-in `claude` that answers the finder from <lab>/finder-answer.json
and records what it read in <lab>/finder-stdin.txt: no Claude, no network, no cost.

    /usr/bin/python3 tests/templates_browser_check.py [--lab <folder>]          the suite; refuses an unclean lab
    /usr/bin/python3 tests/templates_browser_check.py --seed [--state <name>]   a gallery state, left running; prints the addresses
        states: found (the default: six templates, one proposal), empty, finding, enough, failed, many (14 templates)
    /usr/bin/python3 tests/templates_browser_check.py --shots                   every state's screens, 5 widths, both themes, in <lab>/shots
    /usr/bin/python3 tests/templates_browser_check.py --clear                   stop the lab hub and take its state away

Ports: 8750 (hub; preview 8751), 9372 (Chrome), tmux socket agent-hub-orch-p4.
"""
import http.client, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit

ARGV = sys.argv[1:]


def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default


LAB = kit.Lab(opt("--lab", "/private/tmp/claude-502/s/508013870554/scratchpad/p4"), int(opt("--port", "8750")), int(opt("--cdp", "9372")), opt("--socket", "agent-hub-orch-p4"))
SHOTS = Path(opt("--shots-to", str(LAB.dir / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
CONFIG_TEMPLATES = LAB.config.parent / "templates"
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, W if body is not None or method != "GET" else H)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


# ══ the stand-in claude, the data ══

CLAUDE = """#!/usr/bin/python3
# Stand-in for claude in the templates lab: never a real session, never the network. The finder (-p with a JSON schema)
# gets <lab>/finder-answer.json and its stdin is kept in <lab>/finder-stdin.txt; <lab>/finder-mode says ok, slow or fail.
# `-p /context` answers nothing. Anything else prints its arguments and waits, as the kit's stand-in does.
import json, os, sys, time
from pathlib import Path
LAB = Path(%r)
args = sys.argv[1:]
if "-p" in args and "--json-schema" in args:
    (LAB / "finder-stdin.txt").write_text(sys.stdin.read())
    (LAB / "finder-args.json").write_text(json.dumps(args))
    mode = (LAB / "finder-mode").read_text().strip() if (LAB / "finder-mode").exists() else "ok"
    if mode == "slow":
        time.sleep(600)
    if mode == "fail":
        print(json.dumps({"type": "result", "is_error": True, "result": "Not logged in", "total_cost_usd": 0}))
        sys.exit(1)
    answer = json.loads((LAB / "finder-answer.json").read_text()) if (LAB / "finder-answer.json").exists() else {"patterns": []}
    print(json.dumps({"type": "result", "is_error": False, "total_cost_usd": 0.04, "structured_output": answer}))
    sys.exit(0)
if "-p" in args:
    sys.exit(0)
print("stand-in claude: " + " ".join(args))
print("> ")
sys.stdout.flush()
time.sleep(3600)
"""


def install_claude():
    path = LAB.home / ".local" / "bin" / "claude"
    path.write_text(CLAUDE % str(LAB.dir))
    path.chmod(0o755)
    for name in ("finder-stdin.txt", "finder-args.json", "finder-mode", "finder-answer.json"):
        (LAB.dir / name).unlink(missing_ok=True)


def clear_templates():
    if CONFIG_TEMPLATES.is_dir():
        shutil.rmtree(CONFIG_TEMPLATES)
    arch = LAB.home / ".local" / "state" / "agent-memory" / "sessions"
    for p in ("tidepool", "harbor-api", "atlas-notes"):
        if (arch / p).is_dir():
            shutil.rmtree(arch / p)


NOW = time.time()
DAY = 86400
LONG = ("Move every settings page to the new layout, including the three that still use the old form helper, their tests and the "
        "snapshots that pin their markup, at every width and in both themes")


def template(tid, name, request, project, use_when="", used=0, last=None, starts="plain", roles=(), done=(), frm="you", quotes=None, seen=None, kept=7):
    t = {"id": tid, "name": name, "use_when": use_when, "request": request, "blanks": [{"name": m, "hint": ""} for m in dict.fromkeys(re.findall(r"\{([^{}\n]{1,40})\}", request))],
         "starts": starts, "roles": list(roles), "done": list(done), "project": project, "home": project, "used": used, "last_used": last, "from": frm,
         "kept_at": NOW - kept * DAY, "edited": NOW - kept * DAY, "versions": []}
    if quotes:
        t["quotes"], t["seen"] = quotes, seen
    return t


SIX = [
    template("a1b2c3d4e5", "New settings page", "Add a {name} page to settings. It lets a person {what it sets}. It saves by itself, like the other settings pages.", "tidepool",
             "When a setting has no page yet", used=4, last=NOW - 7 * DAY, starts="orchestrator", roles=("designer", "coder", "reviewer"), done=("The page opens from Settings", "Its test passes"), frm="proposal",
             quotes=[{"project": "tidepool", "session": "aaaa0001", "date": "2026-12-10", "words": "Add a notifications page to settings."},
                     {"project": "tidepool", "session": "aaaa0002", "date": "2026-12-11", "words": "Add a privacy page to settings."},
                     {"project": "tidepool", "session": "aaaa0003", "date": "2026-12-12", "words": "Add a units page to settings."}],
             seen={"sessions": 3, "days": 3, "projects": ["tidepool"]}, kept=10),
    template("b2c3d4e5f6", "Release notes", "Write release notes for {what shipped}. Keep them short, one line a change.", None, "Before a release", used=9, last=NOW - 2 * DAY,
             frm="proposal", quotes=[{"project": "tidepool", "session": "aaaa0004", "date": "2026-12-09", "words": "Write release notes for the tide reader."},
                                     {"project": "harbor-api", "session": "bbbb0001", "date": "2026-12-10", "words": "Write release notes for the berth API."},
                                     {"project": "harbor-api", "session": "bbbb0002", "date": "2026-12-13", "words": "Write release notes for the dock schedule."}],
             seen={"sessions": 3, "days": 3, "projects": ["harbor-api", "tidepool"]}, kept=12),
    template("c3d4e5f6a7", "Fix a flaky test", "The test {test name} fails now and then. Find why and make it pass every time, without a retry.", "harbor-api", "A test that fails only sometimes", used=2, last=NOW - 5 * DAY),
    template("d4e5f6a7b8", LONG, "Move the {page} settings page to the new layout. Keep its tests passing and update the snapshots.", "atlas-notes", "One page at a time, when the old form helper is in the way"),
    template("e5f6a7b8c9", "Explain a page", "Explain how the {page} page works to someone new. Plain words, no code.", "atlas-notes", "", used=1, last=NOW - 20 * DAY, frm="brief"),
    template("f6a7b8c9d0", "Weekly tidy-up", "Tidy the {folder} folder: remove dead code, fix the warnings, nothing else.", "tidepool", "On Fridays", kept=1),
]
HOSTILE_T = template("0a1b2c3d4e", "constructor", "__proto__ {toString} <img src=x onerror=\"window.__pwned=1\">", "tidepool", '<img src=x onerror="window.__pwned=1">')
PROPOSAL = {"id": "9f8e7d6c5b", "key": "rate-limit-endpoint", "name": "Rate-limit an endpoint", "use_when": "When an endpoint is open to the public",
            "request": "Rate-limit the {endpoint} endpoint to {limit} requests a minute per key. Return 429 with a Retry-After header.", "blanks": [{"name": "endpoint", "hint": "berths, docks"}, {"name": "limit", "hint": "60"}],
            "starts": "orchestrator", "roles": ["coder", "reviewer"], "done": ["A test sends one request too many and gets 429"], "project": "harbor-api",
            "seen": {"sessions": 3, "days": 3, "projects": ["harbor-api"]}, "at": NOW - 3600,
            "quotes": [{"project": "harbor-api", "session": "bbbb0003", "date": "2026-12-08", "words": "Rate-limit the berths endpoint to 60 requests a minute."},
                       {"project": "harbor-api", "session": "bbbb0004", "date": "2026-12-11", "words": "Rate-limit the docks endpoint, 30 a minute per key."},
                       {"project": "harbor-api", "session": "bbbb0005", "date": "2026-12-15", "words": "Rate-limit the tides endpoint to 120 requests a minute."}]}
NOTE = [{"key": "always-pnpm", "name": "Use pnpm, not npm", "kind": "memory", "project": "harbor-api", "line": "“Use pnpm, not npm” is a fact or a correction about one project, so it belongs in that project's memory. Nothing was changed."}]


def run_row(**more):
    return {"at": NOW - 3 * 3600, "by": "you", "projects": ["harbor-api", "tidepool"], "sessions": 14, "lines": 41, "found": 1, "kept_out": 2, "cost": 0.04, "seconds": 48, "said": "Found 1 pattern.", **more}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))


def seed(state):
    """One gallery state, written while the hub is stopped."""
    tstate = LAB.state / "templates"
    clear_templates()
    if state == "empty":
        return
    write(tstate / "allowed.json", ["harbor-api", "tidepool"])
    temps = SIX
    if state == "many":
        temps = SIX + [template(f"{i:02d}aa{i:02d}bb{i:02d}"[:10].ljust(10, "0"), f"Template number {i}: a job you ask for often", f"Do job {i} for {{thing}}.", ["tidepool", "harbor-api", "atlas-notes", None][i % 4],
                                "Made up for the gallery", used=i % 3, last=NOW - i * DAY if i % 3 else None) for i in range(7, 15)]
    for t in temps:
        write(CONFIG_TEMPLATES / f"{t['id']}.json", t)
    if state == "found":
        write(tstate / "proposals" / f"{PROPOSAL['id']}.json", PROPOSAL)
        write(tstate / "notes.json", NOTE)
        rows = [run_row()]
    elif state == "enough":
        rows = [run_row(found=0, kept_out=1, said="It hasn't seen enough yet. Two requests looked alike. A pattern needs three sessions on two different days.")]
    elif state == "failed":
        rows = [run_row(found=0, kept_out=0, failed=True, cost=None, said="It stopped before it finished: Claude couldn't be started. Nothing was changed.")]
    elif state == "many":
        rows = [run_row(found=0, kept_out=0, sessions=0, lines=0, said="Nothing new to read since the last look.")]
    else:
        rows = [run_row()]
    tstate.mkdir(parents=True, exist_ok=True)
    (tstate / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if state == "finding":
        archive("tidepool", "aaaa0009", "2026-12-16T11:00:00Z", ["Add a sounds page to settings."])


def archive(project, sid, started, typed):
    folder = LAB.home / ".local" / "state" / "agent-memory" / "sessions" / project
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sid}.md").write_text(f"session: {sid}\nstarted: {started}\nended: {started}\nrepo: /x\nsource: /y.jsonl\ntitle: {typed[0][:120]}\nformat: 2\nworking: yes\n\n"
                                      + "\n\n".join(f"**user**: {w}" for w in typed) + "\n\n**assistant**: ASSISTANTWORD done.\n\n**tool result**: TOOLWORD\n")


def fresh(state="found"):
    LAB.setup()
    LAB.stop()
    LAB.clear()
    install_claude()
    LAB.state.mkdir(parents=True, exist_ok=True)
    seed(state)
    print(LAB.start())
    api("POST", "/api/settings/tour", {})
    if state == "finding":
        (LAB.dir / "finder-mode").write_text("slow")
        api("POST", "/api/templates/find", {})


GALLERY = {
    "templates": "#/brief/templates", "template": "#/brief/templates/a1b2c3d4e5", "long-name": "#/brief/templates/d4e5f6a7b8", "every-project": "#/brief/templates/b2c3d4e5f6",
    "picked": "#/brief?t=a1b2c3d4e5", "home": "#/", "new-session": "#/p/tidepool/new",
}
STATES = ("found", "empty", "finding", "enough", "failed", "many")


def gallery_lines(state):
    keys = ["templates"] if state != "found" else list(GALLERY)
    return [f"  {k:16} {LAB.origin}/{GALLERY[k]}" for k in keys]


if "--clear" in ARGV:
    LAB.setup()
    print(LAB.stop())
    print(LAB.clear())
    clear_templates()
    sys.exit(0)

if "--seed" in ARGV:
    state = opt("--state", "found")
    if state not in STATES:
        raise SystemExit(f"--state is one of {', '.join(STATES)}")
    fresh(state)
    print(f"Seeded the {state!r} state. The gallery (sign-in header Tailscale-User-Login: {kit.LOGIN}):")
    print("\n".join(gallery_lines(state)))
    print(f"Other states: --seed --state {' | '.join(s for s in STATES if s != state)}")
    sys.exit(0)

if "--shots" in ARGV:
    out = LAB.dir / "shots"
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HUB_CDP_PORT": str(LAB.cdp)}
    for state in STATES:
        fresh(state)
        time.sleep(1.5)
        pairs = [f"{state}-{k}={GALLERY[k]}" for k in (GALLERY if state == "found" else ["templates"])]
        done = subprocess.run(["/usr/bin/python3", str(HERE / "shots.py"), LAB.origin, str(out), *pairs, "--login", kit.LOGIN, "--wait", "2"], env=env, capture_output=True, text=True)
        print(done.stdout[-400:], done.stderr[-400:])
    fresh("found")
    print(f"shots in {out}")
    sys.exit(0)


# ══ the suite ══

LAB.setup()
held = LAB.holds()
if held:
    raise SystemExit(f"The lab isn't clean ({', '.join(held[:5])}). Run --clear first: this suite runs only on a clean instance.")
started = not LAB.pid()
LAB.stop()
LAB.clear()
install_claude()
clear_templates()
print(LAB.start())
SHOTS.mkdir(parents=True, exist_ok=True)
api("POST", "/api/settings/tour", {})
br = kit.Browser(LAB.cdp, LAB.origin, kit.LOGIN)


def put(values):
    s, _ = api("PUT", "/api/settings", values)
    time.sleep(0.4)
    return s


def tab(width=1440, mobile=False, **kw):
    return br.tab(width, 844 if mobile else 900, mobile=mobile, **kw)


def look(hash_, ready, width=1440, mobile=False, light=False, **kw):
    c = tab(width, mobile, light=light, **kw)
    br.load(c, hash_, ready)
    time.sleep(0.4)
    return c


def shared(c, label, region, light_too=True, allow=()):
    errs = [e for e in kit.page_errors(c, allow) if not (allow and "status of 404" in e)]
    check(f"{label}: no error, exception, CSP violation or failed request", not errs, errs)
    check(f"{label}: nothing scrolls sideways", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, innerWidth]"))
    c.call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)  # a button under the resting pointer shows its hover sweep, which the measure can't see
    time.sleep(0.25)
    for light in ((False, True) if light_too else (False,)):
        kit.set_theme(c, light)
        miss = kit.contrast(c, region)
        check(f"{label}: text is 4.5:1 or more ({'light' if light else 'dark'})", not miss, miss)
    kit.set_theme(c, False)


def restart(state):
    LAB.stop()
    LAB.clear()
    install_claude()
    LAB.state.mkdir(parents=True, exist_ok=True)
    seed(state)
    print(LAB.start())
    api("POST", "/api/settings/tour", {})


READY_LIST = "document.querySelector('.tp-yours h2') && !document.querySelector('.tp-yours [aria-busy=true]')"
try:
    put({"feature_templates": True})

    # ── 1. empty: where everyone starts ──
    c = look("#/brief/templates", READY_LIST)
    check("empty: No templates yet, and to press Find patterns", "No templates yet" in (c.js("document.querySelector('.tp-yours .empty')?.innerText") or "") and "Press Find patterns" in (c.js("document.querySelector('.tp-yours .empty')?.innerText") or ""))
    check("empty: Brief has three tabs, Templates chosen", c.js("[...document.querySelectorAll('.br-tabs [role=tab]')].map(t => t.textContent + ':' + t.getAttribute('aria-selected')).join('|')") == "Write a brief:false|Playbook:false|Templates:true", c.js("[...document.querySelectorAll('.br-tabs [role=tab]')].map(t => t.textContent).join('|')"))
    check("empty: none ticked the first time, and it says it reads nothing", c.js("[...document.querySelectorAll('.tp-may input')].length === 3 && [...document.querySelectorAll('.tp-may input')].every(i => !i.checked)") and "None is ticked." in (c.js("document.querySelector('.tp-find').innerText") or ""))
    check("empty: weekly is off, and it says so", "It is off." in (c.js("document.querySelector('.tp-find').innerText") or ""))
    c.shot(str(SHOTS / "empty-1440.png"))
    shared(c, "empty", ".tp-page")
    # Find patterns with none ticked: no request, focus to the list, said.
    before = len([u for u in c.requests if "/api/templates/find" in u])
    c.js("document.activeElement.blur()")
    c.key("f")
    time.sleep(0.4)
    check("f with none ticked: no request, focus on the first project, and it says so", len([u for u in c.requests if "/api/templates/find" in u]) == before and c.js("document.activeElement?.matches('.tp-may input')") and c.js("document.querySelector('.tp-none')?.getAttribute('role')") == "alert",
          [c.requests[-3:], c.js("document.activeElement?.outerHTML?.slice(0, 120)")])
    # tick two, with real clicks
    c.click("[data-key='tp-may-tidepool']")
    c.click("[data-key='tp-may-harbor-api']")
    time.sleep(0.5)
    s, d = api("GET", "/api/templates")
    check("ticking saves at once: tidepool and harbor-api", sorted(d.get("allowed") or []) == ["harbor-api", "tidepool"], d.get("allowed"))
    br.close(c)

    # ── 2. a run on the person's press: what it read, what it found ──
    archive("tidepool", "aaaa0001", "2026-12-10T11:00:00Z", ["Add a notifications page to settings. It lets a person pick quiet hours."])
    archive("tidepool", "aaaa0002", "2026-12-11T11:00:00Z", ["Add a privacy page to settings. It lets a person hide their log."])
    archive("tidepool", "aaaa0003", "2026-12-12T11:00:00Z", ["Add a units page to settings. It lets a person pick feet or metres."])
    archive("atlas-notes", "cccc0001", "2026-12-12T11:00:00Z", ["ATLASWORD Add a page to settings."])
    (LAB.dir / "finder-answer.json").write_text(json.dumps({"patterns": [{"key": "new-settings-page", "kind": "job", "name": "New settings page", "use_when": "When a setting has no page yet",
        "request": "Add a {name} page to settings. It lets a person {what it sets}.", "blanks": [{"name": "name", "hint": "notifications"}, {"name": "what it sets", "hint": "quiet hours"}],
        "starts": "plain", "roles": [], "done": [], "quotes": [{"session": "S1", "words": "Add a notifications page to settings."}, {"session": "S2", "words": "Add a privacy page to settings."}, {"session": "S3", "words": "Add a units page to settings."}]}]}))
    (LAB.dir / "finder-mode").write_text("ok")
    c = look("#/brief/templates", READY_LIST)
    c.click("[data-key=tp-find]")
    check("Find patterns: it finds one, the page line says a template is proposed", c.wait("document.querySelector('#tp-line')?.textContent === '1 template is proposed'", 20), c.js("document.querySelector('.tp-page')?.innerText.slice(0, 300)"))
    given = (LAB.dir / "finder-stdin.txt").read_text() if (LAB.dir / "finder-stdin.txt").exists() else ""
    check("the finder was given only what was typed, in ticked projects", "Add a notifications page" in given and "ASSISTANTWORD" not in given and "TOOLWORD" not in given and "ATLASWORD" not in given, given[:400])
    check("the side says what the run read and found", c.wait("/Last looked .*: 3 requests read, 1 pattern found\\./.test(document.querySelector('.tp-find').innerText)", 5), c.js("document.querySelector('.tp-find').innerText"))
    check("the proposal: your own words three times, with dates, and what it would read", c.js("document.querySelectorAll('.tp-sheet .tp-quote').length") == 3 and c.js("document.querySelectorAll('.tp-sheet .tp-req .tp-blank').length") == 2
          and "You asked for this three times, on three days." in (c.js("document.querySelector('.tp-sheet').innerText") or ""), c.js("document.querySelector('.tp-sheet')?.innerText"))
    c.shot(str(SHOTS / "proposal-1440.png"))
    shared(c, "a proposal", ".tp-page")
    # y keeps it; Undo brings it back; Edit first; n.
    c.js("document.activeElement.blur()")
    c.key("y")
    check("y: kept, with Open it and Undo", c.wait("document.querySelector('.or-said')?.innerText.includes('Kept as “New settings page”.')", 5) and c.js("!!document.querySelector('[data-key=tp-undo]')") and c.js("document.querySelectorAll('.tp-item').length") == 1, c.js("document.querySelector('.tp-main').innerText.slice(0, 300)"))
    check("…focus goes to the answered line's first link", c.wait("document.activeElement?.dataset.key === 'tp-open-kept'", 2), c.js("document.activeElement?.outerHTML?.slice(0, 100)"))
    c.click("[data-key=tp-undo]")
    check("Undo: the proposal waits again, the template is gone", c.wait("!!document.querySelector('.tp-sheet [data-key=tp-yes]') && !document.querySelector('.tp-item')", 5))
    c.click("[data-key=tp-edit]")
    check("Edit first: fields with the words, focus in the name", c.wait("document.activeElement?.dataset.key === 'tp-edit-name'", 3) and c.js("document.querySelector('[data-key=tp-edit-req]').value").startswith("Add a {name} page"))
    c.js("document.querySelector('[data-key=tp-edit-name]').select()")
    c.type("Settings page, new")
    c.click("[data-key=tp-keep-edited]")
    check("Keep it: kept with the edited name", c.wait("document.querySelector('.or-said')?.innerText.includes('Kept as “Settings page, new”.')", 5), c.js("document.querySelector('.tp-main').innerText.slice(0, 300)"))
    s, d = api("GET", "/api/templates")
    kept = (d.get("templates") or [{}])[0]
    check("…and it is stored as typed, from a proposal, with its quotes", kept.get("name") == "Settings page, new" and kept.get("from") == "proposal" and len(kept.get("quotes") or []) == 3, kept)
    br.close(c)

    # n: a second proposal, refused
    restart("found")
    c = look("#/brief/templates", "!!document.querySelector('.tp-sheet [data-key=tp-no]')")
    c.js("document.activeElement.blur()")
    c.key("n")
    check("n: not kept, and it says two noes keep it away", c.wait("document.querySelector('.or-said')?.innerText.includes('Not kept. After two noes')", 5) and not c.js("!!document.querySelector('.tp-sheet')"))
    br.close(c)

    # ── 3. the gallery: every state at 1440 and 390, shared checks, 320/390 targets ──
    for state in STATES:
        restart(state)
        if state == "finding":
            (LAB.dir / "finder-mode").write_text("slow")
            api("POST", "/api/templates/find", {})
        ready = READY_LIST
        c = look("#/brief/templates", ready)
        time.sleep(0.6)
        text = c.js("document.querySelector('.tp-page').innerText") or ""
        want = {"found": "1 template is proposed", "empty": "No templates yet", "finding": "Usually a minute or two; you can leave this page.", "enough": "It hasn't seen enough yet.",
                "failed": "It stopped before it finished: Claude couldn't be started. Nothing was changed.", "many": "Template number 14"}[state]
        check(f"state {state}: says “{want[:50]}”", want in text, text[:500])
        if state == "failed":
            check("failed: a trouble line with Try again", c.js("!!document.querySelector('.tp-find .fail-line [data-key=tp-retry]')"))
        if state == "many":
            check("very many: a filter appears from 12, and it filters", c.js("!!document.querySelector('[data-key=tp-filter]')"))
            c.click("[data-key=tp-filter]")
            c.type("number 1")
            time.sleep(0.3)
            check("…typing in it filters the list and keeps focus", c.js("document.querySelectorAll('.tp-item').length") == 5 and c.js("document.activeElement?.dataset.key") == "tp-filter", c.js("document.querySelectorAll('.tp-item').length"))
            got = kit.poll_keeps(c, "[data-key=tp-filter]", "page.update && page.update()", text="4")
            check("…and a poll never takes what is typed", got is None, got)
        if state == "found":
            check("six templates, sorted by last use, one for every project", c.js("document.querySelectorAll('.tp-item').length") == 6 and c.js("document.querySelector('.tp-item .tp-item-name a').textContent") == "Release notes" and "Every project" in text, text[:400])
            check("a row: name, when, project, used, roles and Use it", c.js("(() => { const r = document.querySelector('[data-id=a1b2c3d4e5]'); return r && /Used 4 times, last/.test(r.innerText) && r.querySelectorAll('.tp-rmark').length === 3 && !!r.querySelector('[data-key=tp-use-a1b2c3d4e5]'); })()"))
            check("the tab shows a count while a proposal waits", c.js("document.querySelector('#br-t-tpl .tp-count')?.textContent") == "1")
            check("a note: a pattern that isn't a job, where it belongs", "belongs in that project's memory" in text)
        c.shot(str(SHOTS / f"state-{state}-1440.png"))
        shared(c, f"state {state} at 1440", ".tp-page", light_too=state in ("found", "empty"))
        br.close(c)
        c = look("#/brief/templates", ready, 390, True)
        time.sleep(0.5)
        c.shot(str(SHOTS / f"state-{state}-390.png"))
        shared(c, f"state {state} at 390", ".tp-page", light_too=False)
        small = kit.small_targets(c, ".tp-page")
        check(f"state {state} at 390: every target 44 px or more", not small, small)
        br.close(c)
        bad = kit.widths_ok(br, "#/brief/templates", ready, ".tp-page", light_too=False)
        check(f"state {state}: 320 and 390 hold (no sideways scroll, 44 px targets)", not bad, bad)

    # ── 4. a template's page, Use it, Brief with the template, the quiet line ──
    restart("found")
    c = look("#/brief/templates/a1b2c3d4e5", "document.querySelector('.tp-name-in')?.value === 'New settings page'")
    check("a template's page: the request with its blanks, Starts, Done means, the facts", c.js("document.querySelectorAll('.tp-reqbox .tp-blank').length") == 2 and "With an orchestrator, which is asked to plan Designer, Coder and Reviewer" in (c.js("document.querySelector('.tp-starts').innerText") or "")
          and "Where it came from" in (c.js("document.querySelector('.tp-page').innerText") or "") and "Belongs to" in (c.js("document.querySelector('.tp-facts').innerText") or ""), c.js("document.querySelector('.tp-page').innerText.slice(0, 600)"))
    shared(c, "a template's page", ".tp-page")
    # typing in the name saves, and polls never eat a character
    c.click(".tp-name-in")
    c.js("(() => { const i = document.querySelector('.tp-name-in'); i.setSelectionRange(i.value.length, i.value.length); })()")
    for ch in " for tides":
        c.type(ch)
    c.js("page.update && page.update()")
    time.sleep(1.2)
    c.type("!")
    time.sleep(7)  # a poll of its own comes in this time
    check("typing in a template never loses characters to a poll", c.js("document.querySelector('.tp-name-in').value") == "New settings page for tides!" and c.js("document.activeElement?.classList.contains('tp-name-in')"), c.js("document.querySelector('.tp-name-in').value"))
    s, d = api("GET", "/api/templates/a1b2c3d4e5")
    check("…and it saved as typed, keeping the version before", d.get("name") == "New settings page for tides!" and len(d.get("versions") or []) == 1, [d.get("name"), d.get("versions")])
    got = kit.poll_keeps(c, ".tp-when-in", "page.update && page.update()", text=" quickly")
    check("the when line keeps typed text and focus through polls", got is None, got)
    # the request: press to edit, blank typed as {name}
    c.js("document.activeElement.blur()")
    c.click("[data-key=tp-req]")
    check("the request: press to edit it, as text with {blanks}", c.wait("document.activeElement?.dataset.key === 'tp-req-in'", 3) and "{name}" in (c.js("document.activeElement.value") or ""))
    c.type(" Add {screen}.")
    c.key("Escape")
    check("Esc shows it again with the new blank", c.wait("document.querySelectorAll('.tp-reqbox .tp-blank').length === 3", 3))
    # sharing
    c.click("[data-key=tp-share]")
    check("Offer it in every project", c.wait("document.querySelector('.tp-facts').innerText.includes('Every project')", 3))
    c.click("[data-key=tp-unshare]")
    check("…and back to its own project", c.wait("document.querySelector('.tp-facts').innerText.includes('Offer it in every project')", 3))
    # Use it opens Brief with the request filled in and each blank a field
    c.click("[data-key=tp-use]")
    check("Use it: Brief, the template's words, each blank a field, nothing started", c.wait("location.hash === '#/brief?t=a1b2c3d4e5' && document.querySelectorAll('.tp-fill input.tp-blank').length >= 2", 6) and c.js("document.querySelector('.tp-from')?.innerText.includes('From the template')"), c.js("location.hash"))
    s, d = api("GET", "/api/templates/a1b2c3d4e5")
    check("…Use it counted", d.get("used") == 5, d.get("used"))
    c.js("document.querySelector('.tp-fill input.tp-blank').focus()")
    c.type("sounds")
    check("a filled blank goes into what Brief sends", "Add a sounds page to settings." in (c.js("document.querySelector('#br-task').value") or "") and c.js("!document.querySelector('[data-key=brief-write]').disabled"), c.js("document.querySelector('#br-task').value"))
    check("…and nothing started: no brief was asked for", not any("/api/brief/write" in u for u in c.requests))
    c.shot(str(SHOTS / "picked-1440.png"))
    shared(c, "Brief with a template", ".rv-page.brief")
    c.click("[data-key=tp-clear]")
    check("Clear: the box again, with the words to write over", c.wait("!document.querySelector('#br-task').hidden && document.querySelector('.tp-from').hidden", 3) and "sounds" in (c.js("document.querySelector('#br-task').value") or ""))
    # the quiet line
    c.js("(() => { const b = document.querySelector('#br-task'); b.value = ''; b.dispatchEvent(new Event('input')); b.focus(); })()")
    c.type("Write release notes for the new reader")
    check("the quiet line: what is typed fits a template, after a pause", c.wait("document.querySelector('.tp-quiet')?.innerText.includes('This looks like Release notes')", 4), c.js("document.querySelector('.tp-quiet')?.innerText"))
    check("…it is running text, not announced, and the box kept its place", c.js("getComputedStyle(document.querySelector('.tp-quiet')).display") == "block" and c.js("document.querySelector('.tp-quiet').getAttribute('aria-live')") == "off")
    br.close(c)

    # Delete with Undo
    c = look("#/brief/templates/e5f6a7b8c9", "document.querySelector('.tp-name-in')?.value === 'Explain a page'")
    c.click("[data-key=tp-delete]")
    check("Delete: back to the list, with an Undo", c.wait("location.hash === '#/brief/templates' && document.querySelector('#toast a')?.textContent === 'Undo'", 4))
    check("…it is moved aside, not gone", (CONFIG_TEMPLATES / "removed" / "e5f6a7b8c9.json").exists())
    c.click("#toast a")
    check("Undo brings it back", c.wait("location.hash === '#/brief/templates/e5f6a7b8c9' && document.querySelector('.tp-name-in')?.value === 'Explain a page'", 5))
    br.close(c)
    c = look("#/brief/templates/0000000000", "!!document.querySelector('.tp-fail .empty')")
    check("a template that isn't there: says so, with a way back", "That template isn't here." in (c.js("document.querySelector('.tp-page').innerText") or ""))
    br.close(c)

    # hostile names
    (CONFIG_TEMPLATES / f"{HOSTILE_T['id']}.json").write_text(json.dumps(HOSTILE_T))
    c = look("#/brief/templates", "document.querySelectorAll('.tp-item').length >= 7")
    probs = kit.hostile_ok(c, ".tp-page", ["constructor", '<img src=x onerror="window.__pwned=1">'])
    check("hostile names render as text in the list", not probs, probs)
    br.close(c)
    c = look("#/brief/templates/0a1b2c3d4e", "document.querySelector('.tp-name-in')?.value === 'constructor'")
    check("…and on its page", not c.js("window.__pwned") and c.js("!document.querySelector('.tp-page img')"))
    br.close(c)
    (CONFIG_TEMPLATES / f"{HOSTILE_T['id']}.json").unlink()

    # Home's row, Go to, New session, g t, keys and focus
    c = look("#/", "document.querySelector('.rv-sec')")
    check("Home: one row for the waiting proposal", c.wait("[...document.querySelectorAll('.rv-row, .hm-ask')].some(r => r.innerText.includes('Rate-limit an endpoint'))", 8), c.js("document.querySelector('#view').innerText.slice(0, 400)"))
    offers = kit.palette_offers(c, "Release")
    check("Go to: lists templates", any("Release notes" in o for o in offers or []), offers)
    time.sleep(0.6)
    offers = kit.palette_offers(c, "Templates")
    check("Go to: Templates", any(o.startswith("Templates") for o in offers or []), offers)
    c.js("document.activeElement.blur()")
    c.key("g"); c.key("t")
    check("g t opens Templates", c.wait("location.hash === '#/brief/templates'", 3), c.js("location.hash"))
    br.close(c)
    c = look("#/p/tidepool/new", "!!document.querySelector('.compose-panel, .page.narrow')")
    check("New session: one quiet link, From a template", c.js("document.querySelector('[data-key=tp-from-template]')?.getAttribute('href')") == "#/brief/templates")
    br.close(c)
    c = look("#/brief", "!!document.querySelector('#br-t-tpl')")
    c.js("document.querySelector('#br-t-write').focus()")
    c.key("ArrowLeft")
    check("Brief's tabs: arrow keys reach Templates, with focus", c.wait("location.hash === '#/brief/templates' && document.activeElement?.id === 'br-t-tpl'", 3), [c.js("location.hash"), c.js("document.activeElement?.id")])
    br.close(c)
    c = look("#/brief/templates", READY_LIST)
    reach = kit.keyboard_reach(c, ".tp-page")
    check("Templates: every control reached by Tab, focus visible", not reach["missed"] and not reach["unseen"], reach)
    br.close(c)
    c = look("#/brief/templates", READY_LIST, reduce=True)
    moving = kit.still_motion(c, ".tp-page")
    check("reduced motion: nothing moves", not moving, moving)
    br.close(c)

    # ══ the review's list and the designer's pass (round one): each check here failed before its fix ══
    restart("many")
    SPY = ("window.__t0 = performance.now(); window.__gets = []; window.__posts = []; const __f = window.fetch; window.fetch = (u, o) => { const m = (o && o.method) || 'GET';"
           " if (/api.templates.[a-f0-9]{10}$/.test(String(u))) window.__gets.push([m, Math.round(performance.now() - window.__t0)]);"
           " if (/api.brief.write/.test(String(u))) window.__posts.push(String((o && o.body) || '')); return __f(u, o); };")
    ONE = "document.querySelector('[data-key=tp-name]') && document.querySelector('[data-key=tp-name]').value"

    # M3: typing just before a poll, then leaving the field: never lost, never "Saved." over an old copy.
    tid = "c3d4e5f6a7"
    lost = []
    for n, at in enumerate((5.3, 5.6, 5.8)):
        c = tab()
        c.call("Page.addScriptToEvaluateOnNewDocument", source=SPY)
        br.load(c, f"#/brief/templates/{tid}", ONE)
        api("PUT", f"/api/templates/{tid}", {"use_when": f"Changed elsewhere {n}"})  # the hub's copy moves while the page is open
        c.js("document.querySelector('[data-key=tp-name]').focus()")
        c.js(f"new Promise(ok => setTimeout(ok, Math.max(0, window.__gets[0][1] + {int(at * 1000)} - (performance.now() - window.__t0))))")
        c.js("(() => { const i = document.querySelector('[data-key=tp-name]'); i.setSelectionRange(i.value.length, i.value.length); })()")
        c.type(f" TYPED{n}")
        c.js("document.querySelector('[data-key=tp-name]').blur()")
        time.sleep(3.2)
        shown = c.js("document.querySelector('[data-key=tp-name]').value")
        held = api("GET", f"/api/templates/{tid}")[1]
        if not (shown.endswith(f"TYPED{n}") and held.get("name", "").endswith(f"TYPED{n}")):
            lost.append({"at": at, "shown": shown, "hub": held.get("name"), "note": c.js("document.querySelector('.tp-saved').textContent")})
        br.close(c)
    check("M3: typing in a template just before a poll, then leaving the field, is kept on the page and by the hub", not lost, lost)

    # M3: the request edited after a poll was held: kept after Esc and in Brief after Use it.
    c = look(f"#/brief/templates/{tid}", ONE)
    c.click("[data-key=tp-req]")
    time.sleep(7)
    c.type(" Also run the suite twice.")
    time.sleep(2)
    c.key("Escape")
    time.sleep(0.5)
    after_esc = c.js("document.querySelector('.tp-req').textContent")
    c.click("[data-key=tp-use]")
    c.wait("document.querySelector('.tp-fill input')", 6)
    composed = c.js("document.querySelector('#br-task').value")
    hub_req = api("GET", f"/api/templates/{tid}")[1].get("request", "")
    check("M3: the request typed after a held poll stays after Esc, in the hub and in Brief after Use it",
          after_esc.endswith("Also run the suite twice.") and hub_req.endswith("Also run the suite twice.") and "Also run the suite twice." in (composed or ""), [after_esc, hub_req, composed])
    br.close(c)

    # S8: two tabs on one template never wipe each other's other fields.
    tid2 = "e5f6a7b8c9"
    a, b = tab(), tab()
    br.load(a, f"#/brief/templates/{tid2}", ONE)
    br.load(b, f"#/brief/templates/{tid2}", ONE)
    b.js("(() => { const i = document.querySelector('[data-key=tp-name]'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); })()")
    b.type(" B1")
    time.sleep(1.2)
    a.click("[data-key=tp-req]")
    a.type(" ADDED-IN-TAB-A.")
    time.sleep(1.5)
    time.sleep(7)
    b.type(" B2")
    time.sleep(1.5)
    now = api("GET", f"/api/templates/{tid2}")[1]
    check("S8: a save sends only what changed: tab A's request survives tab B's typing in the name", "ADDED-IN-TAB-A" in now.get("request", "") and now.get("name", "").endswith("B1 B2"), {k: now.get(k) for k in ("name", "request")})
    br.close(a); br.close(b)

    # M4: blanks named like Object.prototype's own are names like any; { } is no blank.
    s_, odd = api("POST", "/api/templates", {"name": "Odd blanks", "request": "Add a {constructor} page for {__proto__} and {toString} with {name}, { } and {hasOwnProperty}.", "project": "tidepool"})
    c = look(f"#/brief?t={odd['id']}", "document.querySelector('.tp-fill input')")
    fields = c.js("[...document.querySelectorAll('.tp-fill input')].map(i => [i.placeholder, i.value])")
    check("M4: each blank is a field, empty, and { } is not a blank", fields == [["constructor", ""], ["__proto__", ""], ["toString", ""], ["name", ""], ["hasOwnProperty", ""]], fields)
    check("M4: nothing of a function's text in what Brief would send", "function" not in (c.js("document.querySelector('#br-task').value") or "") and "{ }" in (c.js("document.querySelector('#br-task').value") or ""), c.js("document.querySelector('#br-task').value"))
    c.js("document.querySelector('.tp-fill input[data-blank=\"__proto__\"]').focus()")
    c.type("billing")
    c.js("(() => { const i = document.querySelector('.tp-fill input[data-blank=\"constructor\"]'); i.focus(); })()")
    c.type("alerts")
    time.sleep(0.3)
    check("M4: typing into {__proto__} and {constructor} fills them", "Add a alerts page for billing and" in (c.js("document.querySelector('#br-task').value") or ""), c.js("document.querySelector('#br-task').value"))
    br.close(c)
    api("DELETE", f"/api/templates/{odd['id']}")

    # Designer 1: an empty blank is never sent: nothing is posted, focus to the first empty blank, one alert.
    for width, mobile in ((1440, False), (390, True), (320, True)):
        c = tab(width, mobile)
        c.call("Page.addScriptToEvaluateOnNewDocument", source=SPY)
        br.load(c, "#/brief?t=a1b2c3d4e5", "document.querySelector('.tp-fill input')")
        time.sleep(0.4)
        if width == 1440:
            c.js("document.querySelector('.tp-fill input').focus()")
            c.type("sounds")
            c.key("Enter", modifiers=4)  # ⌘↵ in a blank
        else:
            c.click("[data-key=brief-write]")
        time.sleep(0.6)
        posted = c.js("window.__posts")
        want = "Fill “what it sets” first, or press Edit as text to take it out." if width == 1440 else "2 blanks are empty: name, what it sets. Fill them first, or press Edit as text."
        check(f"designer 1 at {width}: with a blank empty nothing is posted to /api/brief/write", posted == [], posted)
        check(f"designer 1 at {width}: focus on the first empty blank, marked invalid, and one alert says which", c.js("document.activeElement?.getAttribute('aria-invalid')") == "true"
              and c.js("document.activeElement?.dataset.blank") == ("what it sets" if width == 1440 else "name") and c.js("[...document.querySelectorAll('.tp-fill [role=alert]')].filter(e => !e.hidden).map(e => e.textContent)") == [want],
              [c.js("document.activeElement?.outerHTML?.slice(0, 160)"), c.js("[...document.querySelectorAll('.tp-fill [role=alert]')].map(e => e.textContent)")])
        check(f"designer 1 at {width}: the band says Edit as text", "Fill the blanks, or edit it as text." in (c.js("document.querySelector('.tp-from').innerText") or "") and c.js("document.querySelector('[data-key=tp-clear]').textContent") == "Edit as text")
        c.shot(str(SHOTS / f"empty-blank-{width}.png"))
        if width == 1440:
            before = c.js("document.activeElement.getBoundingClientRect().width")
            c.type("which sounds play, and when they play at night")
            w = c.js("[document.activeElement.getBoundingClientRect().width, document.activeElement.scrollWidth <= document.activeElement.clientWidth + 1]")
            check("designer 2: a blank's field grows with what is typed, and shows it whole", w[0] > before + 100 and w[1], [before, w])
            c.key("Enter", modifiers=4)
            time.sleep(0.8)
            posted = c.js("window.__posts")
            check("designer 1: filled, ⌘↵ in a blank posts the filled words, no placeholder", len(posted) == 1 and "Add a sounds page" in posted[0] and "which sounds play, and when" in posted[0] and "{" not in json.loads(posted[0]).get("task", "{"), posted)
        br.close(c)

    # Designer 3: Esc and Try again keep the person's place.
    restart("found")
    c = look("#/brief/templates", "!!document.querySelector('.tp-sheet [data-key=tp-edit]')")
    c.click("[data-key=tp-edit]")
    c.wait("document.activeElement?.dataset.key === 'tp-edit-name'", 3)
    c.key("Escape")
    check("designer 3: Esc in Edit first does what Cancel does, focus back on Edit first", c.wait("document.activeElement?.dataset.key === 'tp-edit' && !document.querySelector('[data-key=tp-edit-name]')", 3), c.js("document.activeElement?.outerHTML?.slice(0, 120)"))
    br.close(c)
    restart("many")
    c = look("#/brief/templates", "!!document.querySelector('[data-key=tp-filter]')")
    c.click("[data-key=tp-filter]")
    c.type("number 1")
    time.sleep(0.3)
    c.key("Escape")
    time.sleep(0.3)
    check("designer 3: Esc in the filter empties it, every row shows, focus stays in it", c.js("document.querySelector('[data-key=tp-filter]').value") == "" and c.js("document.querySelectorAll('.tp-item').length") == 14 and c.js("document.activeElement?.dataset.key") == "tp-filter",
          [c.js("document.querySelector('[data-key=tp-filter]').value"), c.js("document.querySelectorAll('.tp-item').length"), c.js("document.activeElement?.dataset.key")])
    c.type("number 1")
    c.js("page.update && page.update()")
    (CONFIG_TEMPLATES / "f6a7b8c9d0.json").write_text(json.dumps({**json.loads((CONFIG_TEMPLATES / "f6a7b8c9d0.json").read_text()), "used": 3, "last_used": time.time()}))
    time.sleep(9)  # a poll redraws the list
    c.key("Escape")
    time.sleep(0.3)
    check("designer 3: …also after a poll redrew the list", c.js("document.querySelectorAll('.tp-item').length") == 14 and c.js("document.activeElement?.dataset.key") == "tp-filter", [c.js("document.querySelectorAll('.tp-item').length"), c.js("document.activeElement?.dataset.key")])
    br.close(c)
    restart("failed")
    (LAB.dir / "finder-mode").write_text("slow")
    c = look("#/brief/templates", "!!document.querySelector('[data-key=tp-retry]')")
    c.click("[data-key=tp-retry]")
    time.sleep(0.6)
    check("designer 3: Try again puts the focus on Find patterns", c.js("document.activeElement?.dataset.key") == "tp-find", c.js("document.activeElement?.outerHTML?.slice(0, 120)"))
    br.close(c)
    (LAB.dir / "finder-mode").write_text("ok")

    # Designer 4: at 320 the current tab is in view, and the first tab reads Write.
    restart("found")
    c = look("#/brief/templates", READY_LIST, 320, True)
    time.sleep(0.5)
    inview = c.js("(() => { const r = document.querySelector('.br-tabs').getBoundingClientRect(), t = document.querySelector('#br-t-tpl').getBoundingClientRect(); return t.left >= r.left - 1 && t.right <= r.right + 1; })()")
    check("designer 4: at 320 the strip shows the current tab whole", inview, c.js("[document.querySelector('.br-tabs').getBoundingClientRect().right, document.querySelector('#br-t-tpl').getBoundingClientRect().right]"))
    check("designer 4: under 360 px the first tab reads Write (and is named Write a brief)", c.js("document.querySelector('#br-t-write').textContent") == "Write" and c.js("document.querySelector('#br-t-write').getAttribute('aria-label')") == "Write a brief", c.js("document.querySelector('#br-t-write').outerHTML"))
    c.shot(str(SHOTS / "tabs-320.png"))
    br.close(c)
    c = look("#/brief", "!!document.querySelector('#br-t-write')", 320, True)
    check("designer 4: Brief's own tab row reads Write too under 360 px", c.js("document.querySelector('#br-t-write').textContent") == "Write" and c.js("document.querySelector('#br-t-write').getAttribute('aria-label')") == "Write a brief")
    br.close(c)
    put({"feature_advice": False})  # the full form's quiet row; with Suggested setup on, New session has its own (advise_browser_check.py)
    c = look("#/p/tidepool/new", "!!document.querySelector('.more-agents')")
    check("designer (room): New session's From a template sits in the quiet row after Add one in another project", c.js("(() => { const a = document.querySelector('.more-agents [data-key=tp-from-template]'); return !!a && a.previousElementSibling?.dataset.key === 'add-elsewhere'; })()"))
    br.close(c)
    put({"feature_advice": True})
    c = look("#/p/tidepool/new", "!!document.querySelector('.ns-quiet')")
    check("…and with Suggested setup on, From a template leads its quiet row, before Set it up myself", c.js("(() => { const a = document.querySelector('.ns-quiet [data-key=tp-from-template]'); return !!a && a.nextElementSibling?.dataset.key === 'ns-myself'; })()"))
    br.close(c)

    # settings late: never Brief's write page under the Templates address
    bad = kit.settings_late(br, "#/brief/templates", "document.querySelector('#br-write:not([hidden]) #br-task') ? 'Brief write' : ''", "!!document.querySelector('.tp-page .tp-yours h2')")
    check("settings late: #/brief/templates never draws something else first", not bad, bad)

    # ── 5. the switch off: Brief has two tabs and nothing asks /api/templates ──
    put({"feature_templates": False})
    out = kit.off_trace(br, ["#/", "#/brief", "#/brief/templates", "#/brief?t=a1b2c3d4e5", "#/p/tidepool/new"], [r"/api/templates"], [".tp-page", "#br-t-tpl", ".tp-from", ".tp-item", "[data-key=tp-from-template]"], loads=2)
    check("off: no request to /api/templates on any page", not out["asked"], out["asked"])
    check("off: no trace on Home, Brief, New session or the Templates address", not out["seen"], out["seen"])
    check("off: no error", not out["errors"], out["errors"])
    c = look("#/brief", "document.querySelector('.br-tabs [role=tab]')")
    check("off: Brief has its two tabs", c.js("document.querySelectorAll('.br-tabs [role=tab]').length") == 2)
    went = kit.keys_lead_nowhere(br, c, [["g", "t"]], ["#/brief/templates"])
    check("off: g t leads nowhere", not went, went)
    offers = kit.palette_offers(c, "Templates")
    check("off: Go to offers no templates", not any(o.startswith("Templates") or "Template ·" in o for o in (offers or [])), offers)
    br.close(c)
    s, _ = api("GET", "/api/templates")
    check("off: GET /api/templates is a 404", s == 404, s)
    put({"feature_templates": True})
finally:
    br.stop()
    LAB.stop()
    LAB.clear()
    clear_templates()
    if not started:
        print(LAB.start())

print(f"\n{'ALL PASS' if not failures else f'{failures} FAILED'}  (shots in {SHOTS})")
sys.exit(1 if failures else 0)
