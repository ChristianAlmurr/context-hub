"""What is installed on this Mac now, for the Playbook and the brief's writer: skills, agents, plugin commands and MCP
servers with their tools, each in the playbook's own shape, and which of them are new since the hub last looked.

Where each comes from, read as files (nothing here runs anything):
- Skills: hub_roles.skills() (yours, a project's, and plugins' from installed_plugins.json), then the skills, agents and
  commands of every plugin Claude Code itself says it loaded (`plugins` in what `claude -p /context` prints, so synced
  plugins come too), only inside ~/.claude/plugins. A skill Claude Code lists that has no file here (a built-in, or one
  from your Claude account) comes with its name only.
- Agents: ~/.claude/agents and the project's .claude/agents (hub_roles.agent_files), plugins' agents/ folders, and the
  agents Claude Code lists. Built-ins get one line written here; Claude Code says nothing about them.
- MCP servers: the `mcp_servers` and `tools` Claude Code printed when it started (hub_brief.look keeps them). A server
  that needs signing in has no tools yet and says so.

New: found.json in the brief folder keeps every id the last look saw, and when each first appeared (remember()). The
first look is the baseline, so nothing is new then; a new MCP tool makes its server new. Kept NEW_FOR days."""
import os, re, time
from pathlib import Path

import hub_roles

NEW_FOR = 30 * 24 * 3600
NAME = re.compile(r"^[A-Za-z0-9][\w.:+-]{0,99}$")
# Claude Code's own agents: it lists their names and nothing more, so their line is written here.
BUILT_IN_AGENTS = {
    "Explore": "Searches many files quickly and reports what it found, without changing anything.",
    "Plan": "Reads the code and drafts a plan for a change, without changing anything.",
    "general-purpose": "Takes a side job of many steps, does it on its own, and reports back.",
    "claude": "A helper with every tool, for any side job.",
    "web-fetch": "Reads web pages and reports what they say.",
}
PLUMBING_AGENTS = {"statusline-setup", "output-style-setup"}
# Words people use for what a well-known connector reaches, for matching a request to it (hub_brief.closest).
HINTS = {"mail": "email emails inbox message reply send", "calendar": "meeting meetings event schedule invite", "drive": "file files document folder shared",
         "slides": "deck presentation slide", "sheets": "spreadsheet table rows numbers", "docs": "document write", "notion": "notes pages wiki",
         "obsidian": "notes vault note", "figma": "design mockup screen", "vercel": "deploy deployment hosting website logs", "supabase": "database sql postgres auth",
         "stripe": "payment payments billing invoice", "posthog": "analytics events funnel", "github": "pull request issue repository", "slack": "message channel chat"}
FROM = {"claudeai": "From your Claude account.", "plugin": "From a plugin.", "user": "Set up on this Mac.", "project": "Set up in the project.", "local": "Set up in the project."}


def _home(home_dir=None) -> Path:
    return Path(home_dir) if home_dir else hub_roles.home()


def _plugin_folders(installed: dict, home_dir=None) -> list:
    """[(plugin name, folder)] for each plugin Claude Code loaded, only when the folder is inside ~/.claude/plugins."""
    inside = os.path.realpath(_home(home_dir) / ".claude" / "plugins") + os.sep
    out = []
    for p in installed.get("plugins") or []:
        if not isinstance(p, dict) or not NAME.match(str(p.get("name") or "")):
            continue
        real = os.path.realpath(str(p.get("path") or ""))
        if real.startswith(inside) and os.path.isdir(real):
            out.append((p["name"], Path(real)))
    return out[:60]


def _md_files(folder: Path, most: int = 80) -> list:
    try:
        return sorted(p for p in folder.glob("*.md") if p.is_file())[:most]
    except OSError:
        return []


def _about_file(path: Path) -> tuple:
    try:
        fields, _ = hub_roles._frontmatter(hub_roles._read_capped(path))
    except OSError:
        return {}, ""
    return fields, " ".join(str(fields.get("description") or "").split())[:300]


def skills(installed: dict, repos=(), home_dir=None, skip=()) -> list:
    """Every skill and plugin command there is to pick, [{id, name, what, where}], by name. `skip`: names the playbook
    already has as a technique or a command, so nothing is offered twice."""
    found = {}
    for s in hub_roles.skills(repos=list(repos), home_dir=_home(home_dir)):
        found[s["name"]] = {"name": s["name"], "what": s["about"], "where": s["from"]}
    for plugin, folder in _plugin_folders(installed, home_dir):
        for sk in hub_roles._folders_of(folder / "skills"):
            name = f"{plugin}:{sk.name}"
            if name not in found and hub_roles.SKILL.match(name):
                row = hub_roles._skill_row(name, "plugin", f"Plugins: {plugin}", sk / "SKILL.md")
                if row:
                    found[name] = {"name": name, "what": row["about"], "where": "plugin"}
        for path in _md_files(folder / "commands"):
            name = f"{plugin}:{path.stem}"
            if name not in found and hub_roles.SKILL.match(name):
                _, what = _about_file(path)
                found[name] = {"name": name, "what": what, "where": "plugin command"}
    for name in installed.get("skills") or []:
        name = str(name)
        if name not in found and hub_roles.SKILL.match(name):
            found[name] = {"name": name, "what": "", "where": "listed"}
    return [{**row, "id": f"skill:{row['name']}"} for name, row in sorted(found.items()) if name not in skip]


