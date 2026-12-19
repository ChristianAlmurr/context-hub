#!/usr/bin/env python3
"""What an iPhone registered for notices costs the Mac (docs/design/ios/plan.md H2, "Loop cost"), and how soon a hook's
`needs` becomes a queued notice.

A lab hub (tests/browser_kit.Lab: fresh made-up repos, a stand-in `claude` that never runs Claude) with 12 sessions,
an app device paired through the Serve stand-in and registered for notices, and no page open: the state loop runs its
slow lane for the phone alone. Over the window (10 minutes by default) the CPU time of the hub's process, of the
children it waited for (tmux, ps, git), and of the lab's tmux server, is measured from outside (macOS
proc_pid_rusage, which counts a process's own time and its reaped children's); the budget
is 2% of one core. Then a PermissionRequest hook (hub_event.py, as Claude Code runs it) and Claude's status file say
one session waits: the notice must be queued within 3 s. HUB_PUSH_DRY=1 with a throwaway key: nothing leaves the Mac.

  /usr/bin/python3 tests/notify_cost_check.py [--port 8888] [--serve 8890] [--socket agent-hub-ios2] [--minutes 10]
"""
import http.client, json, os, re, shutil, signal, socket, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]


def arg(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default


PORT, SERVE, SOCKET, MINUTES = int(arg("--port", "8888")), int(arg("--serve", "8890")), arg("--socket", "agent-hub-ios2"), float(arg("--minutes", "10"))
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="notify-cost-")))
sys.path.insert(0, str(HERE))
import browser_kit

LAB = browser_kit.Lab(ROOT / "lab", port=PORT, cdp=9396, socket_name=SOCKET)
APP_UA = "ContextHub-iOS/1.0 (iPhone; iOS 26.2)"
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


def A(method, rest, body=None, token=""):
    conn = http.client.HTTPConnection("127.0.0.1", SERVE, timeout=30)
    headers = {"User-Agent": APP_UA, **({"Authorization": f"Bearer {token}"} if token else {}), **({"Content-Type": "application/json"} if body is not None else {})}
    conn.request(method, f"/api/app/v1/{rest}", json.dumps(body) if body is not None else None, headers)
    r = conn.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw.decode(errors="replace")


# macOS proc_pid_rusage (struct rusage_info_v2): a process's own CPU time and its reaped children's. Asked in a short
# helper process: loading libproc into this one made a later fork crash (Python 3.9 on this Mac).
USAGE = r"""
import ctypes, sys
lib = ctypes.CDLL("/usr/lib/libproc.dylib")
class U(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in ("user", "system", "pkg_idle", "intr", "pageins", "wired", "resident", "phys", "start", "exit",
                                                                                 "child_user", "child_system", "child_pkg", "child_intr", "child_pageins", "child_elapsed")]
class B(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]
b = B()
ctypes.CDLL("/usr/lib/libSystem.dylib").mach_timebase_info(ctypes.byref(b))
u = U()
ok = lib.proc_pid_rusage(int(sys.argv[1]), 2, ctypes.byref(u)) == 0
k = b.numer / b.denom / 1e9
print((u.user + u.system) * k if ok else 0, (u.child_user + u.child_system) * k if ok else 0)
"""


def cpu_seconds(pid):
    """(own, children's) CPU seconds of a process so far."""
    if not pid:
        return 0.0, 0.0
    out = subprocess.run(["/usr/bin/python3", "-c", USAGE, str(pid)], capture_output=True, text=True).stdout.split()
    return (float(out[0]), float(out[1])) if len(out) == 2 else (0.0, 0.0)


for port in (PORT, PORT + 1, SERVE):
    if subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
        raise SystemExit(f"Port {port} is taken: stop what holds it, or pass --port / --serve.")

