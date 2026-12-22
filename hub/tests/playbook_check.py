#!/usr/bin/env python3
"""The Playbook as the brief's writer gets it, and its Refresh (hub_brief.py, hub_inventory.py). No hub, no Claude.

- Everything installed is in it, in the playbook's shape: skills (yours, plugins', ones Claude Code only names), agents
  (files, plugins', built-ins), plugin commands, MCP servers with their tools.
- Refresh looks again, and says how many entries are new, or that it failed. The first look is the baseline.
- The writer gets the whole playbook, compact, shuffled for each request (no entry wins by coming first), with the
  entries whose words match the request named first; clearly different requests get different, fitting entries.
- A brief may pick an agent or a connected tool.

Runs on the module alone, with a stand-in `claude` and a throwaway home. It needs the six HUB_* variables of a second
instance only so nothing can touch the installed hub's state (see tests/instance.py); no server has to run.
Run: /usr/bin/python3 tests/playbook_check.py
"""
import json, os, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_base as base

if not any(name in os.environ for name in base.INSTANCE) or base.STATE.resolve() == base.INSTALLED["state"]:
    raise SystemExit("Set the six HUB_* variables of a second instance (see the README): this check writes a state folder.")
import hub_brief as b
import hub_inventory as inv
import hub_roles

failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:500]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


tmp = Path(tempfile.mkdtemp(prefix="hub-playbook."))
home = tmp / "home"
b.ROOT, b.KEPT, b.HOME = tmp / "brief", tmp / "brief" / "briefs", home
b.INSTALLED, b.DOCS, b.FOUND, b.REFRESHED = (b.ROOT / n for n in ("installed.json", "commands.json", "found.json", "refresh.json"))
b.SETTINGS["updates"] = False  # nothing is fetched
os.environ["HOME"] = str(home)  # hub_roles.home(): the skills and agents of this throwaway home only
b.used = lambda: {}


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


write(home / ".claude" / "skills" / "tidy-desk" / "SKILL.md", "---\nname: tidy-desk\ndescription: Puts the desk in order.\n---\nbody")
write(home / ".claude" / "skills" / "slide-maker" / "SKILL.md", "---\nname: slide-maker\ndescription: Builds a slide deck or presentation from notes.\n---\nbody")
write(home / ".claude" / "skills" / "type-scale" / "SKILL.md", "---\nname: type-scale\ndescription: Sets typography, font sizes and line spacing for large text.\n---\nbody")
write(home / ".claude" / "agents" / "reviewer.md", "---\nname: reviewer\ndescription: Reviews a change with fresh eyes.\n---\nYou review.")
plugin = home / ".claude" / "plugins" / "synced" / "lockbox"
write(plugin / "skills" / "audit" / "SKILL.md", "---\nname: audit\ndescription: Security audit of sign-in, passwords and payment code.\n---\nbody")
write(plugin / "agents" / "pen-tester.md", "---\nname: pen-tester\ndescription: Tries to break in, as an attacker would.\n---\nx")
write(plugin / "commands" / "scan.md", "---\ndescription: Scans the dependencies for known holes.\n---\nx")
outside = tmp / "elsewhere" / "sneaky"
write(outside / "skills" / "x" / "SKILL.md", "---\ndescription: should never be read\n---\n")

INIT = {"type": "system", "subtype": "init", "claude_code_version": "9.9.1", "slash_commands": ["goal", "loop", "code-review"], "terminal_slash_commands": [],
        "skills": ["tidy-desk", "anthropic-skills:pdf", "code-review"], "agents": ["Explore", "general-purpose", "statusline-setup", "reviewer"],
        "plugins": [{"name": "lockbox", "path": str(plugin)}, {"name": "sneaky", "path": str(outside)}],
        "mcp_servers": [{"name": "claude.ai Gmail", "status": "connected", "source": "claudeai"}, {"name": "billing", "status": "needs-auth", "source": "user"}],
        "tools": ["Read", "mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Gmail__create_draft", "mcp__billing__authenticate"]}
fake = tmp / "claude"
ANSWER = tmp / "init.json"


def stand_in(init=None):
    ANSWER.write_text(json.dumps(init) if init else "")
    fake.write_text(f"#!/bin/sh\ncat {ANSWER}; echo\n")
    fake.chmod(0o755)
    os.utime(fake, (time.time(), time.time() + stand_in.n)); stand_in.n += 10  # a changed claude is asked again


stand_in.n = 0
b._claude = lambda: str(fake)

