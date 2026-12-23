#!/usr/bin/env python3
"""Offline checks of the iPhone app's way in (hub_app.py, its admission in server.handle, the app token in hub_access.py,
the app rules with Skip permissions behind its confirm, and the stream's device binding); and that browsers see no
change at all.

1. Browsers unchanged: a fixed list of browser requests (reads, writes, a pairing, a paired browser's writes, a stream,
   a WebSocket upgrade, a sandboxed artifact's GET, every way a write is refused) is sent to a lab running `main`
   3d1da8c and to one running this tree, on the same port, each on a fresh state folder. Status and refusal bodies
   must be the same; a 2xx answer may only gain keys.
2. The alias, through a Serve stand-in (tests/serve_standin.py): every refusal of admission, pairing as the app (the
   token comes back once and is in no file), "Changes only from paired devices", hello, each app rule (and a paired
   browser not refused), Skip permissions (409 without the confirm, the action log naming the device), the stream's
   `bye` on a removal and the token back after Undo, WebSocket refused, and the 429 after 20 bearers that don't fit.

Everything is in a temporary folder: a lab HOME with made-up projects (tests/browser_kit.Lab: fresh git repos, never a
worktree of this repo), a stand-in `claude` that never runs Claude, the Mac's pairing dialog replaced by HUB_PAIR_SHOW.
No network, no cost.

  /usr/bin/python3 tests/app_check.py [--port 8880] [--serve 8882] [--socket agent-hub-ios1] [--cdp 9395] [--main <a tree of main>]
                                      [--repo <the hub's git repo, to take main from>] [--keep]
"""
import base64, http.client, json, os, re, shutil, signal, socket, subprocess, sys, tempfile, time, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]


def arg(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default


PORT, SERVE, SOCKET, CDP = int(arg("--port", "8880")), int(arg("--serve", "8882")), arg("--socket", "agent-hub-ios1"), int(arg("--cdp", "9395"))
MAIN_COMMIT = "3d1da8c"
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="app-check-")))
sys.path.insert(0, str(HERE))
import browser_kit

LAB = browser_kit.Lab(ROOT / "lab", port=PORT, cdp=CDP, socket_name=SOCKET)
ORIGIN, LOGIN = LAB.origin, browser_kit.LOGIN
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
APP_UA = "ContextHub-iOS/1.0 (iPhone; iOS 26.2)"
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


for port in (PORT, PORT + 1, SERVE):
    if subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
        raise SystemExit(f"Port {port} is taken: stop what holds it, or pass --port / --serve.")


# ── talking to a hub ──
def call(method, path, body=None, headers=None, port=None, login=True, raw=None):
    """(status, headers, parsed JSON or text) of one request, to the hub's port, or to `port` (the Serve stand-in)."""
    port = port or PORT
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = {"Host": f"127.0.0.1:{PORT}", **({"Tailscale-User-Login": LOGIN} if login and port == PORT else {}), **(headers or {})}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None:
        h.setdefault("Content-Type", "application/json")
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    text = r.read().decode(errors="replace")
    c.close()
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = text
    return r.status, {k.lower(): v for k, v in r.getheaders()}, parsed


