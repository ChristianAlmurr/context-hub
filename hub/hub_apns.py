"""Push to the iPhone app, straight from this Mac to Apple (docs/design/ios/api.md §8.1). Standard library only.

The owner writes an "apns" block in config.json (the hub never writes it):
    "apns": {"team": "<team id>", "key_id": "<the key's id>", "key": "/full/path/to/AuthKey_<id>.p8", "topic": "<bundle id>"}
or "sign": ["<command>", …] in place of "key": a command that reads the JWT's signing input on stdin and writes the DER
signature on stdout (for a key kept in the Keychain). The hub never opens the key: /usr/bin/openssl does, with the input
on stdin.

- The provider token is an ES256 JWT, {"alg": "ES256", "kid": key_id}.{"iss": team, "iat": now}, its DER signature
  turned into raw r‖s, kept in memory only and made again after 50 minutes or when Apple says it expired.
- A notice goes out with `curl -s --http2 -m 20 -K -`: the address, every header (the provider token among them) and
  the body are on curl's stdin, so `ps` shows none of them.
- One sender thread with a queue: the state loop never waits on Apple. Apple's answers: 200 sent; BadDeviceToken,
  DeviceTokenNotForTopic and Unregistered drop that token; ExpiredProviderToken and InvalidProviderToken sign again
  once, then push is "not ready" with the reason for Settings; 429 waits a minute and tries once more; 5xx and no
  answer try again after 2, 10 and 60 s, then the notice is dropped (a stale notice is worse than none).
- <state>/push/sent.jsonl (0600): when, device, kind, session, collapse id, status, reason, the token's first 8
  characters. Never a title, a body, a key path or a JWT. Trimmed past 2000 lines.
- HUB_PUSH_DRY=1 runs the whole path and writes what would have gone to <state>/push/dry.jsonl instead of sending.
  HUB_APNS_URL=http://127.0.0.1:<port> sends to a stand-in, honoured only on a second instance (like HUB_PAIR_SHOW).
"""
import base64, json, os, stat, subprocess, threading, time
from pathlib import Path

import hub_base as base

DIR = base.STATE / "push"
SENT = DIR / "sent.jsonl"
DRY_LOG = DIR / "dry.jsonl"
HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
TOKEN_LIFE = 3000  # seconds a provider token is used: 50 minutes (Apple takes one for an hour)
RETRY = (2, 10, 60)  # seconds between tries after a 5xx or no answer
BUSY_WAIT = 60  # after a 429
SENT_MOST = 2000
DROP = {"BadDeviceToken", "DeviceTokenNotForTopic", "Unregistered"}
RESIGN = {"ExpiredProviderToken", "InvalidProviderToken"}
CURL, OPENSSL = "/usr/bin/curl", "/usr/bin/openssl"
SETUP = "Add an apns block to config.json: team, key_id, key, topic."

_lock = threading.Lock()
_cfg = {"stamp": None, "block": None}
_jwt = {"token": "", "at": 0.0, "for": None}
_broken = ""  # Apple refused the provider token twice: the reason, until the config changes
_queue, _wake = [], threading.Condition()
_paused_until = 0.0
_thread = None
_appends = 0
on_dead = []  # hooks(device id, token): a token Apple says is dead (hub_notify drops it from its registry)
sent_hooks = []  # hooks(job, status, reason): each answer, for the registry's last_sent and last_error


def dry() -> bool:
    return os.environ.get("HUB_PUSH_DRY", "") == "1"


def stand_in() -> str:
    url = os.environ.get("HUB_APNS_URL", "") if base.SECOND else ""
    return url.rstrip("/") if url.startswith(("http://127.0.0.1:", "http://localhost:")) else ""


# ── the config ──
def block():
    """The apns block as config.json has it now (read again when the file changes), or None."""
    try:
        seen = os.stat(base.CONFIG)
        stamp = (seen.st_mtime_ns, seen.st_size)
    except OSError:
        return None
    global _broken
    with _lock:
        if _cfg["stamp"] != stamp:
            try:
                raw = json.loads(Path(base.CONFIG).read_text())
            except (OSError, ValueError):
                raw = {}
            held = raw.get("apns") if isinstance(raw, dict) else None
            if held != _cfg["block"]:
                _broken = ""  # a changed block gets a fresh try with Apple
            _cfg.update(stamp=stamp, block=held)
        return _cfg["block"]