# ── what is installed ──
stand_in(INIT)
got = b.look(force=True)
book = b.playbook()
ids = {r["id"] for part in ("techniques", "more", "skills", "agents", "mcp") for r in book[part]}
check("the first look is the baseline: nothing is new", got == {"failed": False, "new": []} and not any(r.get("new") for part in ("skills", "agents", "mcp") for r in book[part]), got)
skills = {s["name"]: s for s in book["skills"]}
check("your skills come with what each says it is for", skills.get("tidy-desk", {}).get("what") == "Puts the desk in order.", skills.get("tidy-desk"))
check("a synced plugin's skills and commands come from the folder Claude Code named", skills.get("lockbox:audit", {}).get("what", "").startswith("Security audit") and skills.get("lockbox:scan", {}).get("what", "").startswith("Scans"), list(skills))
check("a plugin folder outside ~/.claude/plugins is never read", not any(n.startswith("sneaky:") for n in skills))
check("a skill Claude Code only names is there with its name; one that is a technique already isn't twice", "anthropic-skills:pdf" in skills and "code-review" not in skills, list(skills))
agents = {a["name"]: a for a in book["agents"]}
check("agents: your files, plugins', and Claude Code's own with a line written for them; plumbing left out",
      agents.get("reviewer", {}).get("what") == "Reviews a change with fresh eyes." and "pen-tester" in agents and agents.get("Explore", {}).get("what") and "statusline-setup" not in agents, agents)
mcp = {m["id"]: m for m in book["mcp"]}
gmail = mcp.get("mcp:claude.ai Gmail", {})
check("an MCP server comes with its tools, named for people, and where it is from", gmail.get("name") == "Gmail" and gmail.get("tools") == ["create_draft", "search_threads"] and "Claude account" in gmail.get("what", ""), gmail)
check("a server that needs signing in says so, and its sign-in tool isn't counted as a tool", mcp.get("mcp:billing", {}).get("tools") == [] and "sign in" in mcp["mcp:billing"]["what"], mcp.get("mcp:billing"))
check("every entry has the playbook's shape: id, name, what", all(r.get("id") and r.get("name") and "what" in r for part in ("skills", "agents", "mcp") for r in book[part]))

# ── Refresh ──
check("before any Refresh, the page has nothing to say about one", book["checked"]["refresh"] == {}, book["checked"]["refresh"])
write(home / ".claude" / "skills" / "brand-new" / "SKILL.md", "---\ndescription: Came today.\n---\n")
stand_in({**INIT, "tools": [*INIT["tools"], "mcp__claude_ai_Gmail__send_message"], "agents": [*INIT["agents"], "Plan"]})
b.look_soon(force=True)
end = time.time() + 20
while time.time() < end and (b._looking or not b.REFRESHED.exists()):
    time.sleep(0.05)
said = b.playbook()["checked"]["refresh"]
check("Refresh says how many entries are new, and names them", said.get("new") == 3 and not said.get("failed") and set(said.get("names")) == {"brand-new", "Plan", "claude.ai Gmail"}, said)
again = b.playbook()
check("…and those entries say New in the playbook", next(s for s in again["skills"] if s["name"] == "brand-new")["new"] and next(m for m in again["mcp"] if m["name"] == "Gmail")["new"])
check("a new tool makes its server new, counted once", said.get("names", []).count("claude.ai Gmail") == 1)
b.look_soon(force=True)
end = time.time() + 20
while time.time() < end and (b._looking or json.loads(b.REFRESHED.read_text()).get("new")):
    time.sleep(0.05)
check("a Refresh that finds nothing says nothing is new", b.playbook()["checked"]["refresh"].get("new") == 0)
stand_in(None)
b.look_soon(force=True)
end = time.time() + 20
while time.time() < end and (b._looking or not json.loads(b.REFRESHED.read_text()).get("failed")):
    time.sleep(0.05)
failed = b.playbook()
check("a Refresh where Claude Code says nothing says it failed, and keeps the last list", failed["checked"]["refresh"].get("failed") and any(m["name"] == "Gmail" for m in failed["mcp"]), failed["checked"])
stand_in(INIT)
b.look(force=True)
book = b.playbook()

