#!/usr/bin/env python3
"""Learning's pages in a browser (hub/ui/learn.js): a dream's proposal at the top of a role's page in every state, Home's
row, the roles list's tag and the Settings nav's count, "How it is doing" with each kind of lesson, the Dreams page's
card and its switch, and the shared checks of tests/browser_kit.py. Runs on a clean lab only (a second instance under a
throwaway HOME with the stand-in claude, made-up data: projects tidepool, atlas-notes, harbor-api), never the network.

    /usr/bin/python3 tests/learn_browser_check.py [--lab <folder>] [--shots <folder>]   the suite; refuses an unclean lab
    /usr/bin/python3 tests/learn_browser_check.py --seed [--lab <folder>]   the gallery; prints the addresses
    /usr/bin/python3 tests/learn_browser_check.py --clear [--lab <folder>]  stop the lab hub and take its state away

The suite starts the lab hub when it isn't running, and at the end stops what it started (Chrome, the hub) and clears
what it wrote. --seed leaves the lab hub running with the gallery. Ports: 8740 (hub), 9371 (Chrome).
"""
import http.client, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit

ARGV = sys.argv[1:]
def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default

LAB = kit.Lab(opt("--lab", "/private/tmp/claude-502/s/508013870554/scratchpad/p3"), int(opt("--port", "8740")), int(opt("--cdp", "9371")), opt("--socket", "agent-hub-orch-p3"))
SHOTS = Path(opt("--shots", str(LAB.dir / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, W if body is not None else H)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


def put(values):
    s, _ = api("PUT", "/api/settings", values)
    time.sleep(0.4)
    return s


# ══ the data ══
EDITABLE = ["id", "name", "mark", "use_when", "draft", "off", "instructions", "steps", "done", "skills", "model", "effort", "tools", "worktree", "limit"]
iso = lambda at: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
CHECK = '{"op":"gate","step":"research","gate":"check","list":["Three products that do it well","What each gets wrong","The pattern chosen, and why"]}'
WATCH = '{"kinds":["review-finding","step-sent-back"],"step":"research","words":["pattern"]}'


def item(n, rid, title, change, why, seen="2/3 sessions", evidence="5e55a001, 5e55a004", row="skipped", watch=WATCH):
    return (f'- [ ] {n}. role:{rid} — change — "{title}"\n      why: {why} · seen: {seen} · evidence: {evidence}\n'
            f"      row: {row}\n      change: {change}\n      watch: {watch}")


def open_proposal(project, name, items):
    store, repo = LAB.home / "agent-memory" / project, LAB.home / "projects" / project
    (store / "dreams").mkdir(exist_ok=True)
    (store / "dreams" / name).write_text(f"# Dream 2026-12-17 — 4 sessions, {len(items) + 1} proposed changes\n## Summary\nA role left a step half done twice.\n"
                                         "## Proposed changes (tick to approve)\n- [ ] 1. project/gotchas.md — add — \"- [2026-12-17] The tide table cache keeps yesterday's rows → clear it on a new day (checked: a test)\"\n"
                                         "      why: seen twice · seen: 2/4 sessions · cost: ~3 · evidence: 5e55a001\n"
                                         "## Roles (how a role works; your yes is given in the hub)\n" + "\n".join(items) + "\n## Trend\nFirst dream.\n")
    got = subprocess.run(["/usr/bin/python3", "-c", f"import sys, time; sys.path.insert(0, 'scripts'); import dream_proposal; dream_proposal.opened(dream_proposal.MEM, {name!r}, time.time())"],
                         cwd=repo, env=LAB.env(), capture_output=True, text=True)
    if got.returncode:
        raise SystemExit(f"The proposal in {project} couldn't be opened: {got.stderr[-400:]}")
    subprocess.run(["git", "add", "-A"], cwd=store, env=LAB.env(), capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"dream: {name}"], cwd=store, env=LAB.env(), capture_output=True)


def wipe_stores():
    """What an earlier seed left in the stores and the roles (both outside the state the lab clears)."""
    for name in kit.PROJECTS:
        store = LAB.home / "agent-memory" / name
        for f in (store / "dreams").glob("*proposal*.md"):
            f.unlink()
        if (store / "dreams").is_dir():  # an empty record: with none at all the kit reads the proposal files to tell which is open
            (store / "dreams" / "proposals.json").write_text(json.dumps({"proposals": [], "left": []}))
        subprocess.run(["git", "add", "-A"], cwd=store, env=LAB.env(), capture_output=True)
        subprocess.run(["git", "commit", "-qm", "lab: cleared"], cwd=store, env=LAB.env(), capture_output=True)
    shutil.rmtree(LAB.dir / "roles", ignore_errors=True)


def role(rid):
    return api("GET", f"/api/roles/{rid}")[1]


def bump(rid, words):
    d = role(rid)
    r = {k: d["role"][k] for k in EDITABLE if k in d["role"]}
    r["use_when"] = words
    s, a = api("PUT", f"/api/roles/{rid}", {"base": d["version"], "role": r, "why": "made-up: a second version for the gallery"})
    if s != 200:
        raise SystemExit(f"{rid} couldn't be changed: {a}")
    return role(rid)["version"]


def make(rid, name, steps, use_when, limit=8000, instructions="Do the job well and say what you checked."):
    s, a = api("POST", "/api/roles", {"role": {"id": rid, "name": name, "use_when": use_when, "instructions": instructions, "limit": limit,
                                               "steps": steps, "done": ["What it made is checked"], "skills": {"always": [], "may": []}}})
    if s != 200:
        raise SystemExit(f"The role {rid} couldn't be made: {a}")


def runs(project, rid, version, start, n, ends=None, back=(), words="No rollback for the empty table"):
    """n runs of a role: each ends as `ends[i]` says (accepted, sent-back, changed), and those in `back` hold a finding."""
    out = []
    for i in range(n):
        at, run = start + i * 3600, f"r{rid[:4]}{int(start) % 100000:05d}{i:02d}"
        base = {"project": project, "session": f"5eed{i:04d}", "role": rid, "version": version, "run": run}
        end = (ends or {}).get(i, "accepted")
        if i in back:
            out.append({**base, "at": iso(at), "kind": "review-finding", "step": "states", "by": "reviewer", "text": words})
        if end == "sent-back":
            out.append({**base, "at": iso(at + 20), "kind": "step-sent-back", "step": "states", "by": "reviewer", "text": "Missing the test that fails first"})
        if end == "changed":
            out.append({**base, "at": iso(at + 30), "kind": "gate-answered", "by": "person", "text": "Use the shorter list, and ask me before the second part", "more": {"choice": "Go on", "gate": "plan"}})
        out.append({**base, "at": iso(at + 60), "kind": "run-finished", "by": "hub"})
    return out


def write_rows(rows):
    folder = LAB.state / "evidence"
    folder.mkdir(parents=True, exist_ok=True)
    by = {}
    for r in rows:
        by.setdefault(r["project"], []).append(r)
    for project, rs in by.items():
        with open(folder / f"{project}.jsonl", "a") as f:
            f.writelines(json.dumps(r) + "\n" for r in rs)


def lesson(lid, rid, name, version, before, at, what, watch, project="tidepool"):
    folder = LAB.state / "learning" / "lessons"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{lid}.json").write_text(json.dumps({"id": lid, "role": rid, "name": name, "version": version, "before": before, "scope": "everywhere", "what": what,
                                                   "from": {"project": project, "proposal": "2026-12-01-proposal.md", "at": int(at), "why": "made-up"}, "watch": watch}))


