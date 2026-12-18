"""Learning: a dream proposes a change to a role, the person answers it on the role's page, and the hub counts whether
the mistake stopped. See docs/design/orchestrator-prs-templates.md, phase 3, "Interfaces between the parts (phase 3)".

The model doesn't change; what a role is given does. The spine only:
- the kit's collector hands the dream `_roles.md` (agent-memory-kit/scripts/role_evidence.py), made from the evidence
  hub_orch.evidence() writes; the dream writes `## Roles` items in its proposal, each with a `change:` and a `watch:`;
- this file reads those items from each project's open proposal (hub_data.read_dream, section kind "roles"), makes the
  old and new words itself from the role as it is now and the change applied to it, and on the person's Yes writes the
  role through hub_roles' own person path (save for everywhere, set_project for one project), source "dream", so it
  is a version like any other, signed in the roles ledger, undone with one press, and running sessions keep theirs;
- the item is then marked in the proposal (`answered: yes …` under it, ticked) or, on No, `answered: no …` (unticked):
  the kit's record carries a no as one of the dream's noes (two, and it isn't proposed again) and drops a yes;
- a yes writes `<state>/learning/lessons/<id>.json`; "did it help" and "how it is doing" are counted from evidence when
  asked, never stored. It counts what the hub saw: a mistake nobody caught isn't counted.

Off (Settings › Features › Learning, or Orchestrator and roles): every /api/learn address is a 404, and nothing is read
or written. A project in `learning_skip` is left out of everything here.
"""
import calendar, hashlib, json, os, re, threading, time
from pathlib import Path

import hub_base as base
import hub_data as hub
import hub_kit as kit
import hub_orch
import hub_roles
import hub_settings
from hub_base import Malformed, Refused, STATE

_lock = threading.RLock()
WATCHED = ("review-finding", "step-sent-back", "run-not-finished", "gate-answered", "pr-check-failed", "pr-review")
ENDS = ("run-finished", "run-not-finished", "run-stopped")
LESSON_ID = re.compile(r"^l[0-9]{10,16}[a-z0-9]{0,6}$")
ITEM_ID = re.compile(r"^[0-9a-f]{12}$")
ROLE_TARGET = re.compile(r"^role:([a-z][a-z0-9-]{0,38}[a-z0-9])$")
STEP_LABEL = {"do": "what to do", "produces": "what it produces"}
NUMBER_WORDS = {1: "once", 2: "twice"}


class NotHere(hub_roles.NotHere):
    """The feature is off, or there's no such thing: the address answers as one that doesn't exist."""


def on() -> bool:
    """Learning is on, and so are roles: without roles there is nothing to change."""
    return bool(hub_settings.value("feature_learning")) and hub_roles.on()


def skipped() -> set:
    return set(hub_settings.value("learning_skip") or [])


def folder() -> Path:
    return STATE / "learning" / "lessons"


# ── a change to a role: the same shapes the kit's proposal_check.py checks (role_evidence.apply) ──
class Unfit(Refused):
    """The change doesn't fit the role as it is now."""


def _text(change: dict, key: str, most: int) -> str:
    value = change.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise Unfit(f"Its {key} isn't text of up to {most:,} characters.")
    return " ".join(value.split()) if "\n" not in value else value.strip()


def _step(r: dict, sid) -> dict:
    found = next((s for s in r["steps"] if s.get("id") == sid), None)
    if found is None:
        raise Unfit(f"The step it changes ({sid}) isn't in the role any more.")
    return found


