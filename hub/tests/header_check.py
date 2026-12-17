"""The session header and the titles sessions give themselves. Needs a second instance (the six HUB_* variables).

The titles are checked through the real hook and the real script, with no Claude; the header in headless Chrome, over
faked session states."""
import json, os, re, shutil, subprocess, sys, tempfile, textwrap, time, http.client
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
STATE = Path(os.environ["HUB_STATE"])
src = (HERE / "nav_check.py").read_text()
exec(re.search(r"^class CDP:.*?(?=^sweep\(\))", (HERE / "newproject_check.py").read_text(), re.S | re.M)[0])
exec(textwrap.dedent(re.search(r"    def fake\(self.*?(?=\n    def item)", src, re.S)[0]))
import urllib.request, base64, socket, struct
CFG = json.loads(Path(os.environ["HUB_CONFIG"]).read_text())
PORT, WEB = int(os.environ.get("HUB_CDP_PORT", 9471)), int(os.environ["HUB_PORT"])
failed = []


def check(name, ok, got=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got: {got}"), flush=True)
    if not ok:
        failed.append(name)


def api(method, path, body=None):
    k = http.client.HTTPConnection("127.0.0.1", WEB, timeout=60)
    k.request(method, path, json.dumps(body) if body is not None else None, {"Host": f"127.0.0.1:{WEB}", "Tailscale-User-Login": CFG["login"], "Origin": CFG["origin"], "Content-Type": "application/json"})
    r = k.getresponse()
    return r.status, json.loads(r.read() or b"{}")


def row(sid):
    for _ in range(40):
        found = next((s for s in api("GET", "/api/state")[1]["sessions"] if s["id"] == sid), None)
        if found:
            return found
        time.sleep(0.25)


def settled(sid, test):
    for _ in range(40):
        if test(row(sid)):
            break
        time.sleep(0.25)
    return row(sid)


def hook(sid, prompt="Do it", **more):
    said = subprocess.run(["/usr/bin/python3", str(HUB / "hub_event.py")], input=json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": prompt, **more}), text=True,
                          capture_output=True, env={**os.environ, "HUB_SESSION": sid, "HUB_STATE": str(STATE)})
    assert said.returncode == 0, said.stderr
    return json.loads(said.stdout)["hookSpecificOutput"] if said.stdout.strip() else {}


def titled(sid, *words):
    return subprocess.run(["/usr/bin/python3", str(HUB / "hub_title.py"), *words], text=True, capture_output=True, env={**os.environ, "HUB_SESSION": sid, "HUB_STATE": str(STATE)})


def meta(sid, **changes):
    path = STATE / "sessions" / f"{sid}.json"
    data = json.loads(path.read_text())
    if changes:
        data.update(changes)
        path.write_text(json.dumps(data))
    return data


project = "header-check"
ids, chrome = [], None
try:
    api("POST", "/api/projects", {"name": project})
    for _ in range(4):
        ids.append(api("POST", "/api/sessions", {"project": project, "tasks": [], "isolate": False, "kind": "shell"})[1]["ids"][0])
    A, B, C, D = ids

    # ── Titles ──
    check("a terminal is never asked for a title", hook(A) == {}, hook(A))
    meta(A, kind="claude", named=False, task="please look at the limits", title=f"{project} · please look at the limits")
    said = hook(A)
    check("a new session is asked to title itself", "hub_title.py" in said.get("additionalContext", "") and "48 characters" in said["additionalContext"], said)
    check("a slash command isn't", hook(A, "/clear") == {}, hook(A, "/clear"))
    run = titled(A, "Rate limit returns 429")
    check("the script takes a title", run.returncode == 0, run.stdout)
    got = settled(A, lambda s: s.get("short"))
    check("the hub shows it, with the project kept apart", got["short"] == "Rate limit returns 429" and got["title"] == f"{project} · Rate limit returns 429", got["title"])
    check("a long title is refused, and says how long", titled(A, "x" * 60).returncode == 1 and "60" in titled(A, "x" * 60).stdout)
    check("so is an empty one", titled(A, "").returncode == 1)
    check("control characters are dropped", titled(A, "Two\nlines\x1b[31m").returncode == 0)
    settled(A, lambda s: s["short"].startswith("Two"))
    check("the title is updated", "\x1b" not in row(A)["short"] and row(A)["short"].startswith("Two lines"), row(A)["short"])
    said = hook(A)
    check("once titled, it's only asked when the scope changes", "Only if this message changes" in said.get("additionalContext", ""), said)
    meta(A, claudeTitle="old name")
    check("Claude's own name follows with the next message", hook(A, session_title="old name").get("sessionTitle") == row(A)["title"], hook(A, session_title="old name"))
    check("a name typed in Claude since isn't overwritten", "sessionTitle" not in hook(A, session_title="typed in Claude"))
    status, _ = api("POST", f"/api/sessions/{A}/rename", {"title": "My own name"})
    check("a rename is yours", status == 200 and row(A)["named"] is True and row(A)["short"] == "", row(A))
    check("and nothing is asked for any more", "additionalContext" not in hook(A))
    titled(A, "Not this")
    time.sleep(3)
    check("a title the session leaves anyway is ignored", "My own name" in row(A)["title"], row(A)["title"])
    check("you can let it follow the work again", api("POST", f"/api/sessions/{A}/keep-title", {"on": True})[0] == 200 and "additionalContext" in hook(A))
    check("keep-title wants a yes or no", api("POST", f"/api/sessions/{A}/keep-title", {"on": "yes"})[0] >= 400)
    api("PUT", "/api/settings", {"feature_auto_title": False})
    for _ in range(24):
        if (STATE / "auto-title-off").exists():
            break
        api("GET", "/api/state"); time.sleep(0.25)
    check("turned off in Settings, nothing is asked", "additionalContext" not in hook(A), hook(A))
    api("PUT", "/api/settings", {"feature_auto_title": True})
    rule = json.loads((STATE / "claude-hooks.json").read_text())["permissions"]["allow"]
    check("only the title script is allowed without asking", len(rule) == 1 and "hub_title.py" in rule[0], rule)

    # ── The header ──
    for sid in ids:
        meta(sid, kind="claude")  # so the page builds a Claude pane from the start
    now = time.time()
    base = {"kind": "claude", "alive": True, "mode": "auto", "model": "opus", "created": now - 900, "named": False}
    ST = {A: {**base, "short": "Update banner when behind", "state": "working", "orb": "using", "activity": {"tool": "Edit", "target": "hub/hub_update.py", "since": now - 9}, "turn": {"since": now - 60}},
          B: {**base, "short": "Rate limit returns 429", "state": "needs", "orb": "waiting", "asking": "Which limit?"},
          C: {**base, "short": "Checkout form restyle", "state": "finished", "said": "All 14 fields done.", "changes": {"files": 9, "added": 2, "removed": 1}},
          D: {**base, "short": "Stall map flicker", "state": "working", "orb": "reasoning", "turn": {"since": now - 5}}}
    ask = {"kind": "question", "question": "Which limit?", "multi": False, "steps": [], "options": [{"n": 1, "label": "100 a minute"}, {"n": 2, "label": "60 a minute"}, {"n": 3, "label": "Type something", "text": "type"}]}
    profile = tempfile.mkdtemp(prefix="hub-chrome.")
    chrome = subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page"); break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    for m in ("Page", "Runtime", "Network"):
        c.call(m + ".enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})

    def size(width, height, touch=False):
        c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=touch)
        c.call("Emulation.setTouchEmulationEnabled", enabled=touch)
        c.call("Page.navigate", url=CFG["origin"] + "/#/"); time.sleep(2)
        fake(c, ST)
        c.js("""(() => { const f = window.fetch; window.sent = []; window.fetch = async (u, o) => { const url = String(u.url || u);
          if (url.includes('%s/peek')) return new Response(JSON.stringify({ live: true, text: '', dialog: %s }), { headers: { 'Content-Type': 'application/json' } });
          if (url.includes('/answer')) { window.sent.push(o.body); return new Response('{"ok":true}', { headers: { 'Content-Type': 'application/json' } }); }
          return f(u, o); }; })()""" % (B, json.dumps(ask)))

    def go(where):
        c.js(f"location.hash = '#/s/{where}'"); time.sleep(2.5)

    head = lambda sid, what: c.js(f"""(() => {{ const p = document.querySelector('.pane[data-sid="{sid}"]'); {what} }})()""")
    seen = "const seen = (q) => [...p.querySelectorAll(q)].filter((e) => e.offsetParent && e.getBoundingClientRect().width > 4);"
    size(1440, 900)
    go(A)
    check("the title is the short one, with no project in it", head(A, "return p.querySelector('.name').textContent") == "Update banner when behind")
    check("the project is one pill beside it", head(A, seen + f"return seen('.proj-pill').map((e) => e.textContent).join()") == project, head(A, seen + "return seen('.proj-pill').length"))
    check("working says what it does, to which file", "Editing" in head(A, "return p.querySelector('.pane-strip').textContent") and "hub_update.py" in head(A, "return p.querySelector('.strip-target').textContent"))
    check("the title shows once above the session", c.js("[...document.querySelectorAll('#top h1, .pane-top .name')].filter((e) => e.offsetParent && e.getBoundingClientRect().width > 4).length") == 1)
    head(A, "p.querySelector('[data-key=more]').click()"); time.sleep(0.3)
    menu = c.js("[...document.querySelectorAll('.popup.menu button')].map((b) => b.textContent).join('|')")
    check("mode, model and rename are in the menu", all(w in menu for w in ("Mode: Auto", "Model: Opus", "Rename", "Close session")), menu)
    c.js("document.body.click()")
    go(B)
    over = head(B, "const o = p.querySelector('.ask-over:not([hidden])'); return o ? o.innerText : ''")
    check("a question comes with its answers", "Which limit?" in over and "100 a minute" in over and "60 a minute" in over and "More" in over, over)
    check("and is said once", head(B, seen + "return seen('.strip-target').length") == 0)
    head(B, "[...p.querySelectorAll('.ask-opts .btn')].find((b) => b.textContent === '60 a minute').click()"); time.sleep(0.5)
    check("an answer sends that choice", [json.loads(x) for x in c.js("window.sent") or []] == [{"choice": 2}], c.js("window.sent"))
    head(B, "p.querySelector('[aria-label=\"Hide the question\"]').click()"); time.sleep(2.5)
    check("hidden, it stays hidden, and the head still says it", head(B, "return !p.querySelector('.ask-over')") and "Which limit?" in head(B, "return p.querySelector('.strip-target').textContent"))
    go(C)
    strip = head(C, "return p.querySelector('.pane-strip').innerText")
    check("finished says the result, and offers the changes", "All 14 fields done." in strip and "Review 9 files" in strip, strip)

    go(",".join(ids))
    shape = c.js("""[...document.querySelectorAll('.pane')].map((p) => { const seen = (q) => [...p.querySelectorAll(q)].filter((e) => e.offsetParent && e.getBoundingClientRect().width > 4), n = p.querySelector('.name'), r = p.getBoundingClientRect();
      return { on: p.classList.contains('active'), pill: seen('.proj-pill').map((e) => e.textContent).join(), cut: n.scrollWidth > n.clientWidth, more: seen('[data-key=more]').length,
        out: [...p.querySelectorAll('.pane-top *')].some((e) => e.offsetParent && e.getBoundingClientRect().right > r.right + 1) }; })""")
    check("four panes: each names its project, whole title, nothing over the edge", len(shape) == 4 and all(s["pill"] == project and not s["cut"] and not s["out"] for s in shape), shape)
    check("only the pane you're in shows its controls", all(bool(s["more"]) == s["on"] for s in shape), shape)
    # ── The sidebar says what is open ──
    point = lambda x, y: c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    spot = lambda q: c.js(f"(() => {{ const r = document.querySelector({json.dumps(q)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
    go(f"h({A},{B})")
    screen = "[...document.querySelectorAll('#side .side-screen .screen-row')].filter((e) => e.offsetParent)"
    check("On screen lists both panes in order, each with its project", c.js(screen + ".map((e) => e.dataset.screen)") == [A, B] and all(project in x for x in c.js(screen + ".map((e) => e.innerText)")), c.js(screen + ".map((e) => e.innerText)"))
    focus = lambda: c.js("[document.querySelector('.pane.active').dataset.sid, ...[...document.querySelectorAll('.screen-row.on')].map((e) => e.dataset.screen), ...[...document.querySelectorAll('#side .side-row.focus')].map((e) => e.dataset.sid)]")
    before = focus()
    other = B if before[0] == A else A
    check("the pane in focus is the one marked, above and in the list", before == [before[0]] * 3, before)
    c.js(f"document.querySelector('[data-screen=\"{other}\"]').click()"); time.sleep(0.5)
    check("a click on the other goes to its pane, and the marks follow", focus() == [other] * 3, focus())
    point(*spot(f'[data-screen="{A}"]')); time.sleep(0.3)
    check("pointing at a row outlines its pane alone", c.js("[...document.querySelectorAll('.pane.pointed')].map((e) => e.dataset.sid)") == [A])
    point(700, 600); time.sleep(0.3)
    check("and moving off clears it", c.js("document.querySelectorAll('.pane.pointed').length") == 0)
    c.js("document.querySelector('#side .side-list').scrollTop = 9999"); time.sleep(0.2)
    check("the band stays in view while the list scrolls", c.js("(() => { const a = document.querySelector('.side-screen').getBoundingClientRect(), b = document.querySelector('#side .side-list').getBoundingClientRect(); return a.top >= b.top - 1 && a.bottom <= b.bottom; })()"))
    c.js("document.querySelector('.pane.active .pane-fill').click()"); time.sleep(0.8)
    check("one click fills the split with a pane", c.js("document.querySelectorAll('.pane.zoom-on').length") == 1 and "~" in c.js("location.hash"))
    c.js("document.querySelector('.pane.zoom-on .pane-fill').click()"); time.sleep(0.8)
    check("and the same button brings the rest back", c.js("document.querySelectorAll('.pane.zoom-on').length") == 0 and "~" not in c.js("location.hash"))
    point(*spot(".pane.active .pane-fill")); time.sleep(0.8)
    check("a header icon names itself, with its key", "Fill the split" in c.js("document.querySelector('#tip:not([hidden])')?.innerText || ''") and c.js("!!document.querySelector('#tip kbd')"), c.js("document.querySelector('#tip').outerHTML"))
    point(700, 600); time.sleep(0.4)
    check("then puts the browser's title back", c.js("document.querySelector('#tip').hidden && !!document.querySelector('.pane.active .pane-fill').title"))
    c.js("setRail(true)"); time.sleep(0.6)
    marks = c.js(f"[...document.querySelectorAll('#side .rail-group .side-row .rail-word')].map((e) => e.textContent)")
    check("icons only: each session of a project has its own word", len(marks) >= 4 and len(set(marks[:4])) == 4, marks)
    point(*spot(f'#side .side-row[data-sid="{C}"] .nav')); time.sleep(0.5)
    tip = c.js("document.querySelector('#tip:not([hidden])')?.innerText || ''")
    check("pointing at one shows its title, project and state", c.js(f"bareTitle(session('{C}'))") in tip and project in tip and "All 14 fields" in tip, tip)
    joined = c.js(f"(() => {{ const a = document.querySelector('#side .side-row[data-sid=\"{C}\"] .nav').getBoundingClientRect(), b = document.querySelector('#tip').getBoundingClientRect(); return [Math.round(b.left - a.right), b.top <= a.top + 1 && b.bottom >= a.bottom - 1]; }})()")
    check("the pill grows out of its icon", joined == [0, True], joined)
    point(*spot("#tip")); time.sleep(0.4)
    check("it stays while you reach for it", c.js("!document.querySelector('#tip').hidden"))
    c.js("document.querySelector('#tip').click()"); time.sleep(0.8)
    check("a click on it opens the session", c.js("location.hash") == f"#/s/{C}", c.js("location.hash"))
    point(700, 600); c.js("setRail(false)"); time.sleep(0.6)
    check("opened again, the sidebar leaves no pill behind", c.js("document.querySelector('#tip').hidden"))
    check("one session alone needs no On screen list", c.js(screen + ".length") == 0)
    size(1000, 800); go(f"h({A},{B},{C})")
    tight = c.js("""[...document.querySelectorAll('.pane')].map((p) => { const r = p.getBoundingClientRect(), m = p.querySelector('[data-key=more]').getBoundingClientRect();
      return [Math.round(r.width), [...p.querySelectorAll('.pane-top :is(a, button)')].filter((e) => e.offsetParent).every((e) => e.getBoundingClientRect().right <= r.right + 1), p.classList.contains('active') ? m.width : 28]; })""")
    check("very narrow panes keep their controls inside", len(tight) == 3 and all(t[1] and t[2] for t in tight), tight)
    size(390, 844, True); go(A)
    phone = c.js("({ name: (document.querySelector('#top .top-name') || {}).innerText, pills: [...document.querySelectorAll('#top .proj-pill')].filter((e) => e.offsetParent).length, rows: new Set([...document.querySelectorAll('#top .pane-top button')].filter((e) => e.offsetParent).map((e) => Math.round(e.getBoundingClientRect().top))).size, wide: document.documentElement.scrollWidth })")
    check("a phone has the title and one row of buttons, no project chip (the title keeps the room)", "Update banner" in (phone["name"] or "") and phone["pills"] == 0 and phone["rows"] == 1 and phone["wide"] <= 390, phone)
    check("the page had no errors", not c.errors, c.errors[:3])
finally:
    if chrome:
        chrome.terminate()
    for sid in ids:
        meta(sid, kind="shell")
        api("POST", f"/api/sessions/{sid}/stop", {})
        for _ in range(20):  # a session that is still ending can't be deleted yet
            if api("POST", f"/api/sessions/{sid}/delete", {})[0] == 200:
                break
            time.sleep(0.5)
print(f"{len(failed)} failed")
sys.exit(1 if failed else 0)
