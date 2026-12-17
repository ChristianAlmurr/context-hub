#!/usr/bin/env python3
"""Working through many sessions at once, in headless Chrome over faked session states: the queue on Home and Sessions,
the peek and its Next, the counts, menus, narrow panes, Go to's last row. Needs a second instance (the six HUB_*
variables, see tests/instance.py).

- An answer that comes after you left a page never renames the page you are on.
- A redraw moves nothing: only a row that joins fades in, and a row that changes place glides.
- The peek opens at the row it was asked from (a list, the sidebar, a rail mark, On screen) and gives the focus back.
- Next goes to the next session that asks, never by itself, and an answer goes to the session it was given for.
- The status bar, the browser's tab, Sessions and a project's tab say the same number.
"""
import json, os, re, shutil, subprocess, sys, tempfile, textwrap, time, http.client
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ["HUB_STATE"])
exec(re.search(r"^class CDP:.*?(?=^sweep\(\))", (HERE / "newproject_check.py").read_text(), re.S | re.M)[0])
exec(textwrap.dedent(re.search(r"    def fake\(self.*?(?=\n    def item)", (HERE / "nav_check.py").read_text(), re.S)[0]))
import urllib.request, base64, socket, struct
CFG = json.loads(Path(os.environ["HUB_CONFIG"]).read_text())
PORT, WEB = int(os.environ.get("HUB_CDP_PORT", 9471)), int(os.environ["HUB_PORT"])
CODES = {"Escape": 27, "Enter": 13, " ": 32}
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


def kind(sid, value):
    path = STATE / "sessions" / f"{sid}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "kind": value}))