def agents(installed: dict, repos=(), home_dir=None) -> list:
    """The agents a session can hand work to, [{id, name, what, where}]: your files and the project's, plugins', and
    Claude Code's own."""
    found = {}
    places = [("yours", _home(home_dir) / ".claude" / "agents")] + [("project", Path(r) / ".claude" / "agents") for r in repos]
    places += [(f"plugin {plugin}", folder / "agents") for plugin, folder in _plugin_folders(installed, home_dir)]
    for where, folder in places:
        for path in _md_files(folder):
            fields, what = _about_file(path)
            name = str(fields.get("name") or path.stem)[:80]
            if NAME.match(name) and name not in found:
                found[name] = {"name": name, "what": what, "where": where}
    for name in installed.get("agents") or []:
        name = str(name)
        if name in found or name in PLUMBING_AGENTS or not NAME.match(name):
            continue
        found[name] = {"name": name, "what": BUILT_IN_AGENTS.get(name, ""), "where": "built in" if name in BUILT_IN_AGENTS else "listed"}
    return [{**row, "id": f"agent:{row['name']}"} for _, row in sorted(found.items(), key=lambda kv: kv[0].lower())]


def _prefix(server: str) -> str:
    """How Claude Code names a server's tools: mcp__<server, every other character as _>__<tool>."""
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server) + "__"


def mcp(installed: dict) -> list:
    """The MCP servers Claude Code started with, and their tools: [{id, name, status, where, tools, what}]."""
    tools = [str(t) for t in installed.get("tools") or [] if str(t).startswith("mcp__")]
    out = []
    for s in installed.get("mcp_servers") or []:
        name = str((s or {}).get("name") or "")[:80] if isinstance(s, dict) else ""
        if not name:
            continue
        status, pre = str(s.get("status") or ""), _prefix(name)
        mine = sorted({t[len(pre):][:60] for t in tools if t.startswith(pre)} - {"authenticate", "complete_authentication"})
        shown = name[len("claude.ai "):] if name.startswith("claude.ai ") else name.split(":")[-1] if name.startswith("plugin:") else name
        source = str(s.get("source") or "")
        whose = FROM.get(source, "")
        count = len({t for t in tools if t.startswith(pre)} - {pre + "authenticate", pre + "complete_authentication"})
        if mine:
            what = f"{count} tool{'s' if count != 1 else ''}, such as {', '.join(t.replace('_', ' ') for t in mine[:4])}."
        elif status == "needs-auth":
            what = "It needs you to sign in before Claude can use it."
        else:
            what = "It didn’t say which tools it has yet."
        hints = " ".join(words for key, words in HINTS.items() if key in name.lower())
        out.append({"id": f"mcp:{name}", "name": shown, "server": name, "status": status, "where": source, "tools": mine[:200], "count": count, "words": hints,
                    "what": f"{whose} {what}".strip()})
    return sorted(out, key=lambda r: r["name"].lower())


def ids_of(book: dict) -> set:
    """Every id the playbook holds now, with each MCP tool as mcp:<server>/<tool>, for remember()."""
    out = {t["id"] for t in book.get("techniques", [])} | {m["id"] for m in book.get("more", [])}
    out |= {s["id"] for s in book.get("skills", [])} | {a["id"] for a in book.get("agents", [])}
    for m in book.get("mcp", []):
        out |= {m["id"], *(f"{m['id']}/{t}" for t in m.get("tools") or [])}
    return out


def remember(had: dict, now_ids: set, now: float = None) -> tuple:
    """(what to keep in found.json, the ids that are new in this look). The first look is the baseline. An MCP tool
    that is new makes its server new, and is counted as its server."""
    now = now or time.time()
    before = set(had.get("ids") or [])
    seen = {i: at for i, at in (had.get("seen") or {}).items() if isinstance(at, (int, float)) and now - at < NEW_FOR and i in now_ids}
    fresh = set()
    if before:
        for i in now_ids - before:
            fresh.add(i.split("/", 1)[0] if i.startswith("mcp:") else i)
        seen.update({i: now for i in fresh})
    return {"ids": sorted(now_ids), "seen": seen, "at": now}, fresh