def _inside(path: Path, folder: Path) -> bool:
    try:
        folder = Path(os.path.realpath(folder))
        return folder == path or folder in path.parents
    except OSError:
        return False


def problems(cfg=None) -> list:
    """What keeps push from working, each one sentence in the hub's voice; [] when the block is fine. Nothing from the
    key file is ever read or said, only where it is and who may read it."""
    cfg = block() if cfg is None else cfg
    if cfg is None:
        return [SETUP]
    if not isinstance(cfg, dict):
        return ["The apns block in config.json must be an object: team, key_id, key, topic."]
    out = []
    missing = [name for name in ("team", "key_id", "topic") if not (isinstance(cfg.get(name), str) and cfg[name].strip())]
    has_key, has_sign = "key" in cfg, "sign" in cfg
    if not has_key and not has_sign:
        missing.append("key")
    if missing:
        out.append(f"The apns block in config.json needs {', '.join(missing)}.")
    if has_key and has_sign:
        out.append("The apns block has both key and sign: keep one.")
    if has_sign and not has_key:
        sign = cfg.get("sign")
        if not (isinstance(sign, list) and sign and all(isinstance(x, str) and x for x in sign) and os.path.isabs(sign[0])):
            out.append("The apns sign must be a list: a command's full path, then its arguments.")
        elif not os.access(sign[0], os.X_OK):
            out.append("The apns sign command isn't there, or can't be run.")
    if has_key:
        key = cfg.get("key")
        if not isinstance(key, str) or not os.path.isabs(os.path.expanduser(key)):
            out.append("The apns key must be the key file's full path.")
        else:
            path = Path(os.path.realpath(os.path.expanduser(key)))
            try:
                found = os.stat(path)
            except OSError:
                found = None
            if found is None or not stat.S_ISREG(found.st_mode):
                out.append("The apns key file in config.json isn't there.")
            else:
                if found.st_uid != os.getuid():
                    out.append("The apns key file isn't yours: it must belong to the account the hub runs as.")
                if stat.S_IMODE(found.st_mode) & 0o077:
                    out.append("Others can read the apns key file: run chmod 600 on it.")
                where = next((what for what, folder in (("a memory store", base.STORES), ("the hub's own folder", base.APP.parent), ("the hub's state", base.STATE))
                              if _inside(path, folder)), "")
                if not where and any((parent / ".git").exists() for parent in path.parents):
                    where = "a git repository"
                if where:
                    out.append(f"The apns key file is inside {where}: keep it outside, where it already lives.")
    return out


def ready() -> bool:
    return not problems() and not _broken


def problem() -> str:
    found = problems()
    return found[0] if found else _broken


def key_paths() -> list:
    """The key file as written and as it really is, for the deny rules every hub session gets (hub_data.prepare)."""
    cfg = block()
    key = cfg.get("key") if isinstance(cfg, dict) else None
    if not isinstance(key, str) or not os.path.isabs(os.path.expanduser(key)):
        return []
    given = os.path.expanduser(key)
    return list(dict.fromkeys((given, os.path.realpath(given))))


# ── the provider token ──
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def raw_signature(der: bytes) -> bytes:
    """An ECDSA DER signature (SEQUENCE of two INTEGERs) as the 64 bytes r‖s a JWT carries."""
    if len(der) < 8 or der[0] != 0x30:
        raise ValueError("not a DER signature")
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    parts = []
    for _ in range(2):
        if der[i] != 0x02:
            raise ValueError("not a DER signature")
        n = der[i + 1]
        parts.append(der[i + 2:i + 2 + n])
        i += 2 + n
    return b"".join(p[-32:].rjust(32, b"\0") for p in parts)


def _sign(cfg, data: bytes) -> bytes:
    if "key" in cfg:
        cmd = [OPENSSL, "dgst", "-sha256", "-sign", os.path.expanduser(cfg["key"])]
    else:
        cmd = list(cfg["sign"])
    done = subprocess.run(cmd, input=data, capture_output=True, timeout=15)
    if done.returncode != 0 or not done.stdout:
        raise RuntimeError("the signing command failed")
    return done.stdout