def seed_all():
    """The gallery: a proposal in one project, a full role's, one for a role changed since, one that no longer fits
    (with hostile words); lessons at 0 runs, 8 clean, 8 with two returns, 12; a role with 6 runs, one with 14; one
    that learned nothing."""
    put({"feature_orchestrator": True, "feature_learning": True, "learning_skip": []})
    api("GET", "/api/roles")  # the first use seeds the starters
    now = time.time()
    make("notes-keeper", "Notes keeper", [{"id": "write", "name": "Write the notes", "do": "Write the notes of the meeting, one line a decision.", "produces": "a notes file", "gate": "go"}],
         "Notes of a meeting need keeping.", limit=1000, instructions="Keep notes short and plain. " * 26)
    two = [{"id": "draft", "name": "Draft it", "do": "Write the first version.", "produces": "a draft", "gate": "go"},
           {"id": "states", "name": "Check every case", "do": "Go through each case the change touches.", "produces": "a list of cases", "gate": "go"}]
    make("copy-editor", "Copy editor", two, "Interface words need a second read.")
    make("illustrator", "Illustrator", two, "A page needs a drawing.")  # it hasn't run and has learned nothing
    make("migrator", "Migrator", two, "A database change needs writing and checking.")
    v = {rid: bump(rid, f"{role(rid)['role']['use_when']} (version two)") for rid in ("copy-editor", "migrator", "reviewer")}
    v["researcher"] = role("researcher")["version"]
    time.sleep(1.1)  # the proposals are written after the roles are as they are: only the Coder changes after them
    open_proposal("tidepool", "2026-12-17-proposal.md", [
        item(2, "designer", "Add a check to the Designer's “Research patterns”", CHECK, "Twice the Designer chose a pattern without saying what else it looked at, and you asked. A list it can't finish without is stronger than the words were."),
        item(3, "coder", "Say done means a test that failed before the change", '{"op":"done-add","text":"A test that failed before the change passes after it"}',
             "Twice a change was called done with no test that showed the trouble first. A proof in Done means is checked at the end of every run.", evidence="5e55c001", row="skipped"),
    ])
    open_proposal("harbor-api", "2026-12-17-proposal.md", [
        item(2, "notes-keeper", "Say done means each decision names who made it", '{"op":"done-add","text":"Each decision names who made it","also":[{"op":"instructions","old":"' + ("Keep notes short and plain. " * 26).strip() + '","new":"Keep notes short and plain."}]}',
             "Twice the notes held a decision with nobody named, and you asked who. The role is full, so the same words said thirty times become one line.", seen="3/5 sessions", evidence="5e55d001"),
    ])
    hostile = kit.HOSTILE
    open_proposal("atlas-notes", "2026-12-17-proposal.md", [
        item(2, "researcher", hostile[4], '{"op":"gate","step":"gone","gate":"wait"}', f"A made-up proposal whose words are {hostile[0]}, {hostile[1]} and {hostile[2]}. Its step is gone, so it can't be said yes to.", evidence="5e55e001", row="unclear"),
    ])
    time.sleep(1.1)
    bump("coder", "A change to code needs making, with its tests (changed after the dream)")  # the role changed since the dream
    rows = [{"project": "tidepool", "at": iso(now - 86400 * 2), "kind": "review-finding", "session": "5e55a001", "role": "designer", "version": 1, "run": "rdes00001", "by": "reviewer", "text": "No other pattern was looked at for the notifications page"},
            {"project": "tidepool", "at": iso(now - 86400 * 9), "kind": "gate-answered", "session": "5e55a004", "role": "designer", "version": 1, "run": "rdes00002", "by": "person", "text": "Which patterns did you compare for the tag picker?", "more": {"choice": "Go on", "gate": "states"}}]
    rows += [{"project": "tidepool", "at": iso(now - 86400 * 3), "kind": "step-sent-back", "session": "5e55c001", "role": "coder", "version": 1, "run": "rcod00001", "step": "test", "by": "reviewer", "text": "No test failed before the change"},
             {"project": "harbor-api", "at": iso(now - 86400 * 4), "kind": "gate-answered", "session": "5e55d001", "role": "notes-keeper", "version": 1, "run": "rnot00001", "by": "person", "text": "Who decided the berth order?", "more": {"choice": "Go on", "gate": "write"}}]
    t0 = now - 30 * 86400
    rows += runs("tidepool", "researcher", v["researcher"], t0, 6)
    rows += runs("harbor-api", "reviewer", v["reviewer"], t0, 14, ends={1: "sent-back", 4: "sent-back", 7: "sent-back", 9: "changed", 12: "changed"})
    rows += runs("atlas-notes", "copy-editor", v["copy-editor"], t0 + 86400, 8)
    rows += runs("harbor-api", "migrator", v["migrator"], t0 + 86400, 8, back=(2, 5))
    write_rows(rows)
    # Three of the runs' sessions are still in the hub, so their rows carry the session's title (made-up, ended).
    meta = LAB.state / "sessions"
    meta.mkdir(parents=True, exist_ok=True)
    for sid, title in (("5eed0000", "Check the berth order tables"), ("5eed0001", "Tidy the ferry timetable import"), ("5eed0002", "Review the harbour fees change")):
        (meta / f"{sid}.json").write_text(json.dumps({"id": sid, "project": "harbor-api", "repo": str(LAB.home / "projects" / "harbor-api"), "title": title, "kind": "claude", "created": int(t0)}))
    lesson("l1797000000000", "researcher", "Researcher", v["researcher"], max(0, v["researcher"] - 1), now - 60, "Name the source of every number", {"kinds": ["review-finding"], "words": ["source"]})
    lesson("l1797000000001", "reviewer", "Reviewer", v["reviewer"], v["reviewer"] - 1, t0 + 2 * 3600 - 10, "Read the tests before the code", {"kinds": ["review-finding"], "words": ["empty state"]}, project="harbor-api")
    lesson("l1797000000002", "copy-editor", "Copy editor", v["copy-editor"], v["copy-editor"] - 1, t0 + 86400 - 10, "Check every case against the list", {"kinds": ["review-finding"], "step": "states"}, project="atlas-notes")
    lesson("l1797000000003", "migrator", "Migrator", v["migrator"], v["migrator"] - 1, t0 + 86400 - 10, "Write the rollback before the change", {"kinds": ["review-finding"], "words": ["rollback"]}, project="harbor-api")


