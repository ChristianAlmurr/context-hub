#!/usr/bin/env python3
"""Paired devices in a browser (hub/ui/access.js, access.css, their hooks in app.js, orch.js, learn.js, templates.js):
Settings › Access with nothing paired, the pairing block (a code on the Mac's screen, a wrong code, one that ran out,
Esc), the first pairing, the list (rename, remove and Undo, remove all others, the last device), Pair another device,
this browser unpaired with the protection on (Home, Settings, a plan sheet: the line before the press and after it,
keys that answer nothing), a pairing nobody finished (Home's row, the section's line, That was me), and the shared
checks of tests/browser_kit.py at every width and in both themes. Runs on a clean lab only (a second instance under a
throwaway HOME with the stand-in claude and the stand-in dialog of browser_kit.Lab.pair_show: HUB_PAIR_SHOW is always
set, so no test ever shows a real dialog), made-up data, never the network.

    /usr/bin/python3 tests/access_browser_check.py --lab <folder> [--port 8760] [--cdp 9376] [--socket <tmux>] [--shots <folder>]
                                                                    the suite; refuses an unclean lab
    ... --seed [none|paired] --lab <folder> [...]   a gallery; prints the addresses
    ... --clear --lab <folder> [...]                stop the lab hub and take its state away

The suite starts the lab hub when it isn't running, and at the end stops what it started (Chrome, the hub) and clears
what it wrote. --seed leaves the lab hub running. The lab's folder is always given (browser_kit.py lab <folder> setup
makes one); the ports default to 8760 (hub; its preview listener the next) and 9376 (Chrome).
"""
import http.client, json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit

ARGV = sys.argv[1:]
def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default

if not opt("--lab", ""):
    raise SystemExit("Give the lab's folder: --lab <folder> (tests/browser_kit.py lab <folder> setup makes one).")
LAB = kit.Lab(opt("--lab", ""), int(opt("--port", "8760")), int(opt("--cdp", "9376")), opt("--socket", f"agent-hub-access-{opt('--port', '8760')}"))
SHOTS = Path(opt("--shots", str(LAB.dir / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
LONG = "Sam's old work laptop in the study, the one with the cracked hinge"  # 40 at most once the hub has it
PLAN_SID = "a5e5c0d1"
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None, cookie="", ua="Mozilla/5.0 (Macintosh) Firefox/140.0"):
    """The hub as a program on this Mac (or another device, with its cookie): returns (status, json, set-cookie)."""
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    headers = {**(W if body is not None else H), "User-Agent": ua, **({"Cookie": f"hub_device={cookie}"} if cookie else {})}
    c.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = c.getresponse()
    raw = r.read()
    jar = re.search(r"hub_device=([^;]+)", r.getheader("Set-Cookie") or "")
    try:
        return r.status, json.loads(raw or b"{}"), jar.group(1) if jar else ""
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}, ""


def mode(word):
    (LAB.dir / "pair-mode").write_text(word)


def mac_code(before=""):
    """The code the stand-in dialog was given (it is never in an answer)."""
    path = LAB.dir / "pair-code.txt"
    kit.waited(lambda: path.exists() and path.read_text().strip() != before, 5)
    return path.read_text().strip() if path.exists() else ""


def pair_at_mac(ua):
    """A device paired at the Mac by a program: start, the code from the stand-in, finish. Returns its cookie."""
    old = (LAB.dir / "pair-code.txt").read_text().strip() if (LAB.dir / "pair-code.txt").exists() else ""
    s, got, _ = api("POST", "/api/access/pair/start", {}, ua=ua)
    if s != 200:
        raise SystemExit(f"pair/start answered {s}: {got}")
    s, done, jar = api("POST", "/api/access/pair/finish", {"pairing": got["pairing"], "code": mac_code(old)}, ua=ua)
    if s != 200 or not jar:
        raise SystemExit(f"pair/finish answered {s}: {done}")
    return jar


def pair_from(cookie, ua):
    """Another device paired with a code from a paired one (Pair another device). Returns its cookie."""
    s, give, _ = api("POST", "/api/access/pair/code", {}, cookie=cookie)
    if s != 200:
        raise SystemExit(f"pair/code answered {s}: {give}")
    s, done, jar = api("POST", "/api/access/pair/finish", {"code": give["code"]}, ua=ua)
    if s != 200 or not jar:
        raise SystemExit(f"pair/finish (a given code) answered {s}: {done}")
    return jar


def access(cookie=""):
    return api("GET", "/api/access", cookie=cookie)[1]


# ══ a plan that waits for the person (for its sheet): written as the hub writes it, through hub_orch ══
SEED_PLAN = r"""
import json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.getcwd())
import hub_base as base, hub_data as hub, hub_orch
sid, folder, roles = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
now = time.time()
tmux = [shutil.which("tmux", path=base.ENV["PATH"]) or "tmux", "-L", base.SOCKET_NAME]
subprocess.run(tmux + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
subprocess.run(tmux + ["-f", os.path.join(os.getcwd(), "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", "while :; do sleep 5; done # claude"], check=True)
time.sleep(2)
plan = {"summary": "A Designer first, then a Coder builds it, then a Reviewer checks it.", "why": "Three roles, one after another: each needs what the one before hands over.",
        "roles": [{"role": "designer", "does": "Works out the tide table's layout and every state.", "touches": ["docs/design/tides"], "done": "A mock-up of every state.", "after": []},
                  {"role": "coder", "does": "Builds the table from the mock-up, with its tests.", "touches": ["web/tides"], "done": "The table works and its tests pass.", "after": [1], "worktree": True},
                  {"role": "reviewer", "does": "Reads the change and tries it.", "touches": [], "done": "No finding left open.", "after": [2]}]}
o = hub_orch.Orch(base.STATE / "orch-seed" / sid)
shutil.rmtree(o.dir, ignore_errors=True)
o.dir.mkdir(parents=True)
team = [roles[r] for r in ("designer", "coder", "reviewer")]
hub_orch.write_json(o.path("team.json"), {"roles": team, "isolated": ["coder"], "missing": []})
hub_orch.write_json(o.path("roles.json"), {r["id"]: {"version": r["version"], "name": r["name"], "steps": [s["id"] for s in r["steps"]]} for r in team})
hub_orch.write_json(o.path("meta.json"), {"sid": sid, "project": "tidepool", "repo": folder, "folder": folder, "created": now - 3600, "mode": "", "brief": None, "ticked": [], "missing": [],
                                          "config": str(base.CONFIG), "small_plans": False})
o.path("brief.md").write_text("Show the tide table so a person reads the next high tide in five seconds.\n")
hub_orch._key(o.state, make=True)
hub_orch.write_json(o.path("plan.json"), {"versions": [{"n": 1, "at": now - 600, "by": "orchestrator", "plan": plan}]})
final = base.STATE / "orch" / sid
final.parent.mkdir(parents=True, exist_ok=True)
shutil.rmtree(final, ignore_errors=True)
os.replace(o.dir, final)
hub.META.mkdir(parents=True, exist_ok=True)
(hub.META / f"{sid}.json").write_text(json.dumps({"id": sid, "project": "tidepool", "repo": folder, "folder": folder, "title": "Tide table", "kind": "claude", "created": now - 3600, "orch": True}))
rec = hub.RECORDS / sid
rec.mkdir(parents=True, exist_ok=True)
(rec / "transcript.jsonl").write_text(json.dumps({"type": "user", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3500)), "message": {"role": "user", "content": "Tide table: make it readable at a glance."}}) + "\n")
"""


def seed_plan():
    api("POST", "/api/roles/starters", {})
    roles = {}
    for rid in ("designer", "coder", "reviewer"):
        one = api("GET", f"/api/roles/{rid}")[1]
        role = one.get("role") or {}
        roles[rid] = {"id": rid, "name": role.get("name"), "mark": role.get("mark"), "version": one.get("version"), "use_when": role.get("use_when"),
                      "steps": [{k: s.get(k) for k in ("id", "name", "do", "produces", "gate")} for s in role.get("steps") or []]}
    got = subprocess.run(["/usr/bin/python3", "-c", SEED_PLAN, PLAN_SID, str(LAB.home / "projects" / "tidepool"), json.dumps(roles)], cwd=kit.HUBDIR, env=LAB.env(), capture_output=True, text=True)
    if got.returncode:
        raise SystemExit(f"The plan couldn't be seeded: {got.stderr[-600:]}")
    kit.waited(lambda: (api("GET", f"/api/orch/{PLAN_SID}")[1].get("plan") or {}).get("state") == "waits", 10)


def fresh_lab():
    LAB.setup()
    LAB.stop()
    LAB.clear()
    LAB.state.mkdir(parents=True, exist_ok=True)
    print(LAB.start())
    api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the pages
    mode("")


def seed_paired():
    """Three devices paired by programs (one named at length), the protection on, a plan waiting, a request nobody
    finished. A browser that opens the lab isn't paired: it reads everything and changes nothing."""
    seed_plan()
    a = pair_at_mac("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Version/19.0 Mobile Safari/605.1")
    b = pair_from(a, "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) Firefox/140.0")
    s, view, _ = api("GET", "/api/access", cookie=b)
    mine = next(d for d in view["devices"] if d["this"])
    api("POST", f"/api/access/devices/{mine['id']}", {"name": LONG}, cookie=b)
    pair_from(a, "Mozilla/5.0 (iPad; CPU OS 19_0 like Mac OS X) Version/19.0 Safari/605.1")
    mode("notme")
    api("POST", "/api/access/pair/start", {}, ua="curl/8.7.1")
    kit.waited(lambda: any(x["how"] == "not-me" for x in access(a)["attempts"]), 5)
    mode("")
    return a


GALLERY = [("Settings › Access", "#/settings/access"), ("Its paired devices", "#/settings/access/paired"), ("Home", "#/"), ("A plan sheet", f"#/s/{PLAN_SID}/plan"),
           ("Settings › Sessions", "#/settings/sessions")]


if "--clear" in ARGV:
    LAB.setup()
    print(LAB.stop())
    print(LAB.clear())
    sys.exit(0)

if "--seed" in ARGV:
    which = ARGV[ARGV.index("--seed") + 1] if ARGV.index("--seed") + 1 < len(ARGV) and not ARGV[ARGV.index("--seed") + 1].startswith("--") else "paired"
    fresh_lab()
    if which == "none":
        print("Seeded: nothing paired, the protection off. Pair this browser on Settings › Access: the code the Mac would show is in")
        print(f"  {LAB.dir / 'pair-code.txt'}  (the stand-in dialog's; echo notme > {LAB.dir / 'pair-mode'} makes the next one say Not me)")
        print(f"  Settings › Access   {LAB.origin}/#/settings/access")
    else:
        seed_paired()
        print("Seeded: three devices paired by programs (one with a long name), the protection on, a plan waiting, one request refused at the Mac.")
        print("A browser that opens these isn't paired: the line says so before every answer, and a change it sends is refused with the line under it.")
        print(f"Press Pair this browser, then Show the code on its screen: the code is in {LAB.dir / 'pair-code.txt'}. Type a wrong one for the wrong-code state;")
        print("leave it 2 minutes for the one that ran out. Once paired: rename, remove (Undo), Remove all others, Pair another device.")
        for name, hash_ in GALLERY:
            print(f"  {name:24} {LAB.origin}/{hash_}")
    print(f"(sign-in header Tailscale-User-Login: {kit.LOGIN})")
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
REGION = ".pd-section, .pd-pair, .pd-need-box"
SECTION = "document.querySelector('.pd-section [data-key=pd-this]')"


def tab(width=1440, mobile=False, **kw):
    return br.tab(width, 844 if mobile else 900, mobile=mobile, **kw)


def look(hash_, ready=SECTION, width=1440, mobile=False, **kw):
    c = tab(width, mobile, **kw)
    br.load(c, hash_, ready)
    time.sleep(0.6)
    return c


def shot(c, name):
    c.shot(SHOTS / f"{name}.png")


def shared(c, label, region=REGION, light_too=True, allow_bad=()):
    c.call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)  # a hovered button wears its hover colours
    time.sleep(0.3)
    # A refusal the page asked for on purpose is a failed request and a console line: both allowed, nothing else.
    errs = [e for e in kit.page_errors(c, allow_bad) if not (allow_bad and re.search(r"status of (403|409)", e))]
    check(f"{label}: no error, exception, CSP violation or failed request", not errs, errs)
    check(f"{label}: nothing scrolls sideways", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, innerWidth]"))
    for light in ((False, True) if light_too else (False,)):
        kit.set_theme(c, light)
        miss = kit.contrast(c, region)
        check(f"{label}: text is 4.5:1 or more ({'light' if light else 'dark'})", not miss, miss)
    kit.set_theme(c, False)