def provider_token(force: bool = False) -> str:
    cfg = block()
    if problems(cfg):
        raise RuntimeError("push isn't set up")
    ident = (cfg["team"], cfg["key_id"], cfg.get("key"), tuple(cfg.get("sign") or ()))
    with _lock:
        if not force and _jwt["token"] and _jwt["for"] == ident and time.time() - _jwt["at"] < TOKEN_LIFE:
            return _jwt["token"]
    now = int(time.time())
    head = _b64(json.dumps({"alg": "ES256", "kid": cfg["key_id"]}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"iss": cfg["team"], "iat": now}, separators=(",", ":")).encode())
    signed = f"{head}.{body}"
    token = f"{signed}.{_b64(raw_signature(_sign(cfg, signed.encode())))}"
    with _lock:
        _jwt.update(token=token, at=time.time(), **{"for": ident})
    return token


# ── one request ──
def _q(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


def _post(job: dict, jwt: str):
    """(status, reason) of one request to Apple (or the stand-in). Everything goes on curl's stdin."""
    cfg = block() or {}
    host = stand_in() or HOSTS["sandbox" if job.get("env") == "sandbox" else "production"]
    lines = [f"url = {_q(host + '/3/device/' + job['token'])}",
             f"header = {_q('authorization: bearer ' + jwt)}",
             f"header = {_q('apns-topic: ' + str(cfg.get('topic', '')) + job.get('suffix', ''))}",
             f"header = {_q('apns-push-type: ' + job['push_type'])}",
             f"header = {_q('apns-priority: ' + str(job['priority']))}",
             f"header = {_q('apns-expiration: ' + str(int(job['expiry'])))}",
             f"header = {_q('content-type: application/json')}"]
    if job.get("collapse"):
        lines.append(f"header = {_q('apns-collapse-id: ' + job['collapse'])}")
    lines.append(f"data-binary = {_q(json.dumps(job['payload'], ensure_ascii=False, separators=(',', ':')))}")
    try:
        done = subprocess.run([CURL, "-s", "--http2", "-m", "20", "-o", "-", "-w", "\n%{http_code}", "-K", "-"],
                              input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return 0, "timeout"
    body, _, code = (done.stdout or "\n0").rpartition("\n")
    try:
        reason = str(json.loads(body).get("reason", "")) if body.strip() else ""
    except (ValueError, AttributeError):
        reason = ""
    return int(code) if code.strip().isdigit() else 0, reason[:60]


WORDS = {"BadDeviceToken": "Apple says this iPhone's notice token isn't valid. Open the app on it once.",
         "Unregistered": "Apple says the app isn't on that iPhone any more, or its notices are off.",
         "DeviceTokenNotForTopic": "Apple says this iPhone's token belongs to another app.",
         "ExpiredProviderToken": "Apple refused the hub's key. Check key_id and team in the apns block.",
         "InvalidProviderToken": "Apple refused the hub's key. Check key_id and team in the apns block.",
         "TopicDisallowed": "Apple says this key can't send to that app. Check the apns topic.",
         "BadTopic": "Apple says the apns topic is wrong. Check it in config.json.",
         "TooManyRequests": "Apple asks the hub to slow down. Try again in a minute.",
         "PayloadTooLarge": "That notice was too large for Apple."}


def words(status: int, reason: str) -> str:
    """Apple's answer, in the hub's words."""
    if status == 200:
        return "Sent"
    if reason in WORDS:
        return WORDS[reason]
    if status == 429:
        return WORDS["TooManyRequests"]
    if status == 0:
        return "The hub couldn't reach Apple's push service. Check this Mac's connection."
    if status >= 500:
        return "Apple's push service didn't answer. Try again later."
    return f"Apple refused it ({status}{', ' + reason if reason else ''})."


# ── the record ──
def _private_dir():
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(DIR, 0o700)
    except OSError:
        pass


def _append(path: Path, row: dict):
    global _appends
    _private_dir()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(row, separators=(",", ":")) + "\n")
    _appends += 1
    if _appends % 100 == 0:
        try:
            lines = path.read_text().splitlines()
            if len(lines) > SENT_MOST:
                spare = path.with_suffix(".tmp")
                fd = os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write("\n".join(lines[-SENT_MOST:]) + "\n")
                os.replace(spare, path)
        except OSError:
            pass


def _note(job, status, reason):
    _append(SENT, {"at": round(time.time(), 3), "device": job.get("device"), "kind": job.get("kind"), "sid": job.get("sid"), "collapse": job.get("collapse"),
                   "status": status, "reason": reason, "token": str(job.get("token", ""))[:8]})
    for hook in list(sent_hooks):
        try:
            hook(job, status, reason)
        except Exception as error:
            print(f"error: push record: {type(error).__name__}", flush=True)


def deliver(job: dict):
    """One push now, with the answer table: (status, reason). Used by the sender thread and by push/test."""
    global _broken
    if dry():
        try:
            provider_token()
        except Exception as error:
            return 0, f"no token: {type(error).__name__}"
        cfg = block() or {}
        _append(DRY_LOG, {"at": round(time.time(), 3), "device": job.get("device"), "kind": job.get("kind"), "sid": job.get("sid"), "collapse": job.get("collapse"),
                          "push_type": job["push_type"], "topic": str(cfg.get("topic", "")) + job.get("suffix", ""), "priority": job["priority"],
                          "expiry": int(job["expiry"]), "token": str(job.get("token", ""))[:8], "payload": job["payload"]})
        _note(job, 200, "dry")
        return 200, "dry"
    try:
        jwt = provider_token()
    except Exception as error:
        _note(job, 0, "not-ready")
        return 0, "not-ready"
    status, reason = _post(job, jwt)
    if status == 403 and reason in RESIGN:
        try:
            jwt = provider_token(force=True)
        except Exception:
            jwt = ""
        status, reason = _post(job, jwt) if jwt else (403, reason)
        if status == 403 and reason in RESIGN:
            _broken = WORDS[reason]
    elif status == 200:
        _broken = ""
    if reason in DROP or status == 410:
        for hook in list(on_dead):
            try:
                hook(job.get("device"), job.get("token"))
            except Exception as error:
                print(f"error: push token drop: {type(error).__name__}", flush=True)
    _note(job, status, reason)
    return status, reason


# ── the sender thread ──
def enqueue(job: dict):
    """Queue one push. `job`: device, kind, sid, token, env, push_type, priority, expiry, payload, and optionally
    collapse, suffix (".push-type.liveactivity"), check (a function of the device id: still send?)."""
    _start()
    with _wake:
        _queue.append({**job, "tries": 0, "not_before": 0.0})
        _wake.notify()


def pending() -> int:
    with _wake:
        return len(_queue)


def _next():
    with _wake:
        while True:
            now = time.time()
            ready_jobs = [j for j in _queue if j["not_before"] <= now] if now >= _paused_until else []
            if ready_jobs:
                job = min(ready_jobs, key=lambda j: j["not_before"])
                _queue.remove(job)
                return job
            soonest = min([j["not_before"] for j in _queue] + ([_paused_until] if _paused_until > now and _queue else []), default=None)
            _wake.wait(None if soonest is None else max(0.05, soonest - now))


def _run():
    global _paused_until
    while True:
        job = _next()
        try:
            check = job.get("check")
            if check and not check(job.get("device")):
                continue  # removed, or no longer registered: nothing is sent to it from that moment
            status, reason = deliver(job)
        except Exception as error:
            print(f"error: push sender: {type(error).__name__}", flush=True)
            continue
        again = None
        if status == 429:
            with _wake:
                _paused_until = time.time() + BUSY_WAIT
            again = BUSY_WAIT if job["tries"] == 0 else None
        elif status == 0 and reason != "not-ready" or status >= 500:
            again = RETRY[job["tries"]] if job["tries"] < len(RETRY) else None
        if again is not None:
            with _wake:
                _queue.append({**job, "tries": job["tries"] + 1, "not_before": time.time() + again})
                _wake.notify()


def _start():
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_run, name="push-sender", daemon=True)
            _thread.start()


def reset_for_tests():
    global _broken, _paused_until
    with _wake:
        _queue.clear()
        _paused_until = 0.0
    with _lock:
        _jwt.update(token="", at=0.0, **{"for": None})
        _cfg.update(stamp=None, block=None)
    _broken = ""
