"""Paired devices: telling a press in the person's browser from a request a program on this Mac sends as them.

Every request already carries the owner's login (or the key), the app's Host and, for a write, its Origin. A program
running as the owner can read all three from config.json and send them. A paired browser holds one thing more: a
cookie, `hub_device=<id>.<secret>`, that the hub set when the person typed a code only the Mac's screen (or another
paired browser) showed. The cookie is HttpOnly, so no page script reads it; a program would have to read the browser's
own cookie store, or the screen.

With "Changes only from paired devices" on (`access_paired_only`, kept here, not in config.json), every request that
changes something (any method but GET and HEAD) under /api must come from a paired browser, else 403
{error: "This browser isn't paired", unpaired: true}. Reading stays open to the signed-in person. Exempt, because they
aren't the person's decisions or have their own proof: the pairing routes themselves (start, finish, cancel, undo of a
removal), and the page's own bookkeeping that changes nothing anyone decided (read marks, "seen" notes, trying a
pattern). The hooks' and sessions' own question, GET /api/orch/<sid>/person?token=, is a GET and so was never refused.

The iPhone app (hub_app.py, /api/app/v1) is paired the same way and becomes a device of kind "app": its credential,
the same `<id>.<secret>`, comes back once in the body of the pairing's last answer (never as a cookie) and is sent as
`Authorization: Bearer <id>.<secret>`. The two never cross: a browser's request is matched by its cookies against
devices of kind "browser" only, an app's by its bearer against devices of kind "app" only.

Kept, in <state>/access/ (a protected place for orchestrator sessions, hub_shell.NAMES):
  devices.json    {on, devices: [{id, name, claim, kind, salt, hash, paired_at, used_at, renewed}], seen}, 0600, written
                  whole. `kind` is "browser" or "app" ("browser" when absent: every record from before the app).
                  The secret itself is never kept: a salted SHA-256 of it, compared in constant time.
  attempts.jsonl  one line when a request for a code starts and one when it ends (ran out, cancelled, refused at the
                  Mac, three wrong codes, too many, the hub restarted, or paired), with the browser's own short name;
                  and a line when the device list or the switch was changed outside the hub. Never a code.

  devices.json.hub  the hub's own copy of devices.json, with a MAC made with hub_roles' key (<state>/roles-key, which
                  sessions are denied). Written beside each of its own writes.

The running hub's memory is the authority for the device list and the switch: the file is read once, at start, and a
file changed outside the hub while it runs is put back at its next look, with a line in attempts.jsonl. At start the
file is believed only if it is the copy the hub marked; one that isn't is put aside (devices.json.damaged-<time>) and
the marked copy put back, with the same line. With no marked copy either (or a file that can't be read), the
protection is off with no device paired, and Home and the section say so loudly until he pairs (_rec["damaged"]).
A program running as him can read the key and mark a file of its own (README, Access, says so).

Pairing again after codes that went nowhere waits: after three requests in a row that ended without a pairing, the
next waits ten minutes, then twice as long each time, to a day at most, and a code takes one wrong try meanwhile. A
pairing ends it. So a year of guessing alone stays under one chance in a thousand (tests/access_check.py works it out).

Codes live in memory only: a pending pairing is gone when the hub restarts (and recorded as such). A code from the Mac
is shown on the Mac's screen and nowhere else: /usr/bin/osascript, with the script on its standard input (never in
its arguments, which `ps` shows to every account). HUB_PAIR_SHOW replaces it only on a second instance (tests and labs:
`<cmd> show <file>` with the dialog's words in a 0600 file outside the state folder, and `<cmd> close`). No command,
config line, variable or link pairs a device or turns the protection off.
"""
import hashlib, hmac, json, os, re, secrets, shlex, subprocess, tempfile, threading, time
from pathlib import Path

import hub_base as base

DIR = base.STATE / "access"
DEVICES = DIR / "devices.json"
ATTEMPTS = DIR / "attempts.jsonl"
COOKIE = "hub_device"
COOKIE_AGE = 31536000            # a year, renewed on use at most daily
RENEW_EVERY = 86400
USED_EVERY = 60                  # a read writes a device's last use down once a minute at most; a write, every time
CODE_LIFE = 120                  # seconds a code works
WRONG_LIMIT = 3                  # wrong codes that cancel one
COOL_DOWN = 60                   # after three wrong codes, no new code from the Mac for a minute
START_LIMIT, START_WINDOW = 5, 600
LOCK_AFTER, LOCK_FIRST, LOCK_MOST = 3, 600, 86400   # requests in a row that went nowhere; the first wait; the longest
FAILED = {"three-wrong", "wrong", "ran-out", "cancelled", "not-me", "replaced", "restart"}
UNDO_LIFE = 10
NAME_MOST = 40
SECURE = False                   # server.py sets it: the hub's origin is https (Tailscale Serve)
REFUSAL = {"error": "This browser isn't paired", "unpaired": True}
# Writes that change nothing anyone decided, sent by the page by itself: refusing them would only break the page.
BOOKKEEPING = {("POST", "reads"), ("POST", "settings/seen"), ("POST", "settings/welcome"), ("POST", "settings/tour"), ("POST", "terminal/test")}
# The pairing routes: an unpaired browser is the one that calls them. Each has its own proof (a code, a pairing id, an
# undo token) or does nothing but withdraw a code.
OPEN = {"access/pair/start", "access/pair/finish", "access/pair/cancel"}
SIGNALS = {"ran-out", "cancelled", "not-me", "three-wrong", "wrong", "too-many", "replaced", "restart"}
MARKED = DIR / "devices.json.hub"
_ID = re.compile(r"[0-9a-f]{16}")
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}")