project = "queue-check"
ids, chrome, profile = [], None, None
try:
    api("POST", "/api/projects", {"name": project})
    for _ in range(5):
        ids.append(api("POST", "/api/sessions", {"project": project, "tasks": [], "isolate": False, "kind": "shell"})[1]["ids"][0])
    A, B, C, D, E = ids
    for sid in ids:
        kind(sid, "claude")  # so the page builds a Claude pane from the start
    now = time.time()
    base = {"kind": "claude", "alive": True, "mode": "auto", "model": "opus", "created": now - 9000, "named": False}
    # A, B and C ask, the newest first; D failed an hour ago; E works.
    ST = {A: {**base, "short": "Rate limit returns 429", "title": f"{project} · Rate limits return 500 instead of 429", "state": "needs", "orb": "waiting", "asking": "Which limit?", "changedAt": now - 60},
          B: {**base, "short": "Backfill June", "state": "needs", "orb": "waiting", "asking": "Run the backfill?", "changedAt": now - 600},
          C: {**base, "short": "Checkout form restyle", "state": "needs", "orb": "waiting", "asking": "Keep the old red?", "changedAt": now - 1200},
          D: {**base, "short": "Push opens the wrong tab", "state": "error", "error": "API error 529: overloaded.", "changedAt": now - 3600},
          E: {**base, "short": "Stall map flicker", "state": "working", "orb": "using", "activity": {"tool": "Edit", "target": "map.js", "since": now - 9}, "turn": {"since": now - 65}}}
    ASK = {sid: {"kind": "question", "sign": f"q-{sid}", "question": ST[sid]["asking"], "multi": False, "steps": [], "options": [{"n": 1, "label": f"Yes to {sid}"}, {"n": 2, "label": "No"}]} for sid in (A, B, C)}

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
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
    api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the page

    def waited(expression, seconds=6):
        end = time.time() + seconds
        while time.time() < end:
            value = c.js(expression)
            if value:
                return value
            time.sleep(0.1)
        return c.js(expression)

    def size(width, height, touch=False):
        c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=touch)
        c.call("Emulation.setTouchEmulationEnabled", enabled=touch)
        c.call("Page.navigate", url="about:blank"); c.call("Page.navigate", url=CFG["origin"] + "/#/"); time.sleep(2)
        fake(c, ST)
        # Each asking session's dialog, every answer and where it went, and any address held back for a while (window.slow).
        c.js("""(() => { const f = window.fetch; window.sent = []; window.slow = {}; window.asks = %s; window.fetch = async (u, o) => { const url = String(u.url || u), m = url.match(/sessions\\/([0-9a-f]{8})\\/(peek|answer)$/);
          const json = (x) => new Response(JSON.stringify(x), { headers: { 'Content-Type': 'application/json' } });
          for (const part in window.slow) if (url.includes(part)) await new Promise((r) => setTimeout(r, window.slow[part]));
          if (m && m[2] === 'peek') return json({ live: true, text: '', dialog: window.asks[m[1]] || null });
          if (m && m[2] === 'answer') { window.sent.push([m[1], JSON.parse(o.body)]); return json({ ok: true }); }
          return f(u, o); }; })()""" % json.dumps(ASK))

    def go(where, wait=1.2):
        c.js(f"location.hash = {json.dumps(where)}"); time.sleep(wait)

    def key(k, wait=0.35):
        extra = {"text": "\r" if k == "Enter" else k} if len(k) == 1 or k == "Enter" else {}
        named = dict(key=k, code=k if len(k) > 1 else "Space" if k == " " else f"Digit{k}" if k.isdigit() else f"Key{k.upper()}", windowsVirtualKeyCode=CODES.get(k) or ord(k.upper()))
        c.call("Input.dispatchKeyEvent", type="keyDown", **named, **extra); c.call("Input.dispatchKeyEvent", type="keyUp", **named); time.sleep(wait)

    def state(sid, **fields):
        c.js(f"Object.assign(window.fakeState[{json.dumps(sid)}], {json.dumps(fields)}); tick()"); time.sleep(0.5)

    def answered(sid):  # what the server would say a moment after an answer
        c.js(f"delete window.asks['{sid}']"); state(sid, state="working", orb="reasoning", asking="", turn={"since": time.time()})

    peek = lambda what: c.js(f"(() => {{ const b = document.querySelector('.peek-pop'); if (!b) return null; const r = b.getBoundingClientRect(); return {what}; }})()")
    peeked = lambda: c.js("peekOpen && peekOpen.id")
    box = lambda q: c.js(f"(() => {{ const r = document.querySelector({json.dumps(q)}).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); }})()")
    home_row = lambda sid: f'#view .qrow[data-nav="{sid}"]'

    # ── Late answers ──
    size(1440, 900)
    top = lambda: c.js("document.querySelector('#top').innerText.replace(/\\s+/g, ' ').trim()")
    for name, route, part in (("Dreams", f"#/p/{project}/dreams", "/dreams"), ("a project", f"#/p/{project}", f"/api/p/{project}/home"), ("the Dream Catcher", "#/catcher", "/api/catcher")):
        c.js(f"window.slow = {{ {json.dumps(part)}: 1200 }}")
        go(route, 0.4); go("#/sessions", 0.3); before = top(); time.sleep(1.6)
        check(f"a late answer from {name} doesn't rename the page you went to", before == top() and "Sessions" in top(), [before, top()])
    c.js("window.slow = {}")

    # ── The queue sits still ──
    c.js("window.played = []; document.addEventListener('animationstart', (e) => { if (e.target.matches('.qrow')) window.played.push(e.target.dataset.nav); }, true)")
    for name, where in (("Home", "#/"), ("Sessions", "#/sessions")):
        go(where); c.js("window.played = []")
        state(E, activity={"tool": "Read", "target": f"{name}.js", "since": time.time()})
        check(f"{name}: a session changing its tool fades no row in", c.js("window.played") == [], c.js("window.played"))
        state(E, state="needs", orb="waiting", asking="Use a canvas?", changedAt=time.time())
        check(f"{name}: a session that starts asking fades in, alone", c.js("window.played") == ([E] if name == "Home" else []), c.js("window.played"))
        places = "[...document.querySelectorAll('.hm-needs > [data-nav]')].slice(0, 4).map((e) => [e.dataset.nav, Math.round(e.getBoundingClientRect().top)])"
        tops = c.js(places)
        gliding = c.js(f"(() => {{ Object.assign(window.fakeState['{E}'], {{ state: 'working', orb: 'reasoning', asking: '' }}); return tick().then(() => [...document.querySelectorAll('#view .qrow')].filter((e) => e.getAnimations().length).length); }})()")
        if name == "Home":  # it had joined below them, so leaving moves nothing above it
            check("Home: the rows you were reading stay where they were", tops and tops == c.js(places), [tops, c.js(places)])
        else:
            check(f"{name}: the rows under it glide to their place", gliding >= 3, gliding)
        time.sleep(0.5)
    go("#/"); c.js("window.played = []")
    key("2"); key("1")
    check("going to a part by its number moves nothing", c.js("window.played") == [], c.js("window.played"))
    order = c.js("[...document.querySelectorAll('#view .hm-needs > [data-nav]')].map((e) => e.dataset.nav)")[:4]
    sessions = (go("#/sessions"), c.js("[...document.querySelectorAll('#view .sess-row')].map((e) => e.dataset.nav)"))[1][:4]
    check("Home and Sessions list them in one order", order == sessions and set(order) == {A, B, C, D}, [order, sessions])
    go("#/")
    check("each says how long it has waited", all(c.js(f"[...document.querySelectorAll('#view .hm-needs > [data-nav]')].slice(0, 4).map((e) => (e.querySelector('time') || {{}}).textContent)")), c.js("document.querySelector('.hm-needs').innerText"))

    # ── Counts ──
    tally = lambda: c.js("(document.querySelector('#status .need') || {}).textContent")
    check("the status bar, the tab and Sessions count the same sessions", tally() == "4 sessions need you" and "(4 waiting" in c.js("document.title") and c.js("attentionCounts().needs") == 4, [tally(), c.js("document.title")])
    card = c.js(f"(() => {{ const e = document.querySelector('.hm-project[data-nav=\"p:{project}\"] .q-line.is-needs'); return e && e.firstChild.textContent; }})()")
    check("the project's row says so", card == "Needs you", card)
    c.js("document.querySelector('#status .work').click()"); time.sleep(0.4)
    check("working goes to Working on Home", c.js("document.querySelector('.hm-working .qrow.sel')?.dataset.nav") == E, c.js("navKey"))
    first = c.js("forYou()[0].id")
    c.js("document.querySelector('#status .need').click()"); time.sleep(1)
    check("need you goes to the first of them", c.js("location.hash") == f"#/s/{first}", c.js("location.hash"))
    for sid in (A, B, C):
        state(sid, state="finished")
    go(f"#/p/{project}")
    check("one stopped by an error still counts, on the bar and the project's tab", tally() == "1 session needs you" and c.js("!!document.querySelector('.ptab[data-key=\"tab:home\"] b.hot')"), tally())
    for sid in (A, B, C):
        state(sid, state="needs")

    # ── The peek opens at its row ──
    go("#/sessions"); c.js("document.activeElement.blur()")
    key("j"); key("j"); picked = c.js("navKey")
    key(" ", 0.8)
    row, b = box(home_row(picked)), peek("[r.left, r.top, r.right, r.bottom].map(Math.round)")
    check("space on Sessions opens the peek under the selected row", peeked() == picked and b and b[1] == row[3] + 4 and b[2] == row[2], [picked, peeked(), row, b])
    key("Escape")
    check("Esc gives the keys back to the list, not the sidebar", not peeked() and not c.js("!!document.activeElement.closest('#side')") and c.js("navKey") == picked)
    key("j"); key(" ", 0.6)
    check("so j and space go on to the next row", peeked() and peeked() == c.js("navKey") and peeked() != picked, [peeked(), c.js("navKey")])
    key("Escape")
    go("#/sessions")
    c.js(f"(() => {{ const b = document.querySelector('#view [data-key=\"answer:{B}\"]'); b.focus(); b.click(); }})()"); time.sleep(0.7)
    row, b = box(home_row(B)), peek("[r.left, r.top, r.right, r.bottom].map(Math.round)")
    near = b and (b[1] == row[3] + 4 or b[3] == row[1] - 4) and b[2] == row[2]
    key("Escape")
    check("Answer on Sessions opens it at that row, and Esc goes back to the button", near and c.js("document.activeElement.dataset.key") == f"answer:{B}", [row, b, c.js("document.activeElement.outerHTML")][:3])
    check("an error has no Answer", not c.js(f"!!document.querySelector('[data-key=\"answer:{D}\"]')"))
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=420, deviceScaleFactor=1, mobile=False); go("#/sessions")
    c.js(f"document.querySelector('#view').scrollTop = 0; document.querySelector('[data-key=\"answer:{C}\"]').click()"); time.sleep(0.7)
    b = peek("[r.top, r.bottom].map(Math.round)")
    check("with no room under the row it stays in the window", b and b[0] >= 8 and b[1] <= 420, b)
    key("Escape")
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False); time.sleep(0.3)
    for name, rail in (("a sidebar row", "false"), ("a rail mark", "true")):
        c.js(f"setRail({rail})"); time.sleep(0.5)
        link = f'#side [data-sid="{B}"] a'
        c.js(f"document.querySelector('{link}').focus()"); key(" ", 0.7)
        row, b = box(f'#side [data-sid="{B}"]'), peek("[r.left, r.top].map(Math.round)")
        key("Escape")
        check(f"from {name} it opens beside, and goes back there", b and b[0] == row[2] + 8 and c.js("document.activeElement.dataset.key") == f"s:{B}", [row, b, c.js("document.activeElement.dataset.key")])
    c.js("setRail(false)"); go(f"#/s/h({A},{B})", 2)
    c.js(f"document.querySelector('[data-screen=\"{B}\"]').focus()"); key(" ", 0.7)
    row, b = box(f'[data-screen="{B}"]'), peek("[r.left, r.top].map(Math.round)")
    key("Escape")
    check("from On screen too", b and abs(b[0] - row[2] - 8) <= 8 and abs(b[1] - row[1] + 8) <= 40 and c.js("document.activeElement.dataset.screen") == B, [row, b, c.js("document.activeElement.outerHTML")])

    # ── Next ──
    go("#/sessions")
    one, two, three = c.js("forYou().filter((s) => s.state === 'needs').map((s) => s.id)")  # the order the page has them in by now
    c.js(f"window.sent = []; document.querySelector('[data-key=\"answer:{one}\"]').click()"); time.sleep(0.7)
    label = lambda: c.js("(document.querySelector('.peek-next:not([hidden])') || {}).textContent")
    check("the peek says how many more ask", label() == "Next · 2 more", label())
    at = peek("[r.left, r.top].map(Math.round)")
    c.js("window.slow = { '/answer': 900, '/peek': 1200 }")
    key("1", 0.05); key("n", 0.05); c.js("window.late = new KeyboardEvent('keydown', { key: '1', bubbles: true, cancelable: true })")
    check("Next goes to the one after it, in the same place", peeked() == two and peek("[r.left, r.top].map(Math.round)") == at, [peeked(), at, peek("[r.left, r.top].map(Math.round)")])
    key("1", 0.05); key("1", 1.4)
    check("an answer on its way goes to the session it was given for, and a key held over answers nothing", c.js("window.sent") == [[one, {"choice": 1, "seen": f"q-{one}"}]], c.js("window.sent"))
    c.js("window.slow = {}"); answered(one)
    c.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: '1', repeat: true, bubbles: true, cancelable: true }))"); time.sleep(0.2)
    check("a key held down answers nothing, however long after", len(c.js("window.sent")) == 1, c.js("window.sent"))
    c.js("document.activeElement.dispatchEvent(window.late)"); time.sleep(0.2)
    check("a key pressed for the last question answers nothing when a busy page gets to it late", len(c.js("window.sent")) == 1, c.js("window.sent"))
    check("an answer elsewhere doesn't move the peek", peeked() == two, peeked())
    time.sleep(0.4); key("2", 0.4)
    check("the next answer is the next session's", c.js("window.sent.at(-1)") == [two, {"choice": 2, "seen": f"q-{two}"}], c.js("window.sent"))
    answered(two); time.sleep(1.2)
    check("answered, the peek stays, says so, and puts the focus on Next", peeked() == two and peek("b.querySelector('.peek-answered').textContent") == "Answered" and c.js("document.activeElement.className").find("peek-next") >= 0, [peeked(), peek("b.innerText"), c.js("document.activeElement.className")])
    key("Enter", 0.8)
    check("Enter goes on to the last one, which has no Next", peeked() == three and label() is None, [peeked(), label()])
    key("Escape")
    for sid in (one, two):
        state(sid, state="needs", orb="waiting", asking=ST[sid]["asking"]); c.js(f"window.asks['{sid}'] = {json.dumps(ASK[sid])}")

    # ── Home and a project's page: the question is answered where it is read ──
    sheet = lambda: c.js("(() => { const e = document.querySelector('#view .hm-ask'); return e && { nav: e.dataset.nav, q: e.querySelector('.qa-q').textContent, options: [...e.querySelectorAll('.qa-label')].map((x) => x.textContent), inside: e.contains(document.activeElement), open: !!e.querySelector('a.btn[href^=\"#/s/\"]') }; })()")
    for where, name in (("#/", "Home"), (f"#/p/{project}", "the project's page")):
        go(where); time.sleep(0.6); c.js("window.sent = []; document.activeElement.blur()")
        s1 = sheet(); on = s1 and s1["nav"]
        check(f"{name}: the first question is open, with its real choices and the way to its session", on in (A, B, C, D) and (on == D or (s1["q"] == ST[on]["asking"] and s1["options"] == [f"Yes to {on}", "No"])) and s1["open"], s1)
        X = next(sid for sid in (B, A, C) if sid != on)  # one that is still a row
        c.js(f"document.querySelector('#view [data-key=\"answer:{X}\"]')?.click()"); time.sleep(0.9)
        s1 = sheet()
        check(f"{name}: pressing another opens it in its place, with the keys in it and no peek", s1["nav"] == X and s1["inside"] and not peeked(), [s1, peeked()])
        key("Escape")
        check(f"{name}: Esc steps back to the list", not sheet()["inside"] and c.js("navKey") == X and c.js("location.hash") == where, [sheet(), c.js("location.hash")])
        key("2")
        check(f"{name}: outside the question a number answers nothing", c.js("window.sent") == [], c.js("window.sent"))
        c.js(f"navKey = '{X}'; markNav()"); key(" ", 0.3); key("2", 0.4)
        check(f"{name}: inside it, a number answers it, naming the question it was for", c.js("window.sent") == [[X, {"choice": 2, "seen": f"q-{X}"}]], c.js("window.sent"))
        c.js(f"delete window.asks['{X}']; Object.assign(window.fakeState['{X}'], {{ state: 'working', orb: 'reasoning', asking: '' }}); tick()")
        waited(f"document.querySelector('#view .hm-ask')?.dataset.nav !== '{X}'"); key("1", 0.05)
        check(f"{name}: a press meant for the last question can't answer the next", len(c.js("window.sent")) == 1, c.js("window.sent"))
        time.sleep(0.9); s1 = sheet()
        check(f"{name}: it says what you answered, and the next is open with the keys in it", c.js("document.querySelector('.hm-answered').innerText").startswith("Answered: No") and s1["nav"] != X and s1["inside"], [c.js("(document.querySelector('.hm-answered') || {}).innerText"), s1])
        state(X, state="needs", orb="waiting", asking=ST[X]["asking"]); c.js(f"window.asks['{X}'] = {json.dumps(ASK[X])}")
    go("#/"); c.js(f"document.querySelector('#view [data-key=\"answer:{C}\"]')?.click()"); time.sleep(0.9)
    c.js(f"window.asks['{C}'].options.push({{ n: 3, label: 'Type something', text: 'type' }})"); time.sleep(3.6)
    c.js("document.querySelector('.hm-ask .qa-words input').focus()"); c.call("Input.insertText", text="Keep it, ")
    c.js("window.kept = document.activeElement"); state(E, state="needs", orb="waiting", asking="Use a canvas?"); time.sleep(3.4); c.call("Input.insertText", text="but darker")
    check("Home: what you type in a question stays through polls and new arrivals, in the same field", c.js("document.activeElement === window.kept && window.kept.value") == "Keep it, but darker", c.js("document.activeElement.outerHTML.slice(0, 200)"))
    state(E, state="working", orb="reasoning", asking="")
    c.js(f"window.sent = []; document.activeElement.value = ''; document.activeElement.dispatchEvent(new Event('input')); window.asks['{C}'] = {{ ...window.asks['{C}'], sign: 'changed', question: 'Drop the table?' }}")
    waited("document.querySelector('.hm-ask .qa-q').textContent === 'Drop the table?'"); c.js("document.querySelector('.hm-ask .qa-opt').click()")
    check("Home: a question that changed under you takes no click for a moment", c.js("window.sent") == [], c.js("window.sent"))
    time.sleep(0.9); c.js("document.querySelector('.hm-ask .qa-opt').click()"); time.sleep(0.3)
    check("Home: and then it is answered as the one you see", c.js("window.sent") == [[C, {"choice": 1, "seen": "changed"}]], c.js("window.sent"))
    c.js(f"window.asks['{C}'] = {json.dumps(ASK[C])}")
    go("#/"); time.sleep(0.5); gone_ = sheet()["nav"]; state(gone_, state="working", orb="reasoning", asking="", error=""); time.sleep(0.4)
    check("Home: answered somewhere else, it says it no longer waits, not that you answered", c.js("(document.querySelector('.hm-answered') || {}).innerText || ''").startswith("No longer waiting"), c.js("(document.querySelector('.hm-answered') || {}).innerText"))
    state(gone_, **{k: v for k, v in ST[gone_].items() if k in ("state", "orb", "asking", "error")})

    # ── A permission that opens by itself takes no answer until you turn to it ──
    ALLOW = {"kind": "permission", "sign": "allow", "question": "Do you want to proceed?", "detail": "Bash command\nEmpty the build folder\nrm -rf build", "wants": {"say": "Empty the build folder", "run": "rm -rf build", "from": ""},
             "multi": False, "steps": [], "options": [{"n": 1, "label": "Yes"}, {"n": 2, "label": "No"}]}
    go("#/"); first = c.js("document.querySelector('.hm-ask').dataset.nav")
    if first == D:
        c.js(f"document.querySelector('#view [data-key=\"answer:{A}\"]').click()"); time.sleep(1); first = A
    rest = [sid for sid in (A, B, C) if sid != first]
    for sid in rest:
        c.js(f"window.asks['{sid}'] = {json.dumps(ALLOW)}")
    state(D, state="working", orb="reasoning", error="")
    held = lambda: c.js("(() => { const e = document.querySelector('.hm-ask'); return [e.dataset.nav, 'hold' in e.dataset, e.querySelector('.hm-ask-status').textContent]; })()")
    c.js("window.sent = []; document.querySelector('.hm-ask').focus()"); key("1", 0.4)
    c.js(f"delete window.asks['{first}']; Object.assign(window.fakeState['{first}'], {{ state: 'working', orb: 'reasoning', asking: '' }}); tick()")
    waited(f"document.querySelector('.hm-ask .qa-opt') && document.querySelector('.hm-ask').dataset.nav !== '{first}'"); time.sleep(1.2)
    second = held()[0]; key("1"); key("1"); key("Enter")
    check("a permission that opened by itself takes no number and no Enter, however late, and says why", second in rest and len(c.js("window.sent")) == 1 and held()[1] and "press Space first" in held()[2], [held(), c.js("window.sent"), c.js("document.activeElement.className")])
    check("it leads with what Claude says the command does, then the command", c.js("[document.querySelector('.hm-ask .qa-q').textContent, document.querySelector('.hm-ask .qa-detail').textContent]") == ["Empty the build folder?", "rm -rf build"], c.js("document.querySelector('.hm-ask').innerText"))
    key(" ", 0.05); key(" ", 0.3)
    check("Space turns to it, and a doubled Space chooses nothing", len(c.js("window.sent")) == 1 and not held()[1], [held(), c.js("window.sent")])
    time.sleep(0.8); key("2", 0.4)
    check("then a number answers it, as the one you see", c.js("window.sent")[1:] == [[second, {"choice": 2, "seen": "allow"}]], c.js("window.sent"))
    for sid in (A, B, C, D):
        state(sid, **{k: v for k, v in ST[sid].items() if k in ("state", "orb", "asking", "error")}); sid in ASK and c.js(f"window.asks['{sid}'] = {json.dumps(ASK[sid])}")

    # ── The peek and the question over a terminal name the question too ──
    go("#/sessions"); c.js(f"window.sent = []; navKey = '{A}'; markNav()"); key(" ", 1.2); key("2", 0.5)
    check("an answer from the peek names the question it was for", c.js("window.sent") == [[A, {"choice": 2, "seen": f"q-{A}"}]], c.js("window.sent"))
    key("Escape")

    # ── Dream questions are decided on the sheet, and every count agrees ──
    c.js("""(() => { const f = window.fetch; window.dreamt = [{ text: 'Should the old bucket go?', words: 'Should the old bucket go? · evidence: x.md', who: 'agent', state: 'open', repo: 'web', change: 'Delete it', why: '', result: null, at: 1 },
        { text: 'Renew the payment key', words: 'Renew the payment key', who: 'you', state: 'open', repo: '', change: '', why: 'it needs your login', result: null, at: 1 }]; window.decided = [];
      window.fetch = async (u, o) => { const url = String(u.url || u), m = url.match(/\\/dream\\/(approve|reject|done)$/), d = url.match(/\\/day\\?day=(.*)$/);
        const json = (x) => new Response(JSON.stringify(x), { headers: { 'Content-Type': 'application/json' } });
        if (m) { const words = JSON.parse(o.body).words; window.decided.push([m[1], words]); window.dreamt = window.dreamt.filter((a) => a.words !== words); return json({ said: 'ok' }); }
        if (d) { window.asked = d[1]; return json({ day: d[1], more: 0, activity: [{ kind: 'memory', who: 'human', text: 'principles edited by hand', at: Date.parse(d[1] + 'T10:00') / 1000 }] }); }
        const r = await f(u, o); if (!/\\/api\\/(state|home)$/.test(url)) return r;
        const s = await r.json(); if (url.endsWith('/state')) { const p = s.projects.find((x) => x.name === '%s'); p.needs = window.dreamt.length; p.asks = window.dreamt; } else { const now = new Date(); s.projects['%s'] = { days: [...Array(11).fill(0), 2, 0, 1], until: now.toLocaleDateString('sv-SE'), last: now / 1000 }; }
        return json(s); }; return tick(); })()""" % (project, project)); time.sleep(0.6)
    counts = lambda: [c.js("document.querySelector('.rv-line').textContent"), c.js("(document.querySelector('#side [data-key=home] .count') || {}).textContent || String(hubInbox.counts().all - hubInbox.counts().finished)"), tally()]
    go("#/sessions"); go("#/")
    check("Home's line and the inbox (Home's row, with it off) count sessions and dream questions as one; the status bar counts sessions, and says so", counts() == ["6 things need you", "6", "4 sessions need you"], counts())
    go(f"#/p/{project}")
    both = c.js("[document.querySelector('.ptab[data-key=\"tab:home\"] b').textContent, document.querySelector('.needs-here .n').textContent]")
    check("the project's tab and its Needs you say the same number", both == ["6", "6"], both)
    check("a project's page leads with what needs you, before the start box", c.js("document.querySelector('.overview').firstElementChild.matches('.needs-here')"))
    c.js("[...document.querySelectorAll('.needs-here .q-t')].find((e) => e.textContent.startsWith('Should the old')).click()"); time.sleep(1)
    check("a dream question opens with what the fix does, and its decisions", c.js("[...document.querySelectorAll('.hm-ask .hm-acts > *')].map((e) => e.textContent)") == ["Approve fix", "Reject", "Open in Dreams"] and "An agent can fix it in web: Delete it" in c.js("document.querySelector('.hm-ask').innerText"), c.js("document.querySelector('.hm-ask').innerText"))
    c.js("document.querySelector('.hm-ask .hm-acts .btn').click()"); time.sleep(0.2)
    waited("!!document.querySelector('.hm-answered')"); c.js("document.querySelector('.hm-ask .hm-acts .btn')?.click()"); time.sleep(1.2)
    check("decided there, once, it says so; a press meant for it decides nothing else", c.js("window.decided") == [["approve", "Should the old bucket go? · evidence: x.md"]] and c.js("document.querySelector('.hm-answered').innerText").startswith("Decided: Fix approved"), [c.js("window.decided"), c.js("(document.querySelector('.hm-answered') || {}).innerText")])

    # ── A finish is said once, a day can be read, and the start box waits for your pick ──
    go("#/"); c.js("window.dreamt = []")
    for sid in (A, B, C, D):
        c.js(f"Object.assign(window.fakeState['{sid}'], {{ state: 'working', orb: 'reasoning', asking: '', error: '' }})")
    c.js("tick()"); time.sleep(0.8)
    check("with the last one dealt with, Home says nothing needs you and marks it", c.js("document.querySelector('.rv-line').textContent").startswith("Nothing needs you.") and c.js("document.querySelector('.rv-line').classList.contains('settled')"), c.js("document.querySelector('.rv-line').outerHTML"))
    waited("document.querySelector('.hm-pulse')"); c.js("document.querySelector('.hm-pulse').click()"); time.sleep(0.6)
    told = c.js("document.querySelector('.hm-told').innerText")
    check("a project's bars open its latest day in What happened, in plain words", c.js("window.asked === new Date().toLocaleDateString('sv-SE')") and "You edited your rules" in told and "by hand" not in told, told)
    c.js("document.querySelector('[data-key=\"day:-1\"]').click()"); time.sleep(0.5)
    check("and the day before it that had something", c.js("(() => { const d = new Date(); d.setDate(d.getDate() - 2); return window.asked === d.toLocaleDateString('sv-SE'); })()"), c.js("window.asked"))
    c.js("document.querySelector('[data-key=\"day:all\"]').click()"); time.sleep(0.2)
    check("Show all projects goes back", not c.js("!!document.querySelector('.hm-day')"))
    status, real = api("GET", f"/api/p/{project}/day?day={time.strftime('%Y-%m-%d')}")
    check("the hub reads one day of a project, and refuses what isn't a day", status == 200 and isinstance(real["activity"], list) and api("GET", f"/api/p/{project}/day?day=x")[0] >= 400, [status, real])
    api("POST", "/api/projects", {"name": project + "-two"}); c.js("localStorage.removeItem('home.project'); tick()"); time.sleep(0.6)
    go("#/sessions"); go("#/")
    c.js("window.sent = []; document.querySelector('.hm-start textarea').focus()"); c.call("Input.insertText", text="Fix the footer")
    pill = lambda: c.js("document.querySelector('.hm-start .pick-project').innerText.trim()")
    check("with several projects and none picked, the start box names none and keeps none", pill() == "Choose a project" and not c.js("localStorage.getItem('home.project')"), [pill(), c.js("localStorage.getItem('home.project')")])
    n = c.js("S.sessions.length"); c.js("document.querySelector('.hm-start .start').click()"); time.sleep(0.4)
    check("Start asks which project, and starts nothing", c.js("!!document.querySelector('.popup.menu')") and c.js("S.sessions.length") == n)
    c.js("[...document.querySelectorAll('.popup.menu button')][0].click()"); time.sleep(0.4)
    check("picked, it is kept, with your words, and Start is next", pill() != "Choose a project" and c.js("!!localStorage.getItem('home.project') && document.querySelector('.hm-start textarea').value") == "Fix the footer" and c.js("document.activeElement.matches('.start')"), [pill(), c.js("document.activeElement.outerHTML.slice(0, 120)")])
    size(320, 740, True); go("#/")
    cut = c.js("[...document.querySelectorAll('#view .hm-name')].filter((e) => e.scrollWidth > e.clientWidth && getComputedStyle(e).textOverflow !== 'ellipsis').length")
    check("at 320 wide a name too long for its line ends in an ellipsis, and the page doesn't scroll sideways", cut == 0 and c.js("document.documentElement.scrollWidth <= innerWidth"), cut)
    size(1440, 900)

    # ── Names, menus, narrow panes, what a split leaves out ──
    go(f"#/s/{A}", 2)
    names = c.js("[document.title, document.querySelector('.pane').getAttribute('aria-label')]")
    check("the tab and the pane say the session's one name", all("Rate limit returns 429" in n for n in names), names)
    # With the sidebar a rail, its notices are one bar: the first, and how many more. Open, a row in sight says it itself.
    c.js("setRail(true)"); ask_n = lambda: c.js("S.sessions.filter((s) => s.state === 'needs').length")
    told = lambda: c.js("((k) => k ? k[0].length + k[1] : 0)(alerts.key && JSON.parse(alerts.key))")
    named = lambda: c.js(f"!!document.querySelector('#alerts [data-key=\"alert:{A}\"]')")
    asks = lambda sid: waited(f"!!document.querySelector('.pane[data-sid=\"{sid}\"] .ask-over:not([hidden])')")
    c.js("document.activeElement.blur()"); over = asks(A); c.js("tick()"); time.sleep(0.5)
    check("a question over its terminal isn't repeated as a card", over and not named(), over)
    check("and the others keep theirs", told() == ask_n() - 1 >= 1, [told(), ask_n()])
    go(f"#/p/{project}", 1.2); check("its project's Overview lists the question itself, so no card", not named(), told())
    go(f"#/p/{project}/memory", 0.6)
    time.sleep(0.6); check("leaving the pane brings its card", told() == ask_n(), [told(), ask_n()])
    go(f"#/s/{A}", 1.5); asks(A)
    c.js("document.querySelector('.pane .ask-over [aria-label=\"Hide the question\"]').click(); document.activeElement.blur()"); time.sleep(0.3); c.js("tick()")
    time.sleep(0.6); check("so does hiding the question", told() == ask_n(), [told(), ask_n()]); c.js("setRail(false)")
    c.js("document.querySelector('.pane [data-key=more]').click()"); time.sleep(0.3)
    menu = c.js("(() => { const p = document.querySelector('.popup.menu'), r = p.getBoundingClientRect(); return [p.clientHeight, p.scrollHeight, r.top, innerHeight - r.bottom]; })()")
    check("a menu shows whole when the window has the room", menu[0] >= menu[1] - 1 and menu[1] > 300 and menu[2] >= 0 and menu[3] >= 0, menu)
    key("Escape")
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=360, deviceScaleFactor=1, mobile=False); time.sleep(0.5)
    c.js("document.querySelector('.pane [data-key=more]').click()"); time.sleep(0.3)
    menu = c.js("(() => { const r = document.querySelector('.popup.menu').getBoundingClientRect(); return [r.top, innerHeight - r.bottom]; })()")
    check("and stays inside a low one", menu[0] >= 0 and menu[1] >= 0, menu)
    key("Escape"); c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    c.js("saved.set('deskView', 'chat')"); go(f"#/s/h({D},{E},{A},{B})", 2.5)
    wide = c.js("[...document.querySelectorAll('.pane')].map((p) => [p.clientWidth, (p.querySelector('.chat-row textarea') || {}).clientWidth || 0])")
    check("in four narrow panes the message box takes the pane's width", len(wide) == 4 and all(not t or t > p - 60 for p, t in wide) and sum(1 for p, t in wide if t) >= 2, wide)
    go(f"#/s/{','.join(ids)}", 1)
    note = "document.querySelector('#toast.show') && document.querySelector('#toast').textContent"
    check("a split says how many it left out", (c.js(note) or "").startswith("Showing 4 of 5. The others are in the sidebar."), c.js(note))
    c.js("hideToast()"); go("#/"); go(f"#/s/{','.join(ids)}", 1)
    check("once for each address", not c.js(note), c.js(note))
    c.js("saved.set('deskView', 'terminal')")

    # ── Go to ends with New session ──
    go("#/"); c.js("openPalette()")
    typed = lambda words: (c.js(f"(() => {{ const i = document.querySelector('dialog.palette input'); i.value = {json.dumps(words)}; i.dispatchEvent(new Event('input')); }})()"), c.js("({ rows: [...document.querySelectorAll('.palette .opt .t')].map((e) => e.textContent), on: document.querySelector('.palette .opt.on .t').textContent, n: document.querySelector('.palette .foot-n').textContent })"))[1]
    some, none = typed("Backfill"), typed("Zebra crossing lights")
    check("with a match, the new session is last and not chosen", len(some["rows"]) > 1 and some["rows"][-1].startswith("New session: “Backfill”") and "New session: “" not in some["on"] and some["n"] == f"{len(some['rows']) - 1} result{'s' if len(some['rows']) != 2 else ''}", some)
    check("with none it is the way on, and isn't a result", len(none["rows"]) == 1 and "Zebra crossing lights" in none["on"] and none["n"] == "0 results", none)
    live = len(api("GET", "/api/state")[1]["sessions"])
    key("Enter", 1)
    check("it opens New session with the words, and starts nothing", c.js("location.hash").endswith("/new") and c.js("document.querySelector('.composer textarea').value") == "Zebra crossing lights" and len(api("GET", "/api/state")[1]["sessions"]) == live, [c.js("location.hash"), c.js("(document.querySelector('.composer textarea') || {}).value")])
    c.js("Object.keys(localStorage).filter((k) => k.includes('draft')).forEach((k) => localStorage.removeItem(k))")

    # ── A phone ──
    size(390, 844, True); go("#/sessions")
    c.js(f"document.querySelector('[data-key=\"answer:{A}\"]').click()"); time.sleep(0.8)
    sheet = peek("[b.classList.contains('sheet'), Math.round(r.left), Math.round(r.right), Math.round(innerHeight - r.bottom), b.querySelector('.peek-next').offsetHeight]")
    check("on a phone the peek is a sheet, with Next in thumb's reach", sheet and sheet[:4] == [True, 0, 390, 0] and sheet[4] >= 44, sheet)
    c.js("document.querySelector('.peek-next').click()"); time.sleep(0.6)
    check("and Next works there", peeked() == B, peeked())
    check("nothing is wider than the screen", c.js("document.documentElement.scrollWidth") <= 390, c.js("document.documentElement.scrollWidth"))

    # ── Reduced motion ──
    c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    size(1440, 900); state(E, state="needs", orb="waiting", asking="Use a canvas?")
    still = c.js("[...document.querySelectorAll('#view .qrow')].filter((e) => e.getAnimations().length || e.classList.contains('fresh')).length")
    check("with reduced motion no row fades or glides", still == 0, still)
    check("the page had no errors", not c.errors, c.errors[:3])
finally:
    if chrome:
        chrome.terminate()
        chrome.wait(10)
    if profile:
        shutil.rmtree(profile, ignore_errors=True)
    for sid in ids:
        kind(sid, "shell")
        api("POST", f"/api/sessions/{sid}/stop", {})
        for _ in range(20):  # a session that is still ending can't be deleted yet
            if api("POST", f"/api/sessions/{sid}/delete", {})[0] == 200:
                break
            time.sleep(0.5)
print(f"{len(failed)} failed")
sys.exit(1 if failed else 0)
