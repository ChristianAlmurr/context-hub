"""The iPhone app's way in: /api/app/v1/<rest>, a thin alias of /api/<rest> (docs/design/ios/api.md §1 and §2).

server.handle runs `identified()` first for every request, the alias too (the owner's Tailscale login and the hub's
Host). Then, for a path under /api/app/v1 only, `admit` here:

1. an `Origin` header, any value, `null` too: 403 {"error": "Wrong origin.", "app": "origin"};
2. any `Sec-Fetch-Site`, `Sec-Fetch-Mode` or `Sec-Fetch-Dest`: the same 403;
3. a `Cookie`: the same 403;
4. the open routes (`hello`, the pairing's start, finish, cancel and poll, and a removal's undo) go on without a bearer; everything else
   needs `Authorization: Bearer <id>.<secret>` of a paired device of kind "app" (hub_access.py): none is 401
   `unpaired`, anything else that doesn't fit is 401 `removed`. Past 20 that don't fit in a minute, one that doesn't
   fit is 429 for a minute (a valid bearer still passes: the phone is never locked out by a program that guesses).

Every browser sends `Origin` on every write and `Sec-Fetch-*` on every fetch and can't take them off, so 1 to 3 shut
out every page, the hub's own and a sandboxed artifact included; a page can't send a bearer it doesn't know, and a
cross-site `Authorization` header needs a CORS preflight the hub never answers. So on the alias these stand in for the
Origin check a write has on /api, and nothing a browser can send is let in by them.

Then the prefix is stripped and the request goes through the same guards and handlers as /api/<rest>, with the app's
device as the paired device ("Changes only from paired devices" passes as for a paired browser), and `refuses` adds
the app's own rules (§2.6): what stays on the Mac, and Skip permissions only with the person's yes on the phone.
"""
import collections, json, socket, subprocess, threading, time

import hub_access
import hub_base as base

PREFIX = ["api", "app", "v1"]
VERSIONS = [1]
TOPIC = "com.christianalmurr.contexthub"
WRONG_ORIGIN = {"error": "Wrong origin.", "app": "origin"}
UNPAIRED = {"error": "This iPhone isn't paired.", "unpaired": True}
REMOVED = {"error": "This iPhone was removed from your hub.", "removed": True}
SKIP = "bypassPermissions"
CONFIRM = "skip-permissions"
FAIL_LIMIT, FAIL_WINDOW, FAIL_WAIT = 20, 60.0, 60.0
# Routes the app reaches with no bearer, each with its own proof (hub_access.OPEN): what a phone that isn't paired yet
# needs to tell a Context Hub from something else at that address, and to pair.
OPEN = {("GET", "hello"), ("POST", "access/pair/start"), ("POST", "access/pair/finish"), ("POST", "access/pair/cancel")}

_lock = threading.Lock()
_fails = collections.deque()   # monotonic times of bearers that didn't fit, the last minute's
_blocked_until = 0.0           # monotonic; wall time for the answer is worked out from it
_name = None
_gone = set()  # ids of app devices removed while this server runs (hub_access.on_removed); an undo takes one back out


def _removed(ids, undone):
    with _lock:
        (_gone.difference_update if undone else _gone.update)(ids)


if _removed not in hub_access.on_removed:
    hub_access.on_removed.append(_removed)


def is_app(parts) -> bool:
    return parts[:3] == PREFIX


def canonical(parts) -> list:
    """/api/app/v1/<rest> as the hub's own /api/<rest>: every guard after admission sees the canonical path."""
    return ["api", *parts[3:]]


def _open(method, rest) -> bool:
    return ((method, "/".join(rest)) in OPEN or (method == "GET" and len(rest) == 4 and rest[:3] == ["access", "pair", "poll"])
            or (method == "POST" and len(rest) == 4 and rest[:2] == ["access", "devices"] and rest[3] == "undo"))  # its token is its proof


def _failed():
    """One bearer that didn't fit: True when the minute's limit is past and the answer is 429."""
    global _blocked_until
    now = time.monotonic()
    with _lock:
        _fails.append(now)
        while _fails and now - _fails[0] > FAIL_WINDOW:
            _fails.popleft()
        if len(_fails) > FAIL_LIMIT and now >= _blocked_until:
            _blocked_until = now + FAIL_WAIT
        return now < _blocked_until


def admit(method, parts, headers):
    """(the app's device or None, None) when the request may go on; (None, (status, body)) when it is refused.
    `parts` is the raw path (with the prefix); `headers` lower-cased, as server.handle reads them."""
    if "origin" in headers or any(name in headers for name in ("sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest")) or "cookie" in headers:
        return None, ("403 Forbidden", dict(WRONG_ORIGIN))
    rest = parts[3:]
    if _open(method, rest):
        return hub_access.app_device(headers), None  # a valid bearer is named (hello says which device); none is no matter
    raw = hub_access.bearer(headers)
    if raw == "":
        return None, ("401 Unauthorized", dict(UNPAIRED))
    device = hub_access.app_device(headers) if raw else None
    if device:
        return device, None
    if raw and raw.partition(".")[0] in _gone:  # a phone that was removed always learns so, however busy the limiter is
        return None, ("401 Unauthorized", dict(REMOVED))
    if _failed():
        again = time.time() + max(0.0, _blocked_until - time.monotonic())
        return None, ("429 Too Many Requests", {"error": "Too many requests with a token that doesn't fit. Try again in a minute.", "again_at": again})
    return None, ("401 Unauthorized", dict(REMOVED))


def _desk(sentence):
    return "403 Forbidden", {"error": sentence, "desk": True}


