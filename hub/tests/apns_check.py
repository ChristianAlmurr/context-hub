#!/usr/bin/env python3
"""Offline checks of the push sender (hub/hub_apns.py, docs/design/ios/api.md §8.1): the provider token, the request
Apple gets, the answer table, the record, and that nothing secret shows in `ps`, a file or the log.

A stand-in for Apple's push service answers on a loopback port (HTTP/1.1: curl's --http2 asks for h2c and takes
HTTP/1.1 when the server doesn't upgrade, as here). The key is a throwaway EC P-256 key made with /usr/bin/openssl in a
temporary folder for this run; the hub's config names it by path, as the owner's names his. No network, no cost.

  /usr/bin/python3 tests/apns_check.py [--port 8891]
"""
import base64, contextlib, io, json, os, shutil, stat, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]
PORT = int(ARGV[ARGV.index("--port") + 1]) if "--port" in ARGV else 8891
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="apns-check-")))
TEAM, KID, TOPIC = "TEAM000001", "KEYID00001", "com.example.madeup"
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


# ── the throwaway key, outside any repo ──
keys = ROOT / "keys"
keys.mkdir()
pem, key, pub = keys / "ec.pem", keys / f"AuthKey_{KID}.p8", keys / "pub.pem"
subprocess.run(["/usr/bin/openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(pem)], check=True, capture_output=True)
subprocess.run(["/usr/bin/openssl", "pkcs8", "-topk8", "-nocrypt", "-in", str(pem), "-out", str(key)], check=True, capture_output=True)
subprocess.run(["/usr/bin/openssl", "ec", "-in", str(pem), "-pubout", "-out", str(pub)], check=True, capture_output=True)
pem.unlink()
os.chmod(key, 0o600)

# ── a lab's paths (nothing of the owner's) ──
home, state = ROOT / "home", ROOT / "state"
(home / "agent-memory").mkdir(parents=True)
config = ROOT / "config.json"
os.environ.update({"HOME": str(home), "HUB_STATE": str(state), "HUB_CONFIG": str(config), "HUB_PORT": "8888", "HUB_TMUX": "agent-hub-ios2",
                   "HUB_KIT": str(HUB.parent / "agent-memory-kit"), "HUB_JOBS": str(ROOT / "jobs"), "HUB_APNS_URL": f"http://127.0.0.1:{PORT}"})
os.environ.pop("HUB_PUSH_DRY", None)
sys.path.insert(0, str(HUB))
import hub_base, hub_apns as apns


_writes = [0]


def write_config(block):
    """A new config, with a new mtime each time, so hub_apns reads it again."""
    config.write_text(json.dumps({"settings": {}, **({"apns": block} if block is not None else {})}))
    _writes[0] += 1
    stamp = time.time_ns() + _writes[0] * 1_000_000
    os.utime(config, ns=(stamp, stamp))


GOOD = {"team": TEAM, "key_id": KID, "key": str(key), "topic": TOPIC}


# ── the stand-in for Apple ──
class Apple:
    seen, answers, slow = [], [], 0.0
    lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        with Apple.lock:
            Apple.seen.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body.decode()})
            status, reason = Apple.answers.pop(0) if Apple.answers else (200, "")
        if Apple.slow:
            time.sleep(Apple.slow)
        out = json.dumps({"reason": reason}).encode() if reason else b""
        self.send_response(status)
        self.send_header("apns-id", "00000000-0000-0000-0000-000000000000")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


def reset(answers=(), slow=0.0):
    apns.reset_for_tests()
    with Apple.lock:
        Apple.seen.clear()
        Apple.answers[:] = list(answers)
    Apple.slow = slow


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def der_of(raw):
    def integer(b):
        b = b.lstrip(b"\0") or b"\0"
        if b[0] & 0x80:
            b = b"\0" + b
        return b"\x02" + bytes([len(b)]) + b
    body = integer(raw[:32]) + integer(raw[32:])
    return b"\x30" + bytes([len(body)]) + body