_lock = threading.RLock()
_rec = None          # {"on", "devices": [...], "seen", "dismissed", "damaged"}: the authority while the hub runs
_stamp = None        # devices.json as this hub last wrote or read it: (mtime_ns, size, ino) or None
_attempts = None     # the folded attempts, newest last
_pending = {}        # pairing id -> a code from the Mac
_gives = {}          # give id -> a code shown in a paired browser
_ended = {}          # pairing or give id -> {"state", "at", "name"}: what the page polls for after the end
_undo = {}           # token -> {"until", "devices", "on"}
_cool_until = 0.0


class _Refusal(base.Refused):
    def __init__(self, text, status="409 Conflict", **more):
        super().__init__(text, **more)
        self.status = status


def _now():
    return time.time()


def _hhmm(at):
    return time.strftime("%H:%M", time.localtime(at))


# ── the files ──
def _write(path, text):
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    spare = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(spare, path)
    except BaseException:
        try:
            os.unlink(spare)
        except OSError:
            pass
        raise


def _file_stamp():
    try:
        s = os.stat(DEVICES)
        return (s.st_mtime_ns, s.st_size, s.st_ino)
    except OSError:
        return None


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise TypeError("not a number")
    return float(value)


def _clean_rec(raw):
    """The record as the hub keeps it. A device that isn't whole is dropped (out["dropped"] counts them); the rest of
    the file still counts. None when the file isn't a record at all."""
    if not isinstance(raw, dict) or not isinstance(raw.get("devices", []), list):
        return None
    out = {"on": False, "devices": [], "seen": 0.0, "dismissed": 0.0, "damaged": None, "dropped": 0}
    for d in raw.get("devices") or []:
        try:
            if not (isinstance(d, dict) and isinstance(d.get("id"), str) and _ID.fullmatch(d["id"]) and isinstance(d.get("salt"), str) and isinstance(d.get("hash"), str)
                    and re.fullmatch(r"[0-9a-f]{64}", d["hash"]) and isinstance(d.get("name", ""), str) and isinstance(d.get("claim", ""), str)):
                raise TypeError("not a device")
            out["devices"].append({"id": d["id"], "name": (d.get("name") or "A browser")[:NAME_MOST], "claim": (d.get("claim") or "")[:NAME_MOST],
                                   "kind": "app" if d.get("kind") == "app" else "browser", "salt": d["salt"], "hash": d["hash"], "paired_at": _num(d.get("paired_at", 0)), "used_at": _num(d.get("used_at", 0)),
                                   "renewed": _num(d.get("renewed", 0))})
        except (TypeError, ValueError):
            out["dropped"] += 1
    out["on"] = raw.get("on") is True and bool(out["devices"])
    for mark in ("seen", "dismissed"):  # Home's row goes once seen; the section's line once he says "That was me"
        out[mark] = float(raw.get(mark) or 0) if isinstance(raw.get(mark), (int, float)) and not isinstance(raw.get(mark), bool) else 0.0
    damaged = raw.get("damaged")
    if isinstance(damaged, dict) and damaged.get("what") in ("unreadable", "unmarked", "records") and isinstance(damaged.get("at"), (int, float)):
        out["damaged"] = {"what": damaged["what"], "at": float(damaged["at"]), "n": int(damaged.get("n") or 0) if isinstance(damaged.get("n"), int) else 0}
    return out


def _empty():
    return {"on": False, "devices": [], "seen": 0.0, "dismissed": 0.0, "damaged": None, "dropped": 0}


# ── the hub's mark on its own file ──
def _key():
    import hub_roles  # its key: <state>/roles-key, made once, denied to sessions (hub_data.prepare)
    return hub_roles._key(make=True)


def _mark(data: bytes) -> str:
    return hmac.new(_key(), b"context-hub devices\0" + data, hashlib.sha256).hexdigest()


def _marked_copy():
    """The text of devices.json as the hub last wrote it, when its mark holds; else None."""
    try:
        held = json.loads(MARKED.read_text())
        text = held["devices"]
        if isinstance(text, str) and isinstance(held.get("mark"), str) and hmac.compare_digest(held["mark"], _mark(text.encode())):
            return text
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def _aside(why):
    """The file as it was, kept beside for him to look at: devices.json.damaged-<time>."""
    try:
        os.replace(DEVICES, DEVICES.with_name(f"devices.json.{why}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(_now()))}"))
    except OSError:
        pass


def _save():
    global _stamp
    text = json.dumps({k: v for k, v in _rec.items() if k != "dropped"}, indent=1) + "\n"
    _write(MARKED, json.dumps({"mark": _mark(text.encode()), "devices": text}) + "\n")
    _write(DEVICES, text)
    _stamp = _file_stamp()


def _load():
    """Once per server: the device list and the switch from the file, and the attempts; a pairing that was open when the
    hub stopped is recorded as ended by the restart."""
    global _rec, _stamp, _attempts
    if _rec is not None:
        return
    _attempts = _fold()
    try:
        text = DEVICES.read_text()
    except FileNotFoundError:
        text = None
    except (OSError, ValueError):
        text = ""
    marked, now, line = _marked_copy(), _now(), None
    if text is not None and marked is not None and text == marked:
        rec = _clean_rec(_parse(text))
    elif marked is not None:  # changed (or deleted) while the hub was stopped: its own copy back, and the line
        if text is not None:
            _aside("damaged")
        rec, line = _clean_rec(_parse(marked)), "devices"
        if rec is not None and text:
            was = _clean_rec(_parse(text))
            if was is not None and sorted(map(str, was["devices"])) == sorted(map(str, rec["devices"])) and was["on"] != rec["on"]:
                line = "switch"
    elif text is None and not any(a.get("how") == "paired" for a in _attempts):
        rec = _empty()  # never paired: nothing to say
    else:  # nothing the hub marked: no device is believed, so the protection is off, and that is said loudly
        if text is not None:
            _aside("damaged")
        rec = _empty()
        rec["damaged"] = {"what": "unreadable" if text is None or _clean_rec(_parse(text)) is None else "unmarked", "at": now, "n": 0}
    if rec is None:
        rec = _empty()
        rec["damaged"] = {"what": "unreadable", "at": now, "n": 0}
    if rec.get("dropped"):
        rec["damaged"] = {"what": "records", "at": now, "n": rec["dropped"]}
    _rec = rec
    if line or (rec.get("damaged") and rec["damaged"]["at"] == now):
        _save()  # put back, or the loud line kept for the next start too: both marked as the hub's
    _stamp = _file_stamp()
    if line:
        _append({"ref": secrets.token_hex(4), "at": now, "outside": line})
    for a in _attempts:
        if not a.get("how"):
            _append({"ref": a["ref"], "end": "restart", "ended": now})


