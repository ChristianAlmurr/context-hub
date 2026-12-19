#!/usr/bin/env python3
"""The web's part of push to the iPhone in a browser (docs/design/ios/plan.md H2): Settings › Access's "An iPhone" row
(a paired browser's Pair an iPhone: the code as before, with a QR that Chrome's own BarcodeDetector reads back as the
right contexthub://pair address; an unpaired browser's address-only QR), and Settings › Notifications & sound's "On
your iPhone" block (Ready or what is missing, each registered phone with its switches saving to the phone's prefs,
quiet hours, Send a test notice saying "Sent" or Apple's reason), with the shared page checks of tests/browser_kit.py:
typed text and focus survive the block's own looks, a press that spans one isn't eaten, no request to /api/push while
the section is closed, 44 px targets at 320 and 390 and at the desk, no sideways scroll, both themes; screenshots.

A lab of its own (tests/browser_kit.Lab under a temporary folder: made-up repos, the stand-in claude, the stand-in
pairing dialog), a throwaway key, and a stand-in for Apple's push service on a loopback port (HUB_APNS_URL, honoured
on a second instance only). No network, no cost.

  /usr/bin/python3 tests/push_browser_check.py [--port 8888] [--serve 8890] [--apple 8891] [--cdp 9396]
                                                [--socket agent-hub-ios2] [--shots <folder>] [--keep]
"""
import http.client, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]


def arg(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default


PORT, SERVE, APPLE, CDP, SOCKET = int(arg("--port", "8888")), int(arg("--serve", "8890")), int(arg("--apple", "8891")), int(arg("--cdp", "9396")), arg("--socket", "agent-hub-ios2")
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="push-browser-")))
SHOTS = Path(arg("--shots", str(ROOT / "shots")))
SHOTS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
import browser_kit as kit