GALLERY = [
    ("Proposal in one project", "#/settings/roles/designer"), ("Role full", "#/settings/roles/notes-keeper"), ("Changed since", "#/settings/roles/coder"),
    ("Can't be applied, hostile words", "#/settings/roles/researcher"),
    ("Lesson at 0, 6 runs", "#/settings/roles/researcher/doing"), ("Lesson 8 clean", "#/settings/roles/copy-editor/doing"),
    ("Lesson 8 two returns", "#/settings/roles/migrator/doing"), ("Lesson 12, 14 runs", "#/settings/roles/reviewer/doing"), ("Nothing learned", "#/settings/roles/illustrator/doing"),
    ("Home", "#/"), ("Roles list", "#/settings/roles"), ("Dreams card", "#/p/tidepool/dreams"),
]
READY = {"#/": "document.querySelector('[data-nav^=\"learn:\"]')", "#/settings/roles": "document.querySelector('.ro-item .tag.warn')",
         "#/p/tidepool/dreams": "document.querySelector('.lp-card')"}
ready_of = lambda hash_: READY.get(hash_) or ("document.querySelector('.lp-doing .lp-sum')" if hash_.endswith("/doing") else "document.querySelector('.lp-sheet') && document.querySelector('.lp-doing .lp-sum')")


def gallery_lines():
    return [f"  {name:32} {LAB.origin}/{hash_}" for name, hash_ in GALLERY]


def fresh_lab():
    LAB.setup()
    LAB.stop()
    LAB.clear()
    wipe_stores()
    LAB.state.mkdir(parents=True, exist_ok=True)
    print(LAB.start())
    api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the pages
    seed_all()


if "--clear" in ARGV:
    LAB.setup()
    print(LAB.stop())
    print(LAB.clear())
    wipe_stores()
    sys.exit(0)

if "--seed" in ARGV:
    fresh_lab()
    print(f"Seeded the learning gallery. The addresses (sign-in header Tailscale-User-Login: {kit.LOGIN}):")
    print("\n".join(gallery_lines()))
    sys.exit(0)


# ══ the suite ══
LAB.setup()
held = LAB.holds()
if held:
    raise SystemExit(f"The lab isn't clean ({', '.join(held[:5])}). Run --clear first: this suite runs only on a clean instance.")
started = not LAB.pid()
SHOTS.mkdir(parents=True, exist_ok=True)
fresh_lab()
br = kit.Browser(LAB.cdp, LAB.origin, kit.LOGIN)
REGION = ".lp-box, .lp-doing, .lp-dreams, .ro-jump"


def tab(width=1440, mobile=False, **kw):
    return br.tab(width, 844 if mobile else 900, mobile=mobile, **kw)