def _parse(text):
    try:
        return json.loads(text or "")
    except ValueError:
        return None


def _fold():
    """attempts.jsonl as one entry per request (its start and its end together) plus the outside lines, oldest first."""
    try:
        lines = ATTEMPTS.read_text().splitlines()
    except OSError:
        lines = []
    by, out = {}, []
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                _fold_row(row, by, out)
        except (ValueError, TypeError, AttributeError):
            continue  # a line the hub didn't write as it is: left out
    return out


def _fold_row(row, by, out):
    if row.get("ref") is not None and not isinstance(row["ref"], str):
        raise TypeError("ref")
    if row.get("outside"):
        out.append({"ref": row.get("ref") or secrets.token_hex(4), "at": _num(row.get("at", 0)), "how": "outside", "what": str(row["outside"])})
    elif row.get("ref") and row.get("start"):
        entry = {"ref": row["ref"], "at": _num(row.get("at", 0)), "kind": "code" if row.get("kind") == "code" else "mac", "claim": str(row.get("claim") or "")[:60], "how": "", "wrong": 0, "ended": 0.0}
        by[row["ref"]] = entry
        out.append(entry)
    elif row.get("ref") and row.get("end") and row["ref"] in by:
        wrong = row.get("wrong", 0)
        if isinstance(wrong, bool) or not isinstance(wrong, int):
            raise TypeError("wrong")
        by[row["ref"]].update(how=str(row["end"]), wrong=wrong, ended=_num(row.get("ended", 0)))


def _append(row):
    """One line, and the folded copy kept in step. The file is trimmed to its last 1000 lines past 2000."""
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(ATTEMPTS, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as out:
        out.write(json.dumps(row) + "\n")
    if row.get("outside"):
        _attempts.append({"ref": row["ref"], "at": row["at"], "how": "outside", "what": row["outside"]})
    elif row.get("start"):
        _attempts.append({"ref": row["ref"], "at": row["at"], "kind": row["kind"], "claim": row.get("claim", ""), "how": "", "wrong": 0, "ended": 0.0})
    elif row.get("end"):
        for a in reversed(_attempts):
            if a["ref"] == row["ref"]:
                a.update(how=row["end"], wrong=int(row.get("wrong") or 0), ended=row.get("ended") or _now())
                break
    try:
        lines = ATTEMPTS.read_text().splitlines()
        if len(lines) > 2000:
            _write(ATTEMPTS, "\n".join(lines[-1000:]) + "\n")
    except OSError:
        pass


def _look():
    """The hub's next look at its own file: changed outside the hub, it is put back, and a line says what changed."""
    if _file_stamp() == _stamp:
        return
    try:
        raw = json.loads(DEVICES.read_text())
    except (OSError, ValueError):
        raw = {"broken": True}
    disk = _clean_rec(raw) or _empty()
    shape = lambda r: sorted((d["id"], d["salt"], d["hash"], d["name"]) for d in r["devices"])
    broken = not isinstance(raw, dict) or bool(raw.get("broken")) or disk.get("dropped")
    lists = shape(disk) != shape(_rec) or broken
    switch = bool(isinstance(raw, dict) and raw.get("on") is True) != _rec["on"]
    _save()
    now = _now()
    if lists and (_rec["devices"] or disk["devices"] or broken):
        _append({"ref": secrets.token_hex(4), "at": now, "outside": "devices"})
    if switch:
        _append({"ref": secrets.token_hex(4), "at": now, "outside": "switch"})


# ── who is asking ──
def short_ua(ua: str) -> str:
    """"Safari on iPhone", "Chrome on Mac", "curl": what the browser (or program) says it is. A claim, never proof."""
    ua = str(ua or "")
    low = ua.lower()
    if not ua.strip():
        return "Something unnamed"
    if low.startswith("contexthub-ios/"):  # the iPhone app's own: ContextHub-iOS/<version> (iPhone; iOS <x>)
        return "Context Hub app on iPad" if "(ipad" in low else "Context Hub app on iPhone"
    browser = ("Edge" if "edg/" in low else "Firefox" if "firefox/" in low or "fxios" in low else "Chrome" if "chrome/" in low or "crios" in low or "chromium" in low
               else "Safari" if "safari/" in low or ("applewebkit" in low and "mobile/" in low) else "")
    system = ("iPhone" if "iphone" in low else "iPad" if "ipad" in low else "Android" if "android" in low else "Mac" if "macintosh" in low or "mac os x" in low
              else "Windows" if "windows" in low else "Linux" if "linux" in low or "x11" in low else "")
    if browser:
        return f"{browser} on {system}" if system else browser
    word = re.sub(r"[^A-Za-z0-9 ._-]", "", ua.split("/")[0]).strip()
    return word[:24] or "Something unnamed"


def _name(raw, default):
    text = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f​-‏ -‮⁦-⁩]", "", str(raw or ""))).strip()
    cut = (text or default)[:NAME_MOST]
    if len(text) > NAME_MOST:
        cut = cut.rstrip(" ,;:-")  # cut at 40: no comma or dash left hanging at the end
    return cut.strip() or default