# ── the look runs Claude Code as a session would; the writer stays shut ──
check("the look lets Claude Code start the servers a session gets (no --strict-mcp-config, account connectors on)",
      "ENABLE_CLAUDEAI_MCP_SERVERS" not in b._env(servers=True) and b._env()["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false")
args = b.writer_args("opus")
check("the writer still has no tools and no servers", "--strict-mcp-config" in args and args[args.index("--tools") + 1] == "")

# ── what the writer gets ──
for name, what in (("pptx-kit", "Makes PowerPoint decks and slides."), ("pdf-tools", "Reads and fills PDF forms.")):
    write(home / ".claude" / "skills" / name / "SKILL.md", f"---\ndescription: {what}\n---\n")
book = b.playbook()
text = b._book_text(book, "Fix the double charge")
every = [t["id"] for t in book["techniques"] if not t["gone"]] + [m["id"] for m in book["more"] if m["command"] not in b.PLUMBING] + [s["id"] for s in book["skills"]] + [a["id"] for a in book["agents"]] + [m["id"] for m in book["mcp"]]
check("the writer gets every entry, not the first few", all(f"- {i}" in text for i in every), [i for i in every if f"- {i}" not in text])
many = dict(book, skills=[{"id": f"skill:s{n}", "name": f"s{n}", "what": "x" * 300, "where": "yours"} for n in range(150)])
check("…even with 150 skills, and each line is kept short", all(f"- skill:s{n}:" in b._book_text(many, "x") for n in range(150)) and max(len(l) for l in b._book_text(many, "x").splitlines() if l.startswith("- skill:")) < 230)
check("the same request always gives the same text", b._book_text(book, "Fix the double charge") == text)
firsts = {next(l for l in b._book_text(book, f"job number {n}").splitlines() if l.startswith("- ") and " · " in l and not l.startswith("- mcp")) for n in range(12)}
check("no technique always comes first: the order changes with the request", len(firsts) >= 6, firsts)
TASKS = {"security": "Audit the sign-in and payment code for security holes before launch",
         "deck": "Make a slide deck presentation for investors from our notes",
         "email": "Find the email from Sam about the contract and draft a reply",
         "type": "The app breaks with large text: fix the typography and line spacing"}
near = {k: b.closest(v, book) for k, v in TASKS.items()}
check("a security job is pointed at the security entries", "security-review" in near["security"] and "skill:lockbox:audit" in near["security"], near["security"])
check("a deck is pointed at the deck skills", {"skill:slide-maker", "skill:pptx-kit"} <= set(near["deck"]), near["deck"])
check("an email job is pointed at the mail connector", "mcp:claude.ai Gmail" in near["email"], near["email"])
check("a typography job is pointed at the type skill", "skill:type-scale" in near["type"], near["type"])
firsts = [v[0] for v in near.values() if v]
check("four different jobs lead with four different entries, and share little", len(set(firsts)) == 4 and all(len(set(near[a]) & set(near[c])) <= 2 for a in near for c in near if a < c), near)
check("the matches are named first in what the writer gets", b._book_text(book, TASKS["email"]).split("\n")[1].startswith("- ") and "mcp:claude.ai Gmail" in b._book_text(book, TASKS["email"]).split("\n")[1])
check("a request with no matching words names none", b.closest("hmm", book) == [] and "# Closest" not in b._book_text(book, "hmm"))
prompt = (b.APP / "brief.md").read_text()
check("the writer is told to read all of it, match tools to the job, combine them and say why", all(w in prompt for w in ("read the whole playbook", "There is no default set", "Combine them", "The order of the rest means nothing")))

# ── a brief may pick an agent or a connected tool ──
LESSON = {"title": "T", "why": "W", "weaker": ""}
RAW = {"question": None, "outcome": "Answer Sam.", "done": "A draft is in Gmail.", "limits": "Don't send it.", "report": "Say what you drafted.", "model": "opus", "model_why": "", "effort": "medium", "effort_why": "",
       "mode": "plan", "mode_why": "", "blanks": [], "left_out": [], "lessons": {k: LESSON for k in b.PARTS},
       "techniques": [{"id": "mcp:claude.ai Gmail", "why": "The email is in Gmail.", "text": "Use Gmail to find the thread and save a draft.", "on": True},
                      {"id": "agent:reviewer", "why": "A cold read.", "text": "Have the reviewer agent read the draft.", "on": True}, {"id": "mcp:nothing", "why": "", "text": "x", "on": True}]}
made = {t["id"]: t for t in b.shape(RAW, book)["techniques"]}
check("a connected tool and an agent are kept as lines of the prompt; one that isn't there is dropped",
      made.get("mcp:claude.ai Gmail", {}).get("kind") == "line" and made.get("agent:reviewer", {}).get("text", "").startswith("Have") and "mcp:nothing" not in made, made)

print("ALL PASS" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