def text(c, sel):
    return c.js(f"(document.querySelector({json.dumps(sel)}) || {{}}).innerText || ''") or ""


def focus_key(c):
    return c.js("document.activeElement && document.activeElement.dataset && document.activeElement.dataset.key || ''")


def type_code(c, digits):
    c.js("(() => { const f = document.querySelector('[data-key=pd-code]'); f.focus(); f.select(); })()")
    c.type(digits)
    time.sleep(0.4)


def browser_cookie(c):
    got = c.call("Network.getCookies", urls=[LAB.origin]).get("cookies", [])
    return next((x["value"] for x in got if x["name"] == "hub_device"), "")


def forget_cookie(c):
    c.call("Network.deleteCookies", name="hub_device", url=LAB.origin)


def give_cookie(c, value):
    c.call("Network.setCookie", name="hub_device", value=value, url=LAB.origin, httpOnly=True, sameSite="Strict", path="/")


def nowhere(code):
    """Where a code must never be: the hub's log and its state folder (answers are checked where they are made)."""
    found = []
    if code and code in (LAB.dir / "hub.log").read_text(errors="replace"):
        found.append("hub.log")
    for p in LAB.state.rglob("*"):
        if p.is_file() and p.stat().st_size < 2_000_000 and code and code in p.read_text(errors="replace"):
            found.append(str(p.relative_to(LAB.state)))
    return found