def _unique(name, skip=None):
    taken = {d["name"] for d in _rec["devices"] if d["id"] != skip}
    if name not in taken:
        return name
    n = 2
    while f"{name[:NAME_MOST - 4]} {n}" in taken:
        n += 1
    return f"{name[:NAME_MOST - 4]} {n}"


def _digest(salt, secret):
    return hashlib.sha256(f"context-hub device\n{salt}\n{secret}".encode()).hexdigest()


def _cookie_header(value, age=COOKIE_AGE):
    return f"Set-Cookie: {COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{'; Secure' if SECURE else ''}\r\n"


def _cookies(headers):
    """Every hub_device value the request carries (a browser sends one per path and host it was set for, in any order)."""
    out = []
    for part in str(headers.get("cookie", "")).split(";"):
        key, _, value = part.strip().partition("=")
        if key == COOKIE:
            out.append(value)
    return out[:8]


def _match(raw, kind="browser"):
    """The paired device of that kind whose credential this is, or None. A browser's cookie never matches an app device,
    nor an app's bearer a browser."""
    did, _, secret = raw.partition(".")
    if not (_ID.fullmatch(did) and _SECRET.fullmatch(secret)):
        return None
    found = next((d for d in _rec["devices"] if d["id"] == did and d.get("kind", "browser") == kind), None)
    want = found["hash"] if found else "0" * 64
    got = _digest(found["salt"] if found else "x", secret)
    return found if hmac.compare_digest(got, want) and found else None


def bearer(headers):
    """The app's credential from `Authorization: Bearer <id>.<secret>`: "" when there is no Authorization header, None
    when there is one that isn't a bearer of that shape."""
    value = str(headers.get("authorization", ""))
    if not value:
        return ""
    scheme, _, raw = value.strip().partition(" ")
    raw = raw.strip()
    if scheme.lower() != "bearer" or not raw:
        return None
    did, _, secret = raw.partition(".")
    return raw if _ID.fullmatch(did) and _SECRET.fullmatch(secret) else None


def app_device(headers):
    """hub_app.admit's question: the app device this request's bearer belongs to, or None. Marks nothing."""
    raw = bearer(headers)
    if not raw:
        return None
    with _lock:
        _load()
        found = _match(raw, "app")
        return dict(found) if found else None


def device_of(headers, write=False, app=False):
    """(the paired device this request comes from, or None; a Set-Cookie line when the cookie is due its renewal).
    A browser's request (`app` false): any of its hub_device cookies that is valid for a browser device counts. The
    app's (`app` true, a request hub_app.admit let in): its bearer, for an app device only, and never a Set-Cookie. A
    write marks the device used at once; a read, once a minute at most."""
    with _lock:
        _load()
        if not _rec["devices"]:
            return None, ""
        raw, found = "", None
        for value in ([bearer(headers) or ""] if app else _cookies(headers)):
            found = _match(value, "app" if app else "browser")
            if found:
                raw = value
                break
        if not found:
            return None, ""
        now, renew, dirty = _now(), "", False
        if write or now - found["used_at"] > USED_EVERY:
            found["used_at"], dirty = now, True
        if not app and now - found["renewed"] > RENEW_EVERY:
            found["renewed"], renew, dirty = now, _cookie_header(raw), True
        if dirty:
            _look()
            _save()
        return dict(found), renew


# ── what is refused ──
def refuses(method, parts, device):
    """The refusal for a request that changes something and doesn't come from a paired browser, or None."""
    if method in ("GET", "HEAD") or parts[:1] != ["api"] or device:
        return None
    key = "/".join(parts[1:])
    if key in OPEN or (parts[1:3] == ["access", "devices"] and parts[-1] == "undo" and len(parts) == 5):
        return None
    with _lock:
        _load()
        _look()
        if _rec["on"]:
            return None if (method, key) in BOOKKEEPING else dict(REFUSAL)
        if _rec["devices"] and parts[1:2] == ["access"]:
            return dict(REFUSAL)  # pairing another device, renaming, removing and the signal need a paired device once one exists
    return None


def gate(method, parts, headers, app=False):
    """server.py's one call per API request: (the paired device or None, a renewal Set-Cookie line, the refusal or None).
    `app`: the request came through /api/app/v1 and hub_app.admit let it in, so its device is its bearer's."""
    device, renew = device_of(headers, write=method not in ("GET", "HEAD") and not _bookkeeping(method, parts), app=app)
    return device, renew, refuses(method, parts, device)


def _bookkeeping(method, parts):
    return (method, "/".join(parts[1:])) in BOOKKEEPING


def watch_only(headers) -> bool:
    """The terminal's socket (server.py upgrades it before the gate): with the switch on, a browser or program with no
    paired device's cookie may watch a session and not type into it or size it."""
    device, _ = device_of(headers)
    return device is None and on()


def refuses_setting(body, device):
    """PUT /api/settings naming the switch, from a browser that isn't paired while a device is: refused (with the
    switch on, refuses() already refused it)."""
    if device or not isinstance(body, dict) or "access_paired_only" not in body:
        return None
    with _lock:
        _load()
        return dict(REFUSAL) if _rec["devices"] else None


def on() -> bool:
    with _lock:
        _load()
        _look()
        return bool(_rec["on"])


def set_on(value: bool):
    """The switch, from Settings (hub_settings.write, after server.py let the request in)."""
    with _lock:
        _load()
        _look()
        if value and not _rec["devices"]:
            raise _Refusal("Pair this browser first. With no paired device, nothing could change anything.", unpaired=True)
        if bool(value) != _rec["on"]:
            _rec["on"] = bool(value)
            _save()
        return _rec["on"]