def apply(r: dict, change, depth: int = 0) -> dict:
    """The role with the change made: a new dict. Unfit (a sentence) when it doesn't fit. Refused when it isn't a change at all."""
    if not isinstance(change, dict):
        raise Refused("The proposal's change isn't one JSON object.")
    op = change.get("op")
    out = json.loads(json.dumps(r))
    out["skills"] = {"always": list((out.get("skills") or {}).get("always") or []), "may": list((out.get("skills") or {}).get("may") or [])}
    out["done"] = list(out.get("done") or [])
    if op == "gate":
        step = _step(out, change.get("step"))
        if change.get("gate") == "check":
            items = change.get("list")
            if not isinstance(items, list) or not items or len(items) > 20 or not all(isinstance(i, str) and i.strip() and len(i) <= 160 for i in items):
                raise Refused("A check needs its list: 1 to 20 items of up to 160 characters.")
            step.update(gate="check", checklist=[" ".join(i.split()) for i in items])
            step.pop("wait_if", None)
        elif change.get("gate") == "wait":
            step["gate"] = "wait"
            step.pop("checklist", None)
        else:
            raise Refused("A gate is a check with its list, or a wait.")
    elif op == "step-add":
        new = change.get("step")
        if not isinstance(new, dict) or not isinstance(new.get("id"), str) or not hub_roles.ID.match(new["id"]):
            raise Refused("A new step needs an id of lowercase letters, numbers and dashes.")
        if any(s.get("id") == new["id"] for s in out["steps"]):
            raise Unfit(f"The role has a step called {new['id']} already.")
        step = {"id": new["id"], "name": _text(new, "name", 80), "do": _text(new, "do", 1500), "produces": _text(new, "produces", 300), "gate": new.get("gate", "go")}
        if step["gate"] not in hub_roles.GATES:
            raise Refused("A new step carries on, checks a list or waits.")
        if step["gate"] == "check":
            items = new.get("checklist") or new.get("list")
            if not isinstance(items, list) or not items or not all(isinstance(i, str) and i.strip() for i in items):
                raise Refused("A new step that checks a list needs its list.")
            step["checklist"] = [" ".join(i.split()) for i in items]
        at = next((n for n, s in enumerate(out["steps"]) if s.get("id") == change.get("after")), None)
        if at is None:
            raise Unfit(f"The step it comes after ({change.get('after')}) isn't in the role any more.")
        out["steps"].insert(at + 1, step)
    elif op == "step-edit":
        step = _step(out, change.get("step"))
        if change.get("field") not in STEP_LABEL:
            raise Refused("A step's change is to what it does or what it produces.")
        step[change["field"]] = _text(change, "to", 1500 if change["field"] == "do" else 300)
    elif op == "done-add":
        out["done"].append(_text(change, "text", 300))
    elif op == "instructions":
        old, new = change.get("old", ""), change.get("new", "")
        if not isinstance(old, str) or not isinstance(new, str) or (not old and not new.strip()):
            raise Refused("A change to what it cares about gives the old and the new words.")
        now = out.get("instructions") or ""
        if not old:
            out["instructions"] = (now.rstrip("\n") + "\n\n" + new.strip()).strip() if now else new.strip()
        elif now.count(old) != 1:
            raise Unfit("The words it would replace aren't in what the role cares about any more." if not now.count(old) else "The words it would replace are there more than once.")
        else:
            out["instructions"] = now.replace(old, new.strip())
    elif op == "skill":
        name = change.get("skill")
        if not isinstance(name, str) or not hub_roles.SKILL.match(name):
            raise Refused("A change to its skills names the skill.")
        how = change.get("how")
        if how == "may":
            out["skills"]["always"] = [s for s in out["skills"]["always"] if s != name]
            out["skills"]["may"] = list(dict.fromkeys(out["skills"]["may"] + [name]))
        elif how == "always":
            out["skills"]["may"] = [s for s in out["skills"]["may"] if s != name]
            out["skills"]["always"] = list(dict.fromkeys(out["skills"]["always"] + [name]))
        elif how == "step":
            _step(out, change.get("step"))["skill"] = name
        else:
            raise Refused("A skill is one it may use, always reads, or opens at a step.")
    else:
        raise Refused(f"“{op}” isn't a change the hub can make to a role.")
    also = change.get("also")
    if also is not None:
        if depth or not isinstance(also, list) or not also or len(also) > 5:
            raise Refused("What it also merges or removes is a list of up to five changes.")
        for more in also:
            out = apply(out, more, depth + 1)
    return out


# ── the words the person reads: made here, from the role as it is now ──
def _gate_words(step: dict) -> str:
    gate = step.get("gate", "go")
    if gate == "check":
        return "check the list — " + " · ".join(step.get("checklist") or [])
    if gate == "wait":
        return "wait for you" + (f" if {step['wait_if']}" if step.get("wait_if") else "")
    return "carry on"