def look(hash_, ready=None, width=1440, mobile=False, **kw):
    c = tab(width, mobile, **kw)
    br.load(c, hash_, ready or ready_of(hash_))
    time.sleep(0.5)
    return c


def shot(c, name):
    c.shot(SHOTS / f"{name}.png")


def shared(c, label, region=REGION, light_too=True):
    errs = kit.page_errors(c)
    check(f"{label}: no error, exception, CSP violation or failed request", not errs, errs)
    check(f"{label}: nothing scrolls sideways", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, innerWidth]"))
    for light in ((False, True) if light_too else (False,)):
        kit.set_theme(c, light)
        miss = kit.contrast(c, region)
        check(f"{label}: text is 4.5:1 or more ({'light' if light else 'dark'})", not miss, miss)
    kit.set_theme(c, False)


def focus_said(c):
    """The focus lands on what was said, and is still there after the page has read the role again and redrawn."""
    said = "document.activeElement && document.activeElement.classList.contains('lp-said')"
    if not c.wait(said, 5):
        return False
    time.sleep(1.5)
    return bool(c.js(said))


def down(c, key, repeat=False):
    """A key pressed and held: keyDown only (autoRepeat for the repeats a held key sends)."""
    c.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=f"Key{key.upper()}", text=key, windowsVirtualKeyCode=ord(key.upper()), autoRepeat=repeat)
    time.sleep(0.15)


def up(c, key):
    c.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=f"Key{key.upper()}", windowsVirtualKeyCode=ord(key.upper()))
    time.sleep(0.15)


def text(c, sel):
    return c.js(f"(document.querySelector({json.dumps(sel)}) || {{}}).innerText || ''") or ""