def mine(device) -> dict:
    """For the pages, at load: whether the protection is on, whether this browser is paired, whether any device is."""
    with _lock:
        _load()
        _look()
        return {"on": _rec["on"], "paired": bool(device), "any": bool(_rec["devices"])}


# ── pending codes ──
def _end(entry, how, name=""):
    """A request for a code ends: its line, what the page will learn when it asks, and the Mac's dialog closed."""
    key = entry["id"]
    entry["state"] = how
    _ended[key] = {"state": how, "at": _now(), "name": name, "until": entry["until"]}
    _append({"ref": entry["ref"], "end": how, "ended": _now(), **({"wrong": entry["wrong"]} if entry.get("wrong") else {})})
    _pending.pop(key, None)
    _gives.pop(key, None)
    _close(entry)


def _sweep():
    now = _now()
    for entry in [*_pending.values(), *_gives.values()]:
        if entry["until"] <= now:
            _end(entry, "ran-out")
    for key in [k for k, v in _ended.items() if now - v["at"] > 900]:
        _ended.pop(key, None)
    for key in [k for k, v in _undo.items() if v["until"] <= now]:
        _undo.pop(key, None)


def _code():
    return f"{secrets.randbelow(10 ** 6):06d}"


def _starts_since(at):
    return sum(1 for a in _attempts if a.get("kind") == "mac" and a.get("at", 0) >= at and a.get("how") != "too-many")


def _dialog_words(entry):
    """The Mac's dialog. Where to type the code follows who asked: the hub's page in a browser, or the app on a phone."""
    code = entry["code"]
    where = (f"the Context Hub app on that {'iPad' if entry['claim'].endswith('iPad') else 'iPhone'}" if entry.get("app")
             else "the hub's page in that browser")
    return {"title": "Context Hub pairing code", "code": f"{code[:3]} {code[3:]}",
            "sentence": f"“{entry['claim']}” asked for it at {_hhmm(entry['at'])}: type it only into {where}, never into a session, a terminal or a chat.",
            "small": f"If you didn't just ask to pair, press Not me. It works until {_hhmm(entry['until'])}.", "buttons": ["Not me", "Done"]}


def _script(words):
    q = lambda s: '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'
    return (f"display dialog {q(words['code'])} & return & return & {q(words['sentence'])} & return & return & {q(words['small'])} "
            f"with title {q(words['title'])} buttons {{{q('Not me')}, {q('Done')}}} default button {q('Done')} "
            f"giving up after {CODE_LIFE} with icon note\n")


def _show_command():
    """Where a code from the Mac is shown: the Mac's own dialog, or on a second instance only, HUB_PAIR_SHOW."""
    cmd = os.environ.get("HUB_PAIR_SHOW", "") if base.SECOND else ""
    return shlex.split(cmd) if cmd.strip() else None


