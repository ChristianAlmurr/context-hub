#!/usr/bin/env python3
"""The iPhone app's contract, v1 (docs/design/ios/api.md §4 and §5): every route the app uses, called through the alias
with a paired app's token, and the fields the app reads checked for being there and of their type. A change to the hub
that renames or drops one of them fails here.

A lab of its own in a temporary folder (tests/browser_kit.Lab: made-up projects in fresh git repos, a stand-in
`claude` that never runs Claude, the pairing dialog replaced by HUB_PAIR_SHOW), the Serve stand-in in front of it, and
made-up sessions: one waiting on a question (a tmux pane showing a screen captured from Claude Code, tests/screens),
one idle, one ended; a transcript with your words, Claude's, steps, a picture and an AskUserQuestion.

  /usr/bin/python3 tests/app_contract_check.py [--port 8880] [--serve 8882] [--socket agent-hub-ios1] [--cdp 9395]
                                               [--write [<dir>]] [--keep]

--write saves each answer as the app's fixtures, plus the stream as scripted SSE (full, a diff, a ping, bye), with
every path, name and secret of the lab replaced by made-up ones. The folder defaults to the app's own repo,
/Users/mrbeams/projects/context-hub-ios/Fixtures/hub (it is written, never committed, from here).
Routes that act on the Mac's world (update/apply, a dream run, sync setup) are not called: §2.6 or their own guards
cover them, and their answers are refusals in the hub's words.
"""
import base64, http.client, json, os, re, shutil, signal, socket, struct, subprocess, sys, tempfile, time, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]


def arg(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) and not ARGV[ARGV.index(name) + 1].startswith("--") else default


PORT, SERVE, SOCKET, CDP = int(arg("--port", "8880")), int(arg("--serve", "8882")), arg("--socket", "agent-hub-ios1"), int(arg("--cdp", "9395"))
DEFAULT_OUT = "/Users/mrbeams/projects/context-hub-ios/Fixtures/hub"
OUT = Path(arg("--write", DEFAULT_OUT)) if "--write" in ARGV else None
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="app-contract-")))
sys.path.insert(0, str(HERE))
import browser_kit

LAB = browser_kit.Lab(ROOT / "lab", port=PORT, cdp=CDP, socket_name=SOCKET)
ORIGIN, LOGIN = LAB.origin, browser_kit.LOGIN
APP_UA = "ContextHub-iOS/1.0 (iPhone; iOS 26.2)"
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
TMUX = ["tmux", "-L", SOCKET]
fails, saved = 0, {}

for port in (PORT, PORT + 1, SERVE):
    if subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
        raise SystemExit(f"Port {port} is taken: stop what holds it, or pass --port / --serve.")


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


# ── the pinned shapes: a key ending in ? may be missing; a tuple is any of its types ──
NUM, S, B, D, L, ANY, N = (int, float), str, bool, dict, list, object, type(None)


def problems(value, spec, where="") -> list:
    if spec is ANY:
        return []
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            return [f"{where or 'answer'}: not an object ({type(value).__name__})"]
        out = []
        for key, sub in spec.items():
            optional = key.endswith("?")
            name = key.rstrip("?")
            if name not in value:
                if not optional:
                    out.append(f"{where}.{name}: missing")
                continue
            out += problems(value[name], sub, f"{where}.{name}")
        return out
    if isinstance(spec, list):
        if not isinstance(value, list):
            return [f"{where}: not a list ({type(value).__name__})"]
        return [p for i, item in enumerate(value[:50]) for p in problems(item, spec[0], f"{where}[{i}]")] if spec else []
    kinds = spec if isinstance(spec, tuple) else (spec,)
    if isinstance(value, bool) and bool not in kinds and object not in kinds:
        return [f"{where}: a bool, wanted {'/'.join(k.__name__ for k in kinds)}"]
    return [] if isinstance(value, kinds) else [f"{where}: {type(value).__name__}, wanted {'/'.join(k.__name__ for k in kinds)}"]


ROW = {"id": S, "project": S, "title": S, "kind": S, "created": NUM, "mode": (S, N), "model": (S, N), "effort": (S, N), "pinned": (B, N), "isolate": (B, N),
       "alive": B, "state": S, "orb": (S, N), "activity": ANY, "asking?": (S, N), "asks": B, "turn": ANY,
       "branch?": (S, N), "error?": (S, N), "decisive?": ANY, "tree?": (D, N), "orch?": (D, B, N), "role?": (D, S, N), "resumable?": (B, N)}