try:
    # ── every screen at 1440 and 390, the shared checks on each ──
    for name, hash_ in GALLERY:
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        for width, mobile in ((1440, False), (390, True)):
            c = look(hash_, width=width, mobile=mobile)
            shot(c, f"{key}-{width}")
            shared(c, f"{name} at {width}", light_too=True)
            br.close(c)

    # ── the states of the sheet ──
    c = look("#/settings/roles/designer")
    words = text(c, ".lp-sheet")
    check("one project: the kicker, the title, the why, the old and new rows", "Proposal from the dream in tidepool" in words and "Add a check to the Designer" in words and "you asked" in words
          and c.js("document.querySelectorAll('.lp-sheet .dr-diff .dr-row').length") == 2, words[:400])
    check("…the old row is the role as it is now (carry on), the new the check with its list", "check the list — Three products that do it well · What each gets wrong" in text(c, ".lp-sheet .dr-row.add") and "carry on" in text(c, ".lp-sheet .dr-row.del"), [text(c, ".lp-sheet .dr-row.del"), text(c, ".lp-sheet .dr-row.add")])
    check("…the signs are labelled Now and Proposed", c.js("[...document.querySelectorAll('.lp-sheet .dr-sign')].map(s => s.getAttribute('aria-label')).join()") == "Now,Proposed")
    check("…seen in 2 of 3 sessions, so it changes the Designer in tidepool only; the evidence is the hub's", "Seen in 2 of 3 sessions" in words and "in tidepool only" in words and "The Reviewer found: No other pattern was looked at for the notifications page" in words, words[:600])
    check("…where it came from and the size of the role", "From the dream in tidepool" in words and "of 8,000 characters" in words, words[-300:])
    check("…Yes in tidepool (y), No (n), and the quiet Everywhere", text(c, "[data-key=lp-yes]").startswith("Yes, change it in tidepool") and text(c, "[data-key=lp-no]").startswith("No") and text(c, "[data-key=lp-every]") == "Everywhere")
    check("…Everywhere is named for what it does: Yes, change it everywhere", c.js("document.querySelector('[data-key=lp-every]').getAttribute('aria-label')") == "Yes, change it everywhere")
    check("the roles page's own parts are all still there, under the sheet", c.js("!!document.querySelector('.ro-head') && !!document.querySelector('#ro-doing') && !!document.querySelector('[data-key=jump-doing]')"))
    br.close(c)
    c = look("#/settings/roles/notes-keeper")
    words = text(c, ".lp-sheet")
    check("S3: the words a change adds are marked, as the Dreams page marks them", c.js("(document.querySelector('.lp-sheet .dr-row.add ins.dr-word')?.textContent || '').includes('Each decision names who made it')"), words[:300])
    check("the role is full: a second diff for what it also changes, and the size before and after", c.js("document.querySelectorAll('.lp-sheet .dr-diff').length") == 2 and "The role is full, so to make room" in words and "of 1,000 characters; with the change" in words, words[:600])
    br.close(c)
    c = look("#/settings/roles/coder")
    check("changed since the dream: says so, and the old words are as they are now", "The Coder has changed since this was proposed. The old words above are as they are now." in text(c, ".lp-sheet"), text(c, ".lp-sheet")[:500])
    br.close(c)
    c = look("#/settings/roles/researcher")
    check("no longer fits: says why, and Yes can't be pressed (No can)", "isn't in the role any more" in text(c, ".lp-sheet .or-warn") and c.js("document.querySelector('[data-key=lp-yes]').disabled") and not c.js("document.querySelector('[data-key=lp-no]').disabled") and not c.js("!!document.querySelector('[data-key=lp-every]')"),
          text(c, ".lp-sheet")[:500])
    probs = kit.hostile_ok(c, ".lp-box", [kit.HOSTILE[4], kit.HOSTILE[0], kit.HOSTILE[1], kit.HOSTILE[2]])
    check("hostile words in a proposal render as text, and nothing made from them runs", not probs, probs)
    br.close(c)

    # ── Home, the roles list, the Settings nav, the Dreams page ──
    c = look("#/")
    rows = c.js("[...document.querySelectorAll('[data-nav^=\"learn:\"]')].map(r => r.innerText.replace(/\\s+/g, ' '))") or []
    check("Home: one Role proposal row for each that waits (4)", len(rows) == 4 and all("Role proposal" in r for r in rows), rows)
    probs = kit.hostile_ok(c, "#view", [kit.HOSTILE[4]])
    check("…a hostile title on Home is text", not probs, probs)
    c.js("document.querySelector('[data-nav^=\"learn:tidepool:\"]').click()")
    check("…a row opens the role's page, with the proposal at the top", c.wait("location.hash.startsWith('#/settings/roles/') && !!document.querySelector('.lp-sheet')", 6), c.js("location.hash"))
    br.close(c)
    c = look("#/settings/roles")
    tags = c.js("[...document.querySelectorAll('.ro-item')].filter(r => r.querySelector('.tag.warn')?.textContent === '1 proposal').map(r => r.dataset.key)") or []
    check("the roles list: “1 proposal” on each role one waits for", sorted(tags) == ["role-coder", "role-designer", "role-notes-keeper", "role-researcher"], tags)
    check("the Settings nav: Roles carries the count", text(c, "[data-key='tab:roles'] .set-badge") == "4" and c.js("document.querySelector(\"[data-key='tab:roles'] .set-badge\").getAttribute('aria-label')") == ", 4 proposals", text(c, "[data-key='tab:roles']"))
    br.close(c)
    c = look("#/p/tidepool/dreams")
    cards = c.js("[...document.querySelectorAll('.lp-card')].map(x => x.innerText.replace(/\\s+/g, ' '))") or []
    check("the Dreams page: a role item is one card, with a link to its role's page", len(cards) == 2 and all("Role proposal" in x for x in cards) and c.js("document.querySelector('[data-key^=lp-open-]').getAttribute('href')").startswith("#/settings/roles/"), cards)
    check("…and isn't one of the changes you tick there", "role:" not in (text(c, ".dr-main") or ""), text(c, ".dr-main")[:300])
    check("…the switch says roles learn from this project", c.js("document.querySelector('[data-key=learn-skip]').getAttribute('aria-pressed')") == "true")
    c.click("[data-key=learn-skip]")
    check("…pressed, the project is kept out: in the setting, and its proposals leave Home's count", kit.waited(lambda: api("GET", "/api/settings")[1].get("values", {}).get("learning_skip") == ["tidepool"], 5)
          and kit.waited(lambda: api("GET", "/api/learn")[1].get("waiting") == 2, 5), api("GET", "/api/settings")[1].get("values", {}).get("learning_skip"))
    check("…and the switch says so", c.wait("document.querySelector('[data-key=learn-skip]')?.getAttribute('aria-pressed') === 'false'", 5))
    check("…the focus stays on the switch", c.wait("document.activeElement?.dataset?.key === 'learn-skip'", 3), c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 100)"))
    shot(c, "dreams-kept-out-1440")
    c.click("[data-key=learn-skip]")
    check("…pressed again, it is back in", kit.waited(lambda: api("GET", "/api/learn")[1].get("waiting") == 4, 5))
    check("…and the focus is still on the switch", c.wait("document.querySelector('[data-key=learn-skip]')?.getAttribute('aria-pressed') === 'true' && document.activeElement?.dataset?.key === 'learn-skip'", 5),
          c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 100)"))
    br.close(c)

    # ── a poll never eats a press: the Yes of a full role, pressed while the page polls ──
    c = look("#/settings/roles/notes-keeper")
    got = kit.press_survives(c, "[data-key=lp-yes]", "hubKit.forget('lp-sheet:notes-keeper'); hubLearn.refresh('notes-keeper'); hubRoles.redraw()", "!!document.querySelector('.lp-said')", wait=0.8)
    check("a poll while Yes is held down: the press still lands", got is None, got)
    check("…the full role's change and what it also changes are in harbor-api's own version", kit.waited(lambda: (role("notes-keeper").get("projects") or {}).get("harbor-api") is not None, 5), role("notes-keeper").get("projects"))
    br.close(c)

    # ── keys: y on one role, Undo, n on another; focus lands on what was said ──
    c = look("#/settings/roles/designer")
    check("y and n are in the key hints while a proposal waits", "yes" in (text(c, "#status") or "") and c.js("[...document.querySelectorAll('#status kbd')].some(k => k.textContent === 'y')"), text(c, "#status"))
    c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    time.sleep(1.1)
    c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    down(c, "y")
    for _ in range(4):
        down(c, "y", repeat=True)
    check("y: said yes, in tidepool, with Undo", c.wait("(document.querySelector('.lp-said')?.innerText || '').includes('In tidepool the Designer has the change now')", 6) and c.js("!!document.querySelector('[data-key=lp-undo]')"), text(c, ".lp-box"))
    check("M3: holding y said yes once, to this proposal only", api("GET", "/api/learn")[1].get("waiting") == 2, api("GET", "/api/learn")[1].get("waiting"))
    check("the one-project Yes line has no version number in it", text(c, ".lp-said").startswith("In tidepool the Designer has the change now. New sessions there use it; running ones keep theirs."), text(c, ".lp-said"))
    check("…the focus is on what was said, and stays there once the role is read again", focus_said(c), c.js("document.activeElement && document.activeElement.className"))
    check("…written as tidepool's own version, source dream", (role("designer").get("projects") or {}).get("tidepool") is not None)
    shot(c, "after-yes-1440")
    check("…Home's count is one less", kit.waited(lambda: api("GET", "/api/learn")[1].get("waiting") == 2, 5), api("GET", "/api/learn")[1].get("waiting"))
    c.click("[data-key=lp-undo]")  # y is still held down
    check("Undo: one line says Taken back. The Designer is as it was., and Undo is gone", c.wait("(document.querySelector('.lp-said[role=status]')?.innerText || '').trim() === 'Taken back. The Designer is as it was.' && !document.querySelector('[data-key=lp-undo]')", 6), text(c, ".lp-box"))
    check("…tidepool's own version is gone", kit.waited(lambda: not (role("designer").get("projects") or {}).get("tidepool"), 5), role("designer").get("projects"))
    check("…the proposal is back, with the focus on its Yes", c.wait("document.activeElement?.dataset?.key === 'lp-yes' && !!document.querySelector('.lp-sheet')", 8), c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 120)"))
    check("…and the count goes up again", kit.waited(lambda: api("GET", "/api/learn")[1].get("waiting") == 3, 5), api("GET", "/api/learn")[1].get("waiting"))
    time.sleep(1.2)
    down(c, "y")
    check("M3: after an answer, no key answers until the key has come up (the proposal on screen over a second)", not c.wait("!!document.querySelector('[data-key=lp-undo]')", 1.5) and api("GET", "/api/learn")[1].get("waiting") == 3, text(c, ".lp-box")[:200])
    up(c, "y")
    down(c, "y")
    check("M3: …once it has come up, y answers", c.wait("!!document.querySelector('[data-key=lp-undo]')", 5) and api("GET", "/api/learn")[1].get("waiting") == 2, api("GET", "/api/learn")[1].get("waiting"))
    up(c, "y")
    c.click("[data-key=lp-undo]")
    c.wait("document.activeElement?.dataset?.key === 'lp-yes'", 8)
    down(c, "y")
    check("M3: a proposal on screen less than a second: y (released before) answers nothing", not c.wait("!!document.querySelector('[data-key=lp-undo]')", 0.6) and api("GET", "/api/learn")[1].get("waiting") == 3, api("GET", "/api/learn")[1].get("waiting"))
    up(c, "y")
    br.close(c)
    c = look("#/p/tidepool/dreams")
    card = c.js("[...document.querySelectorAll('.lp-card')].map(x => x.innerText.replace(/\\s+/g, ' ')).find(t => t.includes('Designer')) || ''")
    check("…the Dreams card is as before: answered on the role's page, Open the Designer", "A change to a role is answered on the role's page." in card and "Open the Designer" in card and "You said" not in card, card)
    br.close(c)
    c = look("#/settings/roles/designer/doing", "document.querySelector('.lp-doing .lp-sum')")
    check("…and nothing is listed under What it learned", c.js("document.querySelectorAll('.lp-lesson').length") == 0 and "Nothing yet" in text(c, ".lp-doing"), text(c, ".lp-doing")[-300:])
    br.close(c)

    # ── M2: a key answers only what you can see ──
    c = look("#/settings/roles/designer/history", "document.querySelector('.lp-sheet')")
    time.sleep(1.1)
    c.js("window.scrollTo(0, document.body.scrollHeight); document.querySelectorAll('*').forEach(e => { if (e.scrollHeight > e.clientHeight + 10) e.scrollTop = e.scrollHeight; }); document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    time.sleep(0.3)
    out = c.js("(() => { const r = document.querySelector('[data-key=lp-yes]').getBoundingClientRect(); return r.bottom < 0 || r.top > innerHeight; })()")
    c.key("y")
    check("M2: y with the sheet out of view answers nothing", out and api("GET", "/api/learn")[1].get("waiting") == 3 and not c.js("!!document.querySelector('.lp-said')"), (out, api("GET", "/api/learn")[1].get("waiting")))
    check("M2: …it brings the sheet into view, with the focus on its Yes", c.wait("document.activeElement?.dataset?.key === 'lp-yes' && (() => { const r = document.activeElement.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()", 3),
          c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 100)"))
    # A field of its own, so the y typed into it changes nothing of the role's (a role's own fields keep a draft).
    c.js("(() => { document.querySelector('[data-key=lp-yes]').scrollIntoView({ block: 'center' }); const f = document.createElement('input'); f.id = 'lp-test-field'; f.setAttribute('aria-label', 'test'); document.querySelector('.lp-box').after(f); f.focus(); })()")
    time.sleep(1.1)
    c.key("y")
    check("M2: y while a field has the focus answers nothing", api("GET", "/api/learn")[1].get("waiting") == 3 and c.js("document.getElementById('lp-test-field')?.value") == "y")
    c.js("document.getElementById('lp-test-field')?.remove()")
    br.close(c)
    c = look("#/settings/roles/coder", width=390, mobile=True)
    time.sleep(1.1)
    c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    if not c.js("(() => { const r = document.querySelector('[data-key=lp-yes]').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"):
        c.key("n")  # below the fold on a phone: this one only brings the sheet into view
        check("M2: on a phone, n with Yes below the fold answers nothing, and brings it into view", not c.js("!!document.querySelector('.lp-said')") and c.wait("document.activeElement?.dataset?.key === 'lp-yes'", 3))
        time.sleep(1.1)
    c.key("n")
    check("n: said no, and the role stays as it was", c.wait("(document.querySelector('.lp-said')?.innerText || '').includes('stays as it was')", 6), text(c, ".lp-box"))
    check("…the focus is on what was said, and stays there once the role is read again", focus_said(c), c.js("document.activeElement && document.activeElement.className"))
    shot(c, "after-no-390")
    shared(c, "after no at 390")
    br.close(c)
    c = look("#/settings/roles/designer", "document.querySelector('.lp-doing .lp-sum')")
    check("a new visit: no Undo any more (it is in History); the proposal taken back waits again", not c.js("!!document.querySelector('[data-key=lp-undo]')") and c.js("!!document.querySelector('.lp-sheet')"), text(c, ".lp-box"))
    br.close(c)

    # ── How it is doing, and Did it help ──
    c = look("#/settings/roles/researcher/doing")
    check("6 runs: too few for a percentage, each one shown", text(c, ".lp-sum") == "6 runs so far. That is too few for a percentage, so here is each one." and c.js("document.querySelectorAll('.lp-case').length") == 6, text(c, ".lp-doing")[:300])
    check("…a lesson at 0 runs: Too early to say, no run has used its version", "Too early to say" in text(c, ".lp-help") and "No run has used version" in text(c, ".lp-help"), text(c, ".lp-lesson"))
    check("…the page scrolled to How it is doing (its heading in the top third)", c.js("(() => { const t = document.querySelector('#ro-doing').getBoundingClientRect().top; return t >= 0 && t < innerHeight / 3; })()"), c.js("document.querySelector('#ro-doing').getBoundingClientRect().top"))
    br.close(c)
    c = look("#/settings/roles/reviewer/doing")
    check("14 runs: counts in words, no percentage, 10 shown then Older", text(c, ".lp-sum") == "14 runs. 9 were accepted the first time, 3 were sent back, 2 you changed." and c.js("document.querySelectorAll('.lp-case').length") == 10 and "%" not in text(c, ".lp-doing"), text(c, ".lp-sum"))
    check("…the three kinds of square differ in shape: filled, hollow, turned", c.js("['accepted', 'sent-back', 'changed'].every(k => !!document.querySelector('.lp-case .lp-sq.' + k))") and c.js("getComputedStyle(document.querySelector('.lp-sq.changed')).transform !== 'none' && getComputedStyle(document.querySelector('.lp-sq.sent-back')).backgroundColor !== getComputedStyle(document.querySelector('.lp-sq.accepted')).backgroundColor"))
    c.click("[data-key=lp-older]")
    check("…Older shows the rest", c.wait("document.querySelectorAll('.lp-case').length === 14", 3))
    titles = c.js("[...document.querySelectorAll('.lp-case-t b')].map(b => b.textContent)") or []
    check("a run whose session the hub still has is named by its title; the others read A run on <date>", "Check the berth order tables" in titles and any(t.startswith("A run on ") for t in titles), titles[:6])
    check("…a lesson with 12 runs since: It hasn't come back in 12 runs, 12 squares", "It hasn't come back in 12 runs" in text(c, ".lp-help") and c.js("document.querySelectorAll('.lp-runs .lp-sq').length") == 12, text(c, ".lp-lesson"))
    check("…the squares are one image with the count in words", c.js("document.querySelector('.lp-runs').getAttribute('role')") == "img" and c.js("document.querySelector('.lp-runs').getAttribute('aria-label')") == "12 runs since, none came back")
    br.close(c)
    c = look("#/settings/roles/migrator/doing")
    check("8 runs, two came back: said in the trouble colour, the two as diamonds, and what happens next", "It came back twice in 8 runs" in text(c, ".lp-help b.trouble") and c.js("document.querySelectorAll('.lp-runs .lp-sq.back').length") == 2 and "The next dream looks at this again" in text(c, ".lp-help"), text(c, ".lp-lesson"))
    check("…no stray “null” or “undefined” among the words", not re.search(r"\b(null|undefined)\b", text(c, ".lp-doing")), text(c, ".lp-doing")[:400])
    br.close(c)
    c = look("#/settings/roles/copy-editor/doing")
    check("8 runs, none came back: few, as cases, with Go back to the version before", "It hasn't come back in 8 runs" in text(c, ".lp-help") and "8 runs is few" in text(c, ".lp-help") and text(c, "[data-key^=lp-back-]").startswith("Go back to version"), text(c, ".lp-lesson"))
    before = role("copy-editor")["version"]
    c.click("[data-key^=lp-back-]")
    check("…Go back: a new version as it was before, and the lesson says it was taken back", c.wait("(document.querySelector('.lp-lesson')?.innerText || '').includes('You took it back on')", 8) and role("copy-editor")["version"] == before + 1, [text(c, ".lp-lesson"), role("copy-editor")["version"]])
    check("…the focus is on that line", c.wait("(document.activeElement?.dataset?.key || '').startsWith('lp-took-')", 5), c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 120)"))
    check("…and a lesson taken back shows only that: no Did it help?", "Did it help?" not in text(c, ".lp-lesson") and not c.js("!!document.querySelector('.lp-lesson .lp-help')"), text(c, ".lp-lesson"))
    br.close(c)
    c = look("#/settings/roles/illustrator/doing")
    check("a role that hasn't run and learned nothing: says both", text(c, ".lp-sum") == "It hasn't run yet." and "Nothing yet. When a dream sees the same trouble more than once" in text(c, ".lp-none"), text(c, ".lp-doing"))
    br.close(c)

    # ── the count of what needs you (the inbox bell, or beside Home with the inbox off) is right from the first draw, on every page ──
    c = look("#/")
    c.wait("document.querySelectorAll('[data-nav^=\"learn:\"]').length > 0", 8)
    time.sleep(1)
    full = c.js("document.querySelector('.inbox-bell .inbox-n, .nav[data-key=home] .count')?.textContent || ''")
    br.close(c)
    started_at = time.time()
    c = look("#/settings/appearance")
    on_time = c.wait(f"(document.querySelector('.inbox-bell .inbox-n, .nav[data-key=home] .count')?.textContent || '') === {json.dumps(full)}", 4)
    check("the count of what needs you is whole within a few seconds on a page that isn't Home", bool(full) and on_time, (full, c.js("document.querySelector('.inbox-bell .inbox-n, .nav[data-key=home] .count')?.textContent"), round(time.time() - started_at, 1)))
    br.close(c)

    # ── S9: a change that takes a check away ──
    harbor = LAB.home / "agent-memory" / "harbor-api" / "dreams" / "2026-12-17-proposal.md"
    body = harbor.read_text()
    weak = item(9, "researcher", "Stop waiting when the question is unclear", '{"op":"gate","step":"question","gate":"check","list":["The question is written down"]}', "Twice the question was clear and the wait cost a day.")
    harbor.write_text(body.replace("\n## Trend", "\n" + weak + "\n## Trend", 1) if "\n## Trend" in body else body.rstrip("\n") + "\n" + weak + "\n")
    hubs = [x for x in api("GET", "/api/learn/role/researcher")[1].get("proposals", []) if x.get("title") == "Stop waiting when the question is unclear"]
    check("S9: the hub reads a change that takes a wait away as weaker", hubs and "would no longer wait" in hubs[0].get("weaker", ""), hubs)
    c = look("#/settings/roles/researcher")
    if c.js("!!document.querySelector('[data-key=lp-weaker]')") is False and hubs:
        # the stale proposal from atlas-notes comes first: No on it, so this one is shown
        c.click("[data-key=lp-no]")
        c.wait("!!document.querySelector('[data-key=lp-weaker]')", 8)
    check("S9: one plain warning line above the diff: This takes away a check", c.wait("(document.querySelector('[data-key=lp-weaker]')?.innerText || '').startsWith('This takes away a check:')", 6)
          and c.js("document.querySelector('[data-key=lp-weaker]').compareDocumentPosition(document.querySelector('.lp-sheet .dr-diff')) & 4"), text(c, ".lp-sheet")[:300])
    check("S9: …No leads, Yes doesn't stand out", c.js("document.querySelector('[data-key=lp-no]').classList.contains('primary') && !document.querySelector('[data-key=lp-yes]').classList.contains('primary')"))
    shot(c, "takes-a-check-away-1440")
    br.close(c)

    # ── 44 px targets and no sideways scroll at 390 and 320, in both themes ──
    for hash_, regions in (("#/settings/roles/researcher", REGION), ("#/settings/roles/migrator/doing", REGION), ("#/p/tidepool/dreams", ".lp-dreams, .lp-skip"), ("#/settings/roles/notes-keeper", REGION)):
        bad = kit.widths_ok(br, hash_, ready_of(hash_), regions)
        check(f"{hash_} at 390 and 320: nothing sideways, every target 44 px", not bad, bad)

    # ── keyboard: every control reached by Tab, focus shows ──
    for hash_, region in (("#/settings/roles/researcher", ".lp-box"), ("#/settings/roles/reviewer/doing", ".lp-doing")):
        c = look(hash_)
        got = kit.keyboard_reach(c, region, most=200)
        check(f"{hash_}: every control in {region} reached by Tab, focus shows", not got["missed"] and not got["unseen"], got)
        br.close(c)

    # ── reduced motion: the end state, nothing moving ──
    c = tab(reduce=True)
    br.load(c, "#/settings/roles/researcher", ready_of("#/settings/roles/researcher"))
    moving = kit.still_motion(c, ".lp-box, .lp-doing")
    check("reduced motion: nothing in the sheet or the counts is moving", not moving, moving)
    br.close(c)
    c = look("#/settings/roles/researcher")
    dur = c.js("getComputedStyle(document.querySelector('.lp-sheet')).animationDuration")
    check("motion: the sheet comes in within 120 to 200 ms", dur in ("0.16s", "160ms"), dur)
    br.close(c)

    # ── the settings answer late: no error drawn, the sheet comes ──
    bad = kit.settings_late(br, "#/settings/roles/researcher", "document.querySelector('.lp-box .or-warn[role=alert]') ? 'an error' : ''", "!!document.querySelector('.lp-sheet')")
    check("settings late: the role's page draws the proposal once they answer, and no error first", not bad, bad)

    # ── the switch off: no request, no trace ──
    put({"feature_learning": False})
    out = kit.off_trace(br, ["#/", "#/settings/roles", "#/settings/roles/researcher", "#/settings/roles/reviewer/doing", "#/p/tidepool/dreams"], [r"/api/learn"],
                        [".lp-sheet", ".lp-doing", ".lp-card", "[data-key=learn-skip]", "[data-key=jump-doing]", "[data-nav^='learn:']", ".ro-item .tag.warn"], words=["Role proposal", "1 proposal", "How it is doing"], loads=2)
    check("off: no request to /api/learn on any page", not out["asked"], out["asked"])
    check("off: no trace on Home, the roles, a role's page or the Dreams page", not out["seen"], out["seen"])
    check("off: no error", not out["errors"], out["errors"])
    check("off: the server answers 404", api("GET", "/api/learn")[0] == 404)
    put({"feature_learning": True})
finally:
    br.stop()
    LAB.stop()
    LAB.clear()
    wipe_stores()
    if not started:
        print(LAB.start())

print(f"\n{'ALL PASS' if not failures else f'{failures} FAILED'}  (shots in {SHOTS})")
sys.exit(1 if failures else 0)
