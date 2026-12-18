#!/usr/bin/env python3
"""The pull request pages in a browser (hub/ui/prs.js): every screen and state at 1440 and 390, the shared checks of
tests/browser_kit.py on each page, and the flows. Runs on a clean lab only (a second instance under a throwaway HOME,
made-up data: projects tidepool, atlas-notes, harbor-api; owner saltmarsh; people mira, tomas, drive-by-dev), with the
stand-in `gh` (tests/standin_gh.py), never the real one and never the network.

    /usr/bin/python3 tests/prs_browser_check.py [--lab <folder>] [--shots <folder>]   the suite; refuses an unclean lab
    /usr/bin/python3 tests/prs_browser_check.py --seed [--lab <folder>]   a gallery: the seeder's records (tests/prs_check.py),
                                                                          many more, hostile names; prints the addresses
    /usr/bin/python3 tests/prs_browser_check.py --clear [--lab <folder>]  stop the lab hub and take its state away

The suite starts the lab hub when it isn't running, and at the end stops what it started (Chrome, sessions, the hub)
and clears what it wrote. --seed leaves the lab hub running with the gallery. Ports: 8720 (hub), 9356 (Chrome).
"""
import http.client, json, os, re, shutil, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit
import standin_gh

ARGV = sys.argv[1:]
def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default