def _skills_words(r: dict) -> str:
    s = r.get("skills") or {}
    parts = ([f"always reads {', '.join(s['always'])}"] if s.get("always") else []) + ([f"may use {', '.join(s['may'])}"] if s.get("may") else [])
    return "; ".join(parts) or "none"


def words(now: dict, change: dict) -> dict:
    """{old, new} for one change (its `also` not included): what the role says now and what it would say."""
    after = apply(now, {k: v for k, v in change.items() if k != "also"})
    op = change.get("op")
    if op == "gate":
        a, b = _step(now, change["step"]), _step(after, change["step"])
        return {"old": f"After “{a['name']}”: {_gate_words(a)}", "new": f"After “{b['name']}”: {_gate_words(b)}"}
    if op == "step-add":
        ids = [s["id"] for s in now["steps"]]
        at = ids.index(change["after"])
        prev, nxt = now["steps"][at], (now["steps"][at + 1]["name"] if at + 1 < len(ids) else "Done means")
        new = _step(after, change["step"]["id"])
        return {"old": f"After “{prev['name']}”: “{nxt}”", "new": f"After “{prev['name']}”: a new step, “{new['name']}”: {new['do']}"}
    if op == "step-edit":
        a, b = _step(now, change["step"]), _step(after, change["step"])
        label = STEP_LABEL[change["field"]]
        return {"old": f"“{a['name']}”, {label}: {a.get(change['field'], '')}", "new": f"“{b['name']}”, {label}: {b.get(change['field'], '')}"}
    if op == "done-add":
        return {"old": "Done means: " + (" · ".join(now.get("done") or []) or "nothing yet"), "new": "Done means: " + " · ".join(after["done"])}
    if op == "instructions":
        old = change.get("old") or ""
        return {"old": f"What it cares about: {old}" if old else "What it cares about: nothing on this yet",
                "new": f"What it cares about: {change.get('new', '').strip()}" if change.get("new", "").strip() else "What it cares about: these words taken out"}
    if op == "skill":
        if change.get("how") == "step":
            a, b = _step(now, change["step"]), _step(after, change["step"])
            return {"old": f"“{a['name']}”: " + (f"opens {a['skill']}" if a.get("skill") else "opens no skill"), "new": f"“{b['name']}”: opens {b['skill']}"}
        return {"old": f"Skills: {_skills_words(now)}", "new": f"Skills: {_skills_words(after)}"}
    return {"old": "", "new": ""}


# ── the proposals: each project's open proposal, its `## Roles` items ──
def _details(lines: list, at: int) -> dict:
    """The lines under an item, by their name: why (with seen and evidence), row, change, watch, answered."""
    out, j = {}, at + 1
    while j < len(lines) and lines[j].startswith("      "):
        row = lines[j].strip()
        name, _, value = row.partition(":")
        if name in ("why", "row", "change", "watch", "answered", "left open") and name not in out:
            out[name] = value.strip()
        j += 1
    why = out.get("why", "")
    parts = [p.strip() for p in why.split(" · ")]
    out["why"] = parts[0] if parts else ""
    for p in parts[1:]:
        key, _, value = p.partition(":")
        if key.strip() in ("seen", "evidence") and value.strip():
            out[key.strip()] = value.strip()
    return out


def _json(text):
    try:
        found = json.loads(text or "")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def project_names() -> list:
    return [s.name for s in hub.stores()]


def _names_a_project(text: str, projects: list) -> str:
    low = text.casefold()
    return next((p for p in projects if re.search(rf"(?<![a-z0-9-]){re.escape(p.casefold())}(?![a-z0-9-])", low)), "")


