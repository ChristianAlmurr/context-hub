#!/usr/bin/env python3
"""A project's links, for the iPhone app's Project page: each repo's https address in GET p/<name>/home (repos[].url),
and the profile's website (site), how it is checked, kept and taken away.

In this process only, on a made-up home in a temporary folder: it runs itself again with HOME and the six HUB_*
variables pointing there (the kit is this repo's own, only read), so it never reads or writes the installed hub. No server, no tmux, no Claude.
Run: /usr/bin/python3 tests/project_links_check.py
"""
import json, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent

if os.environ.get("PROJECT_LINKS_LAB") is None:
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="project-links-")))
    for folder in ("home", "state", "jobs"):
        (root / folder).mkdir()
    (root / "config.json").write_text("{}")
    env = {**os.environ, "HOME": str(root / "home"), "PROJECT_LINKS_LAB": str(root), "HUB_PORT": "8899", "HUB_STATE": str(root / "state"),
           "HUB_TMUX": "agent-hub-links", "HUB_CONFIG": str(root / "config.json"), "HUB_KIT": str(HUB.parent / "agent-memory-kit"), "HUB_JOBS": str(root / "jobs")}
    done = subprocess.run([sys.executable, __file__], env=env, cwd=HUB)
    subprocess.run(["rm", "-rf", str(root)])
    sys.exit(done.returncode)

sys.path.insert(0, str(HUB))
import hub_data as hub
from hub_base import Refused

ROOT = Path(os.environ["PROJECT_LINKS_LAB"])
assert str(hub.HOME).startswith(str(ROOT)) and str(hub.STATE).startswith(str(ROOT)), "the lab must not be the installed hub"
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:400]}]"), flush=True)
    fails += 0 if ok else 1


def refused(call):
    try:
        call()
    except Refused as error:
        return str(error)
    return None


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


# ── a made-up project: a store and two repos ──
store = hub.STORES / "tidepool"
store.mkdir(parents=True)
(store / "ORG.md").write_text("# tidepool\n")
repos = []
for name, remote in (("tidepool", "git@github.com:tidepool-labs/tidepool.git"), ("tidepool-web", "https://deploy:s3cret@gitlab.example.com/tide/web.git"), ("tidepool-local", None)):
    folder = ROOT / "home" / "projects" / name
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "Start")
    if remote:
        git(folder, "remote", "add", "origin", remote)
    repos.append(folder)
hub.repos_of = lambda s: list(repos) if s == store else []

# ── repos[].url ──
home = hub.home_of("tidepool", web=True)
urls = {r["name"]: r.get("url") for r in home["repos"]}
check("a git@ remote becomes its https address", urls.get("tidepool") == "https://github.com/tidepool-labs/tidepool", urls)
check("an https remote keeps no name or token", urls.get("tidepool-web") == "https://gitlab.example.com/tide/web", urls)
check("a repo with no remote has no url at all", "url" not in next(r for r in home["repos"] if r["name"] == "tidepool-local"), home["repos"])
check("without web (Home's platform() reads every project) no repo gets a url", all("url" not in r for r in hub.home_of("tidepool")["repos"]))
check("repo_overview itself stays without it", "url" not in hub.repo_overview(str(repos[0])))
git(repos[0], "remote", "set-url", "origin", str(repos[1]))
check("a remote that is a folder on disk gives no url", "url" not in next(r for r in hub.home_of("tidepool", web=True)["repos"] if r["name"] == "tidepool"))

# ── the branch of a repo with no commits, and of a detached one ──
empty = ROOT / "home" / "projects" / "tidepool-empty"
empty.mkdir(parents=True)
git(empty, "init", "-q", "-b", "main")
seen = hub.repo_overview(str(empty))
check("a repo with no commits has an empty branch, not detached", seen["branch"] == "" and seen["commits"] == [], seen)
git(repos[2], "checkout", "-q", "--detach")
check("a repo with a detached HEAD still reads detached", hub.repo_overview(str(repos[2]))["branch"] == "detached", hub.repo_overview(str(repos[2])))
check("a repo on a branch reads its name", hub.repo_overview(str(repos[1]))["branch"] == "main")

# ── the profile's site ──
check("a project with no profile has no site", hub.profile_of("tidepool")["site"] is None)
hub.set_profile("tidepool", {"display": "Tide Pool", "icon": None, "site": "https://Tidepool.Example.com/start?x=1"})
check("an https site is kept, its host in lower case", hub.profile_of("tidepool")["site"] == "https://tidepool.example.com/start?x=1", hub.profile_of("tidepool"))
hub.set_profile("tidepool", {"display": "Tide Pool 2", "icon": {"kind": "letter", "value": "", "color": "#8fb0ff"}})
p = hub.profile_of("tidepool")
check("a save without site (the Mac's settings dialog before this, or a rename) keeps the site", p["site"] == "https://tidepool.example.com/start?x=1" and p["display"] == "Tide Pool 2" and p["icon"]["kind"] == "letter", p)
hub.set_profile("tidepool", {"site": "https://tidepool.example.com"})
p = hub.profile_of("tidepool")
check("a save of the site alone (the app) keeps the name and the icon", p["display"] == "Tide Pool 2" and p["icon"] and p["icon"]["kind"] == "letter" and p["site"] == "https://tidepool.example.com", p)
for bad in ("http://tidepool.example.com", "javascript:alert(1)", "https://", "https://localhost", "https://a b.com", "ftp://tidepool.example.com",
            "https://user:pw@tidepool.example.com", "https://tidepool.example.com/" + "x" * 200, "tidepool.example.com", 42, ["https://x.com"]):
    said = refused(lambda: hub.set_profile("tidepool", {"site": bad}))
    check(f"refused, in words: {str(bad)[:40]!r}", said and ("https://" in said or "web address" in said), said)
check("…and a refused site leaves the one there", hub.profile_of("tidepool")["site"] == "https://tidepool.example.com")
hub.set_profile("tidepool", {"site": ""})
check("an empty site takes it away", hub.profile_of("tidepool")["site"] is None and "site" not in json.loads((hub.PROFILES / "tidepool.json").read_text()))
hub.set_profile("tidepool", {"site": "https://tidepool.example.com"})
hub.set_profile("tidepool", {"site": None})
check("…and so does null", hub.profile_of("tidepool")["site"] is None)
(hub.PROFILES / "tidepool.json").write_text(json.dumps({"display": "Tide Pool", "icon": None, "site": "http://tampered.example.com"}))
check("a site in the file that isn't https reads as none", hub.profile_of("tidepool")["site"] is None)
check("an icon that isn't an object is refused, not a crash", refused(lambda: hub.set_profile("tidepool", {"icon": "glyph"})) is not None)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