STATE = {"sessions": [ROW], "projects": L, "groups": (D, L), "catcher": (D, N), "reads": (D, L), "access": (D, N), "version": S, "at": NUM, "prs?": (D, L, N)}
STEP = {"n": int, "k": S, "what": S, "path?": S}  # n and path: H3
ITEM = {"kind": S, "id": S, "text?": (S, N), "at?": (S, NUM, N), "media?": [{"kind": S, "path?": S, "blob?": S, "url?": S, "name?": S, "w?": (int, N), "h?": (int, N), "size?": int}],
        "steps?": [STEP], "count?": int, "errors?": int}  # id and size: H3
PLAN_LINE = {"key": S, "text": S}
LAST = {"name": S, "display": S, "at": NUM, "plan": [PLAN_LINE], "done": [S], "ok": B, "error?": S, "plain?": S, "detail?": S, "folder?": S, "git?": B, "fresh?": (S, N)}
PROGRESS = {"name": S, "step": S, "plan": [PLAN_LINE], "done": [S], "last": (dict, N)}
INFO = {"name": S, "path": S, "folder?": S, "kind": S, "size": int, "modified": NUM, "width?": int, "height?": int, "duration?": NUM, "pages?": int, "poster?": B}
RECORD = {"title": S, "note?": (S, N), "closedAt?": ANY, "closeResult?": ANY, "created": (NUM, N), "folder": (S, N), "kept?": ANY, "running": L, "items": [ITEM],
          "earlier": int, "sign": S}
OPTION = {"n": int, "label": S, "description?": S, "checked?": B, "text?": ANY, "value?": ANY, "row?": int, "apart?": B}
DIALOG = {"kind": S, "question": S, "detail?": S, "multi": B, "options": [OPTION], "steps?": L, "step?": ANY, "next?": ANY, "rows?": L, "review?": L, "warning?": ANY, "sign": S}
PEEK = {"id": S, "title": S, "state": S, "orb": (S, N), "activity": ANY, "turn": ANY, "error": (S, N), "asking": (S, N), "text": (S, N), "at": ANY, "live": B, "typed": B,
        "menu": (S, N), "options": [OPTION], "dialog": (dict, N)}
HELLO = {"hub": S, "api": [int], "name": S, "version": D, "build": S, "origin": S, "features": {k: B for k in ("orch", "roles", "prs", "advise", "templates", "learn", "catcher", "batch", "interrupt")},
         "push": {"ready": B, "topic": S}, "device?": {"id": S, "name": S}, "paired?": B}
DEVICE = {"id": S, "name": S, "claim": S, "kind": S, "paired_at": NUM, "used_at": NUM, "this": B}
REFUSAL = {"error": S}


# ── requests ──
def call(method, path, body=None, headers=None, port=None, raw=None):
    port = port or PORT
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = {"Host": f"127.0.0.1:{PORT}", **({"Tailscale-User-Login": LOGIN} if port == PORT else {}), **(headers or {})}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None and raw is None:
        h.setdefault("Content-Type", "application/json")
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    blob = r.read()
    c.close()
    try:
        parsed = json.loads(blob)
    except ValueError:
        parsed = None
    return r.status, {k.lower(): v for k, v in r.getheaders()}, parsed, blob


TOKEN = ""


def A(method, rest, body=None, **kw):
    return call(method, f"/api/app/v1/{rest}", body, {"User-Agent": APP_UA, "Accept": "application/json", **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}), **kw.pop("headers", {})},
                port=SERVE, **kw)


def hit(name, method, rest, body=None, ok=(200,), pin=None, json_answer=True, **kw):
    """One route through the alias: its status among `ok`, a JSON answer (or bytes), the pinned fields; kept as a fixture."""
    status, headers, parsed, blob = A(method, rest, body, **kw)
    good = status in ok and (parsed is not None if json_answer else True)
    found = problems(parsed, pin if status < 300 else REFUSAL) if pin is not None and parsed is not None else ([] if status < 300 or parsed is None else problems(parsed, REFUSAL))
    check(f"{method} {rest.split('?')[0]}: {status}{' · ' + ', '.join(found[:3]) if found else ''}", good and not found, (status, blob[:300]))
    if parsed is not None:
        saved[name] = {"request": {"method": method, "path": f"/api/app/v1/{rest}", **({"body": body} if body is not None else {})}, "status": status, "body": parsed}
    return status, parsed, blob


# ── a lab with made-up sessions ──
def png(w, h):
    raw = b"".join(b"\x00" + b"\x80\x90\xa0" * w for _ in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def stamp(ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - ago))


