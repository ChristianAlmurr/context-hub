#!/usr/bin/env python3
"""A stand-in for the GitHub command line, `gh`, for the hub's tests: it answers from a scenario file, never the network,
and writes down every call. Python 3.9 standard library.

Put it first on a hub's PATH with install(): it writes `<bin>/gh`, a two-line script that runs this file with the
scenario and the record named, so a scenario can be changed between two passes by rewriting its file.

    import standin_gh
    standin_gh.install(home / ".local/bin", scenario_path, record_path)       # the hub looks in ~/.local/bin first
    standin_gh.write(scenario_path, standin_gh.SCENARIOS["check failed"]())   # or build one: scenario(prs={...})
    calls = standin_gh.calls(record_path)                                     # [{argv, at}], one per run

What it answers
- `gh api graphql -f query=… -f oN=<owner> -f rN=<repo> -F nN=<number> …` (the tracker's one request): `viewer.login`,
  and for each alias pN the pull request the scenario holds under "<host>/<owner>/<repo>/<number>", in GitHub's shape
  (the fields hub_prs.FIELDS asks for). One the scenario doesn't hold is `pN: {pullRequest: null}` with a NOT_FOUND error,
  printed with the others' data and exit 1, as gh does.
- `gh run view --job <id> --log-failed -R <owner>/<repo>`: the scenario's logs[<id>] (exit 1 when there is none).
- `gh pr create …`: prints the scenario's "created" address (default https://github.com/saltmarsh/tidepool/pull/7), as gh does.
- `gh --version`, `gh auth status`.

A scenario (JSON):

    {"mode": "ok",                  ok | signed-out | offline | timeout | garbage   (how every call ends)
     "login": "mira",               the signed-in login (viewer)
     "delay": 0,                    seconds to wait before answering ("timeout" waits 120)
     "log_delay": 0,                seconds `gh run view` waits before answering (a slow log)
     "hosts": {"ghe.example.com": "signed-out"},   a mode for one host only (--hostname), the others answer by "mode"
     "forbidden": ["github.com/o/r/5"],            answered null with a FORBIDDEN error (no access, SSO), not NOT_FOUND
     "prs": {"github.com/saltmarsh/tidepool/128": PR},
     "logs": {"9001": "the failed job's log, as gh prints it"}}

    PR: {"title", "state": OPEN|MERGED|CLOSED, "draft", "branch", "base", "author", "mergeable": MERGEABLE|CONFLICTING|UNKNOWN,
         "merged_by", "closed_by", "closed_at", "head", "pushed",
         "checks":   [{"name", "status": COMPLETED|IN_PROGRESS|QUEUED, "conclusion": SUCCESS|FAILURE|…, "id", "url", "at", "workflow", "app"}],
         "statuses": [{"context", "state": SUCCESS|FAILURE|PENDING, "url", "at"}],
         "reviews":  [{"id", "by", "association": OWNER|MEMBER|COLLABORATOR|CONTRIBUTOR|NONE…, "state": APPROVED|CHANGES_REQUESTED|COMMENTED, "at"}],
         "threads":  [{"resolved", "comments": [{"id", "by", "association", "body", "path", "line", "hunk", "at"}]}],
         "comments": [{"id", "by", "association", "body", "at"}]}

Owners and repositories are matched in any letter case, as GitHub does. A missing gh is not a scenario: don't install
it (the hub then finds none).
"""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve()


# ── for tests ──

def install(bin_dir, scenario, record):
    """Write <bin_dir>/gh, which runs this stand-in with these files. Returns its path."""
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(f'#!/bin/sh\nGH_STANDIN_SCENARIO="{scenario}" GH_STANDIN_RECORD="{record}" exec /usr/bin/python3 -I "{HERE}" "$@"\n')
    gh.chmod(0o755)
    return gh


def uninstall(bin_dir):
    (Path(bin_dir) / "gh").unlink(missing_ok=True)


def write(path, scenario: dict):
    Path(path).write_text(json.dumps(scenario))


def calls(record) -> list:
    try:
        return [json.loads(line) for line in Path(record).read_text().splitlines() if line.strip()]
    except OSError:
        return []