def _evidence_lines(project: str, rid: str, tokens: list) -> list:
    """The cases the item names, as sentences the hub can stand behind: from its own evidence rows, never the dream's words."""
    rows = [r for r in hub_orch.lines_of(STATE / "evidence" / f"{project}.jsonl") if isinstance(r, dict)]
    out, seen = [], set()
    for token in tokens[:8]:
        token = token.strip()
        if not token:
            continue
        found = [r for r in rows if r.get("role") == rid and (str(r.get("session") or "").startswith(token) or str(r.get("at") or "").startswith(token) or str(r.get("run") or "").startswith(token))]
        pick = next((r for r in found if r.get("kind") in WATCHED), found[0] if found else None)
        if pick is None:
            out.append({"text": f"{token}: not in the hub's evidence.", "at": None, "session": None, "link": None})
            continue
        if id(pick) in seen:
            continue
        seen.add(id(pick))
        text = str(pick.get("text") or "")
        if pick.get("by") == "outside" or pick.get("kind", "").startswith("pr-"):
            said = {"pr-review": "A review on its pull request asked for changes", "pr-check-failed": "A check on its pull request failed"}.get(pick.get("kind"), "Something happened on its pull request")
        else:
            said = {"review-finding": f"The Reviewer found: {text}", "step-sent-back": f"A step was sent back: {text}", "run-not-finished": f"It didn't finish: {text}",
                    "gate-answered": f"You wrote “{text}”", "run-finished": "It finished"}.get(pick.get("kind"), f"{pick.get('kind')}: {text}")
        sid = pick.get("session")
        link = f"#/s/{sid}" if isinstance(sid, str) and re.match(r"^[A-Za-z0-9_-]{1,80}$", sid) and (hub.META / f"{sid}.json").exists() else None
        out.append({"text": said[:400], "at": base_at(pick), "session": sid, "link": link})
    return out