SIDS = {"ask": "c0ffee01", "idle": "c0ffee02", "ended": "c0ffee03", "gone": "c0ffee04"}
FOLDER = LAB.home / "projects" / "tidepool"


def transcript(sid):
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png(48, 32)).decode()}}
    use = lambda i, name, given: {"type": "tool_use", "id": i, "name": name, "input": given}
    res = lambda i, content, **x: {"type": "tool_result", "tool_use_id": i, "content": content, **x}
    you = lambda ago, content: {"type": "user", "timestamp": stamp(ago), "uuid": f"u{ago}", "origin": {"kind": "human"}, "message": {"role": "user", "content": content}}
    back = lambda ago, content: {"type": "user", "timestamp": stamp(ago), "message": {"role": "user", "content": content}}
    claude = lambda ago, blocks: {"type": "assistant", "timestamp": stamp(ago), "message": {"role": "assistant", "model": "claude-opus-5-5", "content": blocks}}
    lines = [you(600, [{"type": "text", "text": "The settings page needs a layout. Here is the old one [Image #1]"}, image]),
             claude(590, [{"type": "text", "text": "I'll read the page and the old layout first."}]),
             claude(585, [use("r1", "Read", {"file_path": str(FOLDER / "shot.png")})]), back(585, [res("r1", [image])]),
             claude(580, [use("b1", "Bash", {"command": "ls web/settings", "description": "List the settings files"})]), back(580, [res("b1", "page.js\nstyle.css")]),
             claude(575, [use("e1", "Edit", {"file_path": str(FOLDER / "README.md"), "old_string": "# tidepool", "new_string": "# tidepool\n"})]), back(575, [res("e1", "ok")]),
             claude(570, [use("q1", "AskUserQuestion", {"questions": [{"question": "Which layout should the page use?", "header": "Layout", "multiSelect": False,
                                                                       "options": [{"label": "Sidebar", "description": "A list at the left"}, {"label": "Top bar", "description": "Tabs along the top"}]}]})]),
             back(560, [res("q1", "User has answered your questions: \"Which layout should the page use?\"=\"Sidebar\".")]),
             claude(555, [{"type": "text", "text": "Sidebar it is. The page is drawn in `shot.png`; next I wire the tabs."}]),
             claude(550, [{"type": "text", "text": "A short walkthrough is in clip.mov, and the old spec in spec.pdf."}])]
    record = LAB.state / "records" / sid
    record.mkdir(parents=True, exist_ok=True)
    (record / "transcript.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))


def session(sid, title, screen=None, more=None):
    (LAB.state / "sessions").mkdir(parents=True, exist_ok=True)
    (LAB.state / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "project": "tidepool", "repo": str(FOLDER), "folder": str(FOLDER), "title": f"tidepool · {title}",
                                                                     "kind": "claude", "created": time.time() - 700, "task": "", "mode": "auto", "model": "", "effort": "", "named": True, **(more or {})}))
    transcript(sid)
    if screen:
        shot = LAB.dir / f"{sid}.screen"
        shutil.copy(HERE / "screens" / screen, shot)
        subprocess.run(TMUX + ["-f", str(HUB / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c",
                               f"while :; do clear; cat {shot}; sleep 2; done # claude"], check=True)


def start_server():
    log = open(LAB.dir / "hub.log", "a")
    proc = subprocess.Popen(["/usr/bin/python3", "server.py"], cwd=HUB, env=LAB.env(), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    end = time.time() + 30
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            return proc
        except OSError:
            time.sleep(0.2)
    raise SystemExit(f"The lab hub didn't start: see {log.name}")


def browser(cookie=""):
    return {"User-Agent": SAFARI, "Origin": ORIGIN, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", **({"Cookie": cookie} if cookie else {})}


def code():
    return (LAB.dir / "pair-code.txt").read_text().strip()


def stream_events(seconds, then=None, until=None):
    """The raw SSE an app stream sends for `seconds` (or until `until` is in it), running `then()` once it has the full."""
    s = socket.create_connection(("127.0.0.1", SERVE), timeout=2)
    s.sendall(f"GET /api/app/v1/stream HTTP/1.1\r\nHost: x\r\nUser-Agent: {APP_UA}\r\nAccept: text/event-stream\r\nAuthorization: Bearer {TOKEN}\r\n\r\n".encode())
    got, end, done = b"", time.time() + seconds, False
    while time.time() < end:
        try:
            chunk = s.recv(65536)
        except socket.timeout:
            chunk = b"."
        if not chunk:
            break
        got += chunk if chunk != b"." else b""
        if then and not done and b"event: full" in got:
            done = True
            then()
        if until and until in got:
            break
    s.close()
    return got.decode(errors="replace").split("\r\n\r\n", 1)[-1]


print(f"Lab in {LAB.dir}", flush=True)
LAB.setup()
cfg = json.loads(LAB.config.read_text())
cfg["settings"] = {"theme": "dark"}
LAB.config.write_text(json.dumps(cfg))
(FOLDER / "shot.png").write_bytes(png(48, 32))
(FOLDER / "notes.md").write_text("# Notes\nA made-up file.\n")
subprocess.run(["git", "-C", str(FOLDER), "remote", "add", "origin", "git@github.com:tidepool-labs/tidepool.git"], check=True)  # made up: only its address is read
shutil.copy(HERE / "screens" / "clip.mov", FOLDER / "clip.mov")  # 2 s, 64x48 (tests/make_clip.swift)
(FOLDER / "spec.pdf").write_bytes(b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>endobj\n"
                                  b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]>>endobj\n4 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
session(SIDS["ask"], "Settings layout", "ask-single.ansi")
session(SIDS["idle"], "Tabs wiring", "named-idle.txt")
session(SIDS["ended"], "An old one")
session(SIDS["gone"], "One to delete")
proc = start_server()
serve = subprocess.Popen(["/usr/bin/python3", str(HERE / "serve_standin.py"), "--port", str(SERVE), "--to", f"127.0.0.1:{PORT}", "--login", LOGIN, "--origin", ORIGIN],
                         stdout=open(LAB.dir / "serve.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
time.sleep(0.8)
sse = ""
try:
    # pairing (§2.5): a browser first, so the switch is on as it will be, then the app
    _, _, st, _ = call("POST", "/api/access/pair/start", {}, browser())
    _, h, _, _ = call("POST", "/api/access/pair/finish", {"pairing": st["pairing"], "code": code(), "name": "Desk"}, browser())
    COOKIE = "hub_device=" + re.match(r"hub_device=([^;]+)", h["set-cookie"])[1]
    hit("hello", "GET", "hello", pin=HELLO)
    s, started, _ = hit("access_pair_start", "POST", "access/pair/start", {}, pin={"pairing": S, "until": NUM, "claim": S})
    hit("access_pair_poll", "GET", f"access/pair/poll/{started['pairing']}", pin={"state": S, "until?": ANY})
    s, done, _ = hit("access_pair_finish", "POST", "access/pair/finish", {"pairing": started["pairing"], "code": code(), "name": "iPhone", "as": "app"},
                     pin={"ok": B, "token": S, "on": B, "first": B, "device": DEVICE})
    TOKEN = done["token"]
    _, again, _ = hit("access_pair_start_2", "POST", "access/pair/start", {})
    hit("access_pair_finish_wrong", "POST", "access/pair/finish", {"pairing": again["pairing"], "code": "000000" if code() != "000000" else "111111"}, ok=(409,))
    hit("access_pair_cancel", "POST", "access/pair/cancel", {"pairing": again["pairing"]}, pin={"ok": B})
    hit("hello_paired", "GET", "hello", pin={**HELLO, "device": {"id": S, "name": S}, "paired": B})
    time.sleep(2.5)  # the pane is drawn and read

    # §4.1 the whole state, with a website on tidepool's profile (H4)
    hit("project_profile", "POST", "p/tidepool/profile", {"site": "https://tidepool.example.com"}, pin={"ok": B})
    hit("project_profile_bad_site", "POST", "p/tidepool/profile", {"site": "http://tidepool.example.com"}, ok=(409,))
    s, state, _ = hit("state", "GET", "state", pin=STATE)
    tidepool = next((p for p in (state or {}).get("projects", []) if p.get("name") == "tidepool"), {})
    check("…the profile's website reaches state.projects[], and the name is kept (H4)", tidepool.get("site") == "https://tidepool.example.com" and tidepool.get("display") == "tidepool", {k: tidepool.get(k) for k in ("display", "site", "icon")})
    rows = {r["id"]: r for r in (state or {}).get("sessions", [])}
    check("the waiting session is a needs row with what it asks", rows.get(SIDS["ask"], {}).get("state") == "needs" and "layout" in (rows[SIDS["ask"]].get("asking") or ""), rows.get(SIDS["ask"]))
    hit("home", "GET", "home", pin=D)

    # §4.2 a session
    sid, idle, ended = SIDS["ask"], SIDS["idle"], SIDS["ended"]
    s, record, _ = hit("session_record", "GET", f"sessions/{sid}/record?n=60", pin=RECORD)
    kinds = [i["kind"] for i in (record or {}).get("items", [])]
    check("the record has your words, Claude's, steps and the question", {"you", "claude", "tools", "ask"} <= set(kinds), kinds)
    check("…and the pasted picture is a blob in your words", any(m.get("blob") for i in record["items"] for m in i.get("media", [])), [i.get("media") for i in record["items"]])
    every = [m for i in record["items"] for m in i.get("media", [])]
    check("every item has an id, every step its n, and the Edit step its path (H3)", len({i["id"] for i in record["items"]}) == len(record["items"])
          and all(isinstance(st.get("n"), int) for i in record["items"] for st in i.get("steps", []))
          and any(st.get("path") == str(FOLDER / "README.md") for i in record["items"] for st in i.get("steps", [])), [(i["kind"], i.get("id"), i.get("steps")) for i in record["items"]])
    check("…every file and pasted picture in media has its size in bytes (H3)", every and all(isinstance(m.get("size"), int) for m in every if m.get("path") or m.get("blob"))
          and any(m.get("name") == "clip.mov" and m.get("kind") == "video" for m in every), every)
    hit("session_record_same", "GET", f"sessions/{sid}/record?n=60&have={record['sign']}", pin={"same": B, "sign": S})
    s, peek, _ = hit("session_peek", "GET", f"sessions/{sid}/peek", pin=PEEK)
    dialog = (peek or {}).get("dialog") or {}
    check("the peek's dialog: the question, its options and its sign", not problems(dialog, DIALOG) and len(dialog.get("options", [])) >= 2, problems(dialog, DIALOG) or dialog)
    hit("session_peek_idle", "GET", f"sessions/{idle}/peek", pin=PEEK)
    hit("session_answer_moved", "POST", f"sessions/{sid}/answer", {"choice": 1, "seen": "0000000000000000"}, ok=(409,))
    check("…an answer to a question that moved: 409 with moved: true", saved["session_answer_moved"]["body"].get("moved") is True, saved["session_answer_moved"]["body"])
    hit("session_answer", "POST", f"sessions/{sid}/answer", {"choice": 1, "seen": dialog.get("sign", "")}, ok=(200, 409), pin={"ok": B, "sent?": ANY})
    hit("session_key", "POST", f"sessions/{idle}/key", {"key": "esc"}, ok=(200, 409), pin={"ok?": B})
    for what in ("closing", "deleting", "agents", "crew", "shared", "artifacts", "overview", "diff"):
        hit(f"session_{what}", "GET", f"sessions/{idle}/{what}", ok=(200, 409), pin=ANY)
    hit("session_artifact_text", "GET", f"sessions/{idle}/artifact-text?path={FOLDER / 'notes.md'}", ok=(200, 409), pin=ANY)
    hit("session_preview", "GET", f"sessions/{idle}/preview?path={FOLDER / 'notes.md'}", ok=(200, 409), pin=ANY)
    hit("session_info", "GET", f"sessions/{sid}/info?path={FOLDER / 'shot.png'}", pin=INFO)
    s, info, _ = hit("session_info_video", "GET", f"sessions/{sid}/info?path={FOLDER / 'clip.mov'}", pin={**INFO, "duration": NUM, "width": int, "height": int, "poster": B})
    check("…a video's length, picture size and poster (H3)", (info or {}).get("duration") == 2.0 and (info.get("width"), info.get("height")) == (64, 48) and info.get("poster") is True, info)
    s, info, _ = hit("session_info_pdf", "GET", f"sessions/{sid}/info?path={FOLDER / 'spec.pdf'}", pin={**INFO, "pages": int})
    check("…a PDF's pages (H3)", (info or {}).get("pages") == 2, info)
    hit("session_mode_confirm", "POST", f"sessions/{idle}/mode", {"mode": "bypassPermissions"}, ok=(409,), pin={"error": S, "confirm": S})
    hit("session_mode", "POST", f"sessions/{idle}/mode", {"mode": "acceptEdits"}, ok=(200, 409), pin={"mode": S})
    hit("session_model", "POST", f"sessions/{idle}/model", {"model": "opus"}, ok=(200, 409), pin=ANY)
    hit("session_rename", "POST", f"sessions/{idle}/rename", {"title": "Tabs wiring, again"}, ok=(200, 409), pin=ANY)
    hit("session_pin", "POST", f"sessions/{idle}/pin", {"on": True}, ok=(200,), pin=ANY)
    hit("session_keep_title", "POST", f"sessions/{idle}/keep-title", {"keep": True}, ok=(200, 400, 409), pin=ANY)
    hit("session_port_stop", "POST", f"sessions/{idle}/port-stop", {"port": 5173}, ok=(200, 400, 409), pin=ANY)
    hit("session_review", "POST", f"sessions/{idle}/review", {"comments": []}, ok=(200, 400, 409), pin=ANY)
    hit("session_clear", "POST", f"sessions/{idle}/clear", {}, ok=(200, 409), pin=ANY)
    hit("reads", "POST", "reads", {"marks": {ended: stamp(0)}}, pin=ANY)
    hit("lost_dismiss", "POST", "lost/dismiss", {}, ok=(200, 409), pin=ANY)
    hit("lost_resume", "POST", "lost/resume", {"ids": []}, ok=(200, 409), pin=ANY)
    hit("session_start_confirm", "POST", "sessions", {"project": "tidepool", "tasks": [""], "mode": "bypassPermissions"}, ok=(409,), pin={"error": S, "confirm": S})
    s, made, _ = hit("session_start", "POST", "sessions", {"project": "tidepool", "tasks": ["Draw the tabs"], "mode": "auto"}, pin={"ids": [S]})
    new = (made or {}).get("ids", [""])[0]
    hit("session_stop", "POST", f"sessions/{new}/stop", {}, ok=(200, 409), pin=ANY)
    hit("session_dismiss", "POST", f"sessions/{ended}/dismiss", {}, ok=(200, 409), pin=ANY)
    hit("session_resume", "POST", f"sessions/{ended}/resume", {}, ok=(200, 409), pin=ANY)
    hit("session_close", "POST", f"sessions/{new}/close", {"choice": "keep"}, ok=(200, 400, 409), pin=ANY)
    hit("session_delete", "POST", f"sessions/{SIDS['gone']}/delete", {}, ok=(200, 409), pin=ANY)
    hit("session_ended", "POST", f"sessions/deadbeef/answer", {"choice": 1, "seen": ""}, ok=(409,))

    # §4.3 projects, memory, dreams, Dream Catcher
    hit("folders", "GET", "folders", pin=ANY)
    hit("projects_progress", "GET", "projects/progress", pin=PROGRESS)
    hit("projects_create", "POST", "projects", {"name": "Kelp API"}, pin={"name": S, "display": S, "fresh": (S, N)})
    s, progress, _ = hit("projects_progress_made", "GET", "projects/progress", pin={**PROGRESS, "last": LAST})
    check("…how the last create ended, with its plan (H3)", ((progress or {}).get("last") or {}).get("ok") is True and progress["last"]["name"] == "kelp-api" and progress["last"]["done"] == ["folder", "memory", "commit"], progress)
    hit("projects_create_taken", "POST", "projects", {"name": "tidepool"}, ok=(409,))
    s, progress, _ = hit("projects_progress_refused", "GET", "projects/progress", pin={**PROGRESS, "last": LAST})
    check("…and a create that was refused, in the hub's words (H3)", ((progress or {}).get("last") or {}).get("ok") is False and "already a project" in progress["last"].get("error", ""), progress)
    for what in ("home", "agents", "worktrees", "artifacts", "map", "memory", "lessons", "dreams", "pins"):
        hit(f"project_{what}", "GET", f"p/tidepool/{what}", ok=(200, 409), pin=ANY)
    home = saved.get("project_home", {}).get("body") or {}
    check("a project's home gives each repo its https address, from git@ (H4)", [r.get("url") for r in home.get("repos", [])] == ["https://github.com/tidepool-labs/tidepool"], home.get("repos"))
    hit("project_day", "GET", f"p/tidepool/day?day={time.strftime('%Y-%m-%d')}", ok=(200, 409), pin=ANY)
    hit("project_map_find", "GET", "p/tidepool/map-find?q=page", ok=(200, 409), pin=ANY)
    hit("project_file", "GET", "p/tidepool/file?path=ORG.md", ok=(200, 409), pin=ANY)
    hit("project_search", "GET", "p/tidepool/search?q=memory", ok=(200, 409), pin=ANY)
    hit("project_dream", "GET", "p/tidepool/dream?file=none.md", ok=(200, 400, 409), pin=ANY)
    hit("project_icon", "GET", "p/tidepool/icon", ok=(200, 404, 409), json_answer=False)
    hit("project_dream_tick", "POST", "p/tidepool/dream/tick", {}, ok=(400, 409), pin=ANY)
    hit("groups", "POST", "groups", {"op": "create", "name": "Made-up folder"}, pin=ANY)
    hit("catcher", "GET", "catcher", pin=ANY)
    hit("catcher_decide", "POST", "catcher/decide", {}, ok=(400, 409), pin=ANY)

    # §4.4 starting, orchestrating, pull requests, roles, templates, learning
    hit("advise", "GET", "advise?project=tidepool", ok=(200, 404), pin=ANY)
    hit("advise_sources", "GET", "advise/sources?project=tidepool", ok=(200, 400, 404, 409), pin=ANY)
    hit("brief", "GET", "brief?project=tidepool", pin=ANY)
    hit("orch_plain", "GET", f"orch/{idle}", ok=(200, 404, 409), pin=ANY)
    hit("prs", "GET", "prs?project=tidepool", ok=(200, 404), pin=ANY)
    hit("roles", "GET", "roles?project=tidepool", ok=(200, 404), pin=ANY)
    hit("roles_text_refused", "PUT", "roles/designer", {"text": "x"}, ok=(403,), pin={"error": S, "desk": B})
    hit("templates", "GET", "templates", ok=(200, 404), pin=ANY)
    hit("learn", "GET", "learn", ok=(200, 404), pin=ANY)

    # §4.5 settings, access, sync, updates
    hit("settings", "GET", "settings", pin={"paired_devices": {"on": B, "paired": B, "any": B}})
    hit("settings_put", "PUT", "settings", {"theme": "dark"}, pin=D)
    hit("settings_default_refused", "PUT", "settings", {"default_mode": "bypassPermissions"}, ok=(409,), pin={"error": S, "name": S})
    hit("settings_health", "GET", "settings/health", pin=ANY)
    hit("settings_about", "GET", "settings/about", pin=ANY)
    hit("settings_seen", "POST", "settings/seen", {"what": "nothing"}, ok=(200, 400), pin=ANY)
    s, access, _ = hit("access", "GET", "access", pin={"on": B, "paired": B, "devices": [DEVICE], "attempts": L, "pending": L})
    me = next((d for d in (access or {}).get("devices", []) if d["this"]), {})
    check("Paired devices: this iPhone is listed as this device, kind app", me.get("kind") == "app" and me.get("name") == "iPhone", me)
    hit("access_rename", "POST", f"access/devices/{me.get('id')}", {"name": "iPhone"}, pin=D)
    hit("access_attempts_seen", "POST", "access/attempts/seen", {"what": "home"}, pin=D)
    hit("access_pair_code", "POST", "access/pair/code", {}, pin={"give": S, "code": S, "until": NUM})
    hit("sync", "GET", "sync", pin=ANY)
    hit("sync_setup_refused", "POST", "sync/setup", {}, ok=(403,), pin={"error": S, "desk": B})
    hit("update", "GET", "update", pin=ANY)
    hit("update_check", "POST", "update/check", {}, ok=(200, 409), pin=ANY)

    # §4.6 media
    hit("session_thumb", "GET", f"sessions/{sid}/thumb?path={FOLDER / 'shot.png'}&px=320", json_answer=False)
    s, h, _, blob = A("GET", f"sessions/{sid}/thumb?path={FOLDER / 'clip.mov'}&px=640")
    check(f"GET sessions/<id>/thumb of a video: {s}, its poster as a JPEG (H3)", s == 200 and h.get("content-type") == "image/jpeg" and blob[:2] == b"\xff\xd8", (s, h.get("content-type"), blob[:8]))
    s, h, _, blob = A("GET", f"sessions/{sid}/thumb?path={FOLDER / 'notes.md'}&px=320")
    check("…and of a file that is no picture, PDF or video: refused as before", s == 409 and b"That file isn't an image." in blob, (s, blob[:200]))
    s, _, blob = hit("session_file", "GET", f"sessions/{sid}/file?path={FOLDER / 'shot.png'}", json_answer=False)
    check("…the file is the picture's bytes", blob.startswith(b"\x89PNG"), blob[:8])
    s, h, _, blob = A("GET", f"sessions/{sid}/file?path={FOLDER / 'shot.png'}", headers={"Range": "bytes=0-7"})
    check("…a Range gives 206 and those bytes", s == 206 and blob == png(48, 32)[:8], (s, blob))
    blob_ref = next((m["blob"] for i in record["items"] for m in i.get("media", []) if m.get("blob")), "0.1")
    hit("session_blob", "GET", f"sessions/{sid}/blob?ref={blob_ref}", json_answer=False)
    s, h, parsed, _ = call("POST", f"/api/app/v1/sessions/{idle}/upload?name=shot.png", headers={"User-Agent": APP_UA, "Authorization": f"Bearer {TOKEN}",
                                                                                                 "Content-Type": "application/octet-stream"}, port=SERVE, raw=png(48, 32))
    check(f"POST sessions/<id>/upload: {s}", s == 200 and not problems(parsed, {"path": S, "name": S}), parsed)
    saved["session_upload"] = {"request": {"method": "POST", "path": f"/api/app/v1/sessions/{idle}/upload?name=shot.png", "body": "<the file's bytes>"}, "status": s, "body": parsed}
    hit("preview_link_refused", "GET", "preview/link?url=http://10.0.0.9/", pin={"refused?": S})
    hit("preview_cached", "GET", "preview/cached?url=http://10.0.0.9/", pin=ANY)

    # §5 the stream, scripted: the full, a diff (a rename), a ping, then bye on a removal
    def rename():
        call("POST", f"/api/sessions/{idle}/rename", {"title": "Tabs wiring, renamed"}, browser(COOKIE))
    sse = stream_events(13, then=rename, until=b"event: ping")
    check("the stream: retry, a full, a diff and a ping", all(f"event: {e}\n" in sse for e in ("full", "diff", "ping")) and "retry: 2000" in sse, sse[:300])

    def remove():
        call("DELETE", f"/api/access/devices/{me['id']}", None, browser(COOKIE))
    bye = stream_events(12, then=remove, until=b"event: bye")
    check("…and bye when the device is removed", 'event: bye\ndata: {"why":"removed"}' in bye, bye[-200:])
    s, _, b, _ = A("GET", "state")
    check("after the removal the token is refused: 401 removed", s == 401 and b.get("removed") is True, (s, b))
    saved["removed"] = {"request": {"method": "GET", "path": "/api/app/v1/state"}, "status": s, "body": b}
finally:
    if serve.poll() is None:
        os.killpg(serve.pid, signal.SIGTERM)
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(10)
    subprocess.run(TMUX + ["kill-server"], capture_output=True)


# ── the fixtures ──
def made_up(text: str) -> str:
    """Every path, address and secret of the lab as made-up ones."""
    for real, fake in ((str(LAB.home), "/Users/you"), (str(LAB.state), "/Users/you/.local/state/agent-hub"), (str(LAB.dir), "/Users/you/lab"), (str(ROOT), "/Users/you/tmp"), (str(HUB.parent), "/Users/you/projects/agent-hub"),
                       (f"127.0.0.1:{PORT + 1}", "mac-mini.tail4d2a.ts.net:8492"),
                       (ORIGIN, "https://mac-mini.tail4d2a.ts.net"), (f"127.0.0.1:{PORT}", "mac-mini.tail4d2a.ts.net")):
        text = text.replace(real, fake).replace(real.replace("/", "\\/"), fake.replace("/", "\\/"))
    if TOKEN:
        text = text.replace(TOKEN, "3fa1c0d2e4b5a697.XyZ0aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789AbCd")
    return text


if OUT is not None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, answer in saved.items():
        if name.startswith("hello"):
            answer["body"]["name"] = "Mac mini"
        (OUT / f"{name}.json").write_text(made_up(json.dumps(answer, indent=1, ensure_ascii=False)) + "\n")
    events = [e for e in (sse + "\n\n" + bye).split("\n\n") if e.strip()]
    first = lambda kind: next((e for e in events if e.startswith(f"event: {kind}\n")), "")
    (OUT / "stream.sse").write_text(made_up("\n\n".join(events)) + "\n\n")  # retry, full, diff, ping, then a second connection's full and bye
    for kind in ("full", "diff", "ping", "bye"):
        (OUT / f"stream_{kind}.sse").write_text(made_up(first(kind)) + "\n\n")
    check(f"fixtures written to {OUT}: {len(saved)} answers and the stream", (OUT / "stream_full.sse").stat().st_size > 10 and not any(
        TOKEN.split(".")[1] in p.read_text() for p in OUT.iterdir() if TOKEN) and not any(where in p.read_text() for p in OUT.iterdir() for where in (str(ROOT), str(Path.home()), "127.0.0.1")))

if "--keep" not in ARGV:
    subprocess.run(["chflags", "-R", "nouchg", str(ROOT)], capture_output=True)  # the kit locks each store's ORG.md (uchg)
    shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