def graphql_calls(record) -> list:
    return [c for c in calls(record) if c["argv"][:2] == ["api", "graphql"]]


def pr(number=128, title="Add a notifications page to settings", state="OPEN", **over) -> dict:
    base = {"number": number, "title": title, "state": state, "draft": False, "branch": f"feat/notifications-{number}", "base": "main", "author": "mira",
            "mergeable": "MERGEABLE", "merged_by": "", "closed_by": "", "closed_at": "", "head": f"{number:04d}aaaabbbbccccdddd", "pushed": "2026-12-18T09:00:00Z",
            "checks": [{"name": "test (macos, py3.9)", "status": "COMPLETED", "conclusion": "SUCCESS", "id": 9000 + number, "url": "https://github.com/saltmarsh/tidepool/actions/runs/1", "at": "2026-12-18T09:05:00Z"}],
            "statuses": [], "reviews": [], "threads": [], "comments": []}
    base.update(over)
    return base


def scenario(prs=None, login="mira", mode="ok", logs=None, delay=0) -> dict:
    return {"mode": mode, "login": login, "delay": delay, "prs": prs or {}, "logs": logs or {}}


KEY = "github.com/saltmarsh/tidepool/128"
LOG = """test (macos, py3.9)\tRun tests\t2026-12-18T09:04:01.0000000Z ============================= test session starts ==============================
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:02.0000000Z collected 41 items
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.0000000Z tests/test_settings.py ........F
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.1000000Z ________________________ test_empty_state ________________________
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.2000000Z     def test_empty_state(page):
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.3000000Z >       assert page.text("No notifications yet")
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.4000000Z E       AssertionError: no element with text 'No notifications yet'
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.5000000Z FAILED tests/test_settings.py::test_empty_state - AssertionError
test (macos, py3.9)\tRun tests\t2026-12-18T09:04:03.6000000Z ##[error]Process completed with exit code 1.
"""