def _show(entry):
    """Shows the code on the Mac's screen. False when it can't be (nobody logged in, the screen locked)."""
    words, stand_in = _dialog_words(entry), _show_command()
    path = None
    try:
        if stand_in:
            fd, path = tempfile.mkstemp(prefix="hub-pair-", suffix=".json")  # 0600, in TMPDIR: never the state folder
            with os.fdopen(fd, "w") as out:
                json.dump(words, out)
            proc = subprocess.Popen([*stand_in, "show", path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            proc = subprocess.Popen(["/usr/bin/osascript", "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
            proc.stdin.write(_script(words).encode())
            proc.stdin.close()
    except OSError as error:
        print(f"pairing: the code couldn't be shown ({type(error).__name__})", flush=True)
        if path:
            os.unlink(path)
        return False
    end = time.time() + 0.8
    while time.time() < end and proc.poll() is None:
        time.sleep(0.05)
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass
    if proc.poll() not in (None, 0):
        print(f"pairing: the code couldn't be shown (the dialog ended with {proc.returncode})", flush=True)
        return False
    entry["proc"] = proc
    threading.Thread(target=_reap, args=(entry, proc), daemon=True).start()
    return True


def _reap(entry, proc):
    try:
        out = proc.communicate()[0] or b""
    except (OSError, ValueError):
        out = b""
    with _lock:
        if entry.get("proc") is proc:
            entry["proc"] = None
        if b"Not me" in out and entry["id"] in _pending:
            _end(entry, "not-me")


def _close(entry):
    proc = entry.get("proc")
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass
    entry["proc"] = None
    if entry.get("kind") == "mac" and entry.get("shown"):
        stand_in = _show_command()
        if stand_in:
            try:
                subprocess.run([*stand_in, "close"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
            except (OSError, subprocess.SubprocessError):
                pass


def _streak():
    """(how many requests for a code from the Mac in a row went nowhere, when the last of them ended). A pairing, by
    either way, ends the run."""
    n, last = 0, 0.0
    for a in reversed(_attempts):
        if a.get("how") == "paired":
            break
        if a.get("kind") == "mac" and a.get("how") in FAILED:
            n += 1
            last = max(last, a.get("ended") or a.get("at") or 0)
    return n, last


def _wait_until():
    """When a new code may be asked for after a run of requests that went nowhere: 0 when it may now."""
    n, last = _streak()
    if n < LOCK_AFTER:
        return 0.0
    return last + min(LOCK_MOST, LOCK_FIRST * 2 ** min(n - LOCK_AFTER, 20))


def _when(at):
    """14:12 today, else 19 Dec, 14:12."""
    same = time.strftime("%Y%m%d", time.localtime(at)) == time.strftime("%Y%m%d", time.localtime(_now()))
    return _hhmm(at) if same else time.strftime("%-d %b, %H:%M", time.localtime(at))


def _dialog_up():
    return any(e.get("proc") is not None and e["proc"].poll() is None for e in _pending.values())


def start(body, ua, app=False):
    """POST /api/access/pair/start: a code on the Mac's screen, bound to a pairing id the page gets (never the code).
    `app`: asked for through /api/app/v1, so the dialog says to type it into the app."""
    global _cool_until
    _sweep()
    now = _now()
    if _dialog_up():
        raise _Refusal("The Mac is already showing a code for another request. Try again in a moment.", busy=True)
    claim = short_ua(ua)
    if now < _cool_until:
        raise _Refusal(f"Three wrong codes, so no new code until {_hhmm(_cool_until)}.", "429 Too Many Requests", again_at=_cool_until)
    wait = _wait_until()
    if now < wait:
        ref = secrets.token_hex(6)
        _append({"ref": ref, "start": True, "at": now, "kind": "mac", "claim": claim})
        _append({"ref": ref, "end": "too-many", "ended": now})
        n, _ = _streak()
        raise _Refusal(f"{n} requests in a row ended without a pairing, so no new code until {_when(wait)}.", "429 Too Many Requests", again_at=wait, waits=True)
    if _starts_since(now - START_WINDOW) >= START_LIMIT:
        firsts = sorted(a["at"] for a in _attempts if a.get("kind") == "mac" and a.get("at", 0) >= now - START_WINDOW and a.get("how") != "too-many")
        again = (firsts[-START_LIMIT] if len(firsts) >= START_LIMIT else now) + START_WINDOW
        ref = secrets.token_hex(6)
        _append({"ref": ref, "start": True, "at": now, "kind": "mac", "claim": claim})
        _append({"ref": ref, "end": "too-many", "ended": now})
        raise _Refusal(f"Five codes were asked for in ten minutes, so no more until {_hhmm(again)}.", "429 Too Many Requests", again_at=again)
    for old in list(_pending.values()):
        _end(old, "replaced")
    pairing = secrets.token_urlsafe(18)
    most = 1 if _streak()[0] >= LOCK_AFTER else WRONG_LIMIT  # after a run that went nowhere, a code takes one wrong try
    entry = {"id": pairing, "ref": secrets.token_hex(6), "kind": "mac", "code": _code(), "at": now, "until": now + CODE_LIFE, "wrong": 0, "most": most, "claim": claim, "proc": None,
             **({"app": True} if app else {})}
    if not _show(entry):
        raise _Refusal("The Mac couldn't show the code: its screen is locked or nobody is logged in at it. Unlock it and try again.", "503 Service Unavailable", nodialog=True)
    entry["shown"] = True
    _pending[pairing] = entry
    _append({"ref": entry["ref"], "start": True, "at": now, "kind": "mac", "claim": claim})
    return {"pairing": pairing, "until": entry["until"], "claim": claim}


def _why_ended(ended):
    state, until = ended["state"], ended.get("until") or 0
    if state == "ran-out":
        return _Refusal(f"That code ran out at {_hhmm(until)}. Nothing was paired.", ran_out=True, until=until)
    if state == "not-me":
        return _Refusal("The request was refused at the Mac. Nothing was paired.", refused=True)
    if state == "three-wrong":
        return _Refusal(f"Three wrong codes, so that code is cancelled. You can ask for a new code at {_hhmm(_cool_until)}.", cancelled=True, again_at=_cool_until)
    if state == "wrong":
        return _Refusal(f"That wasn't the code, so it is cancelled. {_again_words()}", cancelled=True, again_at=_again_at())
    if state == "paired":
        return _Refusal("That code was used already.", used=True)
    return _Refusal("That code was cancelled. Nothing was paired.", cancelled=True)


def _again_at():
    return max(_cool_until, _wait_until())


def _again_words():
    at = _again_at()
    return f"You can ask for a new code at {_when(at)}." if at > _now() else "You can ask for a new code now."


def finish(body, ua, device, app=False):
    """POST /api/access/pair/finish {pairing?, code, name?}: the right code makes this browser a paired device.
    `app` (the request came through /api/app/v1; its body says {"as": "app"}, and over /api that field means nothing):
    a device of kind "app", whose credential is in the answer, once, as `token`, with no cookie."""
    global _cool_until
    _sweep()
    code = re.sub(r"\D", "", str(body.get("code") or ""))[:6]
    pairing = body.get("pairing")
    if pairing is not None and not isinstance(pairing, str):
        raise base.Malformed("The pairing must be the id the hub gave.")
    if len(code) != 6:
        raise base.Malformed("Type the six digits.")
    if pairing:
        entry = _pending.get(pairing)
        if entry is None:
            ended = _ended.get(pairing)
            raise _why_ended(ended) if ended else _Refusal("That code isn't waiting any more. Ask for a new one.", cancelled=True)
        if not hmac.compare_digest(code, entry["code"]):
            entry["wrong"] += 1
            if entry.get("most", WRONG_LIMIT) == 1:
                _end(entry, "wrong")
                raise _Refusal(f"That wasn't the code, so it is cancelled. {_again_words()}", cancelled=True, again_at=_again_at())
            if entry["wrong"] >= WRONG_LIMIT:
                _cool_until = _now() + COOL_DOWN
                _end(entry, "three-wrong")
                raise _Refusal(f"Three wrong codes, so that code is cancelled. You can ask for a new code at {_hhmm(_cool_until)}.", cancelled=True, again_at=_cool_until)
            left = WRONG_LIMIT - entry["wrong"]
            raise _Refusal(f"That isn't the code. {left} {'try' if left == 1 else 'tries'} left.", wrong=True, left=left)
    else:
        entry = next((g for g in list(_gives.values()) if hmac.compare_digest(code, g["code"])), None)
        if entry is None:
            for g in list(_gives.values()):  # a wrong code counts against every code a paired browser shows now
                g["wrong"] += 1
                if g["wrong"] >= WRONG_LIMIT:
                    _end(g, "three-wrong")
            raise _Refusal("That isn't the code, or it ran out. Ask the paired device for a new one.", wrong=True)
    name = _unique(_name(body.get("name"), short_ua(ua)))
    did, secret, salt, now = secrets.token_hex(8), secrets.token_urlsafe(32), secrets.token_hex(16), _now()
    _look()
    first = not _rec["devices"]
    _rec["devices"].append({"id": did, "name": name, "claim": short_ua(ua), "kind": "app" if app else "browser", "salt": salt, "hash": _digest(salt, secret),
                            "paired_at": now, "used_at": now, "renewed": now})
    if first:
        _rec["on"] = True
    if _rec.get("damaged") and _rec["damaged"]["what"] != "records":
        _rec["damaged"] = None  # paired again: the loud line has done its work
    _save()
    _end(entry, "paired", name)
    if app:  # the only place the app's secret ever is: this answer
        return {"ok": True, "token": f"{did}.{secret}", "device": _public(_rec["devices"][-1], did), "on": _rec["on"], "first": first}, ""
    return {"ok": True, "device": _public(_rec["devices"][-1], did), "on": _rec["on"], "first": first}, _cookie_header(f"{did}.{secret}")


def _origin() -> str:
    try:
        return str(json.loads(Path(base.CONFIG).read_text()).get("origin") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def qr() -> dict:
    """GET /api/access/qr: the hub's address as a QR, for an iPhone's camera when this browser isn't paired (the code
    then comes from the Mac's own dialog). The address only: nothing in it pairs anything."""
    import hub_qr
    url = hub_qr.pair_url(_origin())
    return {"url": url, "qr": hub_qr.svg(url)}


def give(device, ua, qr_code=False):
    """POST /api/access/pair/code: a code for another device, shown in this paired browser. One at a time.
    `qr_code` ({"qr": true}, "Pair an iPhone"): the same code, with the address, also as a QR the app opens."""
    _sweep()
    if not device:
        raise _Refusal(REFUSAL["error"], "403 Forbidden", unpaired=True)
    for old in [g for g in _gives.values() if g["by"] == device["id"]]:
        _end(old, "cancelled")
    gid, now = secrets.token_urlsafe(12), _now()
    entry = {"id": gid, "ref": secrets.token_hex(6), "kind": "code", "code": _code(), "at": now, "until": now + CODE_LIFE, "wrong": 0, "by": device["id"], "claim": device["name"]}
    _gives[gid] = entry
    _append({"ref": entry["ref"], "start": True, "at": now, "kind": "code", "claim": short_ua(ua)})
    out = {"give": gid, "code": entry["code"], "until": entry["until"]}
    if qr_code:
        import hub_qr
        url = hub_qr.pair_url(_origin(), entry["code"], entry["until"])
        out.update(url=url, qr=hub_qr.svg(url))
    return out


def cancel(body):
    """POST /api/access/pair/cancel {pairing | give}: the code is withdrawn (the Mac's dialog closes)."""
    _sweep()
    key = body.get("pairing") or body.get("give")
    entry = _pending.get(key) or _gives.get(key) if isinstance(key, str) else None
    if entry is not None:
        _end(entry, "cancelled")
    return {"ok": True}


def poll(key):
    """GET /api/access/pair/<pairing> and /give/<id>: how a request for a code stands, never the code."""
    _sweep()
    entry = _pending.get(key) or _gives.get(key)
    if entry is not None:
        return {"state": "waiting", "until": entry["until"]}
    ended = _ended.get(key)
    if ended:
        return {"state": ended["state"], "until": ended.get("until"), "name": ended.get("name") or ""}
    return {"state": "unknown"}


# ── the list ──
def _public(d, this_id=None):
    return {"id": d["id"], "name": d["name"], "claim": d.get("claim") or "", "kind": d.get("kind", "browser"), "paired_at": d["paired_at"], "used_at": d["used_at"],
            "this": d["id"] == this_id}


def _signals():
    return [a for a in _attempts if a.get("how") in SIGNALS or a.get("how") == "outside"]


def view(device) -> dict:
    """GET /api/access."""
    _sweep()
    _look()
    this = device["id"] if device else None
    devices = sorted((_public(d, this) for d in _rec["devices"]), key=lambda d: (not d["this"], -d["used_at"]))
    seen = _rec["seen"]
    attempts = [{"at": a["at"], "how": a["how"], "kind": a.get("kind", ""), "claim": a.get("claim", ""), "wrong": a.get("wrong", 0), "what": a.get("what", ""),
                 "unseen": a["at"] > seen, "open": a["at"] > _rec["dismissed"]} for a in reversed(_signals())][:50]
    pending = [{"kind": e["kind"], "until": e["until"]} for e in [*_pending.values(), *_gives.values()]]
    return {"on": _rec["on"], "paired": bool(device), "devices": devices, "attempts": attempts, "pending": pending, "seen": seen, "dismissed": _rec["dismissed"],
            "damaged": _rec.get("damaged"), "waits_until": _wait_until() if _wait_until() > _now() else None}


def summary():
    """For /api/state: the request for a code nobody finished that Home shows once, or None (no trace)."""
    with _lock:
        _load()
        _sweep()
        _look()
        unseen = [a for a in _signals() if a["at"] > _rec["seen"]]
        damaged = _rec.get("damaged")
        if not unseen and not damaged:
            return None
        out = {"unseen": len(unseen), "since": unseen[0]["at"] if unseen else None, "damaged": damaged, "outside": sum(1 for a in unseen if a["how"] == "outside")}
        if unseen:
            last = unseen[-1]
            out["last"] = {"at": last["at"], "how": last["how"], "claim": last.get("claim", ""), "what": last.get("what", "")}
        return out


def rename(device, did, body):
    name = body.get("name")
    if not isinstance(name, str):
        raise base.Malformed("Say the new name.")
    _look()
    found = next((d for d in _rec["devices"] if d["id"] == did), None)
    if found is None:
        raise _Refusal("That device isn't paired any more.")
    found["name"] = _unique(_name(name, found.get("claim") or "A browser"), skip=did)
    _save()
    return view(device)


# Called with (the ids, whether this is an undo) after devices are removed and after an undo brings them back, inside
# the lock: hub_push closes the removed app's streams (and later the push sender stops at once). A hook that fails
# never stops the removal.
on_removed = []


def _tell(ids, undone):
    for hook in list(on_removed):
        try:
            hook(set(ids), undone)
        except Exception as error:
            print(f"error: a removal hook: {type(error).__name__}", flush=True)


def paired(did, kind=None) -> bool:
    """Whether a device with this id (and of this kind, when given) is paired now (a stream checks its device on every
    ping; the push sender checks it before each send)."""
    with _lock:
        _load()
        return any(d["id"] == did and (kind is None or d.get("kind", "browser") == kind) for d in _rec["devices"])


def app_devices() -> list:
    """The paired devices of kind app: {id, name}, for Settings' notices (hub_notify.view)."""
    with _lock:
        _load()
        return [{"id": d["id"], "name": d["name"]} for d in _rec["devices"] if d.get("kind", "browser") == "app"]


def _remove(device, ids):
    _look()
    gone = [dict(d) for d in _rec["devices"] if d["id"] in ids]
    if not gone:
        raise _Refusal("That device isn't paired any more.")
    was_on = _rec["on"]
    _rec["devices"] = [d for d in _rec["devices"] if d["id"] not in ids]
    if not _rec["devices"]:
        _rec["on"] = False
    _save()
    token = secrets.token_urlsafe(18)
    _undo[token] = {"until": _now() + UNDO_LIFE, "devices": gone, "on": was_on}
    _tell({g["id"] for g in gone}, False)
    return {**view(device if device and device["id"] not in ids else None), "undo": token, "undo_until": _now() + UNDO_LIFE,
            "removed": [g["name"] for g in gone], "this": bool(device and device["id"] in ids), "off": was_on and not _rec["on"]}


def undo(body):
    """POST /api/access/devices/<id>/undo {token}: the removal taken back exactly (the same secret works again), and the
    switch, if removing the last device turned it off. Within 10 seconds, once."""
    _sweep()
    token = body.get("token")
    held = _undo.pop(token, None) if isinstance(token, str) else None
    if held is None:
        raise _Refusal("Too late to undo that: pair the device again.", late=True)
    _look()
    have = {d["id"] for d in _rec["devices"]}
    for d in held["devices"]:
        if d["id"] not in have:
            _rec["devices"].append(d)
    if held["on"] and _rec["devices"]:
        _rec["on"] = True
    _save()
    _tell({d["id"] for d in held["devices"]}, True)
    return {"restored": sorted(d["id"] for d in held["devices"]), "on": _rec["on"]}


def seen(device, body):
    """POST /api/access/attempts/seen {what}: "home" when the section was opened (Home's row goes), "line" for That was
    me (the section's line goes too)."""
    _look()
    what = (body or {}).get("what")
    if what == "damaged":  # the loud line, put away from a paired browser
        _rec["damaged"] = None
        _save()
        return view(device)
    _rec["seen"] = _now()
    if what == "line":
        _rec["dismissed"] = _now()
    _save()
    return view(device)


# ── /api/access ──
def route(method, parts, query, body, headers, device, app=False):
    """Everything under /api/access. Returns (answer, a Set-Cookie line or ""). `app`: through /api/app/v1."""
    with _lock:
        _load()
        ua = str(headers.get("user-agent", ""))
        if method == "GET":
            if not parts:
                return view(device), ""
            if len(parts) == 3 and parts[0] in ("pair", "give") and parts[1] == "poll":
                return poll(parts[2]), ""
            if parts == ["qr"]:
                return qr(), ""
            return None, ""
        if method == "POST" and parts == ["pair", "start"]:
            return start(body, ua, app=app), ""
        if method == "POST" and parts == ["pair", "finish"]:
            return finish(body, ua, device, app=app)
        if method == "POST" and parts == ["pair", "cancel"]:
            return cancel(body), ""
        if method == "POST" and len(parts) == 3 and parts[0] == "devices" and parts[2] == "undo":
            done = undo(body)
            again, _ = device_of(headers, app=app)  # this browser (or app) may be one the undo brought back
            return {**view(again), **done}, ""
        if not device:  # everything else here is a paired browser's (server.py already refused the rest)
            raise _Refusal(REFUSAL["error"], "403 Forbidden", unpaired=True)
        if method == "POST" and parts == ["pair", "code"]:
            return give(device, ua, qr_code=(body or {}).get("qr") is True), ""
        if method == "POST" and parts == ["attempts", "seen"]:
            return seen(device, body), ""
        if method == "POST" and parts == ["devices", "others", "remove"]:
            others = {d["id"] for d in _rec["devices"] if d["id"] != device["id"]}
            if not others:
                raise _Refusal("There's no other paired device.")
            return _remove(device, others), ""
        if len(parts) == 2 and parts[0] == "devices" and _ID.fullmatch(parts[1]):
            if method == "DELETE":
                return _remove(device, {parts[1]}), ""
            if method == "POST":
                return rename(device, parts[1], body), ""
        return None, ""


def reset_for_tests():
    """Forget what this process holds, as a restart would (tests only)."""
    global _rec, _stamp, _attempts, _cool_until
    with _lock:
        for entry in [*_pending.values(), *_gives.values()]:
            _close(entry)
        _pending.clear(), _gives.clear(), _ended.clear(), _undo.clear()
        _rec, _stamp, _attempts, _cool_until = None, None, None, 0.0
