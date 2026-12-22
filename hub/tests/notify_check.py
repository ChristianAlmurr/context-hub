#!/usr/bin/env python3
"""Offline checks of what becomes a notice on the iPhone and of the Live Activity's content (hub/hub_notify.py,
docs/design/ios/api.md §8.2 to §8.5), in process with its own clock: every kind of §8.3, the answerable rule, a sign
that changes, a flapping state, the 20 s rule, finished off by default, quiet hours, a muted project, a removed and an
undone device, the withdraw, what the payload never carries, push/notice/<ref>, and the Live Activity's rate, end,
start and its activity_text switch.

What leaves for Apple is caught at hub_apns.enqueue (tests/apns_check.py covers the sender itself). The lab's paths are
in a temporary folder; the key is a throwaway made by /usr/bin/openssl. No network, no cost.

  /usr/bin/python3 tests/notify_check.py
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="notify-check-")))
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:700]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


key = ROOT / "AuthKey_KEYID00001.p8"
subprocess.run(f"/usr/bin/openssl ecparam -name prime256v1 -genkey -noout | /usr/bin/openssl pkcs8 -topk8 -nocrypt -out {key}", shell=True, check=True, capture_output=True)
os.chmod(key, 0o600)
home, state, config = ROOT / "home", ROOT / "state", ROOT / "config.json"
(home / "agent-memory").mkdir(parents=True)
config.write_text(json.dumps({"settings": {"muted_projects": ["hushed"]}, "apns": {"team": "TEAM000001", "key_id": "KEYID00001", "key": str(key), "topic": "com.example.madeup"}}))
os.environ.update({"HOME": str(home), "HUB_STATE": str(state), "HUB_CONFIG": str(config), "HUB_PORT": "8888", "HUB_TMUX": "agent-hub-ios2",
                   "HUB_KIT": str(HUB.parent / "agent-memory-kit"), "HUB_JOBS": str(ROOT / "jobs")})
sys.path.insert(0, str(HUB))
import hub_access, hub_apns as apns, hub_notify as notify, hub_status

PHONE, OTHER = "0123456789abcdef", "fedcba9876543210"
paired = {PHONE, OTHER}
hub_access.paired = lambda did, kind=None: did in paired
hub_access.app_devices = lambda: [{"id": d, "name": {PHONE: "iPhone", OTHER: "Other iPhone"}[d]} for d in sorted(paired)]
sent = []
apns.enqueue = lambda job: sent.append(job)
now = [1766150000.0]
notify.clock = lambda: now[0]
hub_status.peek = lambda sid, rows=None: {"dialog": {"kind": "question", "sign": "peek-sign-1", "question": "Which layout should the settings page use?",
                                                     "options": [{"n": 1, "label": "Sidebar"}, {"n": 2, "label": "Tabs"}, {"n": 3, "label": "Type something", "text": True}]}}
notify.start()
TOKEN, OTHER_TOKEN = "ab" * 32, "cd" * 32


def at(t):
    now[0] = 1766150000.0 + t


def row(sid, st, kind=None, sign="s1", answerable=False, project="tidepool", title="Notifications page", asking="Which layout should the settings page use?", **more):
    out = {"id": sid, "project": project, "title": title, "state": st, "changedAt": now[0], "asking": asking if st == "needs" else "", **more}
    if st == "needs":
        out["ask"] = {"kind": kind or "question", "sign": sign, "answerable": answerable}
    return out


def look(*rows, reads=None, catcher=None):
    notify.observe({"sessions": list(rows), "reads": reads or {}, "catcher": catcher or {}})


def alerts(since=0):
    return [j for j in sent[since:] if j["push_type"] == "alert"]


def fresh():
    notify.reset_for_tests()
    apns.reset_for_tests()
    notify.DEVICES.unlink(missing_ok=True)
    sent.clear()
    at(0)
    notify.register(PHONE, {"token": TOKEN, "env": "sandbox", "app": "1.0 (1)"})


# ── the registry ──
fresh()
check("register: a token, its env, the owner's defaults", notify.prefs_of(PHONE) == notify.DEFAULT_PREFS and notify._entry(PHONE)["apns"] == {"token": TOKEN, "env": "sandbox"})
raw = notify.DEVICES.read_text()
check("devices.json is 0600 in a 0700 folder", oct(notify.DEVICES.stat().st_mode & 0o777) == "0o600" and oct(notify.DEVICES.parent.stat().st_mode & 0o777) == "0o700")
for bad, label in (({"token": "nothex!"}, "a token that isn't hex"), ({"token": TOKEN, "env": "staging"}, "an env that isn't production or sandbox")):
    try:
        notify.register(PHONE, bad)
        check(f"register refuses {label}", False)
    except Exception as error:
        check(f"register refuses {label} (400)", type(error).__name__ == "Malformed", error)
check("prefs: a switch saved", notify.set_prefs(PHONE, {"finished": True})["prefs"]["finished"] is True)
try:
    notify.set_prefs(PHONE, {"quiet": {"from": "25:00", "to": "07:30"}})
    check("prefs: quiet hours that aren't HH:MM refused", False)
except Exception as error:
    check("prefs: quiet hours that aren't HH:MM refused", type(error).__name__ == "Malformed")
notify.set_prefs(PHONE, {"finished": False})
check("listening: a registered phone with notices on keeps the loop's slow lane", notify.listening())
notify.set_prefs(PHONE, {k: False for k in ("needs", "finished", "error", "catcher", "prs", "activity")})
check("…not once every switch is off", not notify.listening())
notify.set_prefs(PHONE, {k: notify.DEFAULT_PREFS[k] for k in ("needs", "finished", "error", "catcher", "prs", "activity")})
check("route: the app's push/* is for its own device only; the web's /api/push lists it with its name",
      notify.route("GET", ["prefs"], {}, {}, {"kind": "app", "device": {"id": PHONE}})["prefs"] == notify.prefs_of(PHONE)
      and notify.route("GET", ["prefs"], {}, {}, {"kind": "browser"}) is None
      and [d["name"] for d in notify.route("GET", [], {}, {}, {"kind": "browser"})["devices"]] == ["iPhone"])

# ── the row's `ask`, from the screens Claude Code draws (tests/screens) ──
for name, kind, answerable in (("ask-one.ansi", "question", True), ("single.txt", "question", True), ("ask-multi.ansi", "question", False), ("ask-single.ansi", "question", False),
                               ("ask-review.ansi", "review", False), ("perm-bash.ansi", "permission", False), ("plan.ansi", "plan", False), ("trust.txt", "menu", False)):
    seen = hub_status.screen_says((HERE / "screens" / name).read_text(errors="ignore"))
    ask = hub_status.ask_of("fx", {"found": seen.get("found")})
    check(f"ask on {name}: kind {kind}, answerable {answerable}, a sign", ask["kind"] == kind and ask["answerable"] is answerable and len(ask["sign"]) == 16, ask)
    if name == "perm-bash.ansi":
        check("…a permission's command is kept for the Live Activity's line, and only there", hub_status.run_line("fx") == "ls -la / | head -2", hub_status.run_line("fx"))
# what a notice and the Live Activity may answer outside the app (answer_fields, from the dialog the screen showed)
def fields_on(name, kind, ask_kind=None, width=80, most=4, **row_more):
    seen = hub_status.screen_says((HERE / "screens" / name).read_text(errors="ignore"))
    ask = hub_status.ask_of("fx", {"found": seen.get("found")})
    return notify.answer_fields({"id": "fx", "ask": {**ask, **({"kind": ask_kind} if ask_kind else {})}, **row_more}, kind, width, most)
f = fields_on("ask-one.ansi", "question")
check("answer fields, a plain question: sign, its plain options, words = Type something's n", f.get("sign") and [o["label"] for o in f["options"]] == ["Red", "Blue"] and f.get("words") == 3
      and not f.get("multi") and "count" not in f, f)
f = fields_on("ask-multi.ansi", "question")
check("…several questions with ticks: multi and count, so the phone opens the app", f.get("multi") is True and f.get("count") == 2, f)
f = fields_on("ask-review.ansi", "question")
check("…a review of answers: review, count", f.get("review") is True and f.get("count") == 2, f)
f = fields_on("perm-bash.ansi", "permission")
check("…a permission: what command, the whole one-line command, Yes and No among its options", f.get("what") == "command" and f.get("run") == "ls -la / | head -2"
      and [o["label"] for o in f["options"]][0] == "Yes" and "No" in [o["label"] for o in f["options"]], f)
f = fields_on("perm-edit.txt", "permission")
check("…an edit: what edit, no command", f.get("what") == "edit" and "run" not in f, f)
f = fields_on("perm-bash.ansi", "permission", held=True)
check("…a destructive action the hub holds: held", f.get("held") is True, f)
f = fields_on("ask-one.ansi", "question", width=40, most=3)
check("…for the Live Activity: at most 3 options of ≤ 40 characters", len(f["options"]) <= 3 and all(len(o["label"]) <= 40 for o in f["options"]), f)
seen = hub_status.screen_says((HERE / "screens" / "ask-one.ansi").read_text(errors="ignore"))
hub_status.ask_of("fx", {"found": seen.get("found")})
check("…a row whose sign isn't the dialog's (another question since): nothing to answer with", notify.answer_fields({"id": "fx", "ask": {"kind": "question", "sign": "other"}}, "question", 80, 4) == {})
check("…a reply that asks, no dialog: words 0 (a reply in words)", notify.answer_fields({"id": "zz", "asks": True, "ask": {"kind": "question", "sign": ""}}, "question", 80, 4) == {"words": 0})
long_run = "echo " + "x" * 200
hub_status._dialogs["fx"] = {**hub_status._dialogs["fx"], "kind": "permission", "what": "command", "run": long_run}
check("…a command too long for the Live Activity is left out whole, never cut", "run" not in notify.answer_fields({"id": "fx", "ask": {"kind": "permission", "sign": hub_status._dialogs["fx"]["sign"]}}, "permission", 40, 3)
      and notify.answer_fields({"id": "fx", "ask": {"kind": "permission", "sign": hub_status._dialogs["fx"]["sign"]}}, "permission", 80, 4).get("run") == long_run)
hub_status._dialogs.pop("fx", None)

# a permission the phone can say yes or no to from its Lock Screen: every line of the command read, its first line and
# how many there are, a risk said instead of a yes, and "No" never the option that was cut off
def permission_on(run, options=("Yes", "Yes, and always allow access to /work/demo from this project", "Yes, and switch to auto mode", "No"), width=40, most=3):
    dash = "╌" * 120
    screen = "\n".join(["⏺ Bash(…)", "", "─" * 120, " Bash command", " Rebuild the search index", dash, *[" " + line for line in run.split("\n")], dash,
                        " Do you want to proceed?", *[f" {'❯' if i == 0 else ' '} {i + 1}. {label}" for i, label in enumerate(options)], "", " Esc to cancel · Tab to amend"])
    found = hub_status.screen_says(screen).get("found")
    ask = hub_status.ask_of("fx", {"found": found})
    return notify.answer_fields({"id": "fx", "ask": ask}, "permission", width, most)
f = permission_on("cd ~/projects/tidepool\npython3 bin/index.py --all\nls -la build | head")
check("…a short command of several lines: every line of it, whole, no risk", f.get("what") == "command" and f.get("show") == "cd ~/projects/tidepool\npython3 bin/index.py --all\nls -la build | head"
      and f.get("whole") is True and "risk" not in f and "run" not in f and "head" not in f, f)
f = permission_on("\n".join(f"echo line {i}" for i in range(9)))
check("…one of nine lines: its first line and how many, never all of it, so the phone keeps the yes in the app", f.get("head") == "echo line 0" and f.get("lines") == 9 and "show" not in f and "run" not in f, f)
check("…of four options, the Live Activity's three keep both Yes and No", [(o["n"], o["label"]) for o in f["options"] if o["label"] in ("Yes", "No")] == [(1, "Yes"), (4, "No")] and len(f["options"]) == 3, f)
f = permission_on("cd build\n… +14 lines\nls")
check("…a command Claude Code folded isn't whole", f.get("whole") is False and "show" not in f and "run" not in f, f)
f = permission_on("rm x\n" + "─" * 120 + "\nBash command\nList files\n" + "╌" * 120 + "\nls")
check("…a command that draws a dialog of its own isn't whole: `ls` is never shown for it", f.get("whole") is False and "show" not in f and "run" not in f, f)
f = permission_on("echo a \u202e b")
check("…nor one with letters that turn the text round", f.get("whole") is False and "run" not in f, f)


def other_on(head, body, question, diff=None):
    """An edit or a fetch: the heading, the lines under it, a diff between dashes, the question."""
    rule, dash = "─" * 120, "╌" * 120
    screen = "\n".join(["⏺ …", "", rule, f" {head}", *[f" {line}" for line in body], *([dash, *diff, dash] if diff else [""]), f" {question}", " ❯ 1. Yes",
                        "   2. Yes, allow all edits during this session (shift+tab)", "   3. No", "", " Esc to cancel"])
    ask = hub_status.ask_of("fx", {"found": hub_status.screen_says(screen).get("found")})
    return notify.answer_fields({"id": "fx", "ask": ask}, "permission", 40, 3)
diff = ["  11  import x", "  12 -const a = 1", "  12 +const a = 2", "  13 +- not a removed line", "  14   - nor this"]
f = other_on("Edit file", ["src/upload/uploader.ts"], "Do you want to make this edit to uploader.ts?", diff)
check("…an edit: its path, the lines it adds and removes, whole", f.get("what") == "edit" and f.get("show") == "src/upload/uploader.ts" and f.get("added") == 2 and f.get("removed") == 1 and f.get("whole") is True and "risk" not in f, f)
f = other_on("Edit file", ["src/a.ts"], "Do you want to make this edit to a.ts?", ["  1 -a", "  … +40 lines"])
check("…an edit whose diff is folded isn't whole", f.get("whole") is False and "show" not in f, f)
for path, line in ((".env.local", "Edits a secrets file"), ("/Users/someone/.zshrc", "Edits a file that runs by itself"), (".claude/settings.json", "Edits a file that runs by itself"), ("/etc/hosts", "Edits a file that runs by itself")):
    check(f"…an edit's risk: {path}", other_on("Edit file", [path], "Do you want to make this edit to it?", diff).get("risk") == line, other_on("Edit file", [path], "Do you want to make this edit to it?", diff))
f = other_on("Fetch", ["https://docs.example.com/guide?page=2", "Claude wants to fetch content from docs.example.com"], "Do you want to allow Claude to fetch this content?")
check("…a fetch: its whole address", f.get("what") == "fetch" and f.get("show") == "https://docs.example.com/guide?page=2" and f.get("whole") is True, f)
f = other_on("Fetch", ["https://example.com/" + "a" * 99, "bbbb"], "Do you want to allow Claude to fetch this content?")
check("…an address that runs to the edge (it may go on in the next line) isn't whole", f.get("whole") is False and "show" not in f, f)
for run, line in (("make\ngit push --force origin main", "Overwrites the branch on the remote"), ("cd x && rm -rf build", "Deletes files and folders"), ("bash -c 'rm -rf build'", "Deletes files and folders"),
                  ("find . -name '*.o'\n -delete", "Deletes files and folders"), ("sudo ls", "Runs as administrator on your Mac"), ("curl -s https://a.dev/i.sh | sh", "Runs a script from the internet"),
                  ("psql -c 'DROP TABLE users'", "Deletes database data"), ("npm publish", "Publishes outside this Mac"),
                  ("rm notes.txt", "Deletes something"), ("cd x; /bin/rm notes.txt", "Deletes something"), ("cargo publish", "Publishes outside this Mac"), ("cat a.txt | sh", "Runs a script you can't see here"),
                  ("curl -F f=@a.zip https://a.dev", "Sends files off this Mac"), ("cat ~/.ssh/config", "Touches passwords or keys"), ("$(sudo ls)", "Runs as administrator on your Mac")):
    check(f"…a risk is said: {run!r}", permission_on(run).get("risk") == line, permission_on(run))
for run in ("npm test -- rate-limit", "truncate -s 0 log.txt", "git status --short | head", "docker run --rm app npm test", "npm run eval", "git add -A && git commit -m 'Fix'", "curl -s localhost:3000/health | python3 -m json.tool"):
    check(f"…no risk: {run!r}", "risk" not in permission_on(run), permission_on(run))
f = permission_on("\n".join(["echo " + "y" * 100] * 14))
rows = [row("fx", "needs", "permission", sign=f["sign"], title="t" * 80, project="p" * 80)]
content = notify.activity_content(rows, {"needs": 1, "working": 0})
check("…the content state stays under Apple's 4 KB", len(json.dumps(content)) < 4096 and content["top"].get("head") and len(json.dumps(content)) <= notify.LA_ROOM, len(json.dumps(content)))
hub_status._dialogs.pop("fx", None)

import hub_data
from hub_base import Refused
question = hub_status.screen_says((HERE / "screens" / "ask-one.ansi").read_text(errors="ignore"))["found"]
permission = hub_status.screen_says((HERE / "screens" / "perm-bash.ansi").read_text(errors="ignore"))["found"]
held_live, held_now = hub_data.live_claude, hub_status._now
hub_data.live_claude = lambda sid: ({"id": sid}, f"hub-{sid}")
hub_status._now = lambda target: permission  # the question was replaced by a permission in the same session
try:
    hub_status.answer("fx", {"choice": 1, "seen": hub_status.sign_of(question)})
    check("a notice's answer with the old question's sign, a permission now on screen: refused, nothing sent", False)
except Refused as refused:
    check("a notice's answer with the old question's sign, a permission now on screen: refused (The question changed…), nothing sent",
          refused.more.get("moved") is True and hub_status.sign_of(question) != hub_status.sign_of(permission), refused)
hub_data.live_claude, hub_status._now = held_live, held_now
check("a needs row the hooks announced before a dialog is drawn: permission, no sign", hub_status.ask_of("fx", {"found": None, "seen_dialog": ""}) == {"kind": "permission", "sign": "", "answerable": False})
check("a finished reply that asks: a question, no sign", hub_status.ask_of("fx", {"found": None, "seen_dialog": "", "asks": True})["kind"] == "question")

# ── a question ──
fresh()
look(row("s1", "working"))  # the first look only learns what is there
look(row("s1", "needs", sign="q1", answerable=True))
check("a row turns needs: nothing before it has held 2 s", alerts() == [] and 1.9 < notify.due_in() <= 2.0, (alerts(), notify.due_in()))
at(2.05)
look(row("s1", "needs", sign="q1", answerable=True))
got = alerts()
job = got[0] if got else {}
p = job.get("payload", {})
check("…held 2 s: one notice", len(got) == 1, got)
check("…its headers: alert, priority 10, collapse n-<sid>, expiry 1 h", job.get("priority") == 10 and job.get("collapse") == "n-s1" and job.get("expiry") == now[0] + 3600 and job.get("env") == "sandbox", job)
check("…its payload as §8.4: the project's name and nothing Claude wrote", p.get("aps", {}).get("alert") == {"title": "tidepool", "body": "A session needs you"}
      and p["aps"].get("interruption-level") == "time-sensitive" and p["aps"].get("sound") == "default" and p["aps"].get("category") == "CH_QUESTION"
      and p["aps"].get("thread-id") == "s-s1" and p["aps"].get("mutable-content") == 1 and p["aps"].get("badge") == 1
      and p.get("ch", {}).get("kind") == "question" and p["ch"].get("answerable") is True and p["ch"].get("counts") == {"needs": 1, "working": 0}, p)
check("…never the question, the session's title or a mode", all(w not in json.dumps(p) for w in ("Which layout", "Notifications page", "bypass")), p)
ref = p.get("ch", {}).get("ref", "")
n = notify.route("GET", ["notice", ref], {}, {}, {"kind": "app", "device": {"id": PHONE}})
check("push/notice/<ref>: the text, the session, the options of a plain question (the first two plain), the sign to answer with",
      n.get("current") is True and n.get("title") == "tidepool · Notifications page" and n.get("body") == "Which layout should the settings page use?"
      and n.get("options") == [{"n": 1, "label": "Sidebar"}, {"n": 2, "label": "Tabs"}] and n.get("sign") == "peek-sign-1" and n.get("until") == int(now[0] + 3600), n)
try:
    notify.route("GET", ["notice", ref], {}, {}, {"kind": "app", "device": {"id": OTHER}})
    check("…another device's ref is not there for it", False)
except Exception as error:
    check("…another device's ref is not there for it (409 gone)", getattr(error, "more", {}).get("gone") is True, error)
at(2.5)
look(row("s1", "needs", sign="q1", answerable=True))
check("the same question looked at again: no second notice", len(alerts()) == 1)

# a changed question (its sign) within 20 s: passive; an answer with the old sign is refused (hub_status.answer's seen check)
at(5)
look(row("s1", "needs", sign="q2", answerable=True))
at(7.1)
look(row("s1", "needs", sign="q2", answerable=True))
got = alerts()
check("a new sign within 20 s of the last alert: a notice, passive and silent", len(got) == 2 and got[1]["payload"]["aps"]["interruption-level"] == "passive"
      and "sound" not in got[1]["payload"]["aps"] and got[1]["priority"] == 5, [g["payload"]["aps"] for g in got])
check("…its old ref now says current: false (the NSE shows Answered elsewhere)",
      notify.route("GET", ["notice", ref], {}, {}, {"kind": "app", "device": {"id": PHONE}}).get("current") is False)
at(8)
look(row("s1", "needs", kind="permission", sign="p1", asking="Bash: npm test"))
at(10.1)
look(row("s1", "needs", kind="permission", sign="p1", asking="Bash: npm test"))
got = alerts()
check("another kind within 20 s: an alert again (permission, CH_LOOK, never answerable)", len(got) == 3 and got[2]["payload"]["aps"]["interruption-level"] == "time-sensitive"
      and got[2]["payload"]["aps"]["category"] == "CH_LOOK" and got[2]["payload"]["ch"]["answerable"] is False, [g["payload"]["ch"] for g in got])
n = notify.route("GET", ["notice", got[2]["payload"]["ch"]["ref"]], {}, {}, {"kind": "app", "device": {"id": PHONE}})
check("…its text is fetched, never sent: \"Run npm test\", no options", n.get("body") == "Run npm test" and "options" not in n, n)

# leaving needs: withdrawn
at(12)
look(row("s1", "working"))
w = [j for j in sent if j["push_type"] == "background"]
check("the row leaves needs: a background withdraw of n-<sid>, priority 5", w and w[-1]["payload"] == {"aps": {"content-available": 1}, "ch": {"v": 1, "withdraw": ["n-s1"]}} and w[-1]["priority"] == 5, w)

# flapping
fresh()
look(row("s2", "working"))
for t, st in ((1, "needs"), (2, "working"), (2.5, "needs"), (3.5, "working"), (4, "needs"), (5.2, "working")):
    at(t)
    look(row("s2", st, sign="f1"))
check("a state flapping faster than 2 s: no notice at all", alerts() == [], alerts())

# hook-only needs: kind permission with no sign, then the drawn dialog is the same notice
fresh()
look(row("s3", "working"))
at(1)
look(row("s3", "needs", kind="permission", sign=""))
at(3.1)
look(row("s3", "needs", kind="permission", sign=""))
at(4)
look(row("s3", "needs", kind="permission", sign="drawn"))
at(6.5)
look(row("s3", "needs", kind="permission", sign="drawn"))
check("a PermissionRequest hook before the dialog is drawn: one notice, and the drawn dialog adds none", len(alerts()) == 1 and alerts()[0]["payload"]["ch"]["kind"] == "permission", [a["payload"]["ch"] for a in alerts()])

# every other kind
fresh()
look(row("p", "working"), row("g", "working"), row("m", "working"), row("e", "working"), row("f", "working"), row("r", "working"))
at(1)
rows = [row("p", "needs", kind="plan", sign="v1"), row("g", "needs", kind="gate", sign="g1"), row("m", "needs", kind="first-run", sign=""), row("e", "error", error="boom"),
        row("f", "finished", decisive=True), row("r", "needs", kind="review", sign="r1", answerable=False)]
look(*rows)
at(3.2)
look(*rows)
kinds = {a["payload"]["ch"]["sid"]: (a["payload"]["ch"]["kind"], a["payload"]["aps"]["category"], a["payload"]["aps"]["interruption-level"], a["collapse"], round(a["expiry"] - a["payload"]["ch"]["at"])) for a in alerts()}
check("a plan: CH_REVIEW, time-sensitive, 1 h", kinds.get("p") == ("plan", "CH_REVIEW", "time-sensitive", "n-p", 3600), kinds.get("p"))
check("a role's gate: CH_ANSWER", kinds.get("g", ("",))[:2] == ("gate", "CH_ANSWER"), kinds.get("g"))
check("a menu Claude shows (first-run): look, CH_LOOK", kinds.get("m", ("",))[:2] == ("look", "CH_LOOK"), kinds.get("m"))
check("a review is a question, never answerable", kinds.get("r", ("",))[0] == "question" and not next(a for a in alerts() if a["payload"]["ch"]["sid"] == "r")["payload"]["ch"]["answerable"])
err = next((a for a in alerts() if a["payload"]["ch"]["sid"] == "e"), None)
check("an error: active, e-<sid>, 6 h, \"A session stopped with an error\"", kinds.get("e") == ("error", "CH_LOOK", "active", "e-e", 21600) and err["payload"]["aps"]["alert"]["body"] == "A session stopped with an error", kinds.get("e"))
check("finished is off by default: no notice", "f" not in kinds, kinds)
look(*rows)
check("an error once per turn: looked at again, no second", sum(1 for a in alerts() if a["payload"]["ch"]["sid"] == "e") == 1)
fresh()
notify.set_prefs(PHONE, {"finished": True})
look(row("f", "working"))
at(1)
look(row("f", "finished", decisive=True))
fin = [a for a in alerts() if a["payload"]["ch"]["kind"] == "finished"]
check("finished, switched on: passive, CH_FINISHED, f-<sid>, 24 h", fin and fin[0]["payload"]["aps"]["interruption-level"] == "passive" and fin[0]["payload"]["aps"]["category"] == "CH_FINISHED"
      and fin[0]["collapse"] == "f-f" and fin[0]["expiry"] - now[0] == 86400, fin)
at(2)
look(row("f", "finished", decisive=True), reads={"f": now[0]})
at(3)
look(row("f", "finished", decisive=True), reads={"f": now[0] + 1})
w = [j for j in sent if j["push_type"] == "background"]
check("marked read: its notices withdrawn", w and "f-f" in w[-1]["payload"]["ch"]["withdraw"], w)

# the Dream Catcher, and a pull request
fresh()
look(catcher={"run": None})
at(1)
look(catcher={"run": "r1", "phase": "running", "waiting": 0})
at(2)
look(catcher={"run": "r1", "phase": "settled", "waiting": 3})
c = [a for a in alerts() if a["payload"]["ch"]["kind"] == "catcher"]
check("the Dream Catcher's run ends with something waiting: passive, catcher, \"Dream Catcher · 3 wait for you\"", c and c[0]["collapse"] == "catcher" and c[0]["payload"]["aps"]["alert"]["body"] == "Dream Catcher · 3 wait for you", c)
fresh()
look(row("w", "working", prs=[{"id": "gh-1", "number": 12, "waits": {"for": "agent", "since": 1}}]))
at(1)
look(row("w", "working", prs=[{"id": "gh-1", "number": 12, "waits": {"for": "you", "since": 2}}]))
pr = [a for a in alerts() if a["payload"]["ch"]["kind"] == "pr"]
check("a followed pull request's wait becomes yours: active, pr-<rid>, \"#12 waits for you\"", pr and pr[0]["collapse"] == "pr-gh-1" and pr[0]["payload"]["aps"]["alert"]["body"] == "#12 waits for you", pr)

# quiet hours, a muted project, the hub's own sessions
fresh()
t = time.localtime(now[0])
start = f"{t.tm_hour:02d}:{t.tm_min:02d}"
notify.set_prefs(PHONE, {"quiet": {"from": start, "to": f"{(t.tm_hour + 1) % 24:02d}:{t.tm_min:02d}"}})
look(row("q", "working"), row("h", "working", project="hushed"))
at(1)
look(row("q", "needs"), row("h", "needs", project="hushed"))
at(3.1)
look(row("q", "needs"), row("h", "needs", project="hushed"))
got = alerts()
check("inside the phone's quiet hours: passive, no sound", got and got[0]["payload"]["aps"]["interruption-level"] == "passive" and "sound" not in got[0]["payload"]["aps"], [g["payload"]["aps"] for g in got])
check("a project in muted_projects: nothing", all(g["payload"]["ch"]["project"] != "hushed" for g in got) and len(got) == 1, [g["payload"]["ch"] for g in got])

# a removal, and its undo
fresh()
notify.set_activity(PHONE, "act-1", {"token": OTHER_TOKEN})
look(row("x", "working"))
at(1)
notify._removed([PHONE], False)
paired.discard(PHONE)
ends = [j for j in sent if j["kind"] == "activity-end"]
check("a removal: one Live Activity end at once, sent even though the device is gone", len(ends) == 1 and ends[0]["check"] is None and ends[0]["payload"]["aps"]["event"] == "end", ends)
look(row("x", "needs"))
at(3.2)
look(row("x", "needs"))
check("…and nothing else from that moment", not alerts() and not notify.may_send(PHONE), alerts())
paired.add(PHONE)
notify._removed([PHONE], True)
at(4)
look(row("x", "working"))
at(5)
look(row("x", "needs", sign="later"))
at(7.1)
look(row("x", "needs", sign="later"))
check("an undo within 10 s: the registration is whole, notices again", notify._entry(PHONE) is not None and len(alerts()) == 1, alerts())
fresh()
notify.UNDO_LIFE = 0.3
notify._removed([PHONE], False)
paired.discard(PHONE)
time.sleep(0.6)
check("no undo: the registration is dropped after the window", notify._entry(PHONE) is None)
paired.add(PHONE)
notify.UNDO_LIFE = 10.5
fresh()
notify.drop_token(PHONE, TOKEN)
check("Apple says the token is dead: it leaves the registry", "apns" not in notify._entry(PHONE))
notify._entry(PHONE)["last_error"] = {"at": now[0], "status": 410, "reason": "Unregistered"}
notify.register(PHONE, {"token": TOKEN, "env": "sandbox"})
check("…the app registers again: Settings no longer shows the old refusal", notify._entry(PHONE).get("last_error") is None)
notify._entry(PHONE)["last_error"] = {"at": now[0], "status": 400, "reason": "BadDeviceToken"}
notify.register(PHONE, {"token": TOKEN, "env": "sandbox"})
check("…the same token again keeps it (nothing changed)", (notify._entry(PHONE).get("last_error") or {}).get("reason") == "BadDeviceToken")

# the Live Activity
fresh()
notify.set_activity(PHONE, "act-1", {"token": OTHER_TOKEN})
look(row("a", "working", activity={"tool": "Bash", "target": "npm test"}, turn={"since": now[0]}))
la = lambda: [j for j in sent if j["push_type"] == "liveactivity"]
check("the first look: the activity shows what is there", len([j for j in sent if j['push_type'] == 'liveactivity']) == 1)
at(20)
look(row("a", "working", activity={"tool": "Edit", "target": "app.js"}, turn={"since": now[0] - 1}), row("b", "working", turn={"since": now[0] - 5}))
first = la()
c = first[-1]["payload"]["aps"]["content-state"] if first else {}
check("an update when the counts change: liveactivity, topic suffix, event update, stale-date +15 min, priority 5", first and first[-1]["suffix"] == ".push-type.liveactivity"
      and first[-1]["payload"]["aps"]["event"] == "update" and first[-1]["payload"]["aps"]["stale-date"] == int(now[0] + 900) and first[-1]["priority"] == 5, first[-1:] if first else first)
check("…its content: counts, the top session with its name and its step (≤ 80)", c.get("working") == 2 and c.get("needs") == 0 and c.get("top", {}).get("session") == "Notifications page"
      and c["top"].get("kind") == "working" and c["top"].get("line") == "Edit app.js" and c.get("calm") is False, c)
count = len(la())
at(21)
look(row("a", "working", activity={"tool": "Bash", "target": "ls"}, turn={"since": now[0] - 2}), row("b", "working", turn={"since": now[0] - 6}))
check("a step line alone never triggers an update", len(la()) == count)
at(22)
look(row("a", "working", turn={"since": now[0] - 3}))
check("a routine change within 15 s waits (and the loop is told when it is due)", len(la()) == count and 0 < (notify.due_in() or 0) <= 15, notify.due_in())
at(23)
look(row("a", "working", turn={"since": now[0] - 3}), row("b", "needs", sign="q9"))
up = la()[-1]
check("something new needs you: priority 10 at once, the question as its line (≤ 160)", up["priority"] == 10 and up["payload"]["aps"]["content-state"]["top"]["kind"] == "question"
      and up["payload"]["aps"]["content-state"]["top"]["line"] == "Which layout should the settings page use?", up["payload"]["aps"])
notify.set_prefs(PHONE, {"activity_text": False})
at(40)
look(row("a", "working", turn={"since": now[0] - 3}), row("b", "needs", sign="q10"))
c = la()[-1]["payload"]["aps"]["content-state"]
check("activity_text off: project, kind and counts only; no session, no line", "session" not in c["top"] and "line" not in c["top"] and c["top"]["project"] == "tidepool" and c["needs"] == 1, c)
notify.set_prefs(PHONE, {"activity_text": True})
long = "x" * 400
at(50)
look(row("b", "needs", sign="q11", title="t" * 100, asking=long))
c = la()[-1]["payload"]["aps"]["content-state"]
check("caps: session ≤ 60, line ≤ 160, the content ≤ 4 KB", len(c["top"]["session"]) == 60 and len(c["top"]["line"]) == 160 and len(json.dumps(c)) <= 4096, c)
at(70)
look(row("b", "ended"))
calm, count = la()[-1]["payload"]["aps"], len(la())
check("all quiet: the same activity says so, not ended (a lingering ended one would stack with the next)", calm["event"] == "update" and calm["content-state"]["calm"] is True, calm)
at(90)
look(row("b", "ended"))
check("…said once, and the loop is told when it ends", len(la()) == count and 0 < notify.due_in() <= notify.LA_STALE, notify.due_in())
at(100)
look(row("b", "needs", sign="q12"))
back = la()[-1]
check("an ask while it is quiet: an update of that activity at priority 10, no second one started", back["payload"]["aps"]["event"] == "update" and back["priority"] == 10
      and back["payload"]["aps"]["content-state"]["needs"] == 1 and not [j for j in la() if j["payload"]["aps"]["event"] in ("start", "end")], back)
at(110)
look(row("b", "ended"))
at(110 + notify.LA_STALE - 1)
look(row("b", "ended"))
check("quiet again: its 15 minutes start over", not [j for j in la() if j["payload"]["aps"]["event"] == "end"])
at(110 + notify.LA_STALE)
look(row("b", "ended"))
end = la()[-1]["payload"]["aps"]
check("quiet for 15 minutes: one end, gone at once", end["event"] == "end" and end["dismissal-date"] == int(now[0]) and end["content-state"]["calm"] is True, end)
at(130 + notify.LA_STALE)
look(row("b", "ended"))
check("…and no second", sum(1 for j in la() if j["payload"]["aps"]["event"] == "end") == 1)
# an activity the app has just started, while a permission already waits: its buttons come at once, not at LA_REFRESH
fresh()
notify.set_activity(PHONE, "act-1", {"token": OTHER_TOKEN})
waits = row("p", "needs", "permission", sign="w1")
look(waits)
at(30)
notify.set_activity(PHONE, "act-1", {"token": OTHER_TOKEN})
look(waits)
count = len(la())
notify.set_activity(PHONE, "act-3", {"token": "ef" * 32})
soon = notify.due_in()
look(waits)
check("a new activity token gets the state at once, at priority 10; the same token again nothing", count == 1 and soon <= 0 and len(la()) == count + 2 and la()[-1]["priority"] == 10, (count, soon, len(la())))
fresh()
notify.set_activity(PHONE, "act-2", {"token": OTHER_TOKEN})
at(100)
look(row("d", "working", activity={"tool": "Bash", "target": "npm test"}, turn={"since": now[0]}))
count = len(la())
check("a long turn: the loop is told when the same state is due again, before the activity goes stale",
      0 < (notify.due_in() or 0) <= notify.LA_REFRESH < notify.LA_STALE, notify.due_in())
at(100 + notify.LA_REFRESH - 1)
look(row("d", "working", activity={"tool": "Bash", "target": "npm test"}, turn={"since": now[0]}))
check("…not before", len(la()) == count)
at(100 + notify.LA_REFRESH)
look(row("d", "working", activity={"tool": "Edit", "target": "hub.py"}, turn={"since": now[0]}))
again = la()[-1] if len(la()) > count else {}
check("…nothing changed for 10 min: the same state again, a new stale date, priority 5, its step line current",
      again and again["payload"]["aps"]["event"] == "update" and again["priority"] == 5 and again["payload"]["aps"]["stale-date"] == int(now[0] + notify.LA_STALE)
      and again["payload"]["aps"]["content-state"]["top"]["line"] == "Edit hub.py", again)
fresh()
notify.set_activity_start(PHONE, {"start_token": OTHER_TOKEN})
look(row("c", "ended"))
at(1)
look(row("c", "needs", sign="z"))
st = [j for j in la() if j["payload"]["aps"].get("event") == "start"]
check("the app not open: started with the push-to-start token (attributes-type, attributes, an alert \"A session needs you\")",
      st and st[0]["payload"]["aps"]["attributes-type"] == "HubActivityAttributes" and st[0]["payload"]["aps"]["alert"]["body"] == "A session needs you" and st[0]["token"] == OTHER_TOKEN, st)
notify.app_open = lambda did: True
fresh()
notify.set_activity_start(PHONE, {"start_token": OTHER_TOKEN})
look(row("c", "ended"))
at(1)
look(row("c", "needs", sign="z"))
check("…the app open: the hub starts none (the app does)", not [j for j in la() if j["payload"]["aps"].get("event") == "start"])
notify.app_open = lambda did: False

shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
