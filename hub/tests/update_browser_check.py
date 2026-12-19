#!/usr/bin/env python3
"""The update flow in a browser: the quiet "New version available" line at the sidebar's foot on every page (the foot
of the phone's menu, with a mark on its button), the banner on Home and Settings, and Settings › About › Updates with
Update now, through every state, with browser_kit's shared checks. Offline: the lab hub runs from a clone of this
release whose origin is a bare repository in the lab, a few made-up commits ahead.

    /usr/bin/python3 tests/update_browser_check.py [--lab <folder>] [--shots <folder>]   build the lab, run the suite
    /usr/bin/python3 tests/update_browser_check.py --seed <state> [--build] [--lab <folder>]   a gallery, left running; states:
        main (available on main), branch (available from another branch), detached, byhand, updating, failed, current
    /usr/bin/python3 tests/update_browser_check.py --clear [--lab <folder>]   stop the lab hub and take its state away

The lab: <lab>/src (this release, committed, then three made-up commits, the last touching hub/ui/app.css so that an
update asks for the reload), <lab>/origin.git (bare), <lab>/install (the clone the lab hub runs from), and the lab's
HOME with a stand-in `git` first on its PATH: real git, except that update.sh's step that moves the clone waits while
<lab>/git-hold exists, and fails when that file says "fail". Ports 8870 (hub), 8871 (preview), 9387 (Chrome), tmux
socket agent-hub-upd (--port, --cdp, --socket to run beside a gallery someone is looking at). Nothing outside the lab
is touched; no network.
"""
import http.client, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit

ARGV = sys.argv[1:]
def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default