LAB = kit.Lab(ROOT / "lab", port=PORT, cdp=CDP, socket_name=SOCKET)
H = {"Host": f"127.0.0.1:{PORT}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
APP_UA = "ContextHub-iOS/1.0 (iPhone; iOS 26.2)"
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


def call(method, path, body=None, cookie="", port=PORT, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = headers if headers is not None else {**(W if body is not None else H), **({"Cookie": f"hub_device={cookie}"} if cookie else {})}
    conn.request(method, path, json.dumps(body) if body is not None else None, h)
    r = conn.getresponse()
    raw = r.read()
    try:
        data = json.loads(raw)
    except ValueError:
        data = raw.decode(errors="replace")
    return r.status, data, r.getheader("Set-Cookie") or ""


def code_now(before=""):
    end = time.time() + 15
    while time.time() < end:
        path = LAB.dir / "pair-code.txt"
        if path.exists() and path.read_text().strip() and path.read_text().strip() != before:
            return path.read_text().strip()
        time.sleep(0.1)
    return ""


# ── the stand-in for Apple: 200, or the answer the test asks for ──
class Apple:
    answers, seen = [], []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Apple.seen.append(self.path)
        status, reason = Apple.answers.pop(0) if Apple.answers else (200, "")
        out = json.dumps({"reason": reason}).encode() if reason else b""
        self.send_response(status)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


for port in (PORT, PORT + 1, SERVE, APPLE, CDP):
    if subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
        raise SystemExit(f"Port {port} is taken: stop what holds it, or pass another.")
apple = ThreadingHTTPServer(("127.0.0.1", APPLE), Handler)
threading.Thread(target=apple.serve_forever, daemon=True).start()

print(f"Lab in {LAB.dir}; screenshots in {SHOTS}", flush=True)
LAB.setup()
key = ROOT / "keys" / "AuthKey_KEYID00001.p8"
key.parent.mkdir()
subprocess.run(f"/usr/bin/openssl ecparam -name prime256v1 -genkey -noout | /usr/bin/openssl pkcs8 -topk8 -nocrypt -out {key}", shell=True, check=True, capture_output=True)
os.chmod(key, 0o600)
APNS = {"team": "TEAM000001", "key_id": "KEYID00001", "key": str(key), "topic": "com.example.madeup"}
cfg = json.loads(LAB.config.read_text())
cfg["settings"] = {"theme": "dark"}
LAB.config.write_text(json.dumps(cfg))  # no apns block yet: the block says what is missing
LAB.pair_show()
proc = subprocess.Popen(["/usr/bin/python3", "server.py"], cwd=HUB, env={**LAB.env(), "HUB_APNS_URL": f"http://127.0.0.1:{APPLE}"}, stdout=open(LAB.dir / "hub.log", "a"),
                        stderr=subprocess.STDOUT, start_new_session=True)
serve = subprocess.Popen(["/usr/bin/python3", str(HERE / "serve_standin.py"), "--port", str(SERVE), "--to", f"127.0.0.1:{PORT}", "--login", kit.LOGIN, "--origin", LAB.origin],
                         stdout=open(LAB.dir / "serve.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
br = None
# The page's own image, drawn twice its size on a canvas with no smoothing (the detector reads a canvas more surely than
# an SVG image), then read by Chrome's BarcodeDetector.
DECODE = """(async () => { const img = document.querySelector('img.pd-qr'); if (!img) return {error: 'no QR'}; await img.decode();
  if (typeof BarcodeDetector === 'undefined') return {error: 'no BarcodeDetector'};
  const w = img.width * 2, cv = document.createElement('canvas'); cv.width = cv.height = w; const g = cv.getContext('2d'); g.imageSmoothingEnabled = false;
  g.fillStyle = '#fff'; g.fillRect(0, 0, w, w); g.drawImage(img, 0, 0, w, w);
  const found = await new BarcodeDetector({formats: ['qr_code']}).detect(cv); return {raw: found.map((f) => f.rawValue), size: [img.width, img.height]}; })()"""
try:
    kit.waited(lambda: LAB.pid(), 30)
    # a browser device (its cookie goes into Chrome), then the app through the Serve stand-in, registered for notices
    s, started, _ = call("POST", "/api/access/pair/start", {})
    s, done, jar = call("POST", "/api/access/pair/finish", {"pairing": started["pairing"], "code": code_now(), "name": "Desk"})
    cookie = re.search(r"hub_device=([^;]+)", jar)[1]
    before = (LAB.dir / "pair-code.txt").read_text().strip()
    app = {"User-Agent": APP_UA}
    s, started, _ = call("POST", "/api/app/v1/access/pair/start", {}, port=SERVE, headers={**app, "Content-Type": "application/json"})
    s, done, _ = call("POST", "/api/app/v1/access/pair/finish", {"pairing": started["pairing"], "code": code_now(before), "name": "Mira's iPhone", "as": "app"}, port=SERVE,
                      headers={**app, "Content-Type": "application/json"})
    token = done.get("token", "")
    did = token.split(".")[0]
    bearer = {**app, "Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    s, b, _ = call("POST", "/api/app/v1/push/register", {"token": "ab" * 32, "env": "sandbox", "app": "1.0 (1)"}, port=SERVE, headers=bearer)
    check("a browser and an app paired; the app registered for notices", bool(cookie) and bool(token) and s == 200, (s, b))

    br = kit.Browser(CDP, LAB.origin, kit.LOGIN)

    def tab(width=1440, height=900, mobile=False, paired=True):
        c = br.tab(width, height, mobile=mobile)
        if paired:
            c.call("Network.setCookie", name="hub_device", value=cookie, url=LAB.origin, httpOnly=True, sameSite="Strict", path="/")
        return c

    # ── Settings › Features › iPhone app: off by default, and off the web shows nothing of it ──
    c = tab()
    br.load(c, "#/settings/features", "document.querySelector('#view') && document.body.innerText.includes('iPhone app')")
    check("Features has an iPhone app switch, off by default", c.js("(() => { const r = [...document.querySelectorAll('.set-row')].find((x) => x.innerText.startsWith('iPhone app')); const sw = r && r.querySelector('[role=switch], input[type=checkbox]'); return !!sw && (sw.getAttribute('aria-checked') === 'false' || sw.checked === false); })()"),
          c.js("[...document.querySelectorAll('.set-row')].filter((x) => x.innerText.includes('iPhone')).map((x) => x.outerHTML.slice(0, 300))"))
    br.load(c, "#/settings/access", "document.querySelector('[data-key=pd-this-row]')")
    time.sleep(1)
    check("…off: Access has no An iPhone row", not c.js("!!document.querySelector('[data-key=pd-phone-row]')"))
    c.requests.clear()
    br.load(c, "#/settings/notifications", "document.querySelector('#view') && document.body.innerText.includes('Notices stay')")
    time.sleep(3)
    c.js("1")
    check("…off: Notifications has no On your iPhone block and asks nothing of /api/push", not c.js("!!document.querySelector('.pn-section')") and not [u for u in c.requests if "/api/push" in u],
          [u for u in c.requests if "/api/push" in u])
    br.close(c)
    s, b, _ = call("PUT", "/api/settings", {"feature_iphone": True}, cookie=cookie)
    check("the switch turned on (PUT /api/settings)", s == 200, (s, b))

    # ── Settings › Access: An iPhone ──
    c = tab()
    br.load(c, "#/settings/access", "document.querySelector('[data-key=pd-phone]')")
    check("Access shows the An iPhone row with Pair an iPhone (a paired browser)", c.js("document.querySelector('[data-key=pd-phone]').textContent") == "Pair an iPhone",
          c.js("document.querySelector('[data-key=pd-phone-row]') && document.querySelector('[data-key=pd-phone-row]').innerText"))
    c.click("[data-key=pd-phone]")
    c.wait("!!document.querySelector('img.pd-qr') && !!document.querySelector('[data-key=pd-shown]')", 10)
    shown = (c.js("document.querySelector('[data-key=pd-shown]').textContent") or "").replace(" ", "")
    got = c.js(DECODE) or {}
    raw = (got.get("raw") or [""])[0]
    m = re.fullmatch(r"contexthub://pair\?hub=([^&]+)&code=(\d{6})&until=(\d+)", raw)
    check(f"its QR decodes (Chrome's BarcodeDetector) to contexthub://pair with this hub, the code shown and its time ({raw})",
          bool(m) and m[1] == quote(LAB.origin, safe="") and m[2] == shown and int(m[3]) > time.time(), got)
    check("…under the code, this hub's address in a line of its own; the sentence names the address and the code",
          c.js("document.querySelector('[data-key=pd-address]').textContent") == f"This hub's address: {LAB.origin}"
          and "open the Context Hub app, type this address and the code." in (c.js("document.querySelector('.pd-give').innerText") or ""))
    for light in (False, True):
        kit.set_theme(c, light)
        c.shot(str(SHOTS / f"access-pair-iphone-desk-{'light' if light else 'dark'}.png"))
    kit.set_theme(c, False)
    c.click("[data-key=pd-give-cancel]")
    c.wait("!document.querySelector('.pd-give')", 5)
    c.click("[data-key=pd-this]")
    c.wait("!!document.querySelector('[data-key=pd-shown]')", 10)
    check("Pair another device behaves as before: the code, no QR, the same words",
          not c.js("!!document.querySelector('img.pd-qr')") and "press Pair this browser and type it" in (c.js("document.querySelector('.pd-give').innerText") or ""),
          c.js("document.querySelector('.pd-give') && document.querySelector('.pd-give').innerText"))
    c.click("[data-key=pd-phone]")
    c.wait("!!document.querySelector('img.pd-qr')", 10)
    check("…pressing Pair an iPhone while it is open swaps it for the iPhone's block (one code at a time)", c.js("document.querySelectorAll('.pd-give').length") == 1)
    c.click("[data-key=pd-give-cancel]")
    check("the access page: no error", not kit.page_errors(c), kit.page_errors(c))
    br.close(c)
    c = tab(paired=False)
    c.call("Network.deleteCookies", name="hub_device", url=LAB.origin)  # the profile keeps the cookie the first tab was given
    br.load(c, "#/settings/access", "document.querySelector('[data-key=pd-phone]')")
    check("an unpaired browser: Show the hub's address", c.js("document.querySelector('[data-key=pd-phone]').textContent") == "Show the hub's address")
    c.click("[data-key=pd-phone]")
    c.wait("!!document.querySelector('img.pd-qr')", 10)
    got = c.js(DECODE) or {}
    check("…its QR is the hub's address only, no code", (got.get("raw") or [""])[0] == f"contexthub://pair?hub={quote(LAB.origin, safe='')}", got)
    c.shot(str(SHOTS / "access-address-qr-desk-dark.png"))
    c.js("settingsData.access.way = 'key'; hubAccess.refresh(); 1")  # as on a hub reached on this Mac only, with a key
    c.wait("!document.querySelector('[data-key=pd-phone]')", 5)
    check("a hub on this Mac only: no button, and why an iPhone can't reach it",
          not c.js("!!document.querySelector('[data-key=pd-phone]')") and not c.js("!!document.querySelector('.pd-give')")
          and "An iPhone can't reach this hub: its way in is this Mac only. Run install.sh to open it over Tailscale." in (c.js("document.querySelector('[data-key=pd-phone-row]').innerText") or ""),
          c.js("document.querySelector('[data-key=pd-phone-row]') && document.querySelector('[data-key=pd-phone-row]').innerText"))
    br.close(c)

    # ── Settings › Notifications & sound: On your iPhone ──
    READY = "document.querySelector('.pn-section .pn-state')"
    c = tab()
    br.load(c, "#/settings/notifications", READY)
    check("no apns block: Not set up (as trouble: a phone waits), and what to add", c.js("document.querySelector('.pn-state').textContent") == "Not set up"
          and c.js("document.querySelector('.pn-state').classList.contains('bad')")
          and "Add an apns block to config.json: team, key_id, key, topic." in (c.js("document.querySelector('[data-key=pn-ready]').innerText") or ""),
          c.js("document.querySelector('.pn-section') && document.querySelector('.pn-section').innerText"))
    check("…the phone is listed by its name; its test button says why it can't send", "Mira's iPhone" in (c.js("document.querySelector('.pn-dev').innerText") or "")
          and c.js(f"document.querySelector('[data-key=pn-test-{did}]').getAttribute('aria-disabled')") == "true")
    br.close(c)
    cfg = json.loads(LAB.config.read_text())
    cfg["apns"] = APNS
    LAB.config.write_text(json.dumps(cfg))
    c = tab()
    br.load(c, "#/settings/notifications", f"{READY} && {READY}.textContent === 'Ready'")
    check("the apns block in place: Ready, and the line says what that means (no second Ready)", c.js(f"{READY}.textContent") == "Ready"
          and c.js("document.querySelector('[data-key=pn-ready] .set-help').textContent") == "This Mac sends the notices to Apple itself.",
          c.js("document.querySelector('[data-key=pn-ready]').innerText"))
    sw = f"[data-key=pn-{did}-finished]"
    check("each switch is its whole row, a role=switch, the owner's defaults (finished off, activity text on)",
          c.js(f"document.querySelector('{sw}').getAttribute('aria-checked')") == "false" and c.js(f"document.querySelector('[data-key=pn-{did}-activity_text]').getAttribute('aria-checked')") == "true"
          and c.js(f"document.querySelector('{sw}').getBoundingClientRect().height") >= 44)
    c.click(sw)
    c.wait(f"document.querySelector('{sw}').getAttribute('aria-checked') === 'true'", 5)
    s, b, _ = call("GET", "/api/app/v1/push/prefs", port=SERVE, headers=bearer)
    check("a switch saves to the phone's prefs (the app reads finished: true)", b.get("prefs", {}).get("finished") is True, b)
    c.click(f"[data-key=pn-{did}-activity]")
    c.wait(f"!document.querySelector('[data-key=pn-{did}-activity_text]')", 5)
    check("…the Live Activity off: its text switch goes with it", not c.js(f"!!document.querySelector('[data-key=pn-{did}-activity_text]')"))
    c.click(f"[data-key=pn-{did}-activity]")
    c.wait(f"!!document.querySelector('[data-key=pn-{did}-activity_text]')", 5)
    c.click(f"[data-key=pn-test-{did}]")
    c.wait(f"document.querySelector('[data-key=pn-said-{did}]').textContent === 'Sent'", 10)
    check("Send a test notice: Sent (the stand-in for Apple got it)", c.js(f"document.querySelector('[data-key=pn-said-{did}]').textContent") == "Sent" and Apple.seen,
          (Apple.seen, c.js(f"document.querySelector('[data-key=pn-said-{did}]').textContent")))
    Apple.answers.append((400, "BadDeviceToken"))
    c.click(f"[data-key=pn-test-{did}]")
    c.wait(f"document.querySelector('[data-key=pn-said-{did}]').textContent !== 'Sent' && document.querySelector('[data-key=pn-said-{did}]').textContent !== 'Sending…'", 10)
    said = c.js(f"document.querySelector('[data-key=pn-said-{did}]').textContent")
    check(f"…Apple's reason in words when it refuses ({said})", said == "Apple says this iPhone's notice token isn't valid. Open the app on it once.", said)
    c.wait(f"!!document.querySelector('[data-key=pn-refused-{did}]')", 10)
    refused = c.js(f"(() => {{ const e = document.querySelector('[data-key=pn-refused-{did}]'); return e && [e.textContent, e.className, e.getAttribute('role')]; }})()") or ["", "", ""]
    check("…and the phone's head says it on a line of its own: Last try HH:MM: …", re.fullmatch(r"Last try \d\d:\d\d: Apple says this iPhone's notice token isn't valid\. Open the app on it once\.", refused[0] or "")
          and refused[1] == "pn-said bad" and refused[2] == "status" and "last try" not in (c.js(f"document.querySelector('[data-key=pn-dev-{did}] .pn-dev-head .set-help').textContent") or ""), refused)
    c.shot(str(SHOTS / "notifications-refused-desk-dark.png"))
    s, b, _ = call("POST", "/api/app/v1/push/register", {"token": "ab" * 32, "env": "sandbox", "app": "1.0 (1)"}, port=SERVE, headers=bearer)  # the app registers again
    # quiet hours, and the shared checks: a look that brings changed data keeps typed text, focus and a press
    c.click(f"[data-key=pn-{did}-quiet]")
    c.wait(f"!!document.querySelector('[data-key=pn-{did}-quiet-from]')", 5)
    flip = (f"(async () => {{ const now = await (await fetch('/api/push')).json(); const p = now.devices.find((d) => d.id === {json.dumps(did)}).prefs;"
            f" await fetch('/api/push/devices/{did}/prefs', {{method: 'PUT', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{prs: !p.prs}})}}); hubPush.refresh(); return 1; }})()")
    FROM = f"[data-key=pn-{did}-quiet-from]"
    check("quiet hours on: two time fields, no Keep button, the line says what it does",
          c.js(f"document.querySelector('{FROM}').type") == "time" and not c.js(f"!!document.querySelector('[data-key=pn-{did}-quiet-keep]')")
          and c.js(f"document.querySelector('#pn-{did}-quiet-h').textContent") == "Every notice arrives quietly, with no sound.")
    c.click(FROM)
    c.js(f"document.querySelector('{FROM}').focus(); 1")
    for k in "2315":  # what the digits make depends on the field's 12- or 24-hour form; whatever it is, it must hold and save
        c.key(k)
    typed = c.js(f"document.querySelector('{FROM}').value")
    for _ in range(3):
        c.js(flip)
        time.sleep(0.6)
    got = c.js(f"(() => {{ const f = document.querySelector('{FROM}'); return {{ value: f.value, focused: document.activeElement === f }}; }})()") or {}
    check(f"typed hours ({typed}) and the focus survive three looks that bring changed data", typed and typed != "22:30" and got == {"value": typed, "focused": True}, (typed, got))
    s, b, _ = call("GET", "/api/app/v1/push/prefs", port=SERVE, headers=bearer)
    check(f"…they save as they change, no button: the phone's quiet hours from {typed}", (b.get("prefs", {}).get("quiet") or {}) == {"from": typed, "to": "07:30"}, b)
    lost = kit.press_survives(c, f"[data-key=pn-{did}-error]", flip, f"document.querySelector('[data-key=pn-{did}-error]').getAttribute('aria-checked') === 'false'")
    check("a press that spans a look isn't eaten (A session stops with an error: off)", lost is None, lost)
    small = kit.small_targets(c, ".pn-section")
    check("44 px targets in the block at the desk", not small, small)
    for light in (False, True):
        kit.set_theme(c, light)
        c.shot(str(SHOTS / f"notifications-on-your-iphone-desk-{'light' if light else 'dark'}.png"))
    check("the notifications page: no error", not kit.page_errors(c), kit.page_errors(c))
    br.close(c)
    # no request with the section closed
    c = tab()
    br.load(c, "#/settings/appearance", "document.querySelector('#view')")
    time.sleep(12)
    c.js("1")
    asked = [u for u in c.requests if "/api/push" in u]
    check("no request to /api/push while the section is closed (12 s on Appearance)", not asked, asked)
    br.load(c, "#/settings/notifications", READY)
    time.sleep(1)
    br.load(c, "#/settings/appearance", "document.querySelector('#view')")
    c.requests.clear()
    time.sleep(12)
    c.js("1")
    asked = [u for u in c.requests if "/api/push" in u]
    check("…nor after it was open and closed again (its look stops)", not asked, asked)
    br.close(c)
    # phone widths
    for width, height in ((320, 640), (390, 844)):
        c = tab(width, height, mobile=True)
        br.load(c, "#/settings/notifications", READY)
        time.sleep(0.6)
        for light in (False, True):
            kit.set_theme(c, light)
            c.js("document.querySelector('.pn-section').scrollIntoView({block: 'start'})")
            time.sleep(0.3)
            check(f"{width} px, {'light' if light else 'dark'}: no sideways scroll", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, document.documentElement.clientWidth]"))
            c.shot(str(SHOTS / f"notifications-on-your-iphone-{width}-{'light' if light else 'dark'}.png"))
        small = kit.small_targets(c, ".pn-section")
        check(f"{width} px: 44 px targets in the block", not small, small)
        br.load(c, "#/settings/access", "document.querySelector('[data-key=pd-phone]')")
        c.js("scrollTo(0, 0); document.querySelector('#view') && document.querySelector('#view').scrollTo(0, 0); 1")
        c.tap("[data-key=pd-phone]")
        c.wait("!!document.querySelector('img.pd-qr')", 10)
        IN = "(() => { const r = document.querySelector('img.pd-qr').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
        c.wait(IN, 4)  # the smooth scroll
        seen = c.js("(() => { const r = document.querySelector('img.pd-qr').getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom), innerHeight]; })()")
        check(f"{width} px: the open block scrolls into frame (its QR on screen)", seen and seen[0] >= 0 and seen[1] <= seen[2], seen)
        check(f"{width} px: the iPhone's block fits (no sideways scroll)", not kit.sideways(c))
        small = kit.small_targets(c, "[data-key=pd-phone-row], .pd-give")
        check(f"{width} px: 44 px targets in the An iPhone row and its block", not small, small)
        for light in (False, True):
            kit.set_theme(c, light)
            c.shot(str(SHOTS / f"access-pair-iphone-{width}-{'light' if light else 'dark'}.png"))
        c.click("[data-key=pd-give-cancel]")
        br.close(c)
finally:
    if br:
        br.stop()
    for p in (serve, proc):
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    subprocess.run(["tmux", "-L", SOCKET, "kill-server"], capture_output=True)
    apple.shutdown()
if "--keep" not in ARGV:
    subprocess.run(["chflags", "-R", "nouchg", str(LAB.dir)], capture_output=True)
    shutil.rmtree(LAB.dir, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