LAB = kit.Lab(opt("--lab", "/private/tmp/claude-502/s/508013870554/scratchpad/p2u"), int(opt("--port", "8720")), int(opt("--cdp", "9356")), opt("--socket", "agent-hub-orch-p2u"))
SHOTS = Path(opt("--shots", str(LAB.dir / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, W if body is not None else H)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


# ══ the data ══

def seed_all():
    """The backend's seeder (tests/prs_check.py's seed(), its made-up records), plus what the pages need beyond it: very
    many in one project, hostile names, a closed one to skip, a draft-free one to follow by its link later. Then the
    stand-in gh is told the same story, so the hub's loop reads back what was seeded rather than "not found"."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("prs_check_seed", HERE / "prs_check.py")
    src = (HERE / "prs_check.py").read_text()
    seed_src = src[src.index("# ══ the seeder"):src.index('if __name__ == "__main__" and sys.argv[1:2] == ["--seed"]')]
    ns = {"__name__": "prs_seed"}
    exec("import json, time\nfrom pathlib import Path\n" + seed_src, ns)  # only the seed() function: the rest of prs_check.py runs its own instance
    made = ns["seed"](LAB.state)
    folder = LAB.state / "prs"
    base = json.loads((folder / "github.com__saltmarsh__harbor-api__7.json").read_text())
    now = time.time()

    def copy(repo, number, project, **over):
        r = json.loads(json.dumps(base))
        r.update(id=f"github.com/saltmarsh/{repo}/{number}", repo=repo, number=number, project=project, url=f"https://github.com/saltmarsh/{repo}/pull/{number}",
                 head=f"{number:04d}cafe", sessions=[], branch=f"feat/{number}-more")
        if "spelled" in over:
            over["repo"] = over.pop("spelled")
        r.update(over)
        (folder / f"github.com__saltmarsh__{repo.lower()}__{number}.json").write_text(json.dumps(r, indent=1))
        made.append(r["id"])
    for n in range(201, 241):  # very many: 40 open in harbor-api, a reviewer each
        copy("harbor-api", n, "harbor-api", title=f"Berth schedule, part {n - 200}: move one more endpoint to the new router", waits={"for": "reviewer", "why": "a review", "since": now - 3600 * (n - 200)})
    for n in range(301, 331):  # a long history: 30 merged in atlas-notes
        copy("atlas-notes", n, "atlas-notes", title=f"Notebook export, step {n - 300}", state="merged", waits={"for": "merged", "why": "Merged", "since": now - 86400 * (n - 290)}, ended_at=now - 86400 * (n - 290))
    copy("harbor-api", 3, "harbor-api", title="Closed: a second admin page nobody asked for", state="closed", waits={"for": "closed", "why": "Closed without merging", "since": now - 7200}, ended_at=now - 7200)
    hostile_comments = [{"id": f"r9{i}", "by": name, "can_write": i % 2 == 0, "file": "src/x.js", "line": 1, "words": name, "code": name, "at": "2026-12-18T09:00:00Z", "open": True}
                        for i, name in enumerate(kit.HOSTILE)]
    copy("tidepool", 140, "tidepool", title=kit.HOSTILE[4], comments=hostile_comments, waits={"for": "you", "why": "5 comments are open", "since": now - 60},
         branch="feat/constructor", events=base["events"] + [{"id": f"h{i}", "at": now - 50 + i, "kind": "comment", "text": f"{n} commented", "by": "outside"} for i, n in enumerate(kit.HOSTILE)])
    copy("tidepool", 141, "tidepool", title=kit.LONG_TITLE, waits={"for": "reviewer", "why": "a review", "since": now - 30})
    # What the review of the tracker added: GitHub's own spelling, one set aside, one of no project, a request that
    # failed and one that waits, two checks of one name.
    copy("tidepool", 142, "tidepool", spelled="TidePool", owner="SaltMarsh", url="https://github.com/SaltMarsh/TidePool/pull/142", id="github.com/saltmarsh/tidepool/142",
         title="Tide tables in the reader's own letter case", waits={"for": "reviewer", "why": "a review", "since": now - 900})
    copy("tidepool", 143, "tidepool", title="Someone else's pull request a session only looked at", author="drive-by-dev", sessions=["5eed0143"], stopped=now - 1800, not_yours="drive-by-dev",
         events=base["events"] + [{"id": "not-yours", "at": now - 1800, "kind": "not-yours", "text": "Opened by drive-by-dev, not by you: the session only looked at it, so the hub doesn't follow it", "by": "hub", "told": False}])
    copy("harbor-api", 144, None, title="A pull request of no project here", waits={"for": "reviewer", "why": "a review", "since": now - 600})
    failed = [{"name": "test (macos, py3.9)", "state": "failed", "at": "2026-12-18T09:00:00Z", "link": "", "log": "E   AssertionError: tide off by one"}, {"name": "lint", "state": "passed", "at": "2026-12-18T09:00:00Z", "link": ""}]
    copy("tidepool", 145, "tidepool", title="A request that never reached its session", checks=failed, waits={"for": "you", "why": "a check failed", "since": now - 700},
         requests=[{"at": now - 120, "kind": "fix", "to": "To the session that made it.", "how": "session", "state": "failed", "session": "5eed0145", "head": "0145cafe",
                    "why": "Claude wasn't ready in that session within 90 seconds, so nothing was sent. Try again once it is open."}])
    copy("tidepool", 146, "tidepool", title="A request that waits for its session", checks=failed, waits={"for": "you", "why": "a check failed", "since": now - 800},
         requests=[{"at": now - 30, "kind": "fix", "to": "To the session that made it, resumed for this.", "how": "session", "state": "queued", "session": "5eed0146", "head": "0146cafe"}])
    copy("tidepool", 148, "tidepool", title="A request queued since yesterday", checks=failed, waits={"for": "you", "why": "a check failed", "since": now - 86400 * 2},
         requests=[{"at": now - 26 * 3600, "kind": "fix", "to": "To the session that made it.", "how": "session", "state": "queued", "session": "5eed0148", "head": "0148cafe"}])
    many = [{"id": f"r8{i:02d}", "by": "tomas", "can_write": True, "file": f"src/part{i}.js", "line": i + 1, "words": f"Rename this, part {i}.", "code": "", "at": "2026-12-18T09:00:00Z", "open": True} for i in range(11)]
    copy("harbor-api", 149, "harbor-api", title="Everything waits at once", checks=failed, conflict=True, comments=many, waits={"for": "you", "why": "a check failed", "since": now - 500},
         reviews=[{"id": "v801", "by": "tomas", "can_write": True, "state": "changes", "at": "2026-12-18T09:00:00Z"}])
    nolog = [{"name": "build", "state": "failed", "at": "2026-12-18T09:00:00Z", "link": "", "key": "actions:ci:build", "workflow": "ci", "job": 71500, "log_tries": 0}]
    copy("harbor-api", 150, "harbor-api", title="A failed check with no log yet", checks=nolog, waits={"for": "you", "why": "a check failed", "since": now - 300})
    copy("atlas-notes", 147, "atlas-notes", title="Two checks with one name", waits={"for": "you", "why": "a check failed", "since": now - 400},
         checks=[{"name": "test", "workflow": "CI", "state": "failed", "at": "2026-12-18T09:00:00Z", "link": "", "log": "E   AssertionError: page 2 missing"},
                 {"name": "test", "workflow": "Nightly", "state": "passed", "at": "2026-12-18T09:00:00Z", "link": ""}])
    hold_states(folder, made)
    mirror()
    return made


HELD = "ghe.example.com"  # a made-up second host the lab's loop doesn't ask by itself


def hold_states(folder, made):
    """Two states the loop would overwrite within a minute stay for the designer to see: "gh missing" (tidepool #136)
    and "not checked yet" (harbor-api #10) move to a second host whose next ask is far off, so only Check now asks
    about them. github.com keeps its own pace for every other record."""
    for repo, number in (("tidepool", 136), ("harbor-api", 10)):
        old = folder / f"github.com__saltmarsh__{repo}__{number}.json"
        r = json.loads(old.read_text())
        r.update(id=f"{HELD}/saltmarsh/{repo}/{number}", host=HELD, url=f"https://{HELD}/saltmarsh/{repo}/pull/{number}")
        (folder / f"{HELD}__saltmarsh__{repo}__{number}.json").write_text(json.dumps(r, indent=1))
        old.unlink()
        made[made.index(f"github.com/saltmarsh/{repo}/{number}")] = r["id"]
    loop = folder / ".loop.json"
    held = json.loads(loop.read_text()) if loop.exists() else {}
    hosts = held.get("hosts") if isinstance(held.get("hosts"), dict) else ({"github.com": {k: held.get(k) for k in ("said", "at", "fix", "text", "failures", "asked")}} if held.get("said") else {})
    hosts[HELD] = {"asked": time.time() + 10 * 365 * 86400, "failures": 0}
    loop.write_text(json.dumps({"hosts": hosts}))


def log_lines(name, log):
    return "".join(f"{name}\tRun\t2026-12-18T09:00:00.0000000Z {line}\n" for line in str(log).splitlines())


def job_of(r, i):
    return 70000 + r["number"] * 10 + i


def as_pr(r):
    """A record, in the stand-in's PR shape (standin_gh.pr), so the loop reads back the same pull request."""
    def num(cid):
        return int(re.sub(r"\D", "", str(cid)) or 0)
    checks = [{"name": c["name"], "status": "IN_PROGRESS" if c["state"] == "running" else "COMPLETED", "conclusion": {"passed": "SUCCESS", "failed": "FAILURE"}.get(c["state"]),
               "id": job_of(r, i), "url": c.get("link") or "", "at": c.get("at"), "workflow": c.get("workflow") or "CI"} for i, c in enumerate(r.get("checks") or [])]
    threads = [{"resolved": not c.get("open", True), "comments": [{"id": num(c["id"]), "by": c["by"], "association": "MEMBER" if c.get("can_write") else "NONE", "body": c["words"],
                "path": c["file"], "line": c.get("line"), "hunk": c.get("code") or "", "at": c["at"]}]} for c in r.get("comments") or [] if c.get("file")]
    plain = [{"id": num(c["id"]), "by": c["by"], "association": "MEMBER" if c.get("can_write") else "NONE", "body": c["words"], "at": c["at"]} for c in r.get("comments") or [] if not c.get("file")]
    reviews = [{"id": num(v["id"]), "by": v["by"], "association": "MEMBER" if v.get("can_write") else "NONE", "state": {"approved": "APPROVED", "changes": "CHANGES_REQUESTED"}.get(v["state"], "COMMENTED"), "at": v["at"]}
               for v in r.get("reviews") or []]
    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(r.get("ended_at") or time.time()))
    return standin_gh.pr(number=r["number"], title=r["title"], state=r["state"].upper(), draft=r.get("draft", False), branch=r.get("branch"), base=r.get("base") or "main",
                         author=r.get("author") or "mira", mergeable="CONFLICTING" if r.get("conflict") else "MERGEABLE", head=r.get("head"), pushed=r.get("pushed") or "2026-12-18T08:00:00Z",
                         merged_by="mira" if r["state"] == "merged" else "", closed_by="tomas" if r["state"] == "closed" else "", closed_at=ended if r["state"] != "open" else "",
                         checks=checks, reviews=reviews, threads=threads, comments=plain)


def mirror(mode="ok", extra=None, hosts=None):
    """The stand-in gh's scenario from the records on disk (not the one GitHub no longer has), in `mode`."""
    prs, forbidden, logs = {}, [], {}
    for path in (LAB.state / "prs").glob("*__*__*__*.json"):
        r = json.loads(path.read_text())
        if r.get("said") == "no-access":
            forbidden.append(r["id"])  # GitHub answers, but won't show it
        elif r.get("said") != "not-found":
            prs[r["id"]] = as_pr(r)
            logs.update({str(job_of(r, i)): log_lines(c["name"], c["log"]) for i, c in enumerate(r.get("checks") or []) if c.get("log")})  # gh run view --log-failed
    prs.update(extra or {})
    LAB.gh({**standin_gh.scenario(prs, login="mira", mode=mode, logs=logs), "forbidden": forbidden, "hosts": hosts or {}})


GALLERY = [
    ("Home", "#/"), ("Pull requests", "#/prs"), ("Pull requests in tidepool", "#/prs/tidepool"), ("harbor-api: very many", "#/prs/harbor-api"),
    ("atlas-notes: a long history", "#/prs/atlas-notes"), ("tidepool's page", "#/p/tidepool"),
    ("A check failed", "#/pr/saltmarsh/tidepool/128"), ("Comments to tick", "#/pr/saltmarsh/tidepool/131"), ("Changes asked for", "#/pr/saltmarsh/tidepool/133"),
    ("A conflict", "#/pr/saltmarsh/atlas-notes/12"), ("Approved", "#/pr/saltmarsh/atlas-notes/14"), ("Waits for a reviewer", "#/pr/saltmarsh/harbor-api/7"),
    ("Checks running", "#/pr/saltmarsh/harbor-api/8"), ("A request sent, its session idle", "#/pr/saltmarsh/tidepool/135"), ("Draft", "#/pr/saltmarsh/atlas-notes/15"),
    ("A long title", "#/pr/saltmarsh/harbor-api/9"), ("Not checked yet", f"#/pr/{HELD}/saltmarsh/harbor-api/10"), ("gh missing", f"#/pr/{HELD}/saltmarsh/tidepool/136"), ("Merged", "#/pr/saltmarsh/tidepool/120"),
    ("Closed, why said", "#/pr/saltmarsh/atlas-notes/9"), ("Closed, why not said", "#/pr/saltmarsh/harbor-api/5"), ("Stopped", "#/pr/saltmarsh/tidepool/118"),
    ("Gone from GitHub", "#/pr/saltmarsh/harbor-api/4"), ("Hostile names", "#/pr/saltmarsh/tidepool/140"), ("Not followed here", "#/pr/saltmarsh/tidepool/999"),
    ("No such address", "#/pr/nothing"), ("No access", "#/pr/saltmarsh/atlas-notes/17"), ("Set aside: not yours", "#/pr/saltmarsh/tidepool/143"),
    ("No project here", "#/pr/saltmarsh/harbor-api/144"), ("A request that failed", "#/pr/saltmarsh/tidepool/145"), ("A request waiting", "#/pr/saltmarsh/tidepool/146"),
    ("Two checks, one name", "#/pr/saltmarsh/atlas-notes/147"), ("Queued since yesterday", "#/pr/saltmarsh/tidepool/148"), ("Everything waits", "#/pr/saltmarsh/harbor-api/149"), ("No log yet", "#/pr/saltmarsh/harbor-api/150"), ("GitHub's own spelling", "#/pr/SaltMarsh/TidePool/142"),
]


def gallery_lines():
    return [f"  {name:28} {LAB.origin}/{hash_}" for name, hash_ in GALLERY]


if "--clear" in ARGV:
    LAB.setup()
    print(LAB.stop())
    print(LAB.clear())
    sys.exit(0)

if "--seed" in ARGV:
    LAB.setup()
    LAB.stop()
    LAB.clear()
    LAB.state.mkdir(parents=True, exist_ok=True)
    made = seed_all()
    print(LAB.start())
    api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the gallery
    print(f"Seeded {len(made)} made-up pull requests. The gallery (sign-in header Tailscale-User-Login: {kit.LOGIN}):")
    print("\n".join(gallery_lines()))
    sys.exit(0)


# ══ the suite ══

LAB.setup()
held = LAB.holds()
if held:
    raise SystemExit(f"The lab isn't clean ({', '.join(held[:5])}). Run --clear first: this suite runs only on a clean instance.")
started = not LAB.pid()
if started:
    LAB.clear()
    print(LAB.start())
SHOTS.mkdir(parents=True, exist_ok=True)
api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the pages
br = kit.Browser(LAB.cdp, LAB.origin, kit.LOGIN)
THEIRS = "/api/prs"
PAGE = ".rv-page"


def put(values):
    s, d = api("PUT", "/api/settings", values)
    time.sleep(0.4)
    return s


def REQ_INIT(req):
    """An init script: one record's last request reads as window.__req says ({state, ago} in seconds, or null), set in
    what the page is answered, so a state the tracker ends by itself within a minute can be looked at."""
    return """window.__req = %s; (() => { const real = window.fetch;
      window.fetch = async (u, o) => {
        const got = await real(u, o), url = String(u);
        if (window.__req && /\/api\/prs\/.+\/\d+$/.test(url) && (!o || !o.method || o.method === 'GET') && got.ok) {
          const d = await got.clone().json(), r = d.requests || [];
          if (r.length) Object.assign(r[r.length - 1], { state: window.__req.state, at: Date.now() / 1000 - window.__req.ago });
          return new Response(JSON.stringify(d), { status: 200, headers: { 'Content-Type': 'application/json' } });
        }
        return got;
      }; })();""" % req


def tab(width=1440, mobile=False, **kw):
    return br.tab(width, 844 if mobile else 900, mobile=mobile, **kw)


def look(hash_, ready, width=1440, mobile=False, light=False, **kw):
    c = tab(width, mobile, light=light, **kw)
    br.load(c, hash_, ready)
    time.sleep(0.4)
    return c


def shot(c, name):
    c.shot(SHOTS / f"{name}.png")


def shared(c, label, region, allow_bad=(), light_too=True):
    """The checks every page passes, here and now: errors, sideways, contrast in both themes."""
    errs = [e for e in kit.page_errors(c, allow_bad) if not (allow_bad and "status of 404" in e)]  # an address it follows nothing at: the 404 it asked for
    check(f"{label}: no error, exception, CSP violation or failed request", not errs, errs)
    check(f"{label}: nothing scrolls sideways", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, innerWidth]"))
    for light in ((False, True) if light_too else (False,)):
        kit.set_theme(c, light)
        miss = kit.contrast(c, region)
        check(f"{label}: text is 4.5:1 or more ({'light' if light else 'dark'})", not miss, miss)
    kit.set_theme(c, False)


try:
    # ── 0. empty: nothing followed ──
    put({"feature_prs": True})
    LAB.gh(standin_gh.scenario({}, login="mira"))
    c = look("#/prs", "document.querySelector('.pr-list .empty')")
    check("#/prs with nothing followed: says so, and how to add one", c.js("document.querySelector('.pr-list .empty')?.innerText.includes('No pull request is being followed')") and c.js("!!document.querySelector('#pr-add')"))
    check("#/prs with nothing followed: How it stays up to date says nothing is asked", "Nothing is asked of GitHub" in (c.js("document.querySelector('.pr-side').innerText") or ""))
    shot(c, "empty-1440")
    shared(c, "#/prs empty", ".pr-list")
    br.close(c)
    c = look("#/", "document.querySelector('.rv-sec')")
    time.sleep(1)
    check("Home with nothing followed: no Pull requests section", c.js("(() => { const s = document.querySelector('.pr-home'); return !s || s.hidden; })()"))
    br.close(c)

    # ── 1. follow by its link, and a bad link ──
    c = look("#/prs", "document.querySelector('#pr-add')")
    c.click("#pr-add")
    c.type("https://example.com/not/a/pull")
    c.key("Enter")
    check("a bad link: says it isn't a pull request's link, and asks nothing", c.wait("document.querySelector('.pr-add-err:not([hidden])')?.innerText === \"That isn't a pull request's link.\"", 3)
)
    check("a bad link: the field is marked and keeps focus", c.js("document.activeElement.id === 'pr-add' && document.activeElement.getAttribute('aria-invalid') === 'true'"))
    LAB.gh(standin_gh.scenario({"github.com/saltmarsh/tidepool/150": standin_gh.pr(number=150, title="Tide alerts: one quiet ping a day")}, login="mira"))
    c.js("document.querySelector('#pr-add').value = ''")
    c.type("github.com/saltmarsh/tidepool/pull/150")
    c.key("Enter")
    check("a good link: opens its page", c.wait("location.hash === '#/pr/saltmarsh/tidepool/150'", 5), c.js("location.hash"))
    check("its page fills in once GitHub answers (the loop is asked at once)", c.wait("document.querySelector('.pr-title b')?.textContent === 'Tide alerts: one quiet ping a day'", 25), c.js("document.querySelector('.pr-page')?.innerText.slice(0, 200)"))
    check("…and says who made it: you added it by its link", "You added it by its link" in (c.js("document.querySelector('.pr-facts').innerText") or ""))
    shared(c, "a pull request followed by its link", ".pr-page")
    br.close(c)

    # ── the gallery ──
    LAB.stop()
    LAB.clear()
    LAB.state.mkdir(parents=True, exist_ok=True)
    seed_all()
    print(LAB.start())
    api("POST", "/api/settings/tour", {})
    put({"feature_prs": True})

    # ── 2. every screen at 1440 and 390, shared checks on each ──
    for name, hash_ in GALLERY:
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        ready = "document.querySelector('.pr-row, .pr-page .rv-line:not(:empty), .pr-list .empty, .pr-sheet, .pr-page .empty') && !document.querySelector('[aria-busy=true] .skel')" if hash_ != "#/" and not hash_.startswith("#/p/") else "document.querySelector('.pr-home .pr-row')"
        for width, mobile in ((1440, False), (390, True)):
            c = look(hash_, ready, width, mobile)
            time.sleep(0.6)
            shot(c, f"{key}-{width}")
            allow = (r"/api/prs/github\.com/saltmarsh/tidepool/999$",) if "999" in hash_ else ()
            shared(c, f"{name} at {width}", "#view", allow, light_too=width == 1440 or name in ("A check failed", "Pull requests"))
            if mobile:
                small = kit.small_targets(c, ".pr-list, .pr-page, .pr-home")
                check(f"{name} at 390: every target 44 px or more", not small, small)
            br.close(c)

    # What each page says, at 1440.
    says = {
        "#/pr/saltmarsh/tidepool/128": ("A check failed. It waits for you.", "Fix checks"),
        "#/pr/saltmarsh/tidepool/131": ("3 comments are open. It waits for you.", "Address 2 comments"),
        "#/pr/saltmarsh/tidepool/133": ("Changes were asked for. It waits for you.", "tomas asked for changes"),
        "#/pr/saltmarsh/atlas-notes/12": ("It has a conflict with its base. It waits for you.", "Resolve conflicts"),
        "#/pr/saltmarsh/atlas-notes/14": ("It is approved. Merging it is yours, on GitHub.", "Approved by tomas"),
        "#/pr/saltmarsh/harbor-api/7": ("It waits for a reviewer.", "Review"),
        "#/pr/saltmarsh/harbor-api/8": ("Its checks are running.", "Running"),
        "#/pr/saltmarsh/tidepool/135": ("", "through the orchestrator"),  # its session doesn't run: no agent "at work" on a guess
        "#/pr/saltmarsh/atlas-notes/15": ("A draft. Nothing waits for you.", "It is a draft"),
        "#/pr/saltmarsh/tidepool/120": ("Merged. This pull request is finished.", "Nothing is left to do here"),
        "#/pr/saltmarsh/atlas-notes/9": ("Closed without merging.", "You said why: wrong approach"),
        "#/pr/saltmarsh/harbor-api/5": ("Closed without merging.", "Why was it closed?"),
        "#/pr/saltmarsh/tidepool/118": ("You stopped tracking this pull request.", "Follow it again"),
        "#/pr/saltmarsh/harbor-api/4": ("can't be found on GitHub any more", "doesn't know this pull request any more"),
        "#/pr/saltmarsh/tidepool/999": ("That pull request isn't followed here.", "Follow it"),
        "#/pr/nothing": ("That pull request isn't followed here.", "That address names no pull request"),
        "#/pr/saltmarsh/atlas-notes/17": ("GitHub won't show this pull request to you now.", "won't show this pull request to you"),
        "#/pr/saltmarsh/tidepool/143": ("Someone else opened this pull request.", "Opened by drive-by-dev, not by you: the session only looked at it"),
        "#/pr/saltmarsh/harbor-api/144": ("It waits for a reviewer.", "No project here"),
        "#/pr/saltmarsh/tidepool/145": ("Your request didn't reach the session.", "Claude wasn't ready in that session within 90 seconds"),
        "#/pr/saltmarsh/tidepool/146": ("", "A request that waits for its session"),  # the tracker ends a queued request by itself: sent or failed by now
        "#/pr/saltmarsh/atlas-notes/147": ("A check failed. It waits for you.", "test · CI"),
        "#/pr/SaltMarsh/TidePool/142": ("It waits for a reviewer.", "SaltMarsh/TidePool #142"),
        "#/pr/SALTMARSH/TIDEPOOL/128": ("A check failed. It waits for you.", "Fix checks"),
    }
    for hash_, (line, also) in says.items():
        c = look(hash_, "document.querySelector('.pr-page .rv-line')?.textContent && !document.querySelector('.pr-page .rv-line .skel')")
        time.sleep(0.5)
        text = c.js("document.querySelector('.pr-page').innerText") or ""
        said = c.js("document.querySelector('.pr-page .rv-line').textContent") or ""
        check(f"{hash_}: says {line!r} and shows {also!r}", line in said and also in text and not re.search(r"at work|is fixing|can't be found", said if "17" in hash_ or "135" in hash_ else ""), [said, text[:300]])
        br.close(c)
    c = look("#/pr/saltmarsh/atlas-notes/147", "document.querySelector('.pr-check')")
    names = c.js("[...document.querySelectorAll('.pr-check code')].map(e => [e.textContent, e.dataset.check])") or []
    check("two checks of one name: each by its own key, the workflow beside the name", len(names) == 2 and len({k for _, k in names}) == 2 and {t for t, _ in names} == {"test · CI", "test · Nightly"}, names)
    br.close(c)
    c = look("#/pr/saltmarsh/tidepool/128", "document.querySelector('.pr-log figcaption')")
    check("the failed check's log says since when it fails", "failing since" in (c.js("document.querySelector('.pr-log figcaption').textContent") or ""), c.js("document.querySelector('.pr-log figcaption')?.textContent"))
    br.close(c)
    for n, path in ((128, "tidepool/128"), (144, "harbor-api/144")):
        rec = api("GET", f"/api/prs/github.com/saltmarsh/{path}")[1]
        want = (rec.get("pings") or {}).get("why") or (rec.get("pings") or {}).get("to") or "?"
        c = look(f"#/pr/saltmarsh/{path}", "document.querySelector('[data-said=pings]')")
        check(f"#{n}: one quiet line in the facts says where pings go, or why none can", want in (c.js("document.querySelector('[data-said=pings]')?.textContent") or ""), [want, c.js("document.querySelector('[data-said=pings]')?.textContent")])
        br.close(c)

    # The failed check's log, its marks, and only https links on github.com.
    c = look("#/pr/saltmarsh/tidepool/128", "document.querySelector('.pr-log pre')")
    check("the failed check: its log, the failing lines marked", c.js("document.querySelectorAll('.pr-log pre mark').length >= 2"), c.js("document.querySelector('.pr-log')?.innerText.slice(0, 200)"))
    links = c.js("[...document.querySelectorAll('#view a[target=_blank]')].map(a => [a.href, a.rel])") or []
    check("every outside link: https on github.com, rel=noopener noreferrer", links and all(h.startswith("https://github.com/") and r == "noopener noreferrer" for h, r in links), links)
    check("What happened: the hub's events, with times", c.js("document.querySelectorAll('.pr-tl').length >= 2"))
    check("Checks: the failed one first", (c.js("document.querySelector('.pr-check')?.className") or "").endswith("bad"))
    br.close(c)

    # Home: Needs you rows open their page; Pull requests after Finished, at most five, then more.
    c = look("#/", "document.querySelector('.pr-home .pr-row')")
    time.sleep(0.8)
    needs = c.js("[...document.querySelectorAll('[data-nav^=\"pr:\"]')].filter(e => !e.closest('.pr-home')).map(e => e.dataset.nav)") or []
    check("Home's Needs you: a row for each pull request that waits for you", len(needs) >= 5, needs)
    check("Home's Needs you: no sheet opened by itself for a pull request", not c.js("!!document.querySelector('.rv-sheet [data-key=fix]')"))
    check("Home: Pull requests shows five, then 'N more'", c.wait("document.querySelectorAll('.pr-home .pr-row').length === 5 && !!document.querySelector('.pr-home .pr-more')", 5), c.js("document.querySelector('.pr-home')?.innerText.slice(0, 200)"))
    count = c.js("document.querySelector('.rv-sec:not([hidden]) .n')?.textContent")
    check("Home: Needs you's count includes them", count and int(count) >= len(needs), [count, len(needs)])
    first = needs[0][3:] if needs else ""
    want = "#/pr/" + (first[len("github.com/"):] if first.startswith("github.com/") else first)
    c.js(f"document.querySelector('[data-nav=\"pr:{first}\"]').click()")
    check("a Needs you row opens the pull request's page", c.wait(f"location.hash === '{want}'", 4), [first, c.js("location.hash")])
    br.close(c)
    c = look("#/", "document.querySelector('.pr-home .pr-row')")
    c.js("document.activeElement.blur(); document.getElementById('view').focus()")
    c.key("4")
    check("key 4 on Home moves to Pull requests", (c.js("navKey") or "").startswith("pr:"), c.js("navKey"))
    c.key("Enter")
    check("…and Enter opens it", c.wait("location.hash.startsWith('#/pr/')", 3), c.js("location.hash"))
    br.close(c)

    # A project's page: its own pull requests, "All in tidepool".
    c = look("#/p/tidepool", "document.querySelector('.pr-home .pr-row')")
    rows = c.js("[...document.querySelectorAll('.pr-home .pr-row')].map(r => r.dataset.pr)") or []
    check("a project's page: only its own pull requests", rows and all("/tidepool/" in r for r in rows), rows)
    check("a project's page: 'All in tidepool' goes to #/prs/tidepool", c.js("document.querySelector('[data-key=prs-all]')?.getAttribute('href')") == "#/prs/tidepool")
    br.close(c)

    # g p, Go to, the key sheet.
    c = look("#/", "document.querySelector('.rv-sec')")
    c.js("document.activeElement.blur(); document.getElementById('view').focus()")
    c.key("g"); c.key("p")
    check("g p opens Pull requests", c.wait("location.hash === '#/prs'", 3), c.js("location.hash"))
    offers = kit.palette_offers(c, "Pull")
    check("Go to offers Pull requests", offers and any(o.startswith("Pull requests") for o in offers), offers)
    br.close(c)
    c = look("#/", "document.querySelector('.rv-sec')")
    time.sleep(1)
    offers = kit.palette_offers(c, "notifications page")
    check("Go to offers an open pull request by its title", offers and any("notifications page" in o for o in offers), offers)
    br.close(c)

    # History: 20, then Older.
    c = look("#/prs/atlas-notes", "document.querySelector('.pr-history')")
    check("History shows 20, then Older", c.wait("document.querySelectorAll('.pr-history .pr-row').length === 20 && !!document.querySelector('[data-key=pr-older]')", 5), c.js("document.querySelectorAll('.pr-history .pr-row').length"))
    c.click("[data-key=pr-older]")
    check("…Older shows the rest", c.wait("document.querySelectorAll('.pr-history .pr-row').length > 20", 3))
    check("…and the focus is on the first row it added, not on the page", c.js("document.activeElement === document.querySelectorAll('.pr-history .pr-row')[20]"), c.js("document.activeElement?.outerHTML.slice(0, 90)"))
    br.close(c)

    # ── 3b. the designer's first pass ──
    c = look("#/", "document.querySelector('.pr-home .pr-row')")
    time.sleep(0.8)
    marks = c.js("[...document.querySelectorAll('.pr-home .pr-sq')].map(e => { const b = e.getBoundingClientRect(); return [Math.round(b.width), Math.round(b.height)]; })") or []
    check("Home's Pull requests: every square mark 8 by 8, also beside a long title", marks and all(m == [8, 8] for m in marks), marks)
    check("Home's key hint names 4 while the section is there", "1 2 3 4" in (c.js("document.getElementById('status')?.innerText || document.querySelector('.status, #statusbar, footer')?.innerText") or ""), c.js("document.getElementById('status')?.innerText"))
    br.close(c)
    c = look("#/prs/harbor-api", "document.querySelector('.pr-history .pr-row')")
    gone = c.js("(() => { const r = document.querySelector('.pr-history [data-pr$=\"/harbor-api/4\"]'); return r && [r.querySelector('.pr-waits').textContent, r.getAttribute('aria-label')]; })()") or ["", ""]
    check("one GitHub no longer knows: its row and its name say 'Not on GitHub any more'", gone[0] == "Not on GitHub any more" and "Not on GitHub any more" in gone[1], gone)
    closed = c.js("(() => { const r = document.querySelector('.pr-history [data-pr$=\"/harbor-api/3\"]'); return r && [r.querySelector('.pr-waits').textContent, r.getAttribute('aria-label')]; })()") or ["", ""]
    check("a closed row with no why said: 'Closed without merging', in the row and its name", closed[0] == "Closed without merging" and "Closed without merging." in closed[1], closed)
    br.close(c)
    c = look("#/prs/atlas-notes", "document.querySelector('.pr-history .pr-row')")
    said = "(() => { const r = document.querySelector('.pr-history [data-pr$=\"/atlas-notes/9\"]'); return r && [r.querySelector('.pr-waits').textContent, r.getAttribute('aria-label')]; })()"
    check("a closed row once you said why: 'Closed: wrong approach', in the row and its name", c.wait(f"(({said}) || [''])[0] === 'Closed: wrong approach' && ({said})[1].includes('Closed: wrong approach.')", 6), c.js(said))
    br.close(c)
    c = look(f"#/pr/{HELD}/saltmarsh/harbor-api/10", "document.querySelector('.pr-page .rv-line')?.textContent")
    check("not checked yet: no wait named, Check now and Open on GitHub, no Review",
          c.js("document.querySelector('.pr-page .rv-line').textContent") == "Not checked yet." and "GitHub hasn't answered about this pull request yet" in (c.js("document.querySelector('.pr-sheet').innerText") or "")
          and c.js("!!document.querySelector('[data-key=check-sheet]') && !!document.querySelector('[data-key=github-sheet]') && !document.querySelector('[data-key=review]')"), c.js("document.querySelector('.pr-page')?.innerText.slice(0, 300)"))
    check("…and the status bar doesn't offer j k on a pull request's page", "move" not in (c.js("document.getElementById('status')?.innerText") or ""), c.js("document.getElementById('status')?.innerText"))
    br.close(c)
    c = look("#/pr/saltmarsh/harbor-api/4", "document.querySelector('.pr-facts')")
    check("not found: no Stop tracking", not c.js("!!document.querySelector('[data-key=stop]')"))
    br.close(c)
    c = look("#/pr/saltmarsh/tidepool/120", "document.querySelector('.pr-sheet .k')")
    check("merged with two checks: 'Both checks passed'", "Both checks passed" in (c.js("document.querySelector('.pr-sheet .k').textContent") or ""), c.js("document.querySelector('.pr-sheet .k')?.textContent"))
    br.close(c)
    c = look("#/pr/saltmarsh/tidepool/135", "document.querySelector('.pr-made')")
    check("made in a session the hub no longer has: one line", c.js("document.querySelector('.pr-made').innerText.trim()") == "A session the hub no longer has", c.js("document.querySelector('.pr-made')?.innerText"))
    br.close(c)
    c = look("#/pr/nothing", "document.querySelector('.pr-page .empty')")
    check("#/pr/nothing: no address pattern written out", "#/pr/<" not in (c.js("document.querySelector('.pr-page').innerText") or ""))
    br.close(c)
    # The phone: a plain 44 px icon in the top bar; the message field shows the whole message, caret at the end.
    c = look("#/pr/saltmarsh/atlas-notes/147", "document.querySelector('[data-key=fix]')", 390, True)
    gh = c.js("(() => { const e = document.querySelector('#top .pr-top-gh'), b = e.getBoundingClientRect(), s = getComputedStyle(e); return [Math.round(b.width), Math.round(b.height), s.borderTopWidth, s.backgroundColor, e.getAttribute('aria-label')]; })()") or []
    check("phone top bar: Open on GitHub is a plain 44 px icon button, no box, its name kept", gh[:3] == [44, 44, "0px"] and gh[3] in ("rgba(0, 0, 0, 0)", "transparent") and gh[4] == "Open on GitHub", gh)
    c.click("[data-key=fix]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 20", 5)
    time.sleep(0.3)
    field = c.js("(() => { const t = document.querySelector('.pr-msg textarea'); return [t.scrollHeight, t.clientHeight, t.selectionStart, t.value.length, innerHeight]; })()") or [1, 0, 0, 1, 1]
    check("phone message field: the whole message shows (up to half the screen), the caret at its end", (field[0] <= field[1] + 2 or field[1] >= field[4] / 2 - 4) and field[2] == field[3], field)
    shot(c, "fix-message-390")
    br.close(c)

    # ── 3. hostile names, from GitHub's data ──
    c = look("#/pr/saltmarsh/tidepool/140", "document.querySelector('.pr-cm')")
    probs = kit.hostile_ok(c, ".pr-page", kit.HOSTILE)
    check("hostile names in a title, comments and events: shown as text, nothing made of them", not probs, probs)
    br.close(c)
    c = look("#/prs/tidepool", "document.querySelector('.pr-row')")
    probs = kit.hostile_ok(c, ".pr-list", [kit.HOSTILE[4], kit.LONG_TITLE])
    check("hostile and 400-character titles in the list: text, clamped to two lines", not probs and c.js("(() => { const t = [...document.querySelectorAll('.pr-row .q-t')].find(e => e.textContent.length > 250); return !!t && t.getBoundingClientRect().height < 50; })()"), probs)
    br.close(c)

    # ── 4. Fix checks → read and edit → send → sent ──
    c = look("#/pr/saltmarsh/tidepool/128", "document.querySelector('[data-key=fix]')")
    c.click("[data-key=fix]")
    check("Fix checks: the message, with its To line and what goes with it", c.wait("document.querySelector('.pr-msg textarea')?.value.length > 20", 5)
          and "To a new session" in (c.js("document.querySelector('.pr-msg .to').textContent") or "") and c.js("!!document.querySelector('.pr-msg .to b')") and "fenced as text from outside" in (c.js("document.querySelector('.pr-att')?.textContent") or ""),
          c.js("document.querySelector('.pr-msg')?.innerText"))
    check("…and nothing was sent (only …/message was asked)", not [u for u in c.requests if u.endswith("/send")] and [u for u in c.requests if u.endswith("/message")])
    check("…the field has the focus", c.js("document.activeElement.tagName === 'TEXTAREA'"))
    got = kit.poll_keeps(c, ".pr-msg textarea", "page.update && page.update()", text=" Run the whole suite first.")
    check("typed words and the focus survive three polls", got is None, got)
    c.key("Escape")
    check("Esc cancels the message and puts the focus back on Fix checks", c.wait("!document.querySelector('.pr-msg') && document.activeElement?.dataset.key === 'fix'", 3), c.js("document.activeElement?.outerHTML.slice(0, 80)"))
    c.click("[data-key=fix]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 20", 5)
    c.js("(() => { const t = document.querySelector('.pr-msg textarea'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
    c.type(" Run the whole suite first.")
    shot(c, "fix-message-1440")
    got = kit.press_survives(c, "[data-key=send]", "page.update && page.update()", "!!document.querySelector('.or-said[data-said=sent]')", wait=0.5)
    check("Send, pressed across a poll: sent, and says so", got is None, got)
    check("…says where it went", "new" in (c.js("document.querySelector('.or-said')?.textContent") or "").lower(), c.js("document.querySelector('.or-said')?.textContent"))
    check("…and links its session once the hub knows it, without a reload", c.wait("!!document.querySelector('.or-said a[data-key=open-session]')", 15), c.js("document.querySelector('.or-said')?.outerHTML.slice(0, 300)"))
    sent = [u for u in c.requests if u.endswith("/send")]
    check("…one request to …/send, from the Send button", len(sent) == 1, sent)
    rec = api("GET", "/api/prs/github.com/saltmarsh/tidepool/128")[1]
    check("…the record holds the request with your words", rec.get("requests") and rec["requests"][-1]["kind"] == "fix", rec.get("requests"))
    shot(c, "fix-sent-1440")
    br.close(c)

    # ── 4b. what the tracker's review changed ──
    # A link on a host gh isn't signed in to: the server's sentence, the sign-in command under the field.
    c = look("#/prs", "document.querySelector('#pr-add')")
    c.click("#pr-add")
    c.type("https://git.example.org/saltmarsh/tidepool/pull/1")
    c.key("Enter")
    check("a link on a host gh isn't signed in to: refused with a sentence, the sign-in command under the field",
          c.wait("document.querySelector('.pr-add-err:not([hidden]) code')?.textContent === 'gh auth login --hostname git.example.org'", 5), c.js("document.querySelector('.pr-add-err')?.innerText"))
    files = len(list((LAB.state / "prs").glob("*__*__*__*.json")))
    c.js("document.querySelector('#pr-add').value = ''")
    c.type("https://github.com/SaltMarsh/TidePool/pull/128")
    c.key("Enter")
    check("a link in other letter case: the same record, no second one", c.wait("location.hash === '#/pr/saltmarsh/tidepool/128'", 5) and len(list((LAB.state / "prs").glob("*__*__*__*.json"))) == files, [c.js("location.hash"), files])
    br.close(c)
    # GitHub's own spelling in the rows' addresses.
    c = look("#/prs/tidepool", "document.querySelector('[data-pr=\"github.com/saltmarsh/tidepool/142\"]')")
    check("a row's address uses GitHub's own spelling, its id lower case", c.js("document.querySelector('[data-pr=\"github.com/saltmarsh/tidepool/142\"]').getAttribute('href')") == "#/pr/SaltMarsh/TidePool/142")
    # One set aside (not yours): only where a stopped one shows, never open, never under Needs you.
    check("one set aside (someone else's): in History, not in Open", c.js("!!document.querySelector('.pr-history [data-pr$=\"/143\"]') && !document.querySelector('.pr-main .rv-sec:not(.pr-history) [data-pr$=\"/143\"]')"))
    br.close(c)
    c = look("#/", "document.querySelector('.pr-home .pr-row')")
    time.sleep(0.8)
    check("…and not in Home's Needs you or Pull requests", not c.js("!!document.querySelector('[data-pr$=\"/143\"], [data-nav$=\"/143\"]')"))
    br.close(c)
    # Nothing can be sent: the backend's sentence, no Send.
    c = look("#/pr/saltmarsh/harbor-api/144", "document.querySelector('[data-key=review]')")
    c.click("[data-key=review]")
    check("a pull request of no project: the message step says why nothing can be sent, and offers no Send",
          c.wait("document.querySelector('[data-said=cant-send]')?.textContent.includes('belongs to no project here')", 5) and not c.js("!!document.querySelector('[data-key=send]')"), c.js("document.querySelector('.pr-sheet')?.innerText"))
    shot(c, "cant-send-1440")
    check("pass 2 must 3: a step that can't send takes the focus on its warning", c.js("document.activeElement?.dataset.said === 'cant-send'"), c.js("document.activeElement?.outerHTML.slice(0, 80)"))
    c.key("Escape")
    check("pass 2 must 3: …and Esc gives it back to the button that opened it", c.wait("document.activeElement?.dataset.key === 'review'", 3), c.js("document.activeElement?.outerHTML.slice(0, 80)"))
    br.close(c)
    # A request that failed says why, with the way to try again; one that waits follows the record when it goes.
    c = look("#/pr/saltmarsh/tidepool/145", "document.querySelector('[data-said=failed]')")
    check("a failed request: says why, and offers Try again", "Claude wasn't ready" in (c.js("document.querySelector('[data-said=failed]').textContent") or "") and c.js("!!document.querySelector('[data-key=try-again]')"))
    c.click("[data-key=try-again]")
    check("…Try again opens the message again", c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5))
    br.close(c)
    # The tracker ends a queued request by itself within a minute when its session doesn't take the words, so the
    # record's last request is set as the page reads it (window.__req: the state and age of the last request).
    c = tab(init=REQ_INIT("{ state: 'queued', ago: 5 }"))
    br.load(c, "#/pr/saltmarsh/tidepool/146", "document.querySelector('[data-said=queued]')")
    check("a request waiting for a resumed session: 'Waiting to send', not 'Sent'", "Waiting to send" in (c.js("document.querySelector('[data-said=queued]').textContent") or ""))
    check("…its buttons away while it waits to send", not c.js("!!document.querySelector('.pr-sheet [data-key=fix]')"))
    c.js("window.__req = { state: 'sent', ago: 5 }")
    check("…and once the record says it reached Claude, the page says Sent (the record, not the press)", c.wait("document.querySelector('[data-said=sent]')?.textContent.startsWith('Sent')", 12), c.js("document.querySelector('.pr-sheet')?.innerText"))
    check("…its session idle and the line 'It waits for you': the Sent line stays, Fix checks is back under it",
          "waits for you" in (c.js("document.querySelector('.pr-page .rv-line').textContent") or "") and c.wait("!!document.querySelector('[data-said=sent]') && !!document.querySelector('.pr-sheet [data-key=fix]')", 5), c.js("document.querySelector('.pr-sheet')?.innerText"))
    br.close(c)
    # Send pressed twice: sent once. A stopped tracker refuses a send, with its sentence.
    before = len(api("GET", "/api/prs/github.com/saltmarsh/harbor-api/8")[1].get("requests") or [])
    c = look("#/pr/saltmarsh/harbor-api/8", "document.querySelector('[data-key=review]')")
    c.click("[data-key=review]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
    c.js("(() => { const b = document.querySelector('[data-key=send]'); b.click(); b.click(); })()")
    c.wait("!!document.querySelector('.or-said')", 8)
    text = c.js("document.querySelector('.pr-msg textarea')?.value") or "Review it, please."
    reqs = api("GET", "/api/prs/github.com/saltmarsh/harbor-api/8")[1].get("requests") or []
    check("Send pressed twice: one request", len(reqs) == before + 1 and len([u for u in c.requests if u.endswith("/send")]) == 1, [before, len(reqs)])
    br.close(c)
    stamp = api("POST", "/api/prs/github.com/saltmarsh/harbor-api/9/message", {"kind": "review", "comments": []})[1].get("stamp")
    s1 = api("POST", "/api/prs/github.com/saltmarsh/harbor-api/9/send", {"kind": "review", "text": "Look at the berth list, please.", "comments": [], "stamp": stamp})
    s2 = api("POST", "/api/prs/github.com/saltmarsh/harbor-api/9/send", {"kind": "review", "text": "Look at the berth list, please.", "comments": [], "stamp": stamp})
    n9 = len(api("GET", "/api/prs/github.com/saltmarsh/harbor-api/9")[1].get("requests") or [])
    check("…and the same words twice within 5 s, straight to the server: the first answer, sent once", s1[0] == 200 and s1 == s2 and n9 == 1, [s1, s2, n9])
    c = look("#/pr/saltmarsh/tidepool/141", "document.querySelector('[data-key=review]')")
    c.click("[data-key=review]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
    api("POST", "/api/prs/github.com/saltmarsh/tidepool/141/stop", {})
    c.js("document.querySelector('[data-key=send]').click()")
    check("a stopped tracker refuses a send: its sentence shows", c.wait("document.querySelector('.pr-msg .or-warn')?.textContent.includes('You stopped tracking it')", 5), c.js("document.querySelector('.pr-sheet')?.innerText"))
    api("POST", "/api/prs/github.com/saltmarsh/tidepool/141/follow", {})
    br.close(c)

    # ── 4d. the second review ──
    # In the page: a recorder of what …/send carries, and a stand-in for the contract's stamp and its 409 until the
    # tracker's commit lands (…/message answers a stamp; a send can be refused as changed, or as merged).
    RECORD = """(() => { window.__sends = []; const real = window.fetch; window.__refuse = null;
      window.fetch = async (u, o) => {
        const url = String(u);
        if (url.endsWith('/send')) {
          window.__sends.push(JSON.parse(o.body));
          const r = window.__refuse; window.__refuse = null;
          if (r) return new Response(JSON.stringify(r.body), { status: r.status, headers: { 'Content-Type': 'application/json' } });
        }
        const got = await real(u, o);
        if (url.endsWith('/message') && got.ok) { const d = await got.clone().json(); (window.__stamps = window.__stamps || []).push(d.stamp); }
        return got;
      }; })()"""
    # M1: a tick changed under an open message asks it again; Send carries what is shown.
    c = look("#/pr/saltmarsh/tidepool/140", "document.querySelector('.pr-cm input')")
    c.js(RECORD)
    c.js("[...document.querySelectorAll('.pr-cm input')].find(i => !i.checked).click()")
    c.click("[data-key=address]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
    c.js("[...document.querySelectorAll('.pr-cm input')].filter(i => i.checked).slice(0, 2).forEach(i => i.click())")
    shown = "[...document.querySelectorAll('.pr-cm input')].filter(i => i.checked).map(i => i.dataset.key.slice(3))"
    check("M1 a tick changed with the message open: Send's count follows the ticks, once the message is asked again",
          c.wait(f"(() => {{ const b = document.querySelector('[data-key=send]'); return b && !b.disabled && b.textContent.includes(' · ' + ({shown}).length + ' comment'); }})()", 6), c.js("document.querySelector('[data-key=send]')?.textContent"))
    ids = c.js(shown) or []
    c.click("[data-key=send]")
    c.wait("!!document.querySelector('.or-said')", 8)
    check("pass 2 must 3: after Send is clicked the focus is on the Sent line", c.wait("document.activeElement?.classList.contains('or-said')", 3), c.js("document.activeElement?.tagName"))
    body = (c.js("window.__sends") or [{}])[-1]
    check("M1 …and Send carries the ticks shown and the stamp of the message shown, not the first ones", sorted(body.get("comments") or []) == sorted(ids) and bool(body.get("stamp")) and body.get("stamp") == (c.js("window.__stamps") or [None])[-1] and len(c.js("window.__stamps") or []) >= 2, [body, ids, c.js("window.__stamps")])
    br.close(c)
    # M3 and S8: a send refused as changed keeps the words, asks the message again, says so, and never resends itself.
    c = look("#/pr/saltmarsh/harbor-api/210", "document.querySelector('[data-key=review]')")
    c.js(RECORD)
    c.click("[data-key=review]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
    c.js("window.__refuse = { status: 409, body: { error: 'It changed.', changed: true } }")
    c.js("(() => { const t = document.querySelector('.pr-msg textarea'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
    c.type(" Look at the router first.")
    c.click("[data-key=send]")
    check("M3 refused as changed (409): one line says it changed, the typed words stay, the focus is in the field",
          c.wait("(document.querySelector('[data-said=msg-note]')?.textContent || '').includes('This pull request changed while you wrote. Read the message again, then send.')", 6)
          and "Look at the router first." in (c.js("document.querySelector('.pr-msg textarea').value") or "") and c.js("document.activeElement?.tagName === 'TEXTAREA'"), c.js("document.querySelector('.pr-msg')?.innerText"))
    time.sleep(2)
    check("M3 …the message was asked again, and nothing was resent by itself (S8: a session removed under the message is the same 409)", len(c.js("window.__sends") or []) == 1 and len(c.js("window.__stamps") or []) >= 2, [c.js("window.__sends"), c.js("window.__stamps")])
    c.click("[data-key=send]")
    check("M3 …pressed again, it goes, with the new stamp", c.wait("!!document.querySelector('.or-said')", 8) and (c.js("window.__sends") or [{}])[-1].get("stamp") == (c.js("window.__stamps") or [None])[-1], [c.js("window.__sends"), c.js("window.__stamps")])
    br.close(c)
    # M3: refused as merged: its sentence, the words not lost, also once the page turns merged.
    for n_, width, light in ((211, 1440, False), (212, 390, True)):
      c = tab(width, mobile=width < 500, light=light)
      br.load(c, f"#/pr/saltmarsh/harbor-api/{n_}", "document.querySelector('[data-key=review]')")
      c.js(RECORD)
      c.click("[data-key=review]")
      c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
      c.js("window.__refuse = { status: 400, body: { error: 'It is merged: nothing more goes to an agent for it.' } }")
      c.js("(() => { const t = document.querySelector('.pr-msg textarea'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
      c.type(" Keep these words.")
      c.click("[data-key=send]")
      check("M3 refused as merged: the refusal's sentence shows, the words stay", c.wait("(document.querySelector('[data-said=msg-note]')?.textContent || '').includes('It is merged')", 5) and "Keep these words." in (c.js("document.querySelector('.pr-msg textarea').value") or ""))
      path = LAB.state / "prs" / f"github.com__saltmarsh__harbor-api__{n_}.json"
      r = json.loads(path.read_text())
      r.update(state="merged", ended_at=time.time())
      path.write_text(json.dumps(r, indent=1))
      c.js("document.activeElement.blur()")
      check("M3 …and once the page turns merged, the words are still there, said as not sent", c.wait("(document.querySelector('[data-said=unsent]')?.innerText || '').includes('Keep these words.')", 12), c.js("document.querySelector('.pr-sheet')?.innerText"))
      geo = c.js("(() => { const s = document.querySelector('.pr-unsent > span').getBoundingClientRect(), p = document.querySelector('.pr-unsent pre').getBoundingClientRect(); return { sw: s.width, sb: s.bottom, pt: p.top, pr: p.right, box: document.querySelector('.pr-unsent').getBoundingClientRect().right }; })()") or {}
      check(f"pass 2 must 1 ({width}): 'Your words, not sent' reads as a sentence, its words below it, inside the notice", geo.get("sw", 0) > 200 and geo.get("pt", 0) >= geo.get("sb", 1e9) - 1 and geo.get("pr", 1e9) <= geo.get("box", 0) + 1, geo)
      c.js("document.querySelector('.pr-unsent').scrollIntoView({block: 'center'})")
      kit.set_theme(c, light)
      time.sleep(0.3)
      shot(c, f"words-not-sent-{width}-{'light' if light else 'dark'}")
      br.close(c)
    # M2: never a page with no buttons.
    for path_, label, req in (("tidepool/148", "a request queued 26 hours ago", "{ state: 'queued', ago: 93600 }"), ("tidepool/145", "a request that failed", "null")):
        c = tab(init=REQ_INIT(req))
        br.load(c, f"#/pr/saltmarsh/{path_}", "document.querySelector('.pr-sheet')")
        check(f"M2 {label}: the buttons are there, under its line", c.wait("!!document.querySelector('.pr-sheet [data-key=fix]') && !!document.querySelector('.pr-sheet [data-said]')", 5), c.js("document.querySelector('.pr-sheet')?.innerText"))
        br.close(c)
    # Pass 2 must 4: a request the hub lost track of is said as unknown, not as not sent.
    for path_, label, req in (("tidepool/148", "queued 26 hours ago", "{ state: 'queued', ago: 93600 }"), ("tidepool/146", "lost track of (the tracker's own words)", "null")):
        c = tab(init=REQ_INIT(req))
        br.load(c, f"#/pr/saltmarsh/{path_}", "document.querySelector('.pr-sheet [data-said]')")
        check(f"pass 2 must 4: a request {label}: 'may not have reached', 'Not confirmed, HH:MM' and Try again",
              c.wait("(document.querySelector('.pr-page .rv-line')?.textContent || '').includes('Your request may not have reached the session.') && (document.querySelector('[data-said=unsure]')?.textContent || '').startsWith('Not confirmed, ') && !!document.querySelector('[data-said=unsure] [data-key=try-again]')", 15),
              [c.js("document.querySelector('.pr-page .rv-line')?.textContent"), c.js("document.querySelector('.pr-sheet [data-said]')?.textContent")])
        br.close(c)
    c = look("#/pr/saltmarsh/tidepool/145", "document.querySelector('[data-said=failed]')")
    check("pass 2 must 4: …but a request that wasn't sent still says Not sent", (c.js("document.querySelector('[data-said=failed]').textContent") or "").startswith("Not sent") and "may not have" not in (c.js("document.querySelector('.pr-page .rv-line')?.textContent") or ""))
    br.close(c)
    # S7: under the leading sheet, a quiet line for each other thing that waits.
    c = look("#/pr/saltmarsh/harbor-api/149", "document.querySelector('[data-key=fix]')")
    check("S7 a failed check with a conflict, comments and changes asked for: a line and a button for each",
          c.js("['also-conflicts', 'also-comments', 'also-review'].every(k => !!document.querySelector(`[data-key=${k}]`))") and "11 comments are open" in (c.js("document.querySelector('.pr-also').innerText") or ""), c.js("document.querySelector('.pr-sheet')?.innerText"))
    c.click("[data-key=also-conflicts]")
    check("S7 …each opens its own message step", c.wait("!!document.querySelector('#pr-msg-conflicts')", 5))
    c.key("Escape")
    check("pass 2 must 3: Esc from a step an Also link opened gives the focus back to that link", c.wait("document.activeElement?.dataset.key === 'also-conflicts'", 3), c.js("document.activeElement?.outerHTML.slice(0, 80)"))
    n_msg = len([u for u in c.requests if u.endswith("/message")])
    check("pass 2 must 2: the comments line says 'Show them'", c.js("document.querySelector('[data-key=also-comments]')?.textContent") == "Show them", c.js("document.querySelector('[data-key=also-comments]')?.textContent"))
    c.click("[data-key=also-comments]")
    check("pass 2 must 2: Show them makes the comments sheet lead, to tick, its h2 focused, and asks for no message",
          c.wait("document.activeElement?.id === 'pr-sheet-h' && document.activeElement.textContent === 'Address the comments you tick' && document.querySelectorAll('.pr-cm input').length === 11 && !!document.querySelector('[data-key=address]')", 4)
          and not c.js("!!document.querySelector('.pr-msg')") and len([u for u in c.requests if u.endswith("/message")]) == n_msg, c.js("document.querySelector('.pr-sheet')?.innerText.slice(0, 300)"))
    check("pass 2 must 2: …and the failed check is now 'Also: a check failed · Fix checks' under it", "Also: a check failed" in (c.js("document.querySelector('.pr-also')?.innerText") or "") and c.js("!!document.querySelector('[data-key=also-fix]')"), c.js("document.querySelector('.pr-also')?.innerText"))
    shot(c, "show-them-1440")
    br.close(c)
    # A failed check whose log hasn't come: no empty log box, and an open message follows the backend's words.
    c = look("#/pr/saltmarsh/harbor-api/150", "document.querySelector('[data-key=fix]')")
    check("a failed check with no log yet: a line says so, and no empty log box", c.wait("!!document.querySelector('[data-said=no-log]')", 5) and not c.js("[...document.querySelectorAll('.pr-page pre.txt')].some(p => !p.textContent.trim())"), c.js("document.querySelector('.pr-checks')?.innerText"))
    c.click("[data-key=fix]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 10", 5)
    before = c.js("document.querySelector('.pr-msg textarea').value") or ""
    path = LAB.state / "prs" / "github.com__saltmarsh__harbor-api__150.json"
    r = json.loads(path.read_text())
    r["checks"][0].update(log="E   KeyError: 'berth'", log_tries=1)
    path.write_text(json.dumps(r, indent=1))
    check("…its log arrives with the message open and untouched: the message takes the backend's new words, in place", "couldn't fetch" in before and c.wait("(document.querySelector('.pr-msg textarea')?.value || '').includes('Its log is attached') && document.activeElement?.tagName === 'TEXTAREA'", 15), [before[:90], c.js("document.querySelector('.pr-msg textarea')?.value.slice(0, 90)")])
    br.close(c)
    # A part that is a dot or a slash never reaches the server.
    for bad in ("#/pr/saltmarsh/../128", "#/pr/salt%2Fmarsh/tidepool/128", "#/pr/./tidepool/128"):
        c = look(bad, "document.querySelector('.pr-page .empty')")
        asked = [u for u in c.requests if "/api/prs/" in u]
        check(f"note: {bad} is no such address, and asks the server nothing", "That address names no pull request" in (c.js("document.querySelector('.pr-page').innerText") or "") and not asked, asked)
        br.close(c)

    # ── 5. tick comments → address ──
    c = look("#/pr/saltmarsh/tidepool/131", "document.querySelector('.pr-cm')")
    ticks = c.js("[...document.querySelectorAll('.pr-cm input')].map(i => [i.dataset.key, i.checked])") or []
    check("comments: those with write access ticked, the one without unticked and tagged", ticks == [["cm:r501", True], ["cm:r502", False], ["cm:c601", True]]
          and "No write access" in (c.js("document.querySelectorAll('.pr-cm')[1].innerText") or ""), ticks)
    c.click("[data-key='cm:c601']")
    check("unticking one: the button says so at once", c.wait("document.querySelector('[data-key=address]').textContent === 'Address 1 comment'", 2), c.js("document.querySelector('[data-key=address]').textContent"))
    c.js("page.update && page.update()")
    time.sleep(0.5)
    check("…and a poll keeps the ticks", c.js("[...document.querySelectorAll('.pr-cm input')].map(i => i.checked).join()") == "true,false,false")
    c.click("[data-key='cm:r502']")
    c.click("[data-key=address]")
    c.wait("document.querySelector('.pr-msg textarea')?.value.length > 20", 5)
    msg = [u for u in c.requests if u.endswith("/message")]
    check("Address 2 comments: the message names 2", "2 comments" in (c.js("document.querySelector('.pr-msg textarea').value") or ""), c.js("document.querySelector('.pr-msg textarea')?.value"))
    c.js("document.querySelector('.pr-msg textarea').focus()")
    c.key("Enter", 4)  # ⌘↵
    check("⌘↵ sends", c.wait("!!document.querySelector('.or-said[data-said=sent]')", 5))
    check("pass 2 must 3: after ⌘↵ the focus is on the Sent line, not the page", c.wait("document.activeElement?.classList.contains('or-said')", 3), c.js("document.activeElement?.tagName"))
    rec = api("GET", "/api/prs/github.com/saltmarsh/tidepool/131")[1]
    check("…with the two ticked comments", (rec.get("requests") or [{}])[-1].get("comments") == ["r501", "r502"], rec.get("requests"))
    br.close(c)

    # ── 6. stop tracking → undo ──
    c = look("#/pr/saltmarsh/harbor-api/7", "document.querySelector('[data-key=stop]')")
    c.click("[data-key=stop]")
    check("Stop tracking: says so, offers Undo, focus on it", c.wait("document.activeElement?.dataset.key === 'undo-stop'", 4) and "You stopped tracking" in (c.js("document.querySelector('.pr-page .rv-line').textContent") or ""))
    check("…the record is stopped", bool(api("GET", "/api/prs/github.com/saltmarsh/harbor-api/7")[1].get("stopped")))
    c.key("Enter")
    check("Undo: followed again", c.wait("!!document.querySelector('[data-key=stop]')", 4) and not api("GET", "/api/prs/github.com/saltmarsh/harbor-api/7")[1].get("stopped"))
    br.close(c)

    # ── 7. closed: why, saved; and skipped ──
    c = look("#/pr/saltmarsh/harbor-api/5", "document.querySelector('.pr-why')")
    check("closed: Save waits for a reason", c.js("document.querySelector('[data-key=why-save]').disabled"))
    c.click("[data-key='why:not-needed']")
    c.click("[data-key=why-words]")
    c.type("The admin tools moved to the command line.")
    got = kit.poll_keeps(c, "[data-key=why-words]", "page.update && page.update()", text=" For good.")
    check("own words survive polls", got is None, got)
    c.click("[data-key=why-save]")
    check("Save: says what you said", c.wait("document.querySelector('.or-said[data-said=why]')?.textContent.includes('not needed any more')", 4), c.js("document.querySelector('.pr-sheet')?.innerText"))
    check("…without a stop after the closing quote", "”." not in (c.js("document.querySelector('.or-said[data-said=why]').textContent") or ""), c.js("document.querySelector('.or-said[data-said=why]')?.textContent"))
    why = api("GET", "/api/prs/github.com/saltmarsh/harbor-api/5")[1].get("why") or {}
    check("…kept: the reason and your words", why.get("reason") == "not-needed" and "command line" in why.get("words", ""), why)
    br.close(c)
    c = look("#/pr/saltmarsh/harbor-api/3", "document.querySelector('.pr-why')")
    c.click("[data-key=why-skip]")
    check("Skip: says you skipped", c.wait("document.querySelector('.or-said[data-said=why]')?.textContent.includes('skipped')", 4))
    check("…kept as skip", (api("GET", "/api/prs/github.com/saltmarsh/harbor-api/3")[1].get("why") or {}).get("reason") == "skip")
    br.close(c)

    # ── 8. check now; then GitHub offline, signed out, no gh ──
    calls_before = len(standin_gh.graphql_calls(LAB.dir / "gh-calls.log"))
    c = look("#/pr/saltmarsh/harbor-api/7", "document.querySelector('[data-key=check]')")
    c.click("[data-key=check]")
    check("Check now: GitHub is asked", kit.waited(lambda: len(standin_gh.graphql_calls(LAB.dir / "gh-calls.log")) > calls_before, 15))
    check("note: the facts' Check now ends within 7 s ('No change' or Check now), not busy", c.wait("(() => { const b = document.querySelector('[data-key=check]'); return b && b.getAttribute('aria-busy') !== 'true' && /^(No change|Check now)$/.test(b.textContent); })()", 7), c.js("document.querySelector('[data-key=check]')?.outerHTML"))
    br.close(c)
    mirror(mode="offline")
    api("POST", "/api/prs/github.com/saltmarsh/harbor-api/7/check", {})
    kit.waited(lambda: api("GET", "/api/prs/github.com/saltmarsh/harbor-api/7")[1].get("said") == "offline", 20)
    for width, mobile in ((1440, False), (390, True)):
        c = look("#/pr/saltmarsh/harbor-api/7", "document.querySelector('.pr-fail .fail-line')")
        check(f"GitHub offline ({width}): the page says so once, with Check now, and what it last said", c.wait("(document.querySelector('.pr-fail')?.innerText || '').includes(\"can't be reached\") && document.querySelectorAll('.pr-page .fail-line').length === 1 && !!document.querySelector('.pr-fail [data-key=check-now]')", 6),
              c.js("[...document.querySelectorAll('.pr-page .fail-line')].map(e => e.innerText.slice(0, 80))"))
        shot(c, f"offline-{width}")
        shared(c, f"offline at {width}", ".pr-page", light_too=False)
        br.close(c)
    c = look("#/prs", "document.querySelector('.pr-row')")
    time.sleep(0.5)
    check("GitHub offline: #/prs says so once", c.wait("(document.querySelector('.pr-main').innerText.match(/can't be reached/g) || []).length === 1", 8), c.js("document.querySelector('.pr-main')?.innerText.slice(0, 200)"))
    before_n = len([u for u in c.requests if u.endswith("/check")])
    c.click(".pr-main [data-key=check-now]")
    if not kit.waited(lambda: len([u for u in c.requests if u.endswith("/check")]) > before_n, 3):
        c.click(".pr-main [data-key=check-now]")
    time.sleep(3)
    posted = [u for u in c.requests if u.endswith("/check")][before_n:]
    check("note: Check now on #/prs asks once per host, not once per pull request", 1 <= len(posted) <= 2, posted)
    br.close(c)
    mirror(mode="signed-out")
    api("POST", "/api/prs/github.com/saltmarsh/harbor-api/7/check", {})
    kit.waited(lambda: api("GET", "/api/prs/github.com/saltmarsh/harbor-api/7")[1].get("said") == "signed-out", 20)
    c = look("#/pr/saltmarsh/harbor-api/7", "document.querySelector('.pr-fail .fail-line')")
    check("signed out: says so, with gh auth login", "gh auth login" in (c.js("document.querySelector('.pr-fail').innerText") or ""), c.js("document.querySelector('.pr-fail')?.innerText"))
    check("…one name for the action: Check now, never Check again", "Check again" not in (c.js("document.querySelector('.pr-page').innerText") or "") and "Check now" in (c.js("document.querySelector('.pr-fail').innerText") or ""))
    shot(c, "signed-out-1440")
    br.close(c)
    mirror()
    api("POST", "/api/prs/github.com/saltmarsh/harbor-api/7/check", {})
    kit.waited(lambda: api("GET", "/api/prs/github.com/saltmarsh/harbor-api/7")[1].get("said") == "ok", 20)
    # S6: one other host signed out: a quiet line naming it; github.com's own word stays as it is.
    mirror(hosts={HELD: "signed-out"})
    api("POST", f"/api/prs/{HELD}/saltmarsh/harbor-api/10/check", {})
    kit.waited(lambda: api("GET", f"/api/prs/{HELD}/saltmarsh/harbor-api/10")[1].get("said") == "signed-out", 20)
    c = look("#/prs", "document.querySelector('.pr-row')")
    check("S6 one other host signed out: '<host> isn't signed in' with its command, and not 'the GitHub command line isn't signed in'",
          c.wait(f"(document.querySelector('[data-host=\"{HELD}\"]')?.innerText || '').includes('gh auth login --hostname {HELD}')", 8) and "command line isn't signed in" not in (c.js("document.querySelector('.pr-main').innerText") or ""), c.js("document.querySelector('.pr-main')?.innerText.slice(0, 300)"))
    br.close(c)
    mirror()

    # ── 9. loading, slow and failed ──
    slow = "const _pf = window.fetch; window.fetch = (u, o) => /\\/api\\/prs/.test(String(u)) ? new Promise((ok, no) => setTimeout(() => _pf(u, o).then(ok, no), 2500)) : _pf(u, o);"
    c = tab(init=slow)
    br.load(c, "#/prs", "document.querySelector('.pr-list')")
    check("slow: a skeleton while #/prs loads", c.js("!!document.querySelector('.pr-list [aria-busy=true] .skel')"))
    check("…then the rows", c.wait("!!document.querySelector('.pr-row')", 8))
    br.close(c)
    c = tab(init=slow)
    br.load(c, "#/pr/saltmarsh/tidepool/128", "document.querySelector('.pr-page')")
    check("slow: a skeleton while a pull request loads", c.js("!!document.querySelector('.pr-page .skel')"))
    shot(c, "loading-1440")
    check("…then the page", c.wait("!!document.querySelector('.pr-sheet')", 8))
    br.close(c)
    fail = "const _pf = window.fetch; window.fetch = (u, o) => /\\/api\\/prs/.test(String(u)) && !window._prsOk ? Promise.resolve(new Response(JSON.stringify({error: 'The hub couldn\\'t read its records.'}), {status: 500, headers: {'Content-Type': 'application/json'}})) : _pf(u, o);"
    c = tab(init=fail)
    br.load(c, "#/prs", "document.querySelector('.pr-list .fail-line')")
    check("failed: #/prs says it didn't load, with Try again", c.wait("(document.querySelector('.pr-list .fail-line')?.innerText || '').includes(\"didn't load\") && !!document.querySelector('[data-key=retry]')", 8),
          [c.js("document.querySelector('.pr-list')?.innerText.slice(0, 200)"), c.requests[-4:], kit.page_errors(c)])
    shot(c, "failed-1440")
    c.js("window._prsOk = true")
    c.click("[data-key=retry]")
    check("…Try again loads it", c.wait("!!document.querySelector('.pr-row')", 6))
    br.close(c)

    # ── 10. keyboard: every control reached, focus shows ──
    for hash_, region in (("#/prs", ".pr-list"), ("#/pr/saltmarsh/tidepool/131", ".pr-page"), ("#/pr/saltmarsh/atlas-notes/9", ".pr-page")):
        c = look(hash_, f"document.querySelector('{region} .pr-row, {region} .pr-sheet, {region} .rv-sheet')")
        got = kit.keyboard_reach(c, region)
        check(f"{hash_}: every control reached by Tab, focus shows", not got["missed"] and not got["unseen"], got)
        br.close(c)

    # ── 11. reduced motion: nothing moves ──
    c = tab(reduce=True)
    br.load(c, "#/pr/saltmarsh/tidepool/128", "document.querySelector('[data-key=fix]')")
    c.click("[data-key=review]")
    c.wait("document.querySelector('.pr-msg textarea')", 5)
    moving = kit.still_motion(c, ".pr-page")
    check("reduced motion: nothing in the page is moving", not moving, moving)
    br.close(c)

    # ── 12. the session panel's tab and the sidebar line ──
    s, made = api("POST", "/api/sessions", {"project": "tidepool", "tasks": ["Moon phase widget"]})
    sid = (made.get("ids") or [None])[0]
    check("a lab session to hold a pull request", s == 200 and sid, made)
    if sid:
        path = LAB.state / "prs" / "github.com__saltmarsh__tidepool__128.json"
        r = json.loads(path.read_text()); r["sessions"] = [sid]; path.write_text(json.dumps(r))
        kit.waited(lambda: any(x.get("prs") for x in api("GET", "/api/state")[1].get("sessions", []) if x.get("id") == sid), 10)
        c = look("#/", "true")
        c.js(f"localStorage.setItem('sidePanel', JSON.stringify('pr')); localStorage.setItem('panelBy', JSON.stringify({{ '{sid}': {{ on: true, w: 420 }} }}))")
        br.load(c, f"#/s/{sid}", "document.querySelector('.sp-tabs')")
        check("the session panel: a Pull request tab, chosen", c.wait("document.querySelector('[data-key=\"sp:pr\"]')?.getAttribute('aria-selected') === 'true'", 8), c.js("[...document.querySelectorAll('.sp-tab')].map(t => t.dataset.panel)"))
        check("…which says where it stands, its checks and comments", c.wait("/fixing a check|A check failed/.test(document.querySelector('.pr-panel-line')?.textContent || '') && document.querySelectorAll('.pr-panel .pr-check').length === 2 && /Comments/.test(document.querySelector('.pr-panel').innerText)", 8), c.js("document.querySelector('.pr-panel')?.innerText.slice(0, 200)"))
        shot(c, "panel-1440")
        c.click("[data-key=panel-fix]")
        check("…Fix checks goes to the page with the message open", c.wait("location.hash === '#/pr/saltmarsh/tidepool/128' && !!document.querySelector('.pr-msg textarea, .pr-msg [data-said=cant-send]')", 8), c.js("location.hash"))
        br.close(c)
    c = look("#/", "true")
    words = c.js("""[hubPrs.line({prs: [{id: 'github.com/saltmarsh/tidepool/128', number: 128, state: 'open', waits: {for: 'you', why: 'a check failed'}}]}),
                     hubPrs.line({prs: [{id: 'x/a/b/7', number: 7, state: 'open', waits: {for: 'reviewer', why: 'a review'}}]}),
                     hubPrs.line({prs: [{id: 'x/a/b/7', number: 7, state: 'merged', waits: {for: 'merged'}}]})]""")
    check("the sidebar line's words", words == ["Done · PR #128: a check failed", "Done · PR #7 open", "Done · PR #7 merged"], words)
    br.close(c)

    # ── 13. the settings answer late: never Home's page under a pull request's address ──
    bad = kit.settings_late(br, "#/pr/saltmarsh/tidepool/128", "!document.querySelector('.pr-page, .pr-wait') && document.querySelector('#view .rv-sec') ? 'not this page' : ''", "!!document.querySelector('.pr-sheet')")
    check("settings late: a pull request's page never draws something else first", not bad, bad)
    bad = kit.settings_late(br, "#/prs", "!document.querySelector('.pr-list, .pr-wait') && document.querySelector('#view .rv-sec') ? 'not this page' : ''", "!!document.querySelector('.pr-row')")
    check("settings late: #/prs never draws something else first", not bad, bad)

    # ── 14. the switch off: no request, no trace, no key ──
    put({"feature_prs": False})
    out = kit.off_trace(br, ["#/", "#/p/tidepool", "#/prs", "#/pr/saltmarsh/tidepool/128"], [r"/api/prs"], [".pr-row", ".pr-home:not([hidden])", ".pr-page", ".pr-list", "[data-pr]"], loads=2)
    check("off: no request to /api/prs on any page", not out["asked"], out["asked"])
    check("off: no trace on Home, a project, or a pull request's address (Home instead)", not out["seen"], out["seen"])
    check("off: no error", not out["errors"], out["errors"])
    c = look("#/", "document.querySelector('.rv-sec')")
    went = kit.keys_lead_nowhere(br, c, [["g", "p"]], ["#/prs", "#/pr/"])
    check("off: g p leads nowhere", not went, went)
    offers = kit.palette_offers(c, "Pull requests")
    check("off: Go to offers no pull request", not any(o.startswith("Pull requests") for o in (offers or [])), offers)
    br.close(c)
    put({"feature_prs": True})
finally:
    br.stop()
    LAB.stop()
    LAB.clear()
    if not started:
        print(LAB.start())

print(f"\n{'ALL PASS' if not failures else f'{failures} FAILED'}  (shots in {SHOTS})")
sys.exit(1 if failures else 0)