def verifies(jwt):
    signed, _, sig = jwt.rpartition(".")
    (ROOT / "sig.der").write_bytes(der_of(unb64(sig)))
    done = subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(ROOT / "sig.der")], input=signed.encode(), capture_output=True)
    return done.returncode == 0


TOKEN = "ab" * 32
JOB = {"device": "0123456789abcdef", "kind": "question", "sid": "deadbeef", "token": TOKEN, "env": "production", "push_type": "alert", "priority": 10,
       "expiry": time.time() + 3600, "collapse": "n-deadbeef",
       "payload": {"aps": {"alert": {"title": "tidepool", "body": "A session needs you"}, "interruption-level": "time-sensitive"}, "ch": {"v": 1, "kind": "question", "sid": "deadbeef"}}}
log = io.StringIO()
try:
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        problems = {}
        write_config(None)
        problems["none"] = apns.problems()
        write_config({"team": TEAM, "topic": TOPIC})
        problems["missing"] = apns.problems()
        write_config({**GOOD, "key": "AuthKey.p8"})
        problems["relative"] = apns.problems()
        write_config({**GOOD, "key": str(keys / "nothing.p8")})
        problems["absent"] = apns.problems()
        os.chmod(key, 0o644)
        write_config(GOOD)
        problems["readable"] = apns.problems()
        os.chmod(key, 0o600)
        inrepo = ROOT / "repo"
        (inrepo / ".git").mkdir(parents=True)
        shutil.copy(key, inrepo / "k.p8")
        os.chmod(inrepo / "k.p8", 0o600)
        write_config({**GOOD, "key": str(inrepo / "k.p8")})
        problems["repo"] = apns.problems()
        write_config({**GOOD, "sign": ["/usr/bin/true"]})
        problems["both"] = apns.problems()
        write_config(GOOD)
        problems["good"] = apns.problems()
        ready = apns.ready()
    check("no apns block: one sentence saying what to add", problems["none"] == [apns.SETUP], problems["none"])
    check("a block without key_id or key: says which", problems["missing"] and "key_id" in problems["missing"][0] and "key" in problems["missing"][0], problems["missing"])
    check("a key path that isn't full, or isn't there: said", problems["relative"] == ["The apns key must be the key file's full path."] and problems["absent"] == ["The apns key file in config.json isn't there."], problems)
    check("a key others can read: chmod 600", problems["readable"] == ["Others can read the apns key file: run chmod 600 on it."], problems["readable"])
    check("a key inside a git repository: keep it outside", problems["repo"] == ["The apns key file is inside a git repository: keep it outside, where it already lives."], problems["repo"])
    check("key and sign both: keep one", "The apns block has both key and sign: keep one." in problems["both"], problems["both"])
    check("the good block: no problem, ready", problems["good"] == [] and ready, problems["good"])
    check("the deny rules get the key's path, as written and as it really is", str(key) in apns.key_paths(), apns.key_paths())

    # the provider token
    reset()
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        jwt = apns.provider_token()
        again = apns.provider_token()
        apns._jwt["at"] -= apns.TOKEN_LIFE + 1
        later = apns.provider_token()
    head, claims, _ = jwt.split(".")
    head, claims = json.loads(unb64(head)), json.loads(unb64(claims))
    check("the JWT: alg ES256, kid the key id, iss the team, iat now", head == {"alg": "ES256", "kid": KID} and claims["iss"] == TEAM and abs(claims["iat"] - time.time()) < 5, (head, claims))
    check("…its signature verifies with the key's public half (DER turned into r‖s, 64 bytes)", verifies(jwt) and len(unb64(jwt.rsplit(".", 1)[1])) == 64)
    check("…the same token for 50 minutes, a new one after", jwt == again and later != jwt and verifies(later))

    # one alert, as Apple gets it; ps shows no secret meanwhile
    reset(slow=2.0)
    seen_ps = []

    def watch_ps():
        end = time.time() + 1.8
        while time.time() < end:
            out = subprocess.run(["/bin/ps", "-axww", "-o", "command="], capture_output=True, text=True).stdout
            seen_ps.extend(l for l in out.splitlines() if "/usr/bin/curl" in l)
            time.sleep(0.1)
    watcher = threading.Thread(target=watch_ps)
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        watcher.start()
        status, reason = apns.deliver(JOB)
        watcher.join()
    got = Apple.seen[0] if Apple.seen else {"headers": {}, "path": "", "body": "{}"}
    h = got["headers"]
    check("an alert: 200 Sent", (status, apns.words(status, reason)) == (200, "Sent"), (status, reason))
    check("…to /3/device/<token>, with the bearer JWT", got["path"] == f"/3/device/{TOKEN}" and h.get("authorization", "").startswith("bearer ") and verifies(h["authorization"][7:]), (got["path"], h))
    check("…topic, push-type alert, priority 10, expiration, collapse id, JSON", h.get("apns-topic") == TOPIC and h.get("apns-push-type") == "alert" and h.get("apns-priority") == "10"
          and h.get("apns-expiration") == str(int(JOB["expiry"])) and h.get("apns-collapse-id") == "n-deadbeef" and h.get("content-type") == "application/json", h)
    check("…the body is the payload, byte for byte as JSON", json.loads(got["body"]) == JOB["payload"], got["body"])
    secret_bits = [jwt.split(".")[2][:20], TOKEN, "authorization", "needs you", str(key)]
    check(f"ps during a slow answer: curl is seen ({len(seen_ps)} looks) and its argv holds no JWT, token, header, body or key path",
          seen_ps and all("-K -" in l for l in seen_ps) and not any(b in l for l in seen_ps for b in secret_bits), seen_ps[:2])

    # a background withdraw and a Live Activity update
    reset()
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        apns.deliver({**JOB, "kind": "withdraw", "push_type": "background", "priority": 5, "collapse": None, "payload": {"aps": {"content-available": 1}, "ch": {"v": 1, "withdraw": ["n-deadbeef"]}}})
        apns.deliver({**JOB, "kind": "activity", "push_type": "liveactivity", "suffix": ".push-type.liveactivity", "priority": 5, "collapse": None,
                      "payload": {"aps": {"timestamp": int(time.time()), "event": "update", "content-state": {"v": 1}}}})
    w, la = (Apple.seen + [{"headers": {}}, {"headers": {}}])[:2]
    check("a withdraw: push-type background, priority 5, no collapse id", w["headers"].get("apns-push-type") == "background" and w["headers"].get("apns-priority") == "5" and "apns-collapse-id" not in w["headers"], w["headers"])
    check("a Live Activity: topic <topic>.push-type.liveactivity, push-type liveactivity", la["headers"].get("apns-topic") == TOPIC + ".push-type.liveactivity" and la["headers"].get("apns-push-type") == "liveactivity", la["headers"])

    # the answer table
    dead = []
    apns.on_dead.append(lambda did, tok: dead.append((did, tok)))
    for status_reason, label in (((410, "Unregistered"), "410 Unregistered"), ((400, "BadDeviceToken"), "400 BadDeviceToken"), ((400, "DeviceTokenNotForTopic"), "400 DeviceTokenNotForTopic")):
        reset([status_reason])
        dead.clear()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            apns.deliver(JOB)
        check(f"{label}: the token is dropped (the registry's hook), one request", dead == [(JOB["device"], TOKEN)] and len(Apple.seen) == 1, (dead, len(Apple.seen)))
    reset([(403, "ExpiredProviderToken")])
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        first = apns.provider_token()
        status, reason = apns.deliver(JOB)
    auths = [s["headers"].get("authorization") for s in Apple.seen]
    check("403 ExpiredProviderToken: signed again once, sent again, then 200", status == 200 and len(auths) == 2 and auths[0] != auths[1] and apns.ready(), (status, len(auths)))
    reset([(403, "InvalidProviderToken"), (403, "InvalidProviderToken")])
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        status, reason = apns.deliver(JOB)
        broken, said = apns.ready(), apns.problem()
        write_config({**GOOD, "topic": TOPIC + ".x"})  # the owner mends the block: it is read again, and Apple gets a fresh try
        apns.ready()
        write_config(GOOD)
        mended = apns.ready()
    check("403 twice: not ready, with the reason in words for Settings", status == 403 and len(Apple.seen) == 2 and not broken and said == apns.WORDS["InvalidProviderToken"], (status, len(Apple.seen), said))
    check("…a changed config gets a fresh try", mended)

    # the sender thread: 429 waits and tries once more; 5xx tries after 2, 10, 60 s, then drops; a removed device gets nothing
    apns.BUSY_WAIT, apns.RETRY = 0.4, (0.2, 0.3, 0.4)
    reset([(429, "TooManyRequests"), (429, "TooManyRequests")])
    apns.enqueue(dict(JOB))
    time.sleep(1.5)
    check("429: the sender waits (BUSY_WAIT) and tries once more, then gives up", len(Apple.seen) == 2 and apns.pending() == 0, len(Apple.seen))
    reset([(503, "ServiceUnavailable")] * 5)
    apns.enqueue(dict(JOB))
    time.sleep(2.0)
    check("503: tried again after each RETRY wait (4 tries), then dropped", len(Apple.seen) == 4 and apns.pending() == 0, len(Apple.seen))
    reset([(500, "InternalServerError"), (200, "")])
    apns.enqueue(dict(JOB))
    time.sleep(0.8)
    check("500 then 200: sent on the second try", len(Apple.seen) == 2, len(Apple.seen))
    reset()
    apns.enqueue({**JOB, "check": lambda did: False})
    time.sleep(0.5)
    check("a job whose device check says no (removed, unregistered): nothing goes to Apple", Apple.seen == [], Apple.seen)

    # the record
    rows = [json.loads(l) for l in apns.SENT.read_text().splitlines()]
    raw = apns.SENT.read_text()
    check(f"sent.jsonl: one row per answer ({len(rows)}), with status, reason and the token's first 8 characters",
          rows and all(set(r) == {"at", "device", "kind", "sid", "collapse", "status", "reason", "token"} and len(r["token"]) <= 8 for r in rows), rows[:2])
    check("…never a title, a body, a JWT or the key path", "needs you" not in raw and jwt.split(".")[2] not in raw and str(key) not in raw and "eyJ" not in raw, raw[:300])
    check("…0600 in a 0700 folder", stat.S_IMODE(apns.SENT.stat().st_mode) == 0o600 and stat.S_IMODE(apns.DIR.stat().st_mode) == 0o700,
          (oct(apns.SENT.stat().st_mode), oct(apns.DIR.stat().st_mode)))
    apns.SENT_MOST = 50
    apns._appends = 0
    for _ in range(100):
        apns._note(JOB, 200, "")
    check("…trimmed past SENT_MOST lines", len(apns.SENT.read_text().splitlines()) == 50, len(apns.SENT.read_text().splitlines()))

    # dry run, and the stand-in only on a second instance
    reset()
    os.environ["HUB_PUSH_DRY"] = "1"
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        status, reason = apns.deliver(JOB)
    os.environ.pop("HUB_PUSH_DRY")
    dry = [json.loads(l) for l in apns.DRY_LOG.read_text().splitlines()]
    check("HUB_PUSH_DRY=1: the whole path, written to dry.jsonl, nothing sent", status == 200 and not Apple.seen and dry and dry[-1]["payload"] == JOB["payload"] and dry[-1]["topic"] == TOPIC, (status, len(Apple.seen)))
    hub_base.SECOND = False
    check("HUB_APNS_URL is ignored on the installed hub (not a second instance)", apns.stand_in() == "")
    hub_base.SECOND = True
    check("…and honoured on a second instance", apns.stand_in() == f"http://127.0.0.1:{PORT}")
    check("the server log holds no JWT, token or key path", jwt.split(".")[2] not in log.getvalue() and TOKEN not in log.getvalue() and str(key) not in log.getvalue(), log.getvalue()[-300:])
finally:
    server.shutdown()
    shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