try:
    seed_plan()
    # ── nothing paired: the section, and nothing anywhere else ──
    c = look("#/")
    c.wait("document.querySelector('#view .hm-main, #view main, #view')", 5)
    time.sleep(1.5)
    check("nothing paired: Home has no line about pairing, and asked nothing of /api/access", not c.js("!!document.querySelector('.pd-need, .pd-need-box')") and not [u for u in c.requests if "/api/access" in u], [u for u in c.requests if "/api/access" in u])
    br.close(c)
    c = look(f"#/s/{PLAN_SID}/plan", "document.querySelector('[data-key=plan-approve]')")
    check("nothing paired: the plan sheet's answers are as before (no line, Approve not held back)", not c.js("!!document.querySelector('.pd-need-box')") and c.js("document.querySelector('[data-key=plan-approve]').getAttribute('aria-disabled')") is None,
          c.js("document.querySelector('[data-key=plan-approve]').outerHTML.slice(0, 200)"))
    br.close(c)
    c = look("#/settings/access")
    words = text(c, ".pd-section")
    check("Settings › Access: the heading, This browser: Not paired, and Pair this browser", "Paired devices" in words and "Not paired." in words and text(c, "[data-key=pd-this]") == "Pair this browser", words[:400])
    check("…why, in one sentence, while nothing is paired", "A program on this Mac that runs as you could answer a plan in your name" in words, words[:400])
    check("…the switch is off and can't be pressed: Off until a device is paired", c.js("document.querySelector('[data-key=pd-switch]').getAttribute('aria-checked')") == "false"
          and c.js("document.querySelector('[data-key=pd-switch]').getAttribute('aria-disabled')") == "true" and "Off until a device is paired. Pairing the first one turns it on." in words, words)
    check("…the switch is named Changes only from paired devices", c.js("(() => { const s = document.querySelector('[data-key=pd-switch]'); return document.getElementById(s.getAttribute('aria-labelledby')).textContent; })()") == "Changes only from paired devices")
    check("…no list, no Remove all others, no stray null or undefined", not c.js("!!document.querySelector('.pd-list, [data-key=pd-others]')") and not re.search(r"\b(null|undefined|NaN)\b", words), words)
    check("…the page's own note: those five are set by install.sh", "set by install.sh; run it again to change them." in text(c, "#view"))
    c.click("[data-key=pd-switch]")
    time.sleep(0.6)
    check("…pressing the switch does nothing (no request, still off)", c.js("document.querySelector('[data-key=pd-switch]').getAttribute('aria-checked')") == "false" and not api("GET", "/api/access")[1]["on"])
    shot(c, "none-paired-1440")
    shared(c, "nothing paired at 1440")

    # ── the pairing block: a code on the Mac's screen ──
    c.click("[data-key=pd-this]")
    check("Pair this browser opens the block under its row, and says so (aria-expanded)", c.wait("!!document.querySelector('.pd-pair') && document.querySelector('[data-key=pd-this]').getAttribute('aria-expanded') === 'true'", 4)
          and c.js("document.querySelector('[data-key=pd-this-row]').nextElementSibling === document.querySelector('.pd-pair')"))
    code1 = mac_code()
    check("…the Mac shows a code (the stand-in has it), and the page says where to type it", len(code1) == 6 and c.wait("(document.querySelector('.pd-pair')?.innerText || '').includes('The Mac is showing 6 digits')", 4), text(c, ".pd-pair"))
    shown = json.loads((LAB.dir / "pair-shown.jsonl").read_text().splitlines()[-1])
    check("…the dialog's words: the browser named as a claim, If you didn't just ask to pair, Not me and Done", "asked for it at" in shown["sentence"] and shown["sentence"].startswith("\u201c") and "If you didn't just ask to pair" in shown["small"] and shown["buttons"] == ["Not me", "Done"], shown)
    check("…the code is never on the page, in an answer, the log or the state folder", code1 not in (c.js("document.documentElement.outerHTML") or "") and not nowhere(code1), nowhere(code1))
    check("…the focus is in the code field, a single field for 6 digits with one-time-code", focus_key(c) == "pd-code" and c.js("document.querySelector('[data-key=pd-code]').autocomplete") == "one-time-code" and c.js("document.querySelector('[data-key=pd-code]').inputMode") == "numeric")
    got = kit.poll_keeps(c, "[data-key=pd-code]", "settingsData.values = { ...settingsData.values, sound: 'poll-' + Date.now() }; window.dispatchEvent(new Event('hub:settings'))", text="41")
    check("…the code field keeps its digits and the focus while Settings refills on a poll (kit.poll_keeps)", got is None, got)
    c.js("(() => { const f = document.querySelector('[data-key=pd-code]'); f.value = ''; f.dispatchEvent(new Event('input')); f.focus(); })()")
    check("…the field is named by the block's title", c.js("document.getElementById(document.querySelector('[data-key=pd-code]').getAttribute('aria-labelledby').split(' ')[0]).textContent") == "Type the code on your Mac's screen")
    c.type("418")
    check("…typed digits are grouped 3 and 3 as you type", c.js("document.querySelector('[data-key=pd-code]').value") == "418", c.js("document.querySelector('[data-key=pd-code]').value"))
    c.type("2")
    check("…418 2 after the fourth", c.js("document.querySelector('[data-key=pd-code]').value") == "418 2", c.js("document.querySelector('[data-key=pd-code]').value"))
    shot(c, "code-entry-1440")
    shared(c, "code entry at 1440")
    wrong = "000000" if code1 != "000000" else "111111"
    type_code(c, wrong)
    check("a wrong code, sent by itself at six digits: That isn't the code. 2 tries left.", c.wait("(document.querySelector('.pd-err')?.innerText || '').includes(\"That isn't the code. 2 tries left.\")", 4), text(c, ".pd-pair"))
    check("…the field says it is wrong, keeps the focus, its digits selected", c.js("document.querySelector('[data-key=pd-code]').getAttribute('aria-invalid')") == "true" and focus_key(c) == "pd-code"
          and c.js("(() => { const f = document.querySelector('[data-key=pd-code]'); return f.selectionEnd - f.selectionStart; })()") == 7)
    check("…the message is read out (role=alert)", c.js("!!document.querySelector('.pd-err [role=alert]')"))
    shot(c, "wrong-code-1440")
    shared(c, "a wrong code at 1440", allow_bad=(r"/api/access/pair/finish",))
    c.key("Escape")
    check("Esc cancels: the block goes, the focus is back on Pair this browser", c.wait("!document.querySelector('.pd-pair') && document.activeElement?.dataset?.key === 'pd-this'", 3), focus_key(c))
    check("…the dialog was closed (close sent to the stand-in)", kit.waited(lambda: (LAB.dir / "pair-closed.log").exists(), 4))
    check("…and the request left a line: cancelled, after a wrong try", kit.waited(lambda: any(x["how"] == "cancelled" and x.get("wrong") == 1 for x in access()["attempts"]), 4), access()["attempts"][:2])
    br.close(c)

    # ── a code that ran out (the page's own start and poll, faked: the hub's run of requests that went nowhere stays short) ──
    fake = "(() => { const real = window.fetch; window.fetch = (u, o) => String(u).includes('/api/access/pair/start') ? Promise.resolve(new Response(JSON.stringify({ pairing: 'made-up-pairing', until: Date.now() / 1000 + 120, claim: 'Chrome on Mac' }), { status: 200, headers: { 'Content-Type': 'application/json' } })) : String(u).includes('/api/access/pair/poll/') ? Promise.resolve(new Response(JSON.stringify({ state: 'ran-out', until: Date.now() / 1000 - 1 }), { status: 200, headers: { 'Content-Type': 'application/json' } })) : real(u, o); })();"
    c = tab(init=fake)
    br.load(c, "#/settings/access", SECTION)
    time.sleep(0.5)
    c.click("[data-key=pd-this]")
    check("ran out: That code ran out at HH:MM. Nothing was paired., with Show a new code", c.wait("/That code ran out at \\d\\d:\\d\\d\\. Nothing was paired\\./.test(document.querySelector('.pd-err')?.innerText || '')", 8) and text(c, ".pd-err .btn") == "Show a new code", text(c, ".pd-pair"))
    check("…the focus is on Show a new code", c.wait("document.activeElement?.dataset?.key === 'pd-again'", 2), focus_key(c))
    check("…a dead code: \"The Mac is showing 6 digits…\" and \"It works until\" are gone, only what happened stays", not re.search(r"The Mac is showing|It works until", text(c, ".pd-pair")), text(c, ".pd-pair"))
    shot(c, "ran-out-1440")
    shared(c, "a code that ran out at 1440")
    c.key("Escape")
    br.close(c)

    # ── three wrong codes, as the hub answers them (faked here, so the hub's wait stays out of the rest) ──
    fake3 = "(() => { const real = window.fetch; window.fetch = (u, o) => String(u).includes('/api/access/pair/start') ? Promise.resolve(new Response(JSON.stringify({ pairing: 'made-up-pairing', until: Date.now() / 1000 + 120, claim: 'Chrome on Mac' }), { status: 200, headers: { 'Content-Type': 'application/json' } })) : String(u).includes('/api/access/pair/finish') ? Promise.resolve(new Response(JSON.stringify({ error: 'Three wrong codes, so that code is cancelled. You can ask for a new code at 23:59.', cancelled: true, again_at: Date.now() / 1000 + 60 }), { status: 409, headers: { 'Content-Type': 'application/json' } })) : real(u, o); })();"
    c = tab(init=fake3)
    br.load(c, "#/settings/access", SECTION)
    time.sleep(0.5)
    c.click("[data-key=pd-this]")
    c.wait("(document.querySelector('.pd-pair')?.innerText || '').includes('The Mac is showing 6 digits')", 4)
    type_code(c, "123456")
    check("three wrong: that code is cancelled; the where and until lines are gone; Ask for a new code held back until then",
          c.wait("(document.querySelector('.pd-err')?.innerText || '').includes('that code is cancelled')", 4) and not re.search(r"The Mac is showing|It works until", text(c, ".pd-pair"))
          and c.js("document.querySelector('.pd-err .btn')?.getAttribute('aria-disabled')") == "true", text(c, ".pd-pair"))
    c.key("Escape")
    br.close(c)

    # ── a reload withdraws the code the page asked for ──
    c = look("#/settings/access")
    old = mac_code()
    closes = len((LAB.dir / "pair-closed.log").read_text().splitlines()) if (LAB.dir / "pair-closed.log").exists() else 0
    c.click("[data-key=pd-this]")
    mac_code(old)
    c.wait("(document.querySelector('.pd-pair')?.innerText || '').includes('The Mac is showing 6 digits')", 4)
    c.call("Page.reload")
    check("a reload withdraws the code: the hub records it cancelled and closes the Mac's dialog",
          kit.waited(lambda: access()["attempts"] and access()["attempts"][0]["how"] == "cancelled", 6) and kit.waited(lambda: len((LAB.dir / "pair-closed.log").read_text().splitlines()) > closes, 4), access()["attempts"][:2])
    br.close(c)

    # ── the first pairing ──
    c = look("#/settings/access")
    old = mac_code()
    c.click("[data-key=pd-this]")
    code = mac_code(old)
    c.wait("(document.querySelector('.pd-pair')?.innerText || '').includes('The Mac is showing 6 digits')", 4)
    type_code(c, code)
    check("the right code: paired, the block closes, This browser is paired", c.wait("!document.querySelector('.pd-pair') && (document.querySelector('[data-key=pd-this-row]')?.innerText || '').includes('Paired ')", 6), text(c, ".pd-section"))
    check("…the toast: Paired as “…”. Changes now come only from paired devices.", c.wait("/^Paired as \u201c.+\u201d\\. Changes now come only from paired devices\\./.test(document.getElementById('toast')?.innerText || '')", 3), text(c, "#toast"))
    check("…the first pairing turned the switch on", c.wait("document.querySelector('[data-key=pd-switch]')?.getAttribute('aria-checked') === 'true'", 3) and access(browser_cookie(c))["on"])
    check("…the cookie is HttpOnly and SameSite=Strict", (lambda k: bool(k) and k[0]["httpOnly"] and k[0]["sameSite"] == "Strict")([x for x in c.call("Network.getCookies", urls=[LAB.origin]).get("cookies", []) if x["name"] == "hub_device"]))
    check("…one device listed, tagged This browser; the button is now Pair another device", c.js("document.querySelectorAll('.pd-dev').length") == 1 and text(c, ".pd-dev .tag") == "This browser" and text(c, "[data-key=pd-this]") == "Pair another device")
    check("…the focus is on This browser's button", c.wait("document.activeElement?.dataset?.key === 'pd-this'", 3), focus_key(c))
    check("…the dialog closed by itself once the code was used", kit.waited(lambda: len((LAB.dir / "pair-closed.log").read_text().splitlines()) >= 2, 4))
    check("…the code is nowhere: not the page, the log, the state folder", code not in (c.js("document.documentElement.outerHTML") or "") and not nowhere(code), nowhere(code))
    check("…a request that ended in a pairing leaves no line", not any(x["how"] not in ("cancelled", "replaced", "ran-out") for x in access()["attempts"]), access()["attempts"])
    mine = browser_cookie(c)
    br.close(c)

    # ── three devices, one named at length ──
    tablet = pair_from(mine, "Mozilla/5.0 (iPad; CPU OS 19_0 like Mac OS X) Version/19.0 Safari/605.1")
    laptop = pair_from(mine, "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) Firefox/140.0")
    lid = next(d["id"] for d in access(laptop)["devices"] if d["this"])
    api("POST", f"/api/access/devices/{lid}", {"name": LONG}, cookie=laptop)
    hostile = '<img src=x onerror="window.__pwned=1">'
    tid = next(d["id"] for d in access(tablet)["devices"] if d["this"])
    api("POST", f"/api/access/devices/{tid}", {"name": hostile}, cookie=tablet)
    for width, mobile in ((1440, False), (1024, False), (900, False), (390, True), (320, True)):
        c = look("#/settings/access/paired", width=width, mobile=mobile)
        shot(c, f"three-devices-{width}")
        shared(c, f"three devices at {width}")
        if width == 1440:
            check("three devices: each with its name, when paired and last used; This browser first", c.js("document.querySelectorAll('.pd-dev').length") == 3 and c.js("!!document.querySelector('.pd-dev:first-child .tag')")
                  and all(("Paired " in t and ("Last used" in t or "Not used yet" in t)) for t in c.js("[...document.querySelectorAll('.pd-dev')].map(d => d.innerText)")), c.js("[...document.querySelectorAll('.pd-dev')].map(d => d.innerText)"))
            check("…the long name is kept at 40 characters and wraps, nothing cut off sideways", LONG[:40].rstrip(" ,") + "\n" in text(c, ".pd-list") + "\n" and LONG not in text(c, ".pd-list")
                  and c.js("[...document.querySelectorAll('.pd-dev-t')].every(e => e.scrollWidth <= e.clientWidth + 1)"), text(c, ".pd-list"))
            check("…a name made of markup is text, and nothing in it ran", not kit.hostile_ok(c, ".pd-list", [hostile]), kit.hostile_ok(c, ".pd-list", [hostile]))
            check("#/settings/access/paired: the heading is in view and has the focus", c.js("document.activeElement?.id") == "paired" and c.js("(() => { const r = document.getElementById('paired').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"), c.js("[document.activeElement?.id, document.getElementById('paired').getBoundingClientRect().top]"))
            check("…Rename and Remove are named for their device", c.js(f"document.querySelector('[data-key=\"pd-remove:{lid}\"]').getAttribute('aria-label')").startswith("Remove Sam's"))
        br.close(c)
    # The switch keeps its calm size and takes a 44 px touch through its ::before (app.css, as every switch in the hub):
    # measured by what a touch 15 px above and below its middle lands on.
    bad = kit.widths_ok(br, "#/settings/access", SECTION, REGION)
    for width in list(bad):
        bad[width]["small"] = [x for x in bad[width].get("small", []) if x[0] != "pd-switch"]
        if not bad[width]["small"]:
            bad[width].pop("small")
        if not bad[width]:
            bad.pop(width)
    check("#/settings/access at 390 and 320, both themes: nothing sideways, every target 44 px", not bad, bad)
    c = look("#/settings/access", width=390, mobile=True)
    c.js("document.querySelector('[data-key=pd-switch]').scrollIntoView({ block: 'center' })")
    time.sleep(0.3)
    hit = c.js("(() => { const s = document.querySelector('[data-key=pd-switch]'); const r = s.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2; return [-21, 21].every(d => document.elementFromPoint(x, y + d) === s) && [-21, 21].every(d => document.elementFromPoint(x + d, y) === s || r.width + 16 < 44); })()")
    check("…the switch takes a touch 21 px above and below its middle (a 44 px target)", hit, c.js("document.querySelector('[data-key=pd-switch]').getBoundingClientRect().toJSON()"))
    br.close(c)

    # ── rename, remove and Undo, remove all others ──
    c = look("#/settings/access")
    c.click(f'[data-key="pd-rename:{tid}"]')
    check("Rename: a field with the name, focused and selected", c.wait("document.activeElement?.dataset?.key === 'pd-rename-field'", 3) and c.js("document.activeElement.value") == hostile[:40])
    c.js("document.activeElement.select()")
    c.type("Kitchen iPad")
    c.key("Enter")
    check("…Enter saves it; the focus goes back to its Rename", c.wait(f"(document.querySelector('[data-key=\"pd-dev:{tid}\"]')?.innerText || '').includes('Kitchen iPad') && document.activeElement?.dataset?.key === 'pd-rename:{tid}'", 4), focus_key(c))
    c.click(f'[data-key="pd-rename:{tid}"]')
    c.wait("document.activeElement?.dataset?.key === 'pd-rename-field'", 3)
    c.key("Escape")
    check("…Esc in the field cancels, the section stays", c.wait(f"document.activeElement?.dataset?.key === 'pd-rename:{tid}' && !!document.querySelector('.pd-section')", 3), focus_key(c))
    c.click(f'[data-key="pd-remove:{tid}"]')
    check("Remove (not the last): at once, with Removed “Kitchen iPad”. and Undo", c.wait("(document.getElementById('toast')?.innerText || '').startsWith('Removed \u201cKitchen iPad\u201d.') && !!document.querySelector('[data-key=pd-undo]')", 4)
          and c.wait("document.querySelectorAll('.pd-dev').length === 2", 3), text(c, "#toast"))
    check("…the focus moves to the next row's Remove", c.wait("(document.activeElement?.dataset?.key || '').startsWith('pd-remove:')", 3), focus_key(c))
    check("…the removed device can't change anything", api("PUT", "/api/settings", {"sound": "chime"}, cookie=tablet)[0] == 403)
    shot(c, "removed-undo-1440")
    c.click("[data-key=pd-undo]")
    check("Undo: put back, exactly (the same id, its cookie works again)", c.wait(f"!!document.querySelector('[data-key=\"pd-dev:{tid}\"]')", 4) and access(tablet)["paired"], access(tablet).get("paired"))
    c.click("[data-key=pd-others]")
    check("Remove all others: asks first, naming them, the focus on Keep them", c.wait("!!document.querySelector('[data-key=pd-confirm-others]') && document.activeElement?.dataset?.key === 'pd-others-keep'", 3)
          and "Remove 2 devices?" in text(c, "[data-key=pd-confirm-others]") and "Kitchen iPad" in text(c, "[data-key=pd-confirm-others]"), text(c, "[data-key=pd-confirm-others]"))
    shot(c, "remove-others-1440")
    c.click("[data-key=pd-others-keep]")
    check("…Keep them: nothing removed, the focus back on Remove all others", c.wait("!document.querySelector('[data-key=pd-confirm-others]') && document.activeElement?.dataset?.key === 'pd-others'", 3) and len(access(mine)["devices"]) == 3, focus_key(c))
    c.click("[data-key=pd-others]")
    c.wait("document.activeElement?.dataset?.key === 'pd-others-keep'", 3)
    c.key("Escape")
    check("…Esc in that confirm does what Keep them does: closed, the focus on Remove all others, still on Settings › Access",
          c.wait("!document.querySelector('[data-key=pd-confirm-others]') && document.activeElement?.dataset?.key === 'pd-others'", 3) and c.js("location.hash").startswith("#/settings/access") and len(access(mine)["devices"]) == 3, [focus_key(c), c.js("location.hash")])
    got = kit.press_survives(c, "[data-key=pd-others]", "hubAccess.refresh()", "!!document.querySelector('[data-key=pd-confirm-others]')")
    check("…a press on Remove all others survives a poll that redraws the section (kit.press_survives)", got is None, got)
    c.click("[data-key=pd-others-keep]")
    c.click(f'[data-key="pd-rename:{tid}"]')
    c.wait("document.activeElement?.dataset?.key === 'pd-rename-field'", 3)
    got = kit.poll_keeps(c, "[data-key=pd-rename-field]", "settingsData.values = { ...settingsData.values, sound: 'poll-' + Date.now() }; window.dispatchEvent(new Event('hub:settings')); hubAccess.refresh()", text=" 2")
    check("…the rename field keeps its words and the focus while the page and the section poll (kit.poll_keeps)", got is None, got)
    c.key("Escape")

    # ── Pair another device ──
    c.click("[data-key=pd-this]")
    check("Pair another device: a code, said digit by digit to a screen reader, not selectable", c.wait("!!document.querySelector('[data-key=pd-shown]')", 4)
          and re.fullmatch(r"\d \d \d, \d \d \d", c.js("document.querySelector('[data-key=pd-shown]').getAttribute('aria-label')") or "") and c.js("getComputedStyle(document.querySelector('[data-key=pd-shown]')).userSelect") == "none",
          c.js("document.querySelector('[data-key=pd-shown]')?.outerHTML"))
    given = c.js("document.querySelector('[data-key=pd-shown]').textContent").replace(" ", "")
    shot(c, "pair-another-1440")
    shared(c, "Pair another device at 1440")
    s, done, phone = api("POST", "/api/access/pair/finish", {"code": given}, ua="Mozilla/5.0 (Linux; Android 16) Chrome/140.0 Mobile")
    check("…typed on the other device, it is paired; the block says so and the list has it", s == 200 and c.wait("(document.querySelector('.pd-give')?.innerText || '').startsWith('Paired: \u201c')", 5) and c.wait("document.querySelectorAll('.pd-dev').length === 4", 4), (s, done))
    time.sleep(1.0)
    check("…while that line shows, the focus is on it and not on the page's body", c.js("document.activeElement?.classList?.contains('pd-done') || !!document.activeElement?.closest?.('.pd-give')"), c.js("document.activeElement?.tagName"))
    check("…the \"Paired: …\" line goes after a few seconds and the focus is back on Pair another device", c.wait("!document.querySelector('.pd-give') && document.activeElement?.dataset?.key === 'pd-this'", 9), focus_key(c))
    pid = next(d["id"] for d in access(phone)["devices"] if d["this"])
    api("DELETE", f"/api/access/devices/{pid}", {}, cookie=mine)
    br.close(c)

    # ── this browser unpaired, the protection on ──
    c = tab()
    forget_cookie(c)
    br.load(c, "#/", "document.querySelector('#view')")
    check("unpaired, protection on: Home's line says it can read everything and change nothing", c.wait("(document.querySelector('[data-key=pd-need-home]')?.innerText || '').includes(\"This browser isn't paired: it can read everything and change nothing.\")", 6), text(c, "#view")[:300])
    shot(c, "unpaired-home-1440")
    shared(c, "unpaired, on Home at 1440")
    br.close(c)
    c = tab()
    br.load(c, f"#/s/{PLAN_SID}/plan", "document.querySelector('[data-key=plan-approve]') && document.querySelector('.pd-need-box')")
    time.sleep(0.6)
    check("a plan sheet: the line above the answers, before any press", c.js("(() => { const n = document.querySelector('.pd-need-box'), a = document.querySelector('[data-key=plan-approve]'); return !!n && !!(n.compareDocumentPosition(a) & 4); })()")
          and "so it can read this and not answer it" in text(c, "dialog .pd-need"), text(c, "dialog")[:400])
    check("…Approve and Work alone are held back (aria-disabled)", c.js("document.querySelector('[data-key=plan-approve]').getAttribute('aria-disabled')") == "true" and c.js("document.querySelector('[data-key=plan-alone]').getAttribute('aria-disabled')") == "true")
    check("…the line is in the sticky foot, above the answers", c.js("!!document.querySelector('.or-acts-foot > .pd-need-box')"))
    check("…the sheet opens with the focus on Pair this browser", c.wait("document.activeElement?.dataset?.key === 'pd-need-pair'", 3), focus_key(c))
    check("…\"Or say what to change\" is dimmed and read-only, its send arrow held back", c.js("document.querySelector('[data-key=plan-words]').readOnly") and c.js("!!document.querySelector('.qa-words[data-locked]')")
          and c.js("document.querySelector('[data-key=plan-say]').getAttribute('aria-disabled')") == "true")
    c.js("document.querySelector('[data-key=plan-approve]').focus()")
    time.sleep(0.5)
    c.key("1")
    check("…the key 1 answers nothing: the focus goes to Pair this browser, the plan still waits", c.wait("document.activeElement?.dataset?.key === 'pd-need-pair'", 3) and (api("GET", f"/api/orch/{PLAN_SID}")[1].get("plan") or {}).get("state") == "waits", focus_key(c))
    c.js("document.querySelector('[data-key=plan-approve]').click()")
    time.sleep(0.6)
    check("…a click on Approve answers nothing either", (api("GET", f"/api/orch/{PLAN_SID}")[1].get("plan") or {}).get("state") == "waits")
    shot(c, "unpaired-plan-1440")
    shared(c, "unpaired, a plan sheet at 1440", region=".pd-need-box, dialog")
    s, refused, _ = api("POST", f"/api/orch/{PLAN_SID}/plan", {"action": "approve", "version": 1})
    check("…and the server refuses a program's Approve: 403, unpaired", s == 403 and refused.get("unpaired") is True, (s, refused))
    br.close(c)
    UNCOVERED = """(() => { const out = []; for (const k of ['pd-code', 'pd-pair-go', 'pd-pair-cancel', 'pd-show-mac']) { const e = document.querySelector(`[data-key=${k}]`); if (!e) { out.push(k + ': missing'); continue; }
      e.scrollIntoView({ block: 'nearest' }); const r = e.getBoundingClientRect(), x = r.left + Math.min(r.width / 2, 20), y = r.top + r.height / 2; const at = document.elementFromPoint(x, y);
      if (!(at === e || e.contains(at) || (at && at.closest('.pd-pair') === e.closest('.pd-pair')))) out.push(k + ': under ' + (at ? at.className || at.tagName : 'nothing')); } return out; })()"""
    FOOT = "(document.querySelector('.or-sheet .or-acts-foot') || document.querySelector('.or-acts-foot'))"  # the sheet's own (a phone also has the plan in the chat under it)
    for width, height, mobile in ((1440, 900, False), (390, 844, True), (320, 640, True)):
        c = br.tab(width, height, mobile=mobile)
        br.load(c, f"#/s/{PLAN_SID}/plan", f"{FOOT}?.querySelector('.pd-need-box')")
        time.sleep(0.6)
        c.js(f"{FOOT}.querySelector('[data-key=pd-need-pair]').dataset.probe = 'sheet-pair'")
        check(f"a plan sheet at {width}x{height}: the line and Pair this browser are in the sheet's foot, in view and on top when it opens",
              c.js("(() => { const e = document.querySelector('[data-probe=sheet-pair]'), b = e.getBoundingClientRect(), at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return b.top >= 0 && b.bottom <= innerHeight && (at === e || e.contains(at)); })()"))
        check(f"…at {width}x{height} the focus starts on that Pair this browser", c.wait("document.activeElement?.dataset?.probe === 'sheet-pair'", 3), focus_key(c))
        if width != 1440:
            shot(c, f"unpaired-plan-{width}")
            shared(c, f"unpaired, a plan sheet at {width}", region=".pd-need-box")
        (c.tap if mobile else c.click)("[data-probe=sheet-pair]")  # a phone's is a touch
        c.wait("!!document.querySelector('.pd-pair [data-key=pd-code]')", 4)
        time.sleep(0.4)
        check(f"…the block open at {width}x{height}: the foot lets go, and the field, Pair, Cancel and Show the code are not covered", c.js(f"getComputedStyle({FOOT}).position") == "static" and not c.js(UNCOVERED), [c.js(f"getComputedStyle({FOOT}).position"), c.js(UNCOVERED)])
        shot(c, f"unpaired-plan-pair-open-{width}")
        br.close(c)

    # ── a session unpaired: the terminal only watches, the message box says so above it ──
    c = tab()
    br.load(c, f"#/s/{PLAN_SID}", "!!document.querySelector('.term')")
    c.wait("!!document.querySelector('.term-need:not([hidden]) .pd-need')", 8)
    check("a session's terminal, unpaired: the line over its foot says it can't write to a session, with Pair this browser",
          "This browser isn't paired, so it can't write to a session." in text(c, ".term-need") and c.js("!!document.querySelector('.term-need [data-key=pd-need-pair]')"), text(c, ".term"))
    c.js("document.querySelector('.term .xterm-helper-textarea')?.focus()")
    c.type("zqzq")
    time.sleep(0.8)
    pane = subprocess.run(["tmux", "-L", LAB.socket, "capture-pane", "-p", "-t", f"hub-{PLAN_SID}"], capture_output=True, text=True).stdout
    check("…what it types never reaches the session", "zqzq" not in pane, pane[-300:])
    shot(c, "unpaired-terminal-1440")
    if c.js(f"!!document.getElementById('view-{PLAN_SID}-chat')"):
        c.js(f"document.getElementById('view-{PLAN_SID}-chat').click()")
        if c.wait(f"!!document.querySelector('#chat-{PLAN_SID} .chat-need .pd-need')", 6):
            check("…the chat's message box: the line directly above the box, the box read-only",
                  c.js(f"(() => {{ const v = document.querySelector('#chat-{PLAN_SID}'), n = v.querySelector('.chat-need'), r = v.querySelector('.chat-row'); return n.nextElementSibling === r && v.querySelector('.chat-row textarea').readOnly; }})()")
                  and "can't write to a session" in text(c, f"#chat-{PLAN_SID} .chat-need"))
            c.js(f"(() => {{ const t = document.querySelector('#chat-{PLAN_SID} .chat-row textarea'); t.focus(); }})()")
            c.key("Enter")
            check("…Return in the box sends nothing: the focus goes to that line's Pair this browser, nothing at the top of the page",
                  c.wait(f"document.activeElement?.closest('#chat-{PLAN_SID} .chat-need') && document.activeElement.dataset.key === 'pd-need-pair'", 3) and not c.js("!!document.querySelector('[data-key=pd-need-after]')"), focus_key(c))
            shot(c, "unpaired-message-box-1440")
            shared(c, "unpaired, a session's chat at 1440", region=".chat-need, .term-need")
        else:
            check("…the chat's message box shows the line", False, text(c, f"#chat-{PLAN_SID}")[:300])
    br.close(c)
    bad = kit.settings_late(br, "#/settings/access", "document.querySelector('.pd-section [data-key=pd-switch]')?.getAttribute('aria-checked') === 'false' ? 'the switch drawn off' : ''",
                            "document.querySelector('.pd-section [data-key=pd-switch]')?.getAttribute('aria-checked') === 'true'")
    check("Settings › Access with /api/settings late (kit.settings_late): the switch is never drawn off while the protection is on", not bad, bad)
    c = look("#/settings/access")
    words = text(c, ".pd-section")
    check("Settings › Access unpaired: Not paired. It can read everything here and change nothing.; the switch says only a paired browser can change it",
          "Not paired. It can read everything here and change nothing." in words and "Only a paired browser can change this." in words and c.js("document.querySelector('[data-key=pd-switch]').getAttribute('aria-disabled')") == "true", words[:500])
    check("…the list is shown without Rename or Remove", c.js("document.querySelectorAll('.pd-dev').length") == 3 and not c.js("!!document.querySelector('[data-key^=pd-remove], [data-key^=pd-rename], [data-key=pd-others]')"))
    check("…no settings line under Access's lead: the section says it, so Pair this browser shows once", not c.js("!!document.querySelector('[data-key=pd-need-settings]')") and c.js("[...document.querySelectorAll('#view button')].filter(b => b.textContent.trim() === 'Pair this browser').length") == 1)
    br.close(c)
    c = look("#/settings/sessions", "!!document.querySelector('[data-key=pd-need-settings]')")
    check("…every other Settings page has it under its lead", "settings can be read here, not changed" in text(c, "[data-key=pd-need-settings]"))
    br.close(c)
    # A memory change on Dreams: its press is in the card's .dr-acts or the .applybar; the refusal's line goes under it, not
    # at the top of the page (decision 174). Drawn here as the page draws them, and sent a write the hub refuses.
    c = look("#/", "!!document.querySelector('#view .rv-line')")
    c.js("""(() => { const card = hubKit.h('section', { class: 'rv-sheet dr-card' }, hubKit.h('p', {}, 'One change'), hubKit.h('div', { class: 'dr-acts' }, hubKit.h('button', { class: 'btn', type: 'button', 'data-key': 'probe-yes', onclick: () => fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: '{}' }) }, 'Do it')));
      document.getElementById('view').append(card, hubKit.h('div', { class: 'applybar' }, hubKit.h('button', { class: 'btn', type: 'button', 'data-key': 'probe-apply', onclick: () => fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: '{}' }) }, 'Apply'))); })()""")
    for key, place in (("probe-yes", ".dr-acts"), ("probe-apply", ".applybar")):
        c.js(f"(() => {{ const b = document.querySelector('[data-key={key}]'); b.focus(); b.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true }})); b.click(); }})()")  # the page's own bar may sit over the card here
        check(f"a memory change on Dreams refused ({place}): the line goes right under the pressed control, the focus on Pair this browser",
              c.wait(f"(() => {{ const n = document.querySelector('[data-key=pd-need-after]')?.closest('.pd-need-box'); return !!n && !!n.previousElementSibling && n.previousElementSibling.matches('{place}') && document.activeElement?.dataset?.key === 'pd-need-pair'; }})()", 5),
              [c.js("document.querySelector('[data-key=pd-need-after]')?.closest('.pd-need-box')?.previousElementSibling?.className"), focus_key(c)])
    br.close(c)
    c = look("#/settings/sessions", "[...document.querySelectorAll('.set-row')].some(r => r.innerText.includes('Give each session its own worktree'))")
    c.js("[...document.querySelectorAll('.set-row')].find(r => r.innerText.includes('Give each session its own worktree')).querySelector('.switch, [role=switch]').setAttribute('data-test', 'press')")
    c.click("[data-test=press]")
    check("after the press: a change refused (403), the line under the row that was pressed, the focus on Pair this browser",
          c.wait("!!document.querySelector('[data-key=pd-need-after]') && document.activeElement?.dataset?.key === 'pd-need-pair'", 5)
          and c.js("(() => { const n = document.querySelector('[data-key=pd-need-after]').closest('.pd-need-box'); return !!n.previousElementSibling && n.previousElementSibling.matches('.set-row'); })()"), [text(c, "#view")[:300], focus_key(c)])
    check("…its words: This browser isn't paired, so that wasn't done.", text(c, "[data-key=pd-need-after]").startswith("This browser isn't paired, so that wasn't done."), text(c, "[data-key=pd-need-after]"))
    check("…and no error toast beside it", "didn't work" not in text(c, "#toast"), text(c, "#toast"))
    check("…nor a rose caption under the control saying it a third time", not c.js("[...document.querySelectorAll('.set-said.bad')].some(x => x.textContent.trim())"), c.js("[...document.querySelectorAll('.set-said')].map(x => x.textContent)"))
    shot(c, "unpaired-after-press-1440")
    shared(c, "unpaired, after a press at 1440", region=".pd-need-box", allow_bad=(r"/api/settings",))
    c.click("[data-key=pd-need-pair]")
    check("Pair this browser from the line: the block opens under it, asking for a paired device's code", c.wait("(document.querySelector('.pd-pair')?.innerText || '').includes('Type the 6 digits from a paired device')", 4)
          and c.js("document.querySelector('.pd-need-box .pd-pair') !== null"), text(c, ".pd-pair"))
    check("…At the Mac? Show the code on its screen is offered", text(c, "[data-key=pd-show-mac]") == "Show the code on its screen")
    shot(c, "unpaired-pairing-from-line-1440")
    s, give, _ = api("POST", "/api/access/pair/code", {}, cookie=mine)
    type_code(c, give["code"])
    check("…paired: the line goes, Paired. This browser can change things now., nothing pressed before is sent again",
          c.wait("!document.querySelector('.pd-need-box') && (document.getElementById('toast')?.innerText || '').startsWith('Paired. This browser can change things now.')", 6), [text(c, "#toast"), text(c, "#view")[:200]])
    newer = browser_cookie(c)
    nid = next(d["id"] for d in access(newer)["devices"] if d["this"])
    api("DELETE", f"/api/access/devices/{nid}", {}, cookie=mine)
    br.close(c)

    # ── a pairing nobody finished: Home's row, the section's line ──
    mode("notme")
    api("POST", "/api/access/pair/start", {}, ua="curl/8.7.1")
    kit.waited(lambda: any(x["how"] == "not-me" for x in access(mine)["attempts"]), 5)
    mode("")
    c = tab()
    give_cookie(c, mine)
    br.load(c, "#/", "document.querySelector('[data-nav=\"access:attempt\"]')")
    row = text(c, "[data-nav='access:attempt']")
    check("Home: one row, Something asked to pair and didn't finish, with how many times since when", "Something asked to pair and didn't finish" in row and "nothing was paired" in row, row)
    counted = c.js("(() => { const m = /^(\\d+) things? needs? you/.exec(document.querySelector('.rv-line')?.textContent || ''); return [m ? +m[1] : 0, document.querySelectorAll('#view .hm-wait, #view .hm-ask').length]; })()")
    check("…Home counts it: the line's number is the number of rows that need him", counted and counted[0] == counted[1] and counted[0] >= 2, [counted, text(c, ".rv-line")])
    titles = c.js("""(() => { const keep = S.access, now = Date.now() / 1000, t = (x) => { S.access = x; const r = hubAccess.needRows(); return r.length ? r[r.length - 1].title : ''; };
      const out = [t({ unseen: 2, outside: 1, since: now - 60, last: { at: now, how: 'not-me', claim: 'x', what: '' } }), t({ unseen: 2, outside: 2, since: now - 60, last: { at: now, how: 'outside', claim: '', what: 'devices' } })];
      S.access = keep; return out; })()""")
    check("…its title never calls a change outside the hub a request to pair (several lines, mixed or all outside)", titles and "didn't finish" not in titles[0] and titles[1] == "The paired devices were changed outside the hub", titles)
    shot(c, "unfinished-home-1440")
    c.js("document.querySelector('[data-nav=\"access:attempt\"]').click()")
    check("…it opens Settings › Access at the paired devices, the heading focused", c.wait("location.hash === '#/settings/access/paired' && document.activeElement?.id === 'paired'", 6), c.js("[location.hash, document.activeElement?.id]"))
    check("…the section's line: refused at the Mac, with That was me", c.wait("(document.querySelector('[data-key=pd-odd]')?.innerText || '').includes('You refused it at the Mac.')", 4) and text(c, "[data-key=pd-was-me]") == "That was me", text(c, "[data-key=pd-odd]"))
    check("…the earlier ones as one more sentence: It happened N more times since HH:MM.", bool(re.search(r"It happened \d+ more times? since (\d\d:\d\d|\d{1,2} \w{3})\.", text(c, "[data-key=pd-odd]"))), text(c, "[data-key=pd-odd]"))
    shot(c, "unfinished-section-1440")
    shared(c, "a pairing nobody finished at 1440")
    check("…opening the section was seeing it: Home's row is gone", kit.waited(lambda: not (api("GET", "/api/state")[1].get("access") or {}).get("unseen"), 5), api("GET", "/api/state")[1].get("access"))
    check("…while the section's line stays until That was me", c.js("!!document.querySelector('[data-key=pd-odd]')"))
    c.click("[data-key=pd-was-me]")
    check("That was me: the line goes, the focus goes to This browser's button", c.wait("!document.querySelector('[data-key=pd-odd]') && document.activeElement?.dataset?.key === 'pd-this'", 4), focus_key(c))
    br.close(c)

    # ── the hub didn't answer: the kept list, a fail line, nothing pressable ──
    c = tab(init="(() => { const real = window.fetch; window.fetch = (u, o) => window.__fail && String(u).includes('/api/access') ? Promise.reject(new TypeError('offline')) : real(u, o); })();")
    give_cookie(c, mine)
    br.load(c, "#/settings/access", "!!document.querySelector('.pd-dev')")
    time.sleep(0.4)
    c.js("window.__fail = true; hubAccess.refresh()")
    check("the hub didn't answer, a list kept: the fail line says so, with Try again", c.wait("(document.querySelector('[data-key=pd-offline]')?.innerText || '').includes(\"The hub didn't answer\")", 4), text(c, ".pd-section")[:300])
    check("…the list is still shown, and every control in it is held back", c.js("document.querySelectorAll('.pd-dev').length") >= 1
          and c.js("[...document.querySelectorAll('.pd-section button, .pd-section [role=switch]')].filter(b => b.dataset.key !== 'pd-retry').every(b => b.getAttribute('aria-disabled') === 'true')"),
          c.js("[...document.querySelectorAll('.pd-section button')].map(b => [b.dataset.key, b.getAttribute('aria-disabled')])"))
    c.js("document.querySelector('[data-key=pd-this]').click()")
    time.sleep(0.4)
    check("…pressing one does nothing", not c.js("!!document.querySelector('.pd-give')"))
    c.js("window.__fail = false")
    c.click("[data-key=pd-retry]")
    check("…Try again once it answers: the line goes, the controls come back", c.wait("!document.querySelector('[data-key=pd-offline]') && document.querySelector('[data-key=pd-this]')?.getAttribute('aria-disabled') === null", 4))
    br.close(c)

    # ── keyboard, motion ──
    c = tab()
    give_cookie(c, mine)
    br.load(c, "#/settings/access", SECTION)
    got = kit.keyboard_reach(c, ".pd-section", most=220)
    check("Settings › Access: every control in the section reached by Tab, focus shows", not got["missed"] and not got["unseen"], got)
    br.close(c)
    c = tab(reduce=True)
    give_cookie(c, mine)
    br.load(c, "#/settings/access", SECTION)
    c.click("[data-key=pd-this]")
    time.sleep(0.3)
    moving = kit.still_motion(c, ".pd-section, .pd-pair")
    check("reduced motion: the block opens with nothing moving", not moving and c.js("!!document.querySelector('.pd-give')"), moving)
    c.key("Escape")
    br.close(c)

    # ── the last device: removing it turns the protection off; Undo puts both back ──
    api("POST", "/api/access/devices/others/remove", {}, cookie=mine)
    c = tab()
    give_cookie(c, mine)
    br.load(c, "#/settings/access", SECTION)
    time.sleep(0.4)
    did = next(d["id"] for d in access(mine)["devices"] if d["this"])
    c.click(f'[data-key="pd-remove:{did}"]')
    check("the last device: asks first, says the switch goes off, the focus on Keep it", c.wait("!!document.querySelector('[data-key=pd-confirm-last]') && document.activeElement?.dataset?.key === 'pd-last-keep'", 3)
          and "Removing it turns \u201cChanges only from paired devices\u201d off" in text(c, "[data-key=pd-confirm-last]"), text(c, ".pd-section"))
    shot(c, "last-device-1440")
    c.key("Escape")
    check("…Esc in that confirm does what Keep it does: closed, the focus on its Remove, still on Settings › Access",
          c.wait(f"!document.querySelector('[data-key=pd-confirm-last]') && document.activeElement?.dataset?.key === 'pd-remove:{did}'", 3) and c.js("location.hash").startswith("#/settings/access"), [focus_key(c), c.js("location.hash")])
    c.click(f'[data-key="pd-remove:{did}"]')
    c.wait("!!document.querySelector('[data-key=pd-confirm-last]')", 3)
    c.click("[data-key=pd-last-yes]")
    check("…removed: the switch is off, This browser is not paired, Undo offered", c.wait("document.querySelector('[data-key=pd-switch]')?.getAttribute('aria-checked') === 'false' && !!document.querySelector('[data-key=pd-undo]')", 4) and not access()["on"], text(c, ".pd-section")[:300])
    check("…the toast says the switch is off now (not that this browser can't change anything)", "is off now" in text(c, "#toast") and "can't change anything" not in text(c, "#toast"), text(c, "#toast"))
    c.click("[data-key=pd-undo]")
    check("Undo: the device and the switch are both back", c.wait("document.querySelector('[data-key=pd-switch]')?.getAttribute('aria-checked') === 'true' && document.querySelectorAll('.pd-dev').length === 1", 5) and access(mine)["on"] and access(mine)["paired"], access(mine))
    check("…the focus is on that row's Remove", c.wait(f"document.activeElement?.dataset?.key === 'pd-remove:{did}'", 3), focus_key(c))
    api("DELETE", f"/api/access/devices/{did}", {}, cookie=mine)
    br.close(c)

    # ── nothing paired again: no trace outside Settings › Access ──
    out = kit.off_trace(br, ["#/", f"#/s/{PLAN_SID}/plan", "#/settings/sessions"], [r"/api/access"], [".pd-need-box", ".pd-need", "[data-nav='access:attempt']"], words=["isn't paired"], loads=1)
    check("nothing paired again: no request to /api/access outside Settings › Access", not out["asked"], out["asked"])
    check("…no line anywhere, no Home row (That was me was said)", not out["seen"], out["seen"])
    check("…no error", not out["errors"], out["errors"])

    # ── a damaged file at start: the protection off, said loudly on Home and in the section ──
    LAB.stop()
    (LAB.state / "access" / "devices.json").write_text("{ not JSON")
    (LAB.state / "access" / "devices.json.hub").unlink(missing_ok=True)
    LAB.start()
    c = look("#/", "!!document.querySelector('[data-nav=\"access:damaged\"]')")
    check("devices.json damaged at start (no marked copy): Home's row says the paired devices couldn't be read and the protection is off",
          "couldn't be read, so the protection is off" in text(c, "[data-nav='access:damaged']"), text(c, "#view")[:300])
    br.close(c)
    c = look("#/settings/access", "!!document.querySelector('[data-key=pd-damaged]')")
    check("…and the section: The paired devices couldn't be read, so the protection is off. Pair this browser again.", text(c, "[data-key=pd-damaged]").startswith("The paired devices couldn't be read, so the protection is off. Pair this browser again."), text(c, ".pd-section")[:300])
    shot(c, "damaged-1440")
    shared(c, "a damaged file at 1440")
    br.close(c)
finally:
    br.stop()
    LAB.stop()
    (LAB.dir / "pair-mode").unlink(missing_ok=True)
    subprocess.run(["tmux", "-L", LAB.socket, "kill-server"], capture_output=True)
    LAB.clear()
    if not started:
        print(LAB.start())

print(f"\n{'ALL PASS' if not failures else f'{failures} FAILED'}  (shots in {SHOTS})")
sys.exit(1 if failures else 0)