RELEASE = HERE.parents[1]
DIR = Path(opt("--lab", "/private/tmp/claude-502/s/508013870554/scratchpad/upd/lab")).resolve()
SRC, ORIGIN, INSTALL, HOLD = DIR / "src", DIR / "origin.git", DIR / "install", DIR / "git-hold"
kit.HUBDIR, kit.KIT = INSTALL / "hub", INSTALL / "agent-memory-kit"  # the lab hub runs from the clone, not from here
LAB = kit.Lab(DIR, int(opt("--port", "8870")), int(opt("--cdp", "9387")), opt("--socket", "agent-hub-upd"))
SHOTS = Path(opt("--shots", str(DIR / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
NEW = [("docs/lab-notes.md", "Brief: say why a prompt runs long"), ("docs/lab-notes.md", "Sessions: keep their order after a restart"),
       ("hub/ui/app.css", "Sidebar: a hairline above Settings")]
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1
    return ok


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, W if body is not None else H)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


def git(where, *args, ok=True):
    env = {**LAB.env(), "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin", "GIT_AUTHOR_NAME": "lab", "GIT_AUTHOR_EMAIL": "lab@example.com",
           "GIT_COMMITTER_NAME": "lab", "GIT_COMMITTER_EMAIL": "lab@example.com"}
    done = subprocess.run(["git", "-C", str(where), *map(str, args)], env=env, capture_output=True, text=True)
    if ok and done.returncode:
        raise SystemExit(f"git {' '.join(map(str, args))} in {where}: {done.stderr.strip()}")
    return done.stdout.strip()


# ══ the lab ══

def commit_new(path, subject):
    target = SRC / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a") as f:
        f.write(f"\n/* {subject} */\n" if path.endswith(".css") else f"\n- {subject}\n")
    git(SRC, "add", "-A"); git(SRC, "commit", "-qm", subject)


def build():
    """The release as it is here, committed in <lab>/src, three made-up commits on top, pushed to <lab>/origin.git; the
    install a clone of it. Run from scratch each time, so the lab runs this folder's code."""
    if LAB.pid():
        LAB.stop()
    DIR.mkdir(parents=True, exist_ok=True)
    for old in (SRC, ORIGIN, INSTALL):
        shutil.rmtree(old, ignore_errors=True)
    shutil.copytree(RELEASE, SRC, ignore=shutil.ignore_patterns(".git", "__pycache__", "memory", ".DS_Store", "*.log"))
    git(SRC, "init", "-q", "-b", "main"); git(SRC, "add", "-A"); git(SRC, "commit", "-qm", "Context Hub as it is here")
    base = git(SRC, "rev-parse", "HEAD")
    for path, subject in NEW:
        commit_new(path, subject)
    git(DIR, "clone", "-q", "--bare", SRC, ORIGIN)
    git(SRC, "remote", "add", "origin", ORIGIN)
    git(DIR, "clone", "-q", ORIGIN, INSTALL)
    (DIR / "base").write_text(base)
    print(LAB.setup())  # the lab's HOME and made-up projects, once, with the install's kit
    cfg = json.loads(LAB.config.read_text()); cfg["updates"] = True; LAB.config.write_text(json.dumps(cfg))
    real = shutil.which("git", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin") or "/usr/bin/git"
    stand_in = LAB.home / ".local" / "bin" / "git"
    stand_in.write_text(f"""#!/bin/sh
# The lab's git: the real one, except that update.sh's step that moves the clone waits while {HOLD} exists, and fails
# when that file says fail. Nothing else is changed.
case " $* " in
  *" merge --ff-only "*|*" checkout -q -B "*)
    while [ -f {HOLD} ]; do
      if grep -q fail {HOLD} 2>/dev/null; then echo "error: the lab stopped this step" >&2; exit 1; fi
      sleep 0.1
    done ;;
esac
exec {real} "$@"
""")
    stand_in.chmod(0o755)
    return base


def base():
    return (DIR / "base").read_text().strip()


def tip():
    return git(ORIGIN, "rev-parse", "main")


def place(state):
    """Put the install where `state` wants it, with the hub stopped."""
    git(INSTALL, "fetch", "-q", "origin")
    git(INSTALL, "checkout", "-q", "-f", "--detach", base())
    git(INSTALL, "clean", "-fdq")
    for branch in git(INSTALL, "for-each-ref", "--format=%(refname:short)", "refs/heads").split():
        git(INSTALL, "branch", "-q", "-D", branch)
    if state == "branch":  # the owner's case: a branch of its own name, at an older commit of main, and no main
        git(INSTALL, "checkout", "-q", "-b", "sync", base())
    elif state == "detached":
        pass
    elif state == "current":
        git(INSTALL, "checkout", "-q", "-b", "main", tip()); git(INSTALL, "branch", "-q", "-u", "origin/main")
    else:
        git(INSTALL, "checkout", "-q", "-b", "main", base()); git(INSTALL, "branch", "-q", "-u", "origin/main")
    if state == "byhand":
        (INSTALL / "docs").mkdir(exist_ok=True)
        (INSTALL / "docs" / "mine.md").write_text("A note of my own.\n")
        git(INSTALL, "add", "-A"); git(INSTALL, "commit", "-qm", "A note of my own")


def update_now(seconds=20, test=lambda u: u.get("state") and not u.get("checking")):
    end = time.time() + seconds
    while time.time() < end:
        try:
            s, u = api("GET", "/api/update")
        except OSError:  # the hub just started, or restarts: ask again
            time.sleep(0.3)
            continue
        if s == 200 and test(u):
            return u
        time.sleep(0.3)
    return api("GET", "/api/update")[1]


def seed(state):
    LAB.stop()
    HOLD.unlink(missing_ok=True)
    place(state)
    for name in ("update.json", "update.log", "running.json"):
        (LAB.state / name).unlink(missing_ok=True)
    LAB.start()
    u = update_now()
    if state in ("updating", "failed"):
        HOLD.write_text("fail" if state == "failed" else "hold")
        api("POST", "/api/update/apply", {})
        u = update_now(30, lambda u: (u.get("run") or {}).get("state") == ("failed" if state == "failed" else "running"))
        if state == "failed":
            HOLD.unlink(missing_ok=True)
    return u


def push_one(subject):
    commit_new("docs/lab-notes.md", subject)
    git(SRC, "push", "-q", "origin", "main")


PAGES = ["#/", "#/sessions", "#/brief", "#/catcher", "#/settings/appearance", "#/settings/about", "#/p/tidepool", "#/new"]

if "--clear" in ARGV:
    print(LAB.stop() if LAB.pid() else "not running")
    HOLD.unlink(missing_ok=True)
    print(LAB.clear())
    sys.exit(0)

if "--seed" in ARGV:
    state = opt("--seed", "main")
    if "--build" in ARGV or not INSTALL.is_dir():  # --build: from this folder's code as it is now
        build()
    u = seed(state)
    print(f"{state}: {u.get('state')}{' · ' + u['why'] if u.get('why') else ''}{' · run ' + u['run']['state'] if u.get('run') else ''}")
    for page in ("#/sessions", "#/", "#/settings/about"):
        print(f"  {LAB.origin}/{page}")
    sys.exit(0)

# ══ the suite ══
build()
br = kit.Browser(LAB.cdp, LAB.origin, kit.LOGIN)
SHOTS.mkdir(parents=True, exist_ok=True)

VIS = "(sel) => { const e = document.querySelector(sel); return !!e && !e.closest('[hidden]') && e.getClientRects().length > 0; }"
# Any update banner shown (Home's one-time "Updated. See what's new" line is another thing, and allowed).
NO_BANNER = "![...document.querySelectorAll('.banner.update:not(.news)')].some((b) => !b.hidden && b.getClientRects().length)"
RELOADS = "[...document.querySelectorAll('button')].filter((b) => !b.closest('[hidden]') && b.getClientRects().length && b.textContent.trim() === 'Reload').length"
UPDATES = """[...document.querySelectorAll('.banner.update button, .side-update button, [data-key=update-now]')].filter((b) => !b.closest('[hidden]') && b.getClientRects().length && /^(Update|Update now|Try again)$/.test(b.textContent.trim())).length"""


def look(c, hash_, ready="true"):
    # A fresh document in a tab that has loaded many sometimes never gets Settings' own requests answered (About stays
    # at "Loading…"); the same on main (checked 2026-12-19: 3 loads in 12). One more load then, so the check is of the page.
    if not br.load(c, hash_, ready, seconds=8 if hash_.startswith("#/settings") else 20) and hash_.startswith("#/settings"):
        br.load(c, hash_, ready)
    if getattr(c, "light", False):
        kit.set_theme(c, True)
    time.sleep(0.4)


def vis(c, sel):
    return c.js(f"({VIS})({json.dumps(sel)})")


def shot(c, name):
    c.shot(SHOTS / f"{name}.png")


try:
    # ── available on main ──
    u = seed("main")
    check("the lab is behind by three, on main, nothing in the way", u.get("state") == "available" and u.get("behind") == 3 and not u.get("why"), u)
    for width, mobile in ((1440, False), (1024, False)):
        for light in (False, True):
            c = br.tab(width, 900, light=light)
            c.light = light
            wrong = []
            for page in PAGES:
                look(c, page, "!!document.querySelector('.upd-state')" if page.endswith("about") else "!!document.querySelector('#view')")
                time.sleep(0.4)
                banner, foot, about, n = not c.js(NO_BANNER), vis(c, ".side-update .su-go"), vis(c, "[data-key=update-now]"), c.js(UPDATES)
                want = foot and not banner and (about and n == 2 if page.endswith("about") else not about and n == 1)
                if not want or c.js("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"):
                    wrong.append([page, banner, foot, about, n])
            check(f"{width}{' light' if light else ''}: the side navigation's line on every page, Home and About included, no update banner anywhere, Update now on About too", not wrong, wrong)
            look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
            check(f"{width}{' light' if light else ''}: the foot's line reads New version available and 3 changes, text at 4.5:1",
                  "New version available" in (c.js("document.querySelector('.side-update').innerText") or "") and "3 changes" in c.js("document.querySelector('.side-update').innerText") and not kit.contrast(c, ".side-update"), kit.contrast(c, ".side-update"))
            shot(c, f"foot-{width}{'-light' if light else ''}")
            look(c, "#/settings/about", "!!document.querySelector('[data-key=update-now]')")
            check(f"{width}{' light' if light else ''}: About says the count and newest date, with Update now first and See changes", "3 new changes, newest" in c.js("document.querySelector('.upd-state').textContent")
                  and c.js("[...document.querySelectorAll('.about-updates .set-control .btn')].map(b => b.textContent).join('|')") == "Update now|See changes|Check for updates" and not kit.contrast(c, ".about-updates"), (c.js("document.querySelector('.about-updates').innerText"), kit.contrast(c, ".about-updates")))
            shot(c, f"about-{width}{'-light' if light else ''}")
            br.close(c)

    c = br.tab()
    look(c, "#/settings/about", "!!document.querySelector('[data-key=update-see]')")
    c.click("[data-key=update-see]")
    check("See changes opens the list in place, newest first, and keeps the focus on its button",
          c.js("[...document.querySelectorAll('.about-changes li')].map(l => l.textContent)").__len__() == 3 and "Sidebar: a hairline" in c.js("document.querySelector('.about-changes li').textContent")
          and c.js("document.activeElement.dataset.key") == "update-see" and c.js("document.querySelector('[data-key=update-see]').getAttribute('aria-expanded')") == "true", c.js("document.querySelector('.about-updates').parentNode.innerText"))
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    c.js("setRail(true)")
    time.sleep(0.4)
    check("in the rail the line is one mark that opens Settings › About, named for what it is", vis(c, ".su-rail") and c.js("document.querySelector('.su-rail').getAttribute('href')") == "#/settings/about"
          and "New version available" in c.js("document.querySelector('.su-rail').getAttribute('aria-label')") and c.js(UPDATES) == 0)
    shot(c, "rail")
    c.js("setRail(false)")
    time.sleep(0.3)
    c.js("openKeys()")
    time.sleep(0.3)
    check("the Keyboard sheet says Update available and leads to Settings › About", c.js("[...document.querySelectorAll('.keys-credit a')].some(a => a.textContent === 'Update available' && a.getAttribute('href') === '#/settings/about')"))
    c.js("document.querySelector('dialog.keys-help').close()")
    errs = kit.page_errors(c)
    check("no errors on the way", not errs, errs)
    br.close(c)

    # the phone: the line at the foot of the menu, a mark on the menu button, 44 px targets, nothing sideways
    for width, height in ((390, 844), (320, 640)):
        for light in (False, True):
            c = br.tab(width, height, mobile=True, light=light)
            c.light = light
            look(c, "#/sessions", "!!document.querySelector('.menu-btn')")
            time.sleep(0.4)
            marked = c.js("!!document.querySelector('.menu-btn .menu-hot.c-update') && /new version available/.test(document.querySelector('.menu-btn').getAttribute('aria-label'))")
            top = c.js("[...document.querySelectorAll('#top button, #top a')].filter(b => b.getClientRects().length).map(b => b.textContent.trim()).filter(Boolean)")
            c.tap(".menu-btn")
            time.sleep(0.5)
            small = kit.small_targets(c, ".side-update")
            shut_only = not c.js("!!document.querySelector('.menu-btn .menu-hot.c-update')")
            check(f"phone {width}{' light' if light else ''}: a dot on the shut menu's button and nothing else in the top bar; the open menu's foot has the line (44 px targets, nothing sideways, 4.5:1) and the dot is gone",
                  marked and not any("Update" in t or "version" in t for t in top) and vis(c, ".side-update .su-go") and shut_only and not small and not kit.sideways(c) and not kit.contrast(c, ".side-update"), (marked, top, shut_only, small, kit.contrast(c, ".side-update")))
            shot(c, f"phone-{width}{'-light' if light else ''}")
            look(c, "#/", "!!document.querySelector('.menu-btn')")
            time.sleep(0.4)
            check(f"phone {width}{' light' if light else ''}: on Home the same dot, and no banner", c.js("!!document.querySelector('.menu-btn .menu-hot.c-update')") and c.js(NO_BANNER))
            br.close(c)

    c = br.tab(reduce=True)
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    moving = kit.still_motion(c, ".side-update")
    check("with reduced motion the line comes in without moving", not moving, moving)
    br.close(c)

    # Later: hidden here and on Home, after a reload too, until a newer version
    c = br.tab()
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-later')")
    c.js("document.querySelector('.side-update .su-later').focus()")
    c.key("Enter")
    time.sleep(0.4)
    gone_here, said, focus = not vis(c, ".side-update"), c.js("document.getElementById('say').textContent"), c.js("document.activeElement.dataset.key")
    toasted = c.js("document.getElementById('toast').textContent")
    check("Later shows it in a toast too, the same words", toasted == "Hidden until a newer version. You can still update in Settings › About.", toasted)
    look(c, "#/", "true")
    time.sleep(0.6)
    check("Later hides the line, says so once, puts the focus on Settings below it, and stays hidden after a reload",
          gone_here and said == "Hidden until a newer version. You can still update in Settings › About." and focus == "settings" and not vis(c, ".side-update"), (gone_here, said, focus))
    push_one("Docs: one more line for the lab")
    api("POST", "/api/update/check", {})
    update_now(20, lambda u: u.get("behind") == 4 and not u.get("checking"))
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    check("a newer version brings it back", vis(c, ".side-update .su-go") and "4 changes" in c.js("document.querySelector('.side-update').innerText"))
    br.close(c)

    # the press: one that spans a poll still starts the update; the line says Updating; then the reload offer
    u = seed("main")
    HOLD.write_text("hold")
    c = br.tab()
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    missed = kit.press_survives(c, ".side-update .su-go", "pollUpdate(); tick(); drawSide();", "updateGoing(updateNow)")
    check("Update in the foot survives a poll, and starts the update", missed is None, missed)
    time.sleep(1.8)
    says = c.js("document.querySelector('.side-update').innerText") or ""
    check("while it runs the line says Updating… with the working orb and the count, in place of its buttons, and keeps the focus", "Updating…" in says and "4 changes" in says and vis(c, ".side-update .su-orb") and not vis(c, ".su-mark")
          and not vis(c, ".su-go") and c.js(UPDATES) == 0 and c.js("document.querySelector('.side-update').contains(document.activeElement)"), (says, c.js("document.activeElement.className")))
    shot(c, "updating")
    HOLD.unlink()
    done = update_now(60, lambda u: (u.get("run") or {}).get("state") in ("done", "failed"))
    check("the update ran, on main at origin's", (done.get("run") or {}).get("state") == "done" and git(INSTALL, "rev-parse", "HEAD") == tip(), done)
    ended = c.wait("/Restart the hub to run it/.test(document.querySelector('.side-update').innerText)", 10)
    check("a hub that can't restart itself: the line stays and says Updated, Restart the hub to run it, with See how to About", ended and c.js("document.querySelector('.su-see').getAttribute('href')") == "#/settings/about" and not vis(c, ".su-go"),
          c.js("document.querySelector('.side-update').innerText"))
    shot(c, "updated-restart")
    LAB.stop(); LAB.start()  # what launchd does for an installed hub
    check("once the hub restarted: the line says Updated, Reload to use it, with Reload", c.wait("/Reload to use it/.test(document.querySelector('.side-update').innerText) && document.querySelector('.su-go').textContent === 'Reload'", 25),
          c.js("document.querySelector('.side-update').innerText"))
    check("and it is the one Reload on the page: the hub-wide reload banner stays away for a change that came from Update", c.js(RELOADS) == 1 and c.js("document.querySelector('.banner.stale').hidden"), (c.js(RELOADS), c.js("document.querySelector('.banner.stale').hidden")))
    br.close(c)

    # a change that didn't come from Update (update.sh in a terminal): the reload banner says it, and the line stays out
    u = seed("main")
    c = br.tab()
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    ran = subprocess.run(["/bin/sh", str(INSTALL / "update.sh")], cwd=INSTALL, env={**LAB.env(), "GIT_CONFIG_NOSYSTEM": "1"}, capture_output=True, text=True, timeout=300)
    LAB.stop(); LAB.start()
    shown = c.wait("!document.querySelector('.banner.stale').hidden", 25)
    time.sleep(1.6)
    check("update.sh run in a terminal: the reload banner offers Reload, the side line doesn't, one Reload in all", ran.returncode == 0 and shown and c.js(RELOADS) == 1 and not vis(c, ".side-update"),
          (ran.returncode, ran.stderr[-300:], shown, c.js(RELOADS), c.js("document.querySelector('.side-update').innerText")))
    shot(c, "reload-offer")
    br.close(c)

    # an update that leaves the hub's own files alone, and a page loaded after it: Updated with Hide, and Home's What's
    # new banner keeps away while the line says it; Hide marks the news seen, so the banner doesn't take its place
    push_one("Docs: a line that changes no page")
    api("POST", "/api/update/check", {})
    update_now(20, lambda u: u.get("behind") == 1 and not u.get("checking"))
    c = br.tab()
    look(c, "#/sessions", "!!document.querySelector('.side-update .su-go')")
    c.js("document.querySelector('.side-update .su-go').click()")
    update_now(60, lambda u: (u.get("run") or {}).get("state") in ("done", "failed"))
    look(c, "#/", "!!document.querySelector('.side-update .su-later') && hasNews")
    time.sleep(0.6)
    news = api("GET", "/api/settings/about")[1].get("news") or []
    check("Home after an update: the line says Updated with See what's new and Hide, and the What's new banner keeps away", bool(news) and "Updated" in (c.js("document.querySelector('.side-update').innerText") or "")
          and c.js("document.querySelector('.banner.news').hidden"), (len(news), c.js("hasNews"), c.js("document.querySelector('.side-update').innerText")))
    shot(c, "updated-home")
    c.js("document.querySelector('.side-update .su-later').click()")
    time.sleep(1.0)
    news = api("GET", "/api/settings/about")[1].get("news") or []
    check("Hide puts the line away and marks the news seen, so the banner doesn't come back in its place", not vis(c, ".side-update") and not news and c.js("document.querySelector('.banner.news').hidden")
          and c.js("document.getElementById('say').textContent") == "Hidden.", (vis(c, ".side-update"), len(news), c.js("document.getElementById('say').textContent")))
    look(c, "#/", "!!document.querySelector('.banner.news')")
    time.sleep(1.2)
    check("and after a reload neither comes back", not vis(c, ".side-update") and not vis(c, ".banner.news"),
          (c.js("document.querySelector('.side-update').innerText"), c.js("JSON.stringify(footState())"), vis(c, ".banner.news"), c.js("localStorage.getItem('hub.updateLater')"), c.js("updateNewest"), c.js("JSON.stringify(updateNow)")))
    br.close(c)

    # Settings: Check for updates now, then Update now beside it, with no reload; the focus stays on Check
    u = seed("current")
    c = br.tab()
    look(c, "#/settings/about", "document.querySelector('.upd-state') && /Up to date/.test(document.querySelector('.upd-state').textContent)")
    check("up to date: About says so, and when it checked, and the side navigation says nothing", "Up to date · checked" in (c.js("document.querySelector('.upd-state').textContent") or "") and not vis(c, "[data-key=update-now]") and not vis(c, ".side-update"), c.js("document.querySelector('.upd-state').textContent"))
    push_one("Templates: name the one you started from")
    c.js("document.querySelector('[data-key=update-check]').focus()")
    c.key("Enter")
    checking = c.wait("/Checking/.test(document.querySelector('.upd-state').textContent)", 3)
    found = c.wait("!!document.querySelector('[data-key=update-now]')", 30)
    check("Check for updates says Checking, then Update now appears beside it with no reload, the focus kept on Check",
          checking and found and c.js("document.activeElement.dataset.key") == "update-check" and "1 new change" in c.js("document.querySelector('.upd-state').textContent") and c.js("performance.getEntriesByType('navigation').length") == 1,
          (checking, found, c.js("document.activeElement.dataset.key"), c.js("document.querySelector('.upd-state').textContent")))
    shot(c, "after-check")
    missed = kit.press_survives(c, "[data-key=update-now]", "pollUpdate(); aboutChanged(); tick();", "updateGoing(updateNow) || ((updateNow || {}).run || {}).state === 'done'")
    check("Update now survives a poll, and starts the update", missed is None, missed)
    br.close(c)
    update_now(60, lambda u: (u.get("run") or {}).get("state") in ("done", "failed"))

    # from another branch: one press, and the install is on main, the branch kept
    u = seed("branch")
    c = br.tab()
    look(c, "#/settings/about", "!!document.querySelector('[data-key=update-now]')")
    check("on another branch: available, and About says the move and that sync stays", "moves this copy from sync to main; sync stays as it is" in (c.js("document.querySelector('.upd-state').textContent") or ""), c.js("document.querySelector('.upd-state').textContent"))
    shot(c, "branch-about")
    c.click("[data-key=update-now]")
    ran = update_now(60, lambda u: (u.get("run") or {}).get("state") in ("done", "failed"))
    check("Update now from sync lands the install on main at origin's, sync left where it was", (ran.get("run") or {}).get("state") == "done" and git(INSTALL, "symbolic-ref", "--short", "HEAD") == "main"
          and git(INSTALL, "rev-parse", "HEAD") == tip() and git(INSTALL, "rev-parse", "sync") == base(), ran)
    br.close(c)

    # by hand: the why, the command and Copy; no Update anywhere
    u = seed("byhand")
    c = br.tab()
    look(c, "#/settings/about", "document.querySelector('.upd-state') && /by hand/.test(document.querySelector('.upd-state').textContent)")
    words = c.js("document.querySelector('.upd-state').textContent")
    check("by hand: About says it in one sentence (count, what is in the way, what to do), no empty clause", re.match(r"^\d+ new changes, newest \d{4}-\d\d-\d\d\. This copy has a commit of its own", words) and "so update it by hand: put it on top of the new version, then update." in words and ", ," not in words and ". ," not in words, words)
    check("by hand: About says why, shows the command with Copy, and has no Update now", "A note of my own" in words and "pull --rebase" in c.js("document.querySelector('.about-updates .update-fix code').textContent")
          and c.js("[...document.querySelectorAll('.about-updates .update-fix button')].some(b => b.textContent === 'Copy')") and not vis(c, "[data-key=update-now]"))
    shot(c, "byhand-about")
    wrong = []
    for page in PAGES:
        look(c, page, "!!document.querySelector('#view')")
        time.sleep(0.3)
        text = c.js("document.querySelector('.side-update').innerText") or ""
        if c.js(UPDATES) or not ("New version available" in text and "Update by hand" in text and c.js("(document.querySelector('.su-see') || {}).textContent") == "See how"):
            wrong.append([page, text])
    check("by hand: on every page the line says New version available, Update by hand, See how, and there is no Update button", not wrong, wrong)
    shot(c, "byhand-foot")
    p = br.tab(390, 844, mobile=True)
    look(p, "#/settings/about", "document.querySelector('.upd-state') && /by hand/.test(document.querySelector('.upd-state').textContent)")
    small = kit.small_targets(p, ".about-updates")
    check("by hand on a phone: Copy and the buttons in About are 44 px", not small, small)
    br.close(p)
    m = br.tab(390, 844, mobile=True)
    look(m, "#/sessions", "!!document.querySelector('.menu-btn')")
    time.sleep(0.4)
    check("by hand on a phone: the menu button's dot shows", m.js("!!document.querySelector('.menu-btn .menu-hot.c-update')"))
    br.close(m)
    br.close(c)

    # stopped: said everywhere but About, which says it itself, with Try again
    u = seed("failed")
    c = br.tab()
    look(c, "#/sessions", "!!document.querySelector('.side-update:not([hidden])')")
    check("a stopped update is said at the side navigation's foot, with See why and Try again, and no banner", "The update stopped" in (c.js("document.querySelector('.side-update').innerText") or "")
          and c.js("document.querySelector('.su-see').getAttribute('href')") == "#/settings/about" and not vis(c, ".banner.update") and c.js(UPDATES) == 1, c.js("document.querySelector('.side-update').innerText"))
    see_h = c.js("document.querySelector('.su-see').getBoundingClientRect().height")
    check("See why is a 24 px target at desk width, as See how is", see_h >= 24, see_h)
    shot(c, "failed-foot")
    look(c, "#/", "!!document.querySelector('.side-update:not([hidden])')")
    check("on Home too, the same line, and no banner", "The update stopped" in (c.js("document.querySelector('.side-update').innerText") or "") and c.js(NO_BANNER))
    look(c, "#/settings/about", "!!document.querySelector('[data-key=update-now]')")
    check("About says it stopped and why, with Try again", "The update stopped" in c.js("document.querySelector('.upd-state').textContent") and c.js("document.querySelector('[data-key=update-now]').textContent") == "Try again")
    m = br.tab(390, 844, mobile=True)
    look(m, "#/sessions", "!!document.querySelector('.menu-btn')")
    time.sleep(0.4)
    check("stopped, on a phone: a rose dot on the menu button, and its name says the update stopped", m.js("!!document.querySelector('.menu-btn .menu-hot.c-needs')") and m.js("document.querySelector('.menu-btn').getAttribute('aria-label')") == "Menu, the update stopped",
          m.js("document.querySelector('.menu-btn').getAttribute('aria-label')"))
    m.tap(".menu-btn"); time.sleep(0.5)
    small = kit.small_targets(m, ".side-update")
    check("and the menu's line has 44 px targets", not small, small)
    br.close(m)
    shot(c, "failed-about")
    errs = kit.page_errors(c)
    check("no errors", not errs, errs)
    br.close(c)
finally:
    br.stop()
    HOLD.unlink(missing_ok=True)
    if LAB.pid():
        LAB.stop()
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