def base_at(row: dict):
    """An evidence row's time, in seconds (its `at` is UTC, as hub_orch.now_iso writes it)."""
    try:
        return calendar.timegm(time.strptime(row.get("at", ""), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError, OverflowError):
        return None


def _stamp(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def proposal_of(project: str, file: str, written, item: dict, lines: list, projects: list) -> dict:
    d = _details(lines, item["line"])
    named = ROLE_TARGET.match(item.get("file") or "")
    rid = named[1] if named else ""
    change, watch = _json(d.get("change")), _json(d.get("watch")) or {}
    p = {"id": item["id"], "project": project, "proposal": file, "role": rid, "name": rid, "title": item.get("quote") or "", "why": d.get("why", ""),
         "seen": d.get("seen", ""), "row": d.get("row", ""), "old": "", "new": "", "also": [], "evidence": _evidence_lines(project, rid, re.split(r"[,;]\s*", d.get("evidence", ""))),
         "size": None, "scope_default": "project", "stale": False, "stale_why": "", "can": {"project": False, "everywhere": False, "why_not": ""},
         "written": written, "watch": watch, "version": None, "changed_since": False}
    if d.get("answered"):
        p["said"] = "yes" if d["answered"].startswith("yes") else "no"
    held = hub_roles._state(rid) if rid and rid in hub_roles.ids() else None
    role = hub_roles._usable(held)[0] if held else None
    if role is None:
        p.update(stale=True, stale_why=f"There's no role called {rid} that a session can run now, so this can't be said yes to.")
        p["stamp"] = _stamp(p["id"], "gone")
        return p
    here = hub_roles.with_project(role, project)
    p.update(name=role.get("name", rid), version=held["version"], changed_since=bool(written and (role.get("changed") or 0) > written))
    if change is None:
        p.update(stale=True, stale_why="Its change can't be read, so this can't be said yes to.")
    else:
        try:
            said = words(here, change)
            after = apply(here, change)
            p.update(old=said["old"], new=said["new"])
            now = here
            for more in change.get("also") or []:
                p["also"].append(words(now, more))
                now = apply(now, more)
            limit = here.get("limit", hub_roles.LIMIT)
            p["size"] = {"used": hub_roles.size(here), "limit": limit, "after": hub_roles.size(after)}
            if p["size"]["after"] > limit:
                p.update(stale=True, stale_why=f"It would take the {p['name']} to {p['size']['after']:,} characters, over its limit of {limit:,}.")
            else:
                hub_roles.check({k: after[k] for k in hub_roles.EDITABLE if k in after}, rid=rid)
        except Unfit as unfit:
            p.update(stale=True, stale_why=f"The {p['name']} has changed since this was proposed: {str(unfit)[0].lower()}{str(unfit)[1:]} So this can't be said yes to.")
        except Refused as wrong:
            p.update(stale=True, stale_why=f"This can't be applied: {wrong}")
    if not p["stale"]:
        p["can"]["project"] = True
        try:
            apply(role, change)
            p["can"]["everywhere"] = True
        except Refused:
            p["can"]["why_not"] = f"Everywhere, the {p['name']} reads differently, so this fits only {project}."
        shown = " ".join([p["new"]] + [a["new"] for a in p["also"]])
        clash = _names_a_project(shown, projects)
        if clash and p["can"]["everywhere"]:
            p["can"].update(everywhere=False, why_not=f"The new words name the project {clash}, so they can change it only there.")
    p["stamp"] = _stamp(p["id"], p["version"], p["old"], p["new"], p["also"], hub_roles._project_state(rid, project)["version"])
    return p


def proposals_of(project: str) -> list:
    """The role items of one project's open proposal, as the page shows them. None open, or a project kept out: none."""
    if project in skipped():
        return []
    store = hub.store_of(project)
    record = kit.record_of(store)
    held = next((p for p in record["proposals"] if p["state"] == "open"), None)
    if not held:
        return []
    try:
        dream = hub.read_dream(project, held["name"])
        lines = (store / "dreams" / held["name"]).read_text(errors="ignore").split("\n")
    except (Refused, OSError):
        return []
    projects = project_names()
    return [proposal_of(project, held["name"], held.get("written"), item, lines, projects)
            for section in dream.get("sections", []) if section.get("kind") == "roles" for item in section.get("items", [])]


def all_proposals() -> list:
    out = []
    for name in project_names():
        try:
            out += proposals_of(name)
        except Refused:
            continue
    return out


def listing() -> dict:
    found = all_proposals()
    return {"proposals": found, "waiting": sum(1 for p in found if not p.get("said"))}


# ── evidence: runs, how each ended, and whether a lesson's mistake came back ──
def rows_all() -> list:
    out = []
    try:
        paths = sorted((STATE / "evidence").glob("*.jsonl"))
    except OSError:
        return []
    away = skipped()
    for path in paths:
        if path.stem in away:
            continue
        out += [r for r in hub_orch.lines_of(path) if isinstance(r, dict) and isinstance(r.get("kind"), str)]
    return out


def changed_answer(row: dict) -> bool:
    """A gate answered with words of the person's own, not an option as it was: they changed its direction."""
    if row.get("kind") != "gate-answered":
        return False
    more = row.get("more") if isinstance(row.get("more"), dict) else {}
    text = str(row.get("text") or "").strip()
    return bool(text) and text != str(more.get("choice") or "").strip()


def runs_of(rows: list) -> list:
    found = {}
    for row in rows:
        rid = row.get("run")
        if not isinstance(rid, str) or not rid:
            continue
        key = (row.get("project"), rid)
        if key not in found:
            found[key] = {"run": rid, "project": row.get("project"), "session": row.get("session"), "first": base_at(row) or 0, "last": base_at(row) or 0, "rows": []}
        found[key]["rows"].append(row)
        found[key]["last"] = max(found[key]["last"], base_at(row) or 0)
    return sorted(found.values(), key=lambda r: r["first"])


def returned(run: dict, watch: dict) -> bool:
    watch = watch if isinstance(watch, dict) else {}
    kinds = [k for k in watch.get("kinds") or [] if isinstance(k, str)] or list(WATCHED)
    wanted = [w.casefold() for w in watch.get("words") or [] if isinstance(w, str) and w.strip()]
    for row in run["rows"]:
        if row.get("kind") not in kinds or (row.get("kind") == "gate-answered" and not changed_answer(row)):
            continue
        if watch.get("step") and row.get("step") != watch["step"]:
            continue
        if wanted and not any(w in str(row.get("text") or "").casefold() for w in wanted):
            continue
        return True
    return False


def ending(run: dict) -> str:
    kinds = {r.get("kind") for r in run["rows"]}
    if any(changed_answer(r) for r in run["rows"]):
        return "changed"
    if "step-sent-back" in kinds or "review-finding" in kinds:
        return "sent-back"
    if kinds & {"run-not-finished", "run-stopped"}:
        return "not-finished"
    if "run-finished" in kinds:
        return "accepted"
    return ""


def title_of(sid) -> str:
    if not isinstance(sid, str) or not re.match(r"^[A-Za-z0-9_-]{1,80}$", sid):
        return ""
    try:
        meta = json.loads((hub.META / f"{sid}.json").read_text())
    except (OSError, ValueError):
        return ""
    return str(meta.get("title") or "")[:120] if isinstance(meta, dict) else ""


def since(lesson: dict, rows: list) -> dict:
    after = (lesson.get("from") or {}).get("at") or 0
    mine = [r for r in rows if r.get("role") == lesson.get("role") and (base_at(r) or 0) >= after
            and (lesson.get("scope") != "project" or r.get("project") == lesson.get("project"))
            and (lesson.get("scope") == "project" or not isinstance(r.get("version"), int) or r["version"] >= (lesson.get("version") or 0))]
    cases = [{"at": run["first"], "project": run["project"], "run": run["run"], "came_back": returned(run, lesson.get("watch"))} for run in runs_of(mine) if ending(run)]
    return {"runs": len(cases), "came_back": sum(c["came_back"] for c in cases), "cases": cases}


def help_words(count: dict) -> str:
    n, back = count["runs"], count["came_back"]
    if not n:
        return "Too early to say"
    runs = f"{n} run{'' if n == 1 else 's'}"
    if back:
        return f"It came back {NUMBER_WORDS.get(back, f'{back} times')} in {runs}"
    return f"It hasn't come back in {runs}"


def doing(rid: str, rows: list) -> dict:
    """Each run of the role from evidence, newest first, with how it ended; and the sentence, which never gives a rate."""
    cases = []
    for run in runs_of([r for r in rows if r.get("role") == rid]):
        end = ending(run)
        if end:
            cases.append({"at": run["last"], "project": run["project"], "session": run["session"], "run": run["run"], "end": end, "title": title_of(run["session"])})
    cases.reverse()
    n = len(cases)
    if not n:
        said = "It hasn't run yet."
    elif n < 10:
        said = f"{n} run{'' if n == 1 else 's'} so far. That is too few for a percentage, so here is each one."
    else:
        count = {k: sum(1 for c in cases if c["end"] == k) for k in ("accepted", "sent-back", "changed", "not-finished")}
        parts = [f"{count['accepted']} {'was' if count['accepted'] == 1 else 'were'} accepted the first time"]
        if count["sent-back"]:
            parts.append(f"{count['sent-back']} {'was' if count['sent-back'] == 1 else 'were'} sent back")
        if count["changed"]:
            parts.append(f"{count['changed']} you changed")
        if count["not-finished"]:
            parts.append(f"{count['not-finished']} didn't finish")
        said = f"{n} runs. " + ", ".join(parts) + "."
    return {"runs": n, "cases": cases, "words": said}


def lessons_of(rid: str, rows: list) -> list:
    away = skipped()
    out = []
    for path in sorted(folder().glob("*.json"), reverse=True) if folder().is_dir() else []:
        try:
            found = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(found, dict) or found.get("role") != rid or (found.get("scope") == "project" and found.get("project") in away):
            continue
        count = since(found, rows)
        out.append({**found, "since": count, "words": help_words(count)})
    return out


def for_role(rid: str) -> dict:
    if not isinstance(rid, str) or not hub_roles.ID.match(rid) or rid not in hub_roles.ids():
        raise NotHere("There's no role called that.")
    rows = rows_all()
    return {"proposals": [p for p in all_proposals() if p["role"] == rid], "doing": doing(rid, rows), "lessons": lessons_of(rid, rows)}


# ── the person's answers ──
def _find(project: str, item: str) -> dict:
    if not isinstance(item, str) or not ITEM_ID.match(item):
        raise NotHere("There's no such proposal.")
    hub.store_of(project)
    if project in skipped():
        raise Refused(f"{project} is kept out of learning. Take it off that list on its Dreams page first.")
    found = next((p for p in proposals_of(project) if p["id"] == item), None)
    if found is None:
        raise Refused("That proposal isn't open any more. Its dream may have been applied or dismissed.", reason="gone")
    if found.get("said"):
        raise Refused(f"You answered this already: {found['said']}.", reason="answered")
    return found


def _mark(project: str, p: dict, yes: bool, said: str):
    """Tick (yes) or leave unticked (no) the item in the proposal, with the hub's `answered:` line under it. Open proposals only."""
    store = hub.store_of(project)
    path = hub.open_only(store, p["proposal"], "answered")
    with hub.write_lock:
        text = path.read_text()
        lines = text.split("\n")
        item = next((i for s in hub.parse_proposal(text)["sections"] if s["kind"] == "roles" for i in s["items"] if i["id"] == p["id"]), None)
        if item is None:
            raise Refused("That proposal changed. Open the role again.", reason="gone")
        at = item["line"]
        j = at + 1
        while j < len(lines) and lines[j].startswith("      "):
            if lines[j].strip().startswith(kit.ANSWERED):
                raise Refused("You answered this already.", reason="answered")
            j += 1
        lines[at] = re.sub(r"^- \[[ xX]\]", "- [x]" if yes else "- [ ]", lines[at], count=1)
        lines.insert(j, f"      {kit.ANSWERED} {said}")
        spare = path.with_name(path.name + ".tmp")
        spare.write_text("\n".join(lines))
        os.replace(spare, path)


def _editable(r: dict) -> dict:
    return {k: r[k] for k in hub_roles.EDITABLE if k in r}


def yes(project: str, item: str, body: dict) -> dict:
    """POST /api/learn/<project>/<item>/yes {scope, stamp}: the change, made a new version through hub_roles' person path."""
    scope = body.get("scope", "project")
    if scope not in ("project", "everywhere"):
        raise Malformed("Say where: this project, or everywhere.")
    with _lock:
        p = _find(project, item)
        if not isinstance(body.get("stamp"), str) or body["stamp"] != p["stamp"]:
            raise Refused(f"The {p['name']} or this proposal changed since you read it. Read it again: the words above are as they are now.", reason="stale", stamp=p["stamp"])
        if p["stale"]:
            raise Refused(p["stale_why"], reason="stale")
        if scope == "everywhere" and not p["can"]["everywhere"]:
            raise Refused(p["can"]["why_not"] or "This can change the role only in this project.", reason="scope")
        rid = p["role"]
        change = _json(_details_of(project, p)["change"])
        held = hub_roles._state(rid)
        role, why_not = hub_roles._usable(held)
        if role is None:
            raise Refused(why_not)
        why = f"{p['title']}"[:150] + f" (the dream's proposal {p['proposal']})"
        if scope == "everywhere":
            after = apply(role, change)
            answer = hub_roles.save(rid, {"base": held["version"], "role": _editable(after), "why": why}, source="dream")
            version, before, own_now, own_before = answer["version"], held["version"], None, None
            if version == held["version"]:
                raise Refused("That change is in the role already.")
        else:
            ph = hub_roles._project_state(rid, project)
            after = apply(hub_roles.with_project(role, project), change)
            hub_roles.set_project(rid, {"project": project, "role": _editable(after), "why": why, "base": ph["version"]}, source="dream")
            own_before, own_now = ph["version"], hub_roles._project_state(rid, project)["version"]
            if own_now == own_before:
                raise Refused("That change is in this project's version already.")
            version, before = held["version"], held["version"]
        at = time.time()
        where = "everywhere" if scope == "everywhere" else f"in {project}"
        _mark(project, p, True, f"yes in the hub, {where}, version {version if scope == 'everywhere' else own_now}")
        lid = f"l{int(at * 1000)}"
        lesson = {"id": lid, "role": rid, "name": p["name"], "version": version, "before": before, "scope": scope, **({"project": project, "own_version": own_now, "own_before": own_before} if scope == "project" else {}),
                  "what": p["title"], "from": {"project": project, "proposal": p["proposal"], "at": int(at), "item": p["id"], "why": p["why"], "seen": p["seen"]},
                  "watch": p["watch"] if isinstance(p["watch"], dict) else {}}
        folder().mkdir(parents=True, exist_ok=True)
        _write(folder() / f"{lid}.json", lesson)
    said = (f"The {p['name']} is at version {version}. New sessions use it; running ones keep theirs." if scope == "everywhere"
            else f"In {project} the {p['name']} has the change now (its own version {own_now}). New sessions there use it; running ones keep theirs.")
    return {"role": rid, "version": version, "lesson": {**lesson, "since": {"runs": 0, "came_back": 0, "cases": []}, "words": help_words({"runs": 0, "came_back": 0})}, "said": said}


def _details_of(project: str, p: dict) -> dict:
    lines = (hub.store_of(project) / "dreams" / p["proposal"]).read_text(errors="ignore").split("\n")
    item = next((i for s in hub.parse_proposal("\n".join(lines))["sections"] if s["kind"] == "roles" for i in s["items"] if i["id"] == p["id"]), None)
    if item is None:
        raise Refused("That proposal changed. Open the role again.", reason="gone")
    return _details(lines, item["line"])


def _write(path: Path, data: dict):
    spare = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    spare.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    os.replace(spare, path)


def no(project: str, item: str, body: dict = None) -> dict:
    """POST /api/learn/<project>/<item>/no: the dream's no. Two noes and the same change isn't proposed again."""
    hub.the_person("answer a role proposal")
    with _lock:
        p = _find(project, item)
        _mark(project, p, False, "no in the hub")
    hub.record_action(project, "role-no", f"Said no to a change to the {p['name']}: {p['title']}")
    return {"said": f"The {p['name']} stays as it was. The same proposal won't come back unless it happens again."}


def undo(lid: str, body: dict = None) -> dict:
    """POST /api/learn/lessons/<id>/undo: back to the version before the yes, as a new version; the lesson is marked undone."""
    if not isinstance(lid, str) or not LESSON_ID.match(lid):
        raise NotHere("There's no such lesson.")
    path = folder() / f"{lid}.json"
    with _lock:
        try:
            lesson = json.loads(path.read_text())
        except (OSError, ValueError):
            raise NotHere("There's no such lesson.")
        if lesson.get("undone"):
            raise Refused("This change was taken back already.", reason="undone")
        rid = lesson.get("role")
        held = hub_roles._role_or_refuse(rid)
        name = (held["shown"] or {}).get("name", rid)
        if lesson.get("scope") == "project":
            project = lesson.get("project")
            ph = hub_roles._project_state(rid, project)
            if ph["version"] != lesson.get("own_version"):
                raise Refused(f"{project}'s version of the {name} changed since: go back from its History.", reason="moved")
            if lesson.get("own_before"):
                hub_roles.project_back(rid, {"project": project, "version": lesson["own_before"], "base": ph["version"]})
            else:
                hub_roles.clear_project(rid, {"project": project, "base": ph["version"]})
            said = f"In {project} the {name} is as it was before the change. Nothing is lost: it is in History."
            version = held["version"]
        else:
            if held["version"] != lesson.get("version"):
                raise Refused(f"The {name} changed since: it is at version {held['version']} now. Go back from its History.", reason="moved")
            answer = hub_roles.back(rid, {"version": lesson.get("before"), "base": held["version"]})
            version = answer["version"]
            said = f"The {name} is back to version {lesson.get('before')}, as version {version}. Nothing is lost."
        lesson["undone"] = int(time.time())
        _write(path, lesson)
    return {"said": said, "role": rid, "version": version, "lesson": lid}


def route(method, parts, query, body):
    """Everything under /api/learn. Off, every address is one that doesn't exist, and nothing is read or written."""
    if not on():
        raise NotHere("Not found")
    body = body if isinstance(body, dict) else {}
    if method == "GET" and parts == []:
        return listing()
    if method == "GET" and len(parts) == 2 and parts[0] == "role":
        return for_role(parts[1])
    if method == "POST" and len(parts) == 3 and parts[0] == "lessons" and parts[2] == "undo":
        return undo(parts[1], body)
    if method == "POST" and len(parts) == 3 and parts[2] in ("yes", "no"):
        if not hub_settings.PROJECT.match(parts[0] or ""):
            raise NotHere("There's no such project.")
        return (yes if parts[2] == "yes" else no)(parts[0], parts[1], body)
    raise NotHere("Not found")