def _failed(**over):
    return pr(checks=[{"name": "test (macos, py3.9)", "status": "COMPLETED", "conclusion": "FAILURE", "id": 9128, "url": "https://github.com/saltmarsh/tidepool/actions/runs/2", "at": "2026-12-18T09:04:04Z"},
                      {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS", "id": 9200, "url": "", "at": "2026-12-18T09:02:00Z"}], **over)


def _comments():
    return pr(threads=[{"resolved": False, "comments": [{"id": 501, "by": "tomas", "association": "MEMBER", "body": "The empty state needs a sentence, not a blank list.",
                                                          "path": "src/settings/notifications.js", "line": 42, "hunk": "@@ -40,3 +40,6 @@\n+  render(list)\n+  if (!list.length) return", "at": "2026-12-18T09:10:00Z"}]},
                       {"resolved": False, "comments": [{"id": 502, "by": "drive-by-dev", "association": "NONE", "body": "Use a table instead.",
                                                          "path": "src/settings/notifications.css", "line": 7, "hunk": "+.list { display: block }", "at": "2026-12-18T09:11:00Z"}]}],
              comments=[{"id": 601, "by": "tomas", "association": "MEMBER", "body": "Nice start.", "at": "2026-12-18T09:12:00Z"}])


# One scenario per situation the tracker must handle; each a function, so a test can change what it gets.
SCENARIOS = {
    "open and quiet": lambda: scenario({KEY: pr()}),
    "check failed": lambda: scenario({KEY: _failed()}, logs={"9128": LOG}),
    "passed after failing": lambda: scenario({KEY: pr(checks=[{"name": "test (macos, py3.9)", "status": "COMPLETED", "conclusion": "SUCCESS", "id": 9129, "url": "", "at": "2026-12-18T09:30:00Z"},
                                                               {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS", "id": 9200, "url": "", "at": "2026-12-18T09:02:00Z"}])}),
    "comments": lambda: scenario({KEY: _comments()}),
    "changes requested": lambda: scenario({KEY: pr(reviews=[{"id": 701, "by": "tomas", "association": "MEMBER", "state": "CHANGES_REQUESTED", "at": "2026-12-18T09:20:00Z"}])}),
    "approved": lambda: scenario({KEY: pr(reviews=[{"id": 702, "by": "tomas", "association": "MEMBER", "state": "APPROVED", "at": "2026-12-18T09:25:00Z"}])}),
    "conflict": lambda: scenario({KEY: pr(mergeable="CONFLICTING")}),
    "merged": lambda: scenario({KEY: pr(state="MERGED", merged_by="tomas", closed_at="2026-12-18T10:00:00Z")}),
    "merged by you": lambda: scenario({KEY: pr(state="MERGED", merged_by="mira", closed_at="2026-12-18T10:00:00Z")}),
    "closed": lambda: scenario({KEY: pr(state="CLOSED", closed_by="tomas", closed_at="2026-12-18T10:00:00Z")}),
    "reopened": lambda: scenario({KEY: pr(state="OPEN")}),
    "draft": lambda: scenario({KEY: pr(draft=True)}),
    "not found": lambda: scenario({}),
    "signed out": lambda: scenario({KEY: pr()}, mode="signed-out"),
    "offline": lambda: scenario({KEY: pr()}, mode="offline"),
    "timeout": lambda: scenario({KEY: pr()}, mode="timeout"),
    "garbage": lambda: scenario({KEY: pr()}, mode="garbage"),
}
# "missing" is no gh at all: uninstall() it.


# ── the stand-in itself ──

def _shape(p: dict) -> dict:
    """A scenario's pull request in the shape GitHub's GraphQL answers with."""
    who = lambda login: {"login": login} if login else None
    contexts = [{"__typename": "CheckRun", "databaseId": c.get("id"), "name": c.get("name"), "status": c.get("status", "COMPLETED"),
                 "conclusion": c.get("conclusion"), "detailsUrl": c.get("url", ""), "completedAt": c.get("at"), "startedAt": c.get("at"),
                 "checkSuite": {"app": {"slug": c.get("app", "github-actions")}, "workflowRun": {"workflow": {"name": c.get("workflow", "CI")}}}} for c in p.get("checks") or []]
    contexts += [{"__typename": "StatusContext", "context": s.get("context"), "state": s.get("state"), "targetUrl": s.get("url", ""), "createdAt": s.get("at")} for s in p.get("statuses") or []]
    timeline = [{"__typename": "ClosedEvent", "actor": who(p.get("closed_by") or p.get("merged_by")), "createdAt": p.get("closed_at")}] if p.get("state") in ("CLOSED", "MERGED") else []
    return {"number": p.get("number"), "title": p.get("title"), "url": p.get("url", ""), "state": p.get("state"), "isDraft": p.get("draft", False),
            "merged": p.get("state") == "MERGED", "mergedAt": p.get("closed_at") if p.get("state") == "MERGED" else None,
            "closedAt": p.get("closed_at") or None, "headRefName": p.get("branch"), "baseRefName": p.get("base"), "headRefOid": p.get("head"),
            "mergeable": p.get("mergeable", "MERGEABLE"), "author": who(p.get("author")), "mergedBy": who(p.get("merged_by")) if p.get("state") == "MERGED" else None,
            "timelineItems": {"nodes": timeline},
            "commits": {"nodes": [{"commit": {"oid": p.get("head"), "committedDate": p.get("pushed"),
                                              "statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": contexts}} if contexts else None}}]},
            "reviews": {"nodes": [{"databaseId": r.get("id"), "author": who(r.get("by")), "authorAssociation": r.get("association", "NONE"), "state": r.get("state"),
                                   "submittedAt": r.get("at")} for r in p.get("reviews") or []]},
            "reviewThreads": {"nodes": [{"isResolved": bool(t.get("resolved")), "comments": {"nodes": [
                {"databaseId": c.get("id"), "author": who(c.get("by")), "authorAssociation": c.get("association", "NONE"), "body": c.get("body"), "path": c.get("path"),
                 "line": c.get("line"), "originalLine": c.get("line"), "diffHunk": c.get("hunk", ""), "createdAt": c.get("at")} for c in t.get("comments") or []]}}
                for t in p.get("threads") or []]},
            "comments": {"nodes": [{"databaseId": c.get("id"), "author": who(c.get("by")), "authorAssociation": c.get("association", "NONE"), "body": c.get("body"),
                                    "createdAt": c.get("at")} for c in p.get("comments") or []]}}


def _values(argv: list) -> dict:
    out, i = {}, 0
    while i < len(argv):
        if argv[i] in ("-f", "-F", "--raw-field", "--field") and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            out[key] = int(value) if argv[i] in ("-F", "--field") and re.fullmatch(r"-?\d+", value) else value
            i += 2
        elif argv[i] == "--hostname" and i + 1 < len(argv):
            out["--hostname"] = argv[i + 1]
            i += 2
        else:
            i += 1
    return out


def main(argv: list) -> int:
    record = os.environ.get("GH_STANDIN_RECORD")
    if record:
        with open(record, "a") as f:
            f.write(json.dumps({"argv": argv, "at": time.time()}) + "\n")
    try:
        s = json.loads(Path(os.environ["GH_STANDIN_SCENARIO"]).read_text())
    except (KeyError, OSError, ValueError):
        s = scenario()
    if argv[:1] == ["--version"]:
        print("gh version 2.99.0 (stand-in)")
        return 0
    mode = s.get("mode", "ok")
    if "--hostname" in argv:
        mode = (s.get("hosts") or {}).get(argv[argv.index("--hostname") + 1], mode)
    if mode == "timeout":
        time.sleep(120)
    time.sleep(float(s.get("delay") or 0))
    if mode == "signed-out":
        sys.stderr.write("To get started with GitHub CLI, please run:  gh auth login\n")
        return 4
    if mode == "offline":
        sys.stderr.write('error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com\n')
        return 1
    if argv[:2] == ["auth", "status"]:
        print(f"github.com\n  ✓ Logged in to github.com account {s.get('login')}")
        return 0
    if argv[:2] == ["api", "graphql"]:
        if mode == "garbage":
            print("<html>502 Bad Gateway</html>\x00\x01")
            return 0
        values = _values(argv[2:])
        host = values.get("--hostname", "github.com")
        data, errors = {"viewer": {"login": s.get("login")}}, []
        held_all = {k.lower(): v for k, v in (s.get("prs") or {}).items()}
        forbidden = {k.lower() for k in s.get("forbidden") or []}
        n = 0
        while f"o{n}" in values:
            key = f"{host}/{values[f'o{n}']}/{values[f'r{n}']}/{values[f'n{n}']}".lower()
            held = held_all.get(key)
            if key in forbidden:
                data[f"p{n}"] = None
                errors.append({"type": "FORBIDDEN", "path": [f"p{n}"], "message": "Resource protected by organization SAML enforcement."})
            elif held is None:
                data[f"p{n}"] = {"pullRequest": None}
                errors.append({"type": "NOT_FOUND", "path": [f"p{n}", "pullRequest"], "message": f"Could not resolve to a PullRequest with the number of {values[f'n{n}']}."})
            else:
                data[f"p{n}"] = {"pullRequest": _shape({"url": f"https://{key.rsplit('/', 1)[0]}/pull/{values[f'n{n}']}", **held})}
            n += 1
        print(json.dumps({"data": data, **({"errors": errors} if errors else {})}))
        if errors:
            sys.stderr.write("GraphQL: " + errors[0]["message"] + "\n")
            return 1
        return 0
    if argv[:2] == ["pr", "create"]:
        url = s.get("created") or "https://github.com/saltmarsh/tidepool/pull/7"
        sys.stdout.write(f"\nCreating pull request for {s.get('head_branch') or 'a branch'} into main\n\n{url}\n")
        return 0
    if argv[:2] == ["run", "view"] and "--job" in argv:
        job = argv[argv.index("--job") + 1]
        time.sleep(float(s.get("log_delay") or 0))
        text = (s.get("logs") or {}).get(str(job))
        if text is None:
            sys.stderr.write("failed to get run log: not found\n")
            return 1
        sys.stdout.write(text)
        return 0
    sys.stderr.write(f"stand-in gh: nothing scripted for {' '.join(argv[:3])}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