def browser(write=False, cookie="", origin=None):
    h = {"User-Agent": SAFARI, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
    if write:
        h["Origin"] = origin or ORIGIN
    if cookie:
        h["Cookie"] = cookie
    return h


def app(token=""):
    return {"User-Agent": APP_UA, "Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}


def A(method, rest, body=None, token="", extra=None):
    """A request as the app sends it: through the Serve stand-in, on the alias."""
    return call(method, f"/api/app/v1/{rest}", body, {**app(token), **(extra or {})}, port=SERVE)


def raw_head(port, text, wait=5.0):
    """Sends a request by hand and returns what came back within `wait` seconds (for upgrades)."""
    s = socket.create_connection(("127.0.0.1", port), timeout=wait)
    s.sendall(text.encode())
    out, end = b"", time.time() + wait
    try:
        while time.time() < end:
            chunk = s.recv(65536)
            if not chunk:
                break
            out += chunk
    except socket.timeout:
        pass
    s.close()
    return out.decode(errors="replace")


def first_event(port, path, headers, wait=8.0):
    """The status and the first event name a stream sends."""
    lines = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    s = socket.create_connection(("127.0.0.1", port), timeout=wait)
    s.sendall(f"GET {path} HTTP/1.1\r\n{lines}\r\n".encode())
    got, end = b"", time.time() + wait
    try:
        while time.time() < end and b"\nevent: " not in got:
            chunk = s.recv(65536)
            if not chunk:
                break
            got += chunk
    except socket.timeout:
        pass
    s.close()
    text = got.decode(errors="replace")
    status = text.split(" ", 2)[1] if text.startswith("HTTP/") else "?"
    found = re.search(r"\nevent: (\w+)", text)
    return status, found[1] if found else None


def code():
    return (LAB.dir / "pair-code.txt").read_text().strip()


def pair_browser(origin_hdr=True):
    s, _, started = call("POST", "/api/access/pair/start", {}, browser(True))
    s2, h, done = call("POST", "/api/access/pair/finish", {"pairing": started["pairing"], "code": code(), "name": "Desk"}, browser(True))
    cookie = re.match(r"hub_device=([^;]+)", h.get("set-cookie", ""))
    return (f"hub_device={cookie[1]}" if cookie else ""), done


# ── the labs ──
def tree_of_main() -> Path:
    given = arg("--main", "")
    if given:
        return Path(given).resolve()
    out = ROOT / "main"
    out.mkdir()
    repo = arg("--repo", str(HUB.parent))
    # git archive: a copy of the commit's files, with no checkout and so no git hook of the repo's run
    archive = subprocess.run(["git", "-C", repo, "archive", MAIN_COMMIT, "hub", "agent-memory-kit"], capture_output=True)
    if archive.returncode:
        raise SystemExit(f"Couldn't take {MAIN_COMMIT} from {repo}: {archive.stderr.decode()[-300:]}")
    subprocess.run(["tar", "-x", "-C", str(out)], input=archive.stdout, check=True)
    return out


def start_server(hubdir: Path):
    log = open(LAB.dir / f"hub-{hubdir.parent.name}.log", "a")
    proc = subprocess.Popen(["/usr/bin/python3", "server.py"], cwd=hubdir, env=LAB.env(), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    end = time.time() + 30
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            return proc
        except OSError:
            time.sleep(0.2)
    proc.kill()
    raise SystemExit(f"The lab hub in {hubdir} didn't start: see {log.name}")


def stop_server(proc):
    if proc and proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    subprocess.run(["tmux", "-L", SOCKET, "kill-server"], capture_output=True)


def fresh_state():
    shutil.rmtree(LAB.state, ignore_errors=True)
    for name in ("pair-code.txt", "pair-shown.jsonl", "pair-closed.log", "pair-mode"):
        (LAB.dir / name).unlink(missing_ok=True)
    cfg = json.loads(LAB.config.read_text())
    cfg["settings"] = {"theme": "dark"}
    LAB.config.write_text(json.dumps(cfg))


def seed_artifact():
    """A made-up ended session whose folder holds one HTML page: the sandboxed artifact the replay asks for."""
    sid = "a1b2c3d4"
    folder = LAB.home / "projects" / "tidepool"
    (folder / "page.html").write_text("<!doctype html><title>A page</title><p>Made up.</p>\n")
    (LAB.state / "sessions").mkdir(parents=True, exist_ok=True)
    (LAB.state / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "project": "tidepool", "repo": str(folder), "folder": str(folder), "title": "tidepool · A page",
                                                                      "kind": "claude", "created": time.time() - 600, "task": "", "mode": "", "model": "", "effort": ""}))
    return sid, folder / "page.html"


# ── 1. browsers unchanged ──
def replay():
    """The fixed list, in order, against whichever lab runs now. One entry per request: (label, status, body or keys)."""
    out = []

    def keep(label, status, body):
        if status >= 300 or not isinstance(body, dict):
            out.append((label, status, body))
        else:
            out.append((label, status, sorted(body)))

    sid, page = seed_artifact()
    for label, method, path, body, headers in (
            ("state", "GET", "/api/state", None, browser()), ("settings", "GET", "/api/settings", None, browser()), ("access", "GET", "/api/access", None, browser()),
            ("home", "GET", "/api/home", None, browser()), ("folders", "GET", "/api/folders", None, browser()), ("a record", "GET", f"/api/sessions/{sid}/record?n=60", None, browser()),
            ("unknown route", "GET", "/api/nope", None, browser()), ("hello on /api", "GET", "/api/hello", None, browser()),
            ("another project", "GET", "/api/p/no-such-project/home", None, browser()),
            ("a write with no Origin", "POST", "/api/reads", {"read": []}, browser()),
            ("a write from another site", "POST", "/api/reads", {"read": []}, browser(True, origin="https://elsewhere.example")),
            ("a write from a null origin", "POST", "/api/groups", {}, browser(True, origin="null")),
            ("a cross-site fetch", "GET", "/api/state", None, {**browser(), "Sec-Fetch-Site": "cross-site"}),
            ("a link preview from another site", "GET", "/api/preview/link?url=https://example.com", None, {**browser(), "Sec-Fetch-Site": "same-site"}),
            ("a write of the wrong type", "POST", "/api/reads", None, {**browser(True), "Content-Type": "text/plain"}),
            ("a bookkeeping write", "POST", "/api/settings/seen", {"what": "nothing"}, browser(True)),
            ("a start in no project", "POST", "/api/sessions", {"project": "no-such-project", "tasks": [""]}, browser(True)),
            ("Skip permissions on an ended session", "POST", f"/api/sessions/{sid}/mode", {"mode": "bypassPermissions"}, browser(True)),
            ("an answer to an ended session", "POST", f"/api/sessions/{sid}/answer", {"choice": 1, "seen": ""}, browser(True)),
            ("a bearer on /api is nothing", "GET", "/api/state", None, {**browser(), "Authorization": "Bearer 0123456789abcdef." + "A" * 43}),
            ("the sandboxed artifact", "GET", f"/api/sessions/{sid}/raw{page}", None, {**browser(), "Origin": "null", "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "iframe"}),
            ("no owner login", "GET", "/api/state", None, None)):
        s, _, b = call(method, path, body, headers, login=headers is not None)
        keep(label, s, b)
    s, ev = first_event(PORT, "/api/stream", {"Host": f"127.0.0.1:{PORT}", "Tailscale-User-Login": LOGIN, **browser()})
    out.append(("the stream", int(s) if s.isdigit() else s, ev))
    key = "dGhlIHNhbXBsZSBub25jZQ=="
    up = raw_head(PORT, f"GET /ws/term/deadbeef HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nTailscale-User-Login: {LOGIN}\r\nOrigin: {ORIGIN}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    out.append(("a terminal's WebSocket upgrade", up.split("\r\n", 1)[0], up.rsplit("\r\n\r\n", 1)[-1]))
    up = raw_head(PORT, f"GET /ws/term/deadbeef HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nTailscale-User-Login: {LOGIN}\r\nOrigin: https://elsewhere.example\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    out.append(("a WebSocket upgrade from another site", up.split("\r\n", 1)[0], up.rsplit("\r\n\r\n", 1)[-1]))
    # a pairing: a wrong code, then the right one (the first device turns the switch on), then a paired and an unpaired write
    s, _, started = call("POST", "/api/access/pair/start", {}, browser(True))
    keep("pairing: start", s, started)
    s, _, b = call("POST", "/api/access/pair/finish", {"pairing": started.get("pairing"), "code": "000000" if code() != "000000" else "111111"}, browser(True))
    keep("pairing: a wrong code", s, b)
    s, h, b = call("POST", "/api/access/pair/finish", {"pairing": started.get("pairing"), "code": code(), "name": "Desk", "as": "app"}, browser(True))
    keep("pairing: the code, with as: app over /api", s, b)
    cookie = re.match(r"hub_device=([^;]+)", h.get("set-cookie", ""))
    out.append(("pairing over /api sets a cookie and gives no token", 0, bool(cookie) and "token" not in b))
    cookie = f"hub_device={cookie[1]}" if cookie else ""
    for label, method, path, body, headers in (
            ("paired: access", "GET", "/api/access", None, browser(cookie=cookie)),
            ("unpaired: a write with the switch on", "POST", "/api/groups", {}, browser(True)),
            ("paired: a write", "POST", f"/api/sessions/{sid}/rename", {"title": "Renamed"}, browser(True, cookie)),
            ("paired: Skip permissions as the default", "PUT", "/api/settings", {"default_mode": "bypassPermissions"}, browser(True, cookie)),
            ("paired: a start with that default", "POST", "/api/sessions", {"project": "tidepool", "tasks": [""], "mode": ""}, browser(True, cookie)),
            ("paired: the default put back", "PUT", "/api/settings", {"default_mode": ""}, browser(True, cookie)),
            ("paired: a terminal write", "POST", "/api/terminal/test", {"pattern": "x", "text": "x"}, browser(True, cookie)),
            ("paired: a role's text", "PUT", "/api/roles/no-such-role", {"text": "x"}, browser(True, cookie)),
            ("unpaired: the switch", "PUT", "/api/settings", {"access_paired_only": False}, browser(True))):
        s, _, b = call(method, path, body, headers)
        keep(label, s, b)
    return out


def normal(value):
    """Times and ids that differ from one run to the next, made alike."""
    if isinstance(value, dict):
        return {k: ("<t>" if k in ("until", "again_at", "at", "paired_at", "used_at") else normal(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [normal(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"\b\d\d:\d\d\b", "HH:MM", value)
    return value


print(f"Lab in {LAB.dir}", flush=True)
LAB.setup()
main_tree = tree_of_main()
fresh_state()
proc = start_server(main_tree / "hub")
try:
    before = replay()
finally:
    stop_server(proc)
fresh_state()
proc = start_server(HUB)
try:
    after = replay()
finally:
    stop_server(proc)
same = True
for (label, s1, b1), (label2, s2, b2) in zip(before, after):
    if label != label2:
        same = check("the replay lists line up", False, (label, label2))
        break
    if isinstance(b1, list) and isinstance(b2, list) and all(isinstance(k, str) for k in b1 + b2) and s1 == s2 and s1 < 300:
        ok, extra = set(b1) <= set(b2), sorted(set(b2) - set(b1))
        same &= check(f"browsers unchanged: {label} ({s1}{', adds ' + ', '.join(extra) if extra else ''})", ok, (b1, b2))
    else:
        same &= check(f"browsers unchanged: {label} ({s1})", s1 == s2 and normal(b1) == normal(b2), f"main {s1} {normal(b1)} | this {s2} {normal(b2)}")
check(f"the replay: {len(after)} browser requests, identical on main {MAIN_COMMIT} and here", same and len(before) == len(after))

# ── 2. the alias ──
fresh_state()
proc = start_server(HUB)
serve = subprocess.Popen(["/usr/bin/python3", str(HERE / "serve_standin.py"), "--port", str(SERVE), "--to", f"127.0.0.1:{PORT}", "--login", LOGIN, "--origin", ORIGIN],
                         stdout=open(LAB.dir / "serve.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
time.sleep(0.8)
token = ""
try:
    s, _, b = A("GET", "hello")
    check("hello, open: it says it is a Context Hub and speaks v1, no device", s == 200 and b.get("hub") == "context-hub" and b.get("api") == [1] and "device" not in b, b)
    for label, extra in (("the hub's own Origin", {"Origin": ORIGIN}), ("another site's Origin", {"Origin": "https://elsewhere.example"}), ("a null Origin", {"Origin": "null"}),
                         ("Sec-Fetch-Site", {"Sec-Fetch-Site": "none"}), ("Sec-Fetch-Mode", {"Sec-Fetch-Mode": "cors"}), ("Sec-Fetch-Dest", {"Sec-Fetch-Dest": "empty"}),
                         ("a Cookie", {"Cookie": "something=else"})):
        for method, rest, body in (("GET", "hello", None), ("GET", "state", None), ("POST", "access/pair/start", {})):
            s, _, b = A(method, rest, body, extra=extra)
            check(f"the alias refuses {label}: {method} {rest}", s == 403 and b == {"error": "Wrong origin.", "app": "origin"}, (s, b))
    s, _, b = call("GET", "/api/app/v1/state", headers=app(), login=False)
    check("the alias without the owner's login: Not yours. (identified() runs first)", s == 403 and b == {"error": "Not yours."}, (s, b))
    s, _, b = call("GET", "/api/app/v1/hello", headers={**app(), "Host": "elsewhere.example"})
    check("…nor with another Host", s == 403 and b == {"error": "Not yours."}, (s, b))
    s, _, b = A("GET", "state")
    check("no bearer: 401 unpaired", s == 401 and b == {"error": "This iPhone isn't paired.", "unpaired": True}, (s, b))
    for label, value in (("a well-formed unknown bearer", "Bearer 0123456789abcdef." + "A" * 43), ("a bearer of the wrong shape", "Bearer nope"), ("Basic", "Basic eDp5")):
        s, _, b = call("GET", "/api/app/v1/state", headers={"User-Agent": APP_UA, "Authorization": value}, port=SERVE)
        check(f"{label}: 401 removed", s == 401 and b == {"error": "This iPhone was removed from your hub.", "removed": True}, (s, b))
    for method, rest in (("GET", "stream"), ("GET", "access"), ("POST", "sessions"), ("GET", "sessions/deadbeef/peek"), ("GET", "sessions/deadbeef/file?path=/etc/hosts")):
        s, _, b = A(method, rest, {} if method == "POST" else None)
        check(f"no bearer, {method} {rest.split('?')[0]}: 401 before any handler", s == 401 and b.get("unpaired") is True, (s, b))
    # a browser first (the first device turns the switch on); its secret is no bearer
    cookie, done = pair_browser()
    check("a browser paired over /api: a cookie, the switch on", bool(cookie) and done.get("on") is True and "token" not in done, done)
    s, _, b = call("GET", "/api/app/v1/state", headers={"User-Agent": APP_UA, "Authorization": f"Bearer {cookie.split('=', 1)[1]}"}, port=SERVE)
    check("a browser device's secret as a bearer: 401 removed", s == 401 and b.get("removed") is True, (s, b))
    # the app pairs through the alias
    s, h, started = A("POST", "access/pair/start", {})
    words = json.loads((LAB.dir / "pair-shown.jsonl").read_text().splitlines()[-1])
    check("pairing through the alias: the Mac shows a code, named for the app", s == 200 and started.get("claim") == "Context Hub app on iPhone" and "Context Hub app on that iPhone" in words["sentence"], (started, words))
    s, _, polled = A("GET", f"access/pair/poll/{started.get('pairing')}")
    check("…its poll is open and never says the code", s == 200 and polled.get("state") == "waiting" and code() not in json.dumps(polled), polled)
    s, h, done = A("POST", "access/pair/finish", {"pairing": started["pairing"], "code": code(), "name": "iPhone", "as": "app"})
    token = done.get("token", "") if isinstance(done, dict) else ""
    check("…the code: a token, once, in the body; no Set-Cookie; a device of kind app", s == 200 and re.fullmatch(r"[0-9a-f]{16}\.[A-Za-z0-9_-]{43}", token) is not None
          and "set-cookie" not in h and done["device"]["kind"] == "app" and done["device"]["this"] is True, {k: v for k, v in (done or {}).items() if k != "token"})
    did, secret = token.split(".") if token else ("", "x" * 43)
    s, _, b = A("GET", "state", token=token)
    check("the token reads the state", s == 200 and isinstance(b.get("sessions"), list), (s, str(b)[:200]))
    s, _, b = A("GET", "hello", token=token)
    check("hello with the token names the device", b.get("device") == {"id": did, "name": "iPhone"} and b.get("paired") is True, b)
    s, _, b = call("GET", "/api/access", headers=browser(cookie=cookie))
    row = next((x for x in b.get("devices", []) if x["id"] == did), {})
    check("Paired devices lists the app with its kind", row.get("kind") == "app" and row.get("claim") == "Context Hub app on iPhone" and "hash" not in row and "salt" not in row, row)
    s, h, b = call("GET", "/api/state", headers={**browser(), "Cookie": f"hub_device={token}"})
    check("the app's token as a browser cookie is no paired device", s == 200, s)
    s, _, b = call("POST", "/api/groups", {}, {**browser(True), "Cookie": f"hub_device={token}"})
    check("…so a write with it as a cookie is refused (the switch is on)", s == 403 and b.get("unpaired") is True, (s, b))
    # the same code typed over /api is a cookie and no token
    s, _, st2 = call("POST", "/api/access/pair/start", {}, {**browser(True), "User-Agent": APP_UA})
    s, h, d2 = call("POST", "/api/access/pair/finish", {"pairing": st2["pairing"], "code": code(), "name": "Phone page", "as": "app"}, {**browser(True), "User-Agent": APP_UA})
    check("a code typed over /api, even with as: app: a cookie and no token", s == 200 and "hub_device=" in h.get("set-cookie", "") and "token" not in d2 and d2["device"]["kind"] == "browser", d2)
    # "Changes only from paired devices" is on
    s, _, b = A("POST", "sessions/deadbeef/rename", {"title": "x"}, token=token)
    check("with the switch on, an app write passes the gate", s != 403 and not (isinstance(b, dict) and b.get("unpaired")), (s, b))
    s, _, b = call("POST", "/api/sessions/deadbeef/rename", {"title": "x"}, browser(True))
    check("…and an unpaired browser's is still refused", s == 403 and b.get("unpaired") is True, (s, b))
    s, _, b = A("PUT", "settings", {"theme": "dark"}, token=token)
    check("the app may change a setting (refuses_setting passes for its device)", s == 200 and b.get("paired_devices", {}).get("paired") is True, (s, str(b)[:200]))

    # the app rules (§2.6), each against a paired browser doing the same
    s, _, b = A("POST", "sessions", {"project": "tidepool", "kind": "shell", "tasks": [""]}, token=token)
    check("app rule: a shell", s == 403 and b == {"error": "A shell is opened on the Mac.", "desk": True}, (s, b))
    for method, rest, body, sentence in (
            ("POST", "terminal/scratch", {"sid": "deadbeef"}, "The terminal is on the Mac."), ("POST", "terminal/test", {}, "The terminal is on the Mac."),
            *(("PUT" if r == "designer" else "POST", f"roles/{r}" if r else "roles", {}, "Roles are changed on the Mac for now.")
              for r in ("designer", "", "copy", "designer/project", "starters", "designer/reset", "designer/back", "designer/keep", "designer/delete", "designer/duplicate",
                        "designer/restore", "designer/project/clear", "designer/project/back")),
            ("DELETE", "roles/designer", None, "Roles are changed on the Mac for now."),
            ("POST", "sync/setup", {}, "Set this up on the Mac: it shows a recovery key there."), ("POST", "sync/join", {}, "Set this up on the Mac: it shows a recovery key there."),
            ("POST", "sync/recover", {}, "Set this up on the Mac: it shows a recovery key there."), ("POST", "sync/rotate", {}, "Set this up on the Mac: it shows a recovery key there."),
            ("POST", "sessions/deadbeef/reveal", {}, "That opens on the Mac."), ("GET", "browser/state", None, "That opens on the Mac.")):
        s, _, b = A(method, rest, body, token=token)
        check(f"app rule: {method} {rest}", s == 403 and b == {"error": sentence, "desk": True}, (s, b))
    for method, rest, body in (("POST", "terminal/test", {"pattern": "x", "text": "x"}), ("PUT", "roles/designer", {"text": "x"}), ("POST", "sessions/deadbeef/reveal", {})):
        s, _, b = call(method, f"/api/{rest}", body, browser(method != "GET", cookie))
        check(f"…a paired browser is not refused by it: {method} {rest} ({s})", not (isinstance(b, dict) and b.get("desk")), (s, b))
    s, _, b = A("GET", "roles", token=token)
    check("…roles stay readable from the app (GET roles)", not (isinstance(b, dict) and b.get("desk")), (s, str(b)[:200]))
    s, _, b = call("POST", "/api/roles/starters", {}, browser(True, cookie))
    check("…and a paired browser's roles/starters is not refused by it", not (isinstance(b, dict) and b.get("desk")), (s, b))

    # Skip permissions (D37)
    actions = LAB.state / "person-actions.jsonl"
    skip_rows = lambda: [json.loads(l) for l in (actions.read_text().splitlines() if actions.exists() else []) if "Skip permissions" in l]
    s, _, b = A("POST", "sessions", {"project": "tidepool", "tasks": [""], "mode": "bypassPermissions"}, token=token)
    check("Skip permissions: a start without the confirm is 409 confirm", s == 409 and b == {"error": "Skip permissions needs your yes on the iPhone first.", "confirm": "skip-permissions"}, (s, b))
    s, _, b = A("POST", "sessions", {"project": "tidepool", "tasks": [""], "mode": "bypassPermissions", "confirm": "yes"}, token=token)
    check("…a confirm that isn't the word is no confirm", s == 409 and b.get("confirm") == "skip-permissions", (s, b))
    s, _, b = A("POST", "sessions", {"project": "tidepool", "tasks": [""], "mode": "bypassPermissions", "confirm": "skip-permissions"}, token=token)
    started_sid = (b.get("ids") or [""])[0] if isinstance(b, dict) else ""
    check("…with the confirm it starts", s == 200 and bool(started_sid), (s, b))
    rows = skip_rows()
    check("…and the action log names the device (the caller crossed into the executor)", len(rows) == 1 and rows[0]["what"] == "Skip permissions, from “iPhone”" and rows[0]["project"] == "tidepool", rows)
    s, _, b = A("POST", "sessions", {"project": "@hub", "tasks": [""]}, token=token)
    check("…a hub-wide session (always without permission prompts) needs the confirm too", s == 409 and b.get("confirm") == "skip-permissions", (s, b))
    s, _, b = A("POST", f"sessions/{started_sid}/mode", {"mode": "bypassPermissions"}, token=token)
    check("a mode change to Skip permissions without the confirm: 409 confirm", s == 409 and b.get("confirm") == "skip-permissions", (s, b))
    s, _, b = A("POST", f"sessions/{started_sid}/mode", {"mode": "bypassPermissions", "confirm": "skip-permissions"}, token=token)
    check("…with it, it reaches set_mode (a stand-in pane shows no mode: the hub's own refusal)", s == 409 and "confirm" not in b, (s, b))
    s, _, b = A("POST", f"sessions/{started_sid}/mode", {"mode": "auto"}, token=token)
    check("…another mode needs no confirm", "confirm" not in b, (s, b))
    s, _, b = A("PUT", "settings", {"default_mode": "bypassPermissions"}, token=token)
    check("Skip permissions as the default from the app: refused", s == 409 and b == {"error": "Skip permissions can't be the default from the iPhone. Choose it for each session.", "name": "default_mode"}, (s, b))
    s, _, b = call("PUT", "/api/settings", {"default_mode": "bypassPermissions"}, browser(True, cookie))
    check("…from a paired browser it is set, as today", s == 200, (s, str(b)[:200]))
    for label, body in (("an empty mode", {"project": "tidepool", "tasks": [""], "mode": ""}), ("no mode", {"project": "tidepool", "tasks": [""]})):
        s, _, b = A("POST", "sessions", body, token=token)
        check(f"a start with {label} and Skip permissions as the hub's default: 409 confirm", s == 409 and b.get("confirm") == "skip-permissions", (s, b))
    s, _, b = A("POST", "sessions", {"project": "tidepool", "tasks": [""], "mode": "auto"}, token=token)
    check("…a start that names another mode passes", s == 200, (s, b))
    s, _, b = call("POST", "/api/sessions", {"project": "tidepool", "tasks": [""], "mode": ""}, browser(True, cookie))
    check("a paired browser's start with that default: as today, no confirm", s == 200, (s, b))
    s, _, b = call("POST", f"/api/sessions/{started_sid}/mode", {"mode": "bypassPermissions"}, browser(True, cookie))
    check("…its mode change to Skip permissions: no confirm asked", "confirm" not in b, (s, b))
    check("…and the browser's starts and changes add no line naming a device", len(skip_rows()) == 1, skip_rows())
    call("PUT", "/api/settings", {"default_mode": ""}, browser(True, cookie))

    # Skip permissions wherever the mode is decided, not only on POST sessions (review of H1): a resume in the saved mode, the Dream Catcher
    def ended_session(mode):
        sid, folder = os.urandom(4).hex(), LAB.home / "projects" / "tidepool"
        claude_id = "0f0e0d0c-0b0a-4909-8807-%012x" % int(sid, 16)
        transcript = LAB.home / ".claude" / "projects" / "-tidepool" / f"{claude_id}.jsonl"
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "made up"}}) + "\n")
        (LAB.state / "events").mkdir(parents=True, exist_ok=True)
        (LAB.state / "events" / f"{sid}.json").write_text(json.dumps({"transcript": str(transcript), "at": time.time() - 900}))
        (LAB.state / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "project": "tidepool", "repo": str(folder), "folder": str(folder), "title": f"tidepool · Saved {mode or 'default'}",
                                                                          "kind": "claude", "created": time.time() - 900, "task": "", "mode": mode, "model": "", "effort": "", "claude_session": claude_id}))
        return sid
    before = len(skip_rows())
    saved = ended_session("bypassPermissions")
    s, _, b = A("POST", f"sessions/{saved}/resume", {}, token=token)
    check("a resume of a session saved in Skip permissions, from the app without the confirm: 409 confirm", s == 409 and b == {"error": "Skip permissions needs your yes on the iPhone first.", "confirm": "skip-permissions"}, (s, b))
    s, _, b = A("POST", f"sessions/{saved}/resume", {"confirm": "skip-permissions"}, token=token)
    check("…with the confirm it resumes, and the action log names the device", s == 200 and len(skip_rows()) == before + 1 and skip_rows()[-1]["what"] == "Skip permissions, from “iPhone”", (s, b, skip_rows()[-1:]))
    s, _, b = A("POST", f"sessions/{ended_session('auto')}/resume", {}, token=token)
    check("…a session saved in another mode resumes from the app with no confirm", s == 200, (s, b))
    s, _, b = call("POST", f"/api/sessions/{ended_session('bypassPermissions')}/resume", {}, browser(True, cookie))
    check("…a paired browser's resume of one saved in Skip permissions: as today, no confirm, no line", s == 200 and len(skip_rows()) == before + 1, (s, b))
    s, _, b = A("POST", "catcher/run", {}, token=token)
    check("the Dream Catcher (its session always skips permissions) from the app without the confirm: 409 confirm", s == 409 and b.get("confirm") == "skip-permissions", (s, b))
    s, _, b = call("POST", "/api/catcher/run", {}, browser(True, cookie))
    check("…from a paired browser: no confirm asked", not (isinstance(b, dict) and b.get("confirm")), (s, b))

    # WebSocket upgrades on the alias
    key = "dGhlIHNhbXBsZSBub25jZQ=="
    up = raw_head(SERVE, f"GET /api/app/v1/ws/term/{started_sid} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {token}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    check("a WebSocket upgrade on the alias: 404", up.startswith("HTTP/1.1 404"), up[:120])
    up = raw_head(SERVE, f"GET /api/app/v1/stream HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {token}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    check("…on any path", up.startswith("HTTP/1.1 404"), up[:120])

    # the stream, and a removal
    sock = socket.create_connection(("127.0.0.1", SERVE), timeout=20)
    sock.sendall(f"GET /api/app/v1/stream HTTP/1.1\r\nHost: x\r\nUser-Agent: {APP_UA}\r\nAccept: text/event-stream\r\nAuthorization: Bearer {token}\r\n\r\n".encode())
    got, end = b"", time.time() + 10
    while time.time() < end and b"event: full" not in got:
        got += sock.recv(65536)
    check("the stream over the alias: 200, then the whole state", got.startswith(b"HTTP/1.1 200") and b"event: full" in got, got[:200])
    # …and to an app that takes gzip: the same events, gzipped, each one whole as it comes (nothing held for the next)
    small = socket.create_connection(("127.0.0.1", SERVE), timeout=20)
    small.sendall(f"GET /api/app/v1/stream HTTP/1.1\r\nHost: x\r\nUser-Agent: {APP_UA}\r\nAccept: text/event-stream\r\nAccept-Encoding: gzip, deflate\r\nAuthorization: Bearer {token}\r\n\r\n".encode())
    raw, text, end = b"", b"", time.time() + 25
    while time.time() < end and b"event: ping" not in text:
        raw += small.recv(65536)
        head, _, packed = raw.partition(b"\r\n\r\n")
        text = zlib.decompressobj(31).decompress(packed) if b"content-encoding: gzip" in head.lower() and packed else b""
    small.close()
    full = re.search(rb"event: full\ndata: ([^\n]*)\n\n", text)
    whole = json.loads(full[1]) if full else {"state": {"sessions": []}}
    plain = call("GET", "/api/state", None, browser(True, cookie))[2]
    check("the stream to an app that takes gzip: the whole state, with /api/state's sessions and parts",
          [r["id"] for r in whole["state"]["sessions"]] == [r["id"] for r in plain["sessions"]] and set(whole["state"]) == set(plain), raw[:300])
    check("…and a ping comes whole, not held back", re.search(rb"event: ping\ndata: [^\n]*\n\n", text) is not None, text[-200:])
    s, _, removed = call("DELETE", f"/api/access/devices/{did}", None, browser(True, cookie))
    at, tail, closed = time.time(), b"", False
    sock.settimeout(1)
    while time.time() - at < 13:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            continue
        if not chunk:
            closed = True
            break
        tail += chunk
    took = time.time() - at
    sock.close()
    check(f"a removal: the open stream gets bye and is closed ({took:.1f} s, within one ping)", s == 200 and b'event: bye\ndata: {"why":"removed"}' in tail and closed and took < 10.5, (s, tail[-200:], closed))
    s, _, b = A("GET", "state", token=token)
    check("…the next request is 401 removed", s == 401 and b.get("removed") is True, (s, b))
    s, _, b = call("POST", f"/api/access/devices/{did}/undo", {"token": removed.get("undo")}, browser(True, cookie))
    s2, _, b2 = A("GET", "state", token=token)
    check("Undo within 10 s brings the same token back", s == 200 and did in b.get("restored", []) and s2 == 200, (s, b, s2))

    # the secret is in no file the hub keeps, nor in its log
    hits = []
    for folder in (ROOT, Path(os.environ.get("TMPDIR", "/tmp"))):
        for path in folder.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink() and secret.encode() in path.read_bytes():
                    hits.append(str(path))
            except OSError:
                pass
    check("grep for the app's secret under the lab, its state, attempts.jsonl and the server log: 0 hits", not hits and (LAB.state / "access" / "devices.json").exists(), hits)
    check("…and devices.json holds the app device with its kind", '"kind": "app"' in (LAB.state / "access" / "devices.json").read_text())

    # 20 bearers that don't fit in a minute: the next is 429, a valid one still passes
    for _ in range(21):
        A("GET", "state", token="0123456789abcdef." + "B" * 43)
    s, _, b = A("GET", "state", token="0123456789abcdef." + "B" * 43)
    s2, _, _ = A("GET", "state", token=token)
    check("past 20 bearers that don't fit in a minute: 429; the paired app still gets in", s == 429 and "again_at" in b and s2 == 200, (s, b, s2))
    s, _, _ = call("DELETE", f"/api/access/devices/{did}", None, browser(True, cookie))
    s2, _, b2 = A("GET", "state", token=token)
    s3, _, b3 = A("GET", "state", token="fedcba9876543210." + "C" * 43)
    check("…a phone removed while the limiter says 429 still learns it was removed (401 removed); a bearer never paired still gets 429",
          s == 200 and s2 == 401 and b2.get("removed") is True and s3 == 429, (s, s2, b2, s3))
finally:
    if serve.poll() is None:
        os.killpg(serve.pid, signal.SIGTERM)
    stop_server(proc)

# In process: what needs no server.
os.environ.update(LAB.env())
sys.path.insert(0, str(HUB))
import hub_app, hub_browser
check("the guard on its own: a mode change with the confirm passes it", hub_app.refuses("POST", ["api", "sessions", "deadbeef", "mode"], {"mode": "bypassPermissions", "confirm": "skip-permissions"}) is None)
head = hub_browser._upstream_head("GET", "/", [("Authorization", f"Bearer {'0' * 16}.{'A' * 43}"), ("Cookie", "hub_device=x; theirs=1")], 3000).decode()
check("the preview proxy drops a bearer in the hub's shape, as it drops the hub's cookies", "Authorization" not in head and "hub_device" not in head and "theirs=1" in head, head)
head = hub_browser._upstream_head("GET", "/", [("Authorization", "Basic eDp5")], 3000).decode()
check("…and passes a dev server's own Basic auth on", "Authorization: Basic eDp5" in head, head)

# Skip permissions where the mode is decided (review of H1): the routes that start or resume a session without naming a mode
import asyncio, hub_base, hub_data, hub_prs, hub_catcher, hub_push
from hub_base import Refused
proposal = ROOT / "made-up-proposal.md"
proposal.write_text("- [x] 1. A made-up item\n")
hub_data.open_only = lambda store, name, what: proposal
held_record = hub_data.kit.record_of


def waiting_now():
    hub_data.kit.record_of = lambda store: {"left": [{"waiting": "a session"}], "proposals": []}
    try:
        return hub_data.waiting_session("tidepool", {})
    finally:
        hub_data.kit.record_of = held_record


held_value = hub_data.settings.value
hub_data.settings.value = lambda key: "bypassPermissions" if key == "default_mode" else held_value(key)
hub_data.tmux = lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "the in-process check starts nothing")


def confirm_asked(fn):
    try:
        fn()
    except Refused as refused:
        return refused.more.get("confirm") == "skip-permissions", str(refused)
    return False, "no refusal"


lost_sid = "c0ffee01"
(LAB.state / "sessions").mkdir(parents=True, exist_ok=True)
(LAB.state / "sessions" / f"{lost_sid}.json").write_text(json.dumps({"id": lost_sid, "project": "tidepool", "repo": str(LAB.home / "projects" / "tidepool"), "folder": str(LAB.home / "projects" / "tidepool"),
                                                                       "title": "tidepool · Lost", "kind": "claude", "created": time.time(), "task": "", "mode": "bypassPermissions", "model": "", "effort": ""}))
hub_data.write_alive({"alive": {}, "lost": {lost_sid: {"at": time.time()}}})
routes = (("dream/apply (apply_dream, the hub's default mode)", lambda: hub_data.apply_dream("tidepool", {"file": "made-up-proposal.md"})),
          ("dream/session (waiting_session)", waiting_now),
          ("a pull request's new session (hub_prs._start_new)", lambda: hub_prs._start_new({"project": "tidepool", "number": 7, "id": "made-up", "sessions": []}, {"how": "author"}, "Made-up words")),
          ("lost/resume (a session saved in Skip permissions)", lambda: hub_data.resume_lost({})),
          ("catcher/run", lambda: hub_catcher.start({})))
for confirmed in (False, True):
    token_ctx = hub_base.CALLER.set({"kind": "app", "device": {"id": "0123456789abcdef", "name": "iPhone"}, "confirm": confirmed})
    try:
        for label, fn in routes:
            asked, said = confirm_asked(fn)
            if confirmed:
                check(f"…{label} with the confirm: past the rule (it fails later, at the stand-in tmux)", not asked, said)
            else:
                check(f"from the app without the confirm, {label}: 409 confirm", asked, said)
    finally:
        hub_base.CALLER.reset(token_ctx)
for label, fn in routes[:3]:
    asked, said = confirm_asked(fn)
    check(f"…from a browser, {label}: no confirm asked", not asked, said)

# the stream checks its device once it is registered, and every PING however busy the feed (review of H1)
hub_push.PING = 0.4


class Writer:
    def __init__(self):
        self.out = b""

    def write(self, data):
        self.out += data

    async def drain(self):
        return None


async def one_stream(paired_now, feed=False, seconds=3.0):
    reader = asyncio.StreamReader()
    writer = Writer()
    hub_push._still_paired = paired_now
    hub_push._latest, hub_push._seq, hub_push._writes, hub_push._latest_gen, hub_push._latest_at = {"sessions": []}, 1, 0, 0, time.monotonic()
    hub_push._wake = asyncio.Event()
    task = asyncio.ensure_future(hub_push.stream(reader, writer, "", device="0123456789abcdef"))
    end = time.monotonic() + seconds
    while time.monotonic() < end and not task.done():
        if feed:
            for st in list(hub_push._streams):
                st["queue"].put_nowait(hub_push._event("diff", {"seq": 2, "ops": []}))
        await asyncio.sleep(0.05)
    reader.feed_eof()
    await asyncio.wait_for(task, 3)
    return writer.out.decode()


out = asyncio.get_event_loop().run_until_complete(one_stream(lambda did: False, seconds=1.0))
check("a stream whose device is removed between admission and registering: bye before any state", "event: bye" in out and "event: full" not in out, out[-300:])
flips = {"at": time.monotonic() + 0.6}
out = asyncio.get_event_loop().run_until_complete(one_stream(lambda did: time.monotonic() < flips["at"], feed=True, seconds=3.0))
check("a busy stream (a diff every 50 ms, never a ping) still checks its device each PING: bye once it is gone", "event: bye" in out and out.rstrip().endswith('data: {"why":"removed"}'), out[-300:])

if "--keep" not in ARGV:
    subprocess.run(["chflags", "-R", "nouchg", str(ROOT)], capture_output=True)  # the kit locks each store's ORG.md (uchg)
    shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