def start_mode(body) -> str:
    """The mode a POST /api/sessions would start in, as hub_data.start_sessions works it out: the one given, else the
    hub's default (an empty mode counts as none given, so a default can't slip Skip permissions in). A hub-wide
    session always runs with permissions skipped (hub_data.hub_flags), whatever the body says."""
    if str(body.get("project", "")) == base.HUB_PROJECT:
        return SKIP
    mode = body.get("mode")
    if isinstance(mode, str) and mode:
        return mode
    import hub_settings
    return str(hub_settings.value("default_mode") or "")


def refuses(method, parts, body=None):
    """The app's own rules (api.md §2.6), on the canonical path, after the gate: (status, body) or None.
    Called twice by server.handle: with `body` None before anything is read (the rules a path decides), and with the
    request's JSON body once it is read (the rules a body decides)."""
    rest = parts[1:]
    key = "/".join(rest)
    if body is None:
        if rest[:1] == ["terminal"] and method == "POST":
            return _desk("The terminal is on the Mac.")
        if rest[:1] == ["roles"] and method not in ("GET", "HEAD"):  # roles are read-only from the app in v1 (owner): every change, not only the text
            return _desk("Roles are changed on the Mac for now.")
        if method == "POST" and key in ("sync/setup", "sync/join", "sync/recover", "sync/rotate"):
            return _desk("Set this up on the Mac: it shows a recovery key there.")
        if rest[:1] == ["browser"] or (method == "POST" and len(rest) == 3 and rest[0] == "sessions" and rest[2] == "reveal"):
            return _desk("That opens on the Mac.")
        return None
    confirmed = body.get("confirm") == CONFIRM
    if method == "POST" and rest == ["sessions"]:
        if body.get("kind") == "shell":
            return _desk("A shell is opened on the Mac.")
        if start_mode(body) == SKIP and not confirmed:
            return "409 Conflict", {"error": SKIP_NEEDS, "confirm": CONFIRM}
    if method == "POST" and len(rest) == 3 and rest[0] == "sessions" and rest[2] == "mode" and body.get("mode") == SKIP and not confirmed:
        return "409 Conflict", {"error": SKIP_NEEDS, "confirm": CONFIRM}
    if method == "PUT" and rest == ["settings"] and body.get("default_mode") == SKIP:
        return "409 Conflict", {"error": "Skip permissions can't be the default from the iPhone. Choose it for each session.", "name": "default_mode"}
    return None


SKIP_NEEDS = "Skip permissions needs your yes on the iPhone first."


def confirm_skip(project: str = ""):
    """Where a session is about to start or resume with permissions skipped (hub_data.start_sessions, resume_session,
    resume_lost, hub_catcher.start): from the app only with "confirm": "skip-permissions" in its request (D37), so no
    route can start one without it (a dream's apply, a pull request's new session, a resume of a session saved in Skip
    permissions, the Dream Catcher). A browser, and the hub's own loops, pass as before."""
    caller = base.CALLER.get()
    if caller and caller.get("kind") == "app" and not caller.get("confirm"):
        raise base.Refused(SKIP_NEEDS, confirm=CONFIRM)


def caller_name() -> str:
    """The device named in the action log, when the request came from the app: "iPhone"; else ""."""
    caller = base.CALLER.get()
    if not caller or caller.get("kind") != "app":
        return ""
    return str((caller.get("device") or {}).get("name") or "the iPhone app")


def note_skip(project: str):
    """A start or mode change to Skip permissions from the app, in the project's action log, naming the device."""
    name = caller_name()
    if not name:
        return
    import hub_data
    try:
        hub_data.record_action(project or "", "mode", f"Skip permissions, from “{name}”")
    except OSError as error:
        print(f"error: the action log: {type(error).__name__}", flush=True)


def _mac_name() -> str:
    global _name
    if _name is None:
        try:
            _name = subprocess.run(["/usr/sbin/scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            _name = ""
        _name = _name or socket.gethostname().split(".")[0] or "Mac"
    return _name


def _features() -> dict:
    def on(module, name="on"):
        try:
            return bool(getattr(__import__(module), name)())
        except Exception:
            return False
    return {"orch": on("hub_orch", "available"), "roles": on("hub_roles"), "prs": on("hub_prs"), "advise": on("hub_advise"),
            "templates": on("hub_templates"), "learn": on("hub_learn"), "catcher": True,
            "batch": True,  # POST sessions/<id>/answer takes `answers`, every answer to a question of several
            "interrupt": True}  # and `interrupt` with `text`: stop the step Claude is on, then send (Stop and send)


def _push() -> dict:
    import hub_apns
    cfg = hub_apns.block()
    topic = cfg.get("topic") if isinstance(cfg, dict) and isinstance(cfg.get("topic"), str) else TOPIC
    return {"ready": hub_apns.ready(), "topic": topic}


def hello(device) -> dict:
    """GET /api/app/v1/hello (open, read-only): that this is a Context Hub, which app versions it speaks, and with a
    valid bearer which device the phone is to it."""
    import hub_data, hub_update
    try:
        origin = str(json.loads(base.CONFIG.read_text()).get("origin") or "")
    except (OSError, ValueError, AttributeError):
        origin = ""
    out = {"hub": "context-hub", "api": list(VERSIONS), "name": _mac_name(), "version": hub_update.version() or {}, "build": hub_data.version(),
           "origin": origin, "features": _features(), "push": _push()}
    if device:
        out["device"] = {"id": device["id"], "name": device["name"]}
        out["paired"] = True
    return out


def adapt(version, parts, result):
    """The one place an older app's shape would be rebuilt from the hub's (a /api/app/v2 beside v1). Nothing in v1."""
    return result