print(f"Lab in {LAB.dir}", flush=True)
LAB.setup()
key = ROOT / "keys" / "AuthKey_KEYID00001.p8"
key.parent.mkdir()
subprocess.run(f"/usr/bin/openssl ecparam -name prime256v1 -genkey -noout | /usr/bin/openssl pkcs8 -topk8 -nocrypt -out {key}", shell=True, check=True, capture_output=True)
os.chmod(key, 0o600)
cfg = json.loads(LAB.config.read_text())
cfg["apns"] = {"team": "TEAM000001", "key_id": "KEYID00001", "key": str(key), "topic": "com.example.madeup"}
LAB.config.write_text(json.dumps(cfg))
env = {**LAB.env(), "HUB_PUSH_DRY": "1"}
if "--profile" in ARGV:  # each ps, tmux and git the hub runs, one line in <lab>/calls.log (the shims cost a little themselves)
    for name, real in (("ps", "/bin/ps"), ("git", "/usr/bin/git"), ("tmux", subprocess.run(["/usr/bin/which", "tmux"], capture_output=True, text=True, env={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"}).stdout.strip())):
        shim = LAB.home / ".local" / "bin" / name
        shim.write_text(f"#!/bin/sh\necho \"$(/bin/date +%s) {name} $1 $2\" >> {LAB.dir}/calls.log\nexec {real} \"$@\"\n")
        shim.chmod(0o755)
LAB.pair_show()
log = open(LAB.dir / "hub.log", "a")
proc = subprocess.Popen(["/usr/bin/python3", "server.py"], cwd=HUB, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
serve = subprocess.Popen(["/usr/bin/python3", str(HERE / "serve_standin.py"), "--port", str(SERVE), "--to", f"127.0.0.1:{PORT}", "--login", browser_kit.LOGIN, "--origin", LAB.origin],
                         stdout=open(LAB.dir / "serve.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
try:
    end = time.time() + 30
    while time.time() < end and not LAB.pid():
        time.sleep(0.2)
    server_pid = LAB.pid()
    time.sleep(1)
    s, started = A("POST", "access/pair/start", {})
    end = time.time() + 15
    while time.time() < end and not (LAB.dir / "pair-code.txt").exists():
        time.sleep(0.1)
    code = (LAB.dir / "pair-code.txt").read_text().strip()
    s, done = A("POST", "access/pair/finish", {"pairing": started["pairing"], "code": code, "name": "iPhone", "as": "app"})
    token = done.get("token", "")
    check("an app device paired through the Serve stand-in", s == 200 and bool(token), done)
    s, b = A("POST", "push/register", {"token": "ab" * 32, "env": "sandbox", "app": "1.0 (1)"}, token)
    check("…registered for notices: the owner's defaults come back", s == 200 and b.get("prefs", {}).get("needs") is True, (s, b))
    s, b = A("GET", "hello", token=token)
    check("hello says push is ready (the lab's apns block, a throwaway key)", b.get("push", {}).get("ready") is True and b["push"].get("topic") == "com.example.madeup", b.get("push"))
    sids = []
    for project in browser_kit.PROJECTS[:2]:
        s, b = A("POST", "sessions", {"project": project, "tasks": [f"Made-up task {i}" for i in range(6)], "mode": "auto"}, token)
        sids += b.get("ids", []) if isinstance(b, dict) else []
    check("12 sessions (the stand-in claude)", len(sids) == 12, sids)
    time.sleep(25)  # past WATCHED: the requests above counted as a page; from now only the phone watches
    tmux_pid = int(subprocess.run(["tmux", "-L", SOCKET, "display", "-p", "#{pid}"], capture_output=True, text=True).stdout.strip() or 0)
    (own0, kids0), (tmux0, _), t0 = cpu_seconds(server_pid), cpu_seconds(tmux_pid), time.time()
    time.sleep(MINUTES * 60)
    (own1, kids1), (tmux1, _), t1 = cpu_seconds(server_pid), cpu_seconds(tmux_pid), time.time()
    span = t1 - t0
    own, kids, tm = (own1 - own0) / span, (kids1 - kids0) / span, (tmux1 - tmux0) / span
    print(f"      in {span:.0f} s: the hub's process {own1 - own0:.2f} s CPU ({own * 100:.2f}% of one core), the children it ran {kids1 - kids0:.2f} s ({kids * 100:.2f}%), "
          f"the lab's tmux server {tmux1 - tmux0:.2f} s ({tm * 100:.2f}%)", flush=True)
    check(f"the loop's cost with only a registered phone watching: {(own + kids + tm) * 100:.2f}% of one core in all, under 2%", own + kids + tm < 0.02)

    # a hook says one session waits: queued within 3 s
    sid = sids[0]
    pane = int(subprocess.run(["tmux", "-L", SOCKET, "list-panes", "-t", f"hub-{sid}", "-F", "#{pane_pid}"], capture_output=True, text=True).stdout.split()[0])
    sessions = LAB.home / ".claude" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    dry = LAB.state / "push" / "dry.jsonl"
    before = len(dry.read_text().splitlines()) if dry.exists() else 0
    (sessions / f"{pane}.json").write_text(json.dumps({"pid": pane, "sessionId": "00000000-0000-4000-8000-000000000001", "status": "waiting", "statusUpdatedAt": int(time.time() * 1000)}))
    at = time.time()
    subprocess.run(["/usr/bin/python3", str(HUB / "hub_event.py")], input=json.dumps({"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "npm test"}, "cwd": "/"}),
                   text=True, env={**env, "HUB_SESSION": sid}, check=True)
    took, got = None, []
    while time.time() - at < 8:
        rows = [json.loads(l) for l in (dry.read_text().splitlines() if dry.exists() else [])][before:]
        got = [r for r in rows if r.get("kind") == "permission" and r.get("sid") == sid]
        if got:
            took = time.time() - at
            break
        time.sleep(0.05)
    check(f"a PermissionRequest hook becomes a queued notice within 3 s ({took if took is None else round(took, 2)} s)", took is not None and took <= 3.0, got)
    if got:
        check("…a permission notice with the project's name and nothing Claude wrote", got[0]["payload"]["aps"]["alert"]["body"].endswith("needs you") and "npm test" not in json.dumps(got[0]["payload"]), got[0])
finally:
    if serve.poll() is None:
        os.killpg(serve.pid, signal.SIGTERM)
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    subprocess.run(["tmux", "-L", SOCKET, "kill-server"], capture_output=True)
errors = [l for l in (LAB.dir / "hub.log").read_text().splitlines() if l.startswith("error: notices") or "Traceback" in l]
check("the hub's log has no notice error", not errors, errors[:3])
if "--keep" not in ARGV:
    subprocess.run(["chflags", "-R", "nouchg", str(ROOT)], capture_output=True)
    shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
