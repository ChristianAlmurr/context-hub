#!/usr/bin/env python3
"""An orchestrator's plan: `hub_plan.py propose <plan.json>`, run by the orchestrator in a session Context Hub started
with one. The file is one the orchestrator wrote with the Write tool in its drafts folder (hub_orch.drafts_of), so the
command holds only a path and Claude Code never stops to ask about it. In plan mode, where nothing can be written,
`propose --json "<the plan>"`; `propose -` still reads stdin.

A plan is {summary, why, alone, roles: [{role, does, touches: [], reads: [], done, after: [], worktree}]}. It is checked
here and kept as a new version in <state>/orch/<sid>/plan.json. It never approves anything: a plan with a team waits for
the person, who approves it in the hub, and only the hub server writes that down (hub_orch.decide_plan). A plan that
says alone needs no approval and is only recorded. What counts as a small plan (one role besides a Reviewer, touching
nothing outside the session's folder) is decided here, in code, from the plan itself, never taken on the model's word.
"""
import json, os, sys, time
from pathlib import PurePosixPath

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub_orch  # noqa: E402

KEYS = {"summary", "why", "alone", "roles"}
ROW_KEYS = {"role", "does", "touches", "reads", "done", "after", "worktree"}
MOST_ROWS = 12


def _text(value, most: int) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= most and "\x00" not in value


def _paths(value) -> bool:
    return isinstance(value, list) and len(value) <= 30 and all(_text(p, 300) for p in value)


def validate(plan, roles: dict) -> list:
    """Every reason the plan can't be kept, as sentences; [] when it is fine. `roles` are the session's ({id: role})."""
    if not isinstance(plan, dict):
        return ["A plan is a JSON object: {summary, why, alone, roles: [...]}."]
    problems = [f"A plan has no `{k}`; it has {', '.join(sorted(KEYS))}." for k in sorted(set(plan) - KEYS)]
    alone = plan.get("alone", False)
    if not isinstance(alone, bool):
        problems.append("`alone` is true or false.")
    for key, most in (("summary", 200), ("why", 600)):
        if key in plan and not _text(plan[key], most):
            problems.append(f"`{key}` is text of at most {most} characters.")
    rows = plan.get("roles", [])
    if not isinstance(rows, list):
        return problems + ["`roles` is a list of rows."]
    if alone and rows:
        problems.append("A plan that works alone has no roles: leave `roles` empty.")
    if not alone and not rows:
        problems.append("A plan has `roles`, or says `alone: true`.")
    if len(rows) > MOST_ROWS:
        problems.append(f"At most {MOST_ROWS} rows: split the work differently.")
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            problems.append(f"Row {n} isn't an object.")
            continue
        problems += [f"Row {n} has no `{k}`; a row has {', '.join(sorted(ROW_KEYS))}." for k in sorted(set(row) - ROW_KEYS)]
        if not isinstance(row.get("role"), str) or row.get("role") not in roles:
            shown = row.get("role") if isinstance(row.get("role"), str) else json.dumps(row.get("role"))[:60]
            problems.append(f"Row {n}: `role` is one role id, and `{shown}` isn't one of this session's roles ({', '.join(sorted(roles)) or 'none'}).")
        if not _text(row.get("does"), 400):
            problems.append(f"Row {n}: `does` says what it does, in one sentence.")
        if "done" in row and not _text(row["done"], 400):
            problems.append(f"Row {n}: `done` says what proves it is done.")
        for key in ("touches", "reads"):
            if key in row and not _paths(row[key]):
                problems.append(f"Row {n}: `{key}` is a list of paths.")
        after = row.get("after", [])
        if not isinstance(after, list) or not all(isinstance(a, int) and not isinstance(a, bool) and 1 <= a <= len(rows) and a != n for a in after):
            problems.append(f"Row {n}: `after` lists the numbers of other rows, from 1 to {len(rows)}.")
        if "worktree" in row and not isinstance(row["worktree"], bool):
            problems.append(f"Row {n}: `worktree` is true or false.")
    if not problems and _cycle(rows):
        problems.append("The rows wait for each other in a circle: one of them must go first.")
    return problems


def _after(rows) -> dict:
    return {n: set(row.get("after") or []) for n, row in enumerate(rows, 1)}


def _cycle(rows) -> bool:
    edges, state = _after(rows), {}

    def visit(n):
        state[n] = 1
        for m in edges.get(n, ()):
            if state.get(m) == 1 or (state.get(m) is None and visit(m)):
                return True
        state[n] = 2
        return False
    return any(state.get(n) is None and visit(n) for n in edges)


def _before(rows) -> dict:
    """Every row each row waits for, directly or not."""
    edges = _after(rows)
    out = {}
    for n in edges:
        seen, todo = set(), list(edges[n])
        while todo:
            m = todo.pop()
            if m not in seen:
                seen.add(m)
                todo += list(edges.get(m, ()))
        out[n] = seen
    return out


def norm(path: str, folder: str) -> str:
    """A path as the plan means it: relative ones from the session's folder; `..` and trailing slashes resolved."""
    text = path.strip()
    joined = text if text.startswith("/") else os.path.join(folder or "/", text)
    parts = []
    for part in PurePosixPath(joined).parts[1:]:
        if part in ("", "."):
            continue
        if part == "..":
            parts and parts.pop()
        else:
            parts.append(part.rstrip("*") or part)
    return "/" + "/".join(p for p in parts if p not in ("", "**", "*"))


def _within(a: str, b: str) -> bool:
    return a == b or a.startswith(b.rstrip("/") + "/")


def overlaps(rows, folder: str = "") -> list:
    """Pairs of rows that may run at once (neither waits for the other) and may touch the same files."""
    if not isinstance(rows, list):
        return []
    before, out = _before(rows), []
    for i, a in enumerate(rows, 1):
        for j, b in enumerate(rows, 1):
            if j <= i or not isinstance(a, dict) or not isinstance(b, dict) or i in before.get(j, ()) or j in before.get(i, ()):
                continue
            pairs = [(p, q) for p in (a.get("touches") or []) for q in (b.get("touches") or [])
                     if isinstance(p, str) and isinstance(q, str) and (_within(norm(p, folder), norm(q, folder)) or _within(norm(q, folder), norm(p, folder)))]
            shared = sorted({x for pair in pairs for x in pair})
            if shared:
                out.append({"rows": [i, j], "roles": [a.get("role"), b.get("role")], "paths": shared})
    return out


def small(plan, folder: str, roles: dict) -> bool:
    """One role besides a Reviewer, which names what it touches, all of it inside the session's folder. Decided here,
    from the plan. A worker that names nothing it touches could touch anything: not small."""
    if not isinstance(plan, dict) or plan.get("alone") or validate(plan, roles):
        return False
    rows = plan.get("roles") or []
    workers = [r for r in rows if not hub_orch.is_reviewer(roles.get(r.get("role")) or {"id": r.get("role")})]
    if len(workers) != 1 or len(rows) - len(workers) > 1 or not folder or not workers[0].get("touches"):
        return False
    home = norm(folder, "/")
    return all(_within(norm(p, folder), home) for r in rows for p in (r.get("touches") or []))


def changes(old: list, new: list, roles: dict) -> list:
    """What the person changed, in words: rows removed, added, and each changed field."""
    name = lambda rid: (roles.get(rid) or {}).get("name") or rid
    out, left = [], list(old or [])
    for n, row in enumerate(new or [], 1):
        same = next((o for o in left if o.get("role") == row.get("role")), None)
        if same is None:
            out.append(f"added the {name(row.get('role'))} (row {n})")
            continue
        left.remove(same)
        for key in ("does", "touches", "reads", "done", "after", "worktree"):
            if same.get(key) != row.get(key):
                out.append(f"changed the {name(row.get('role'))}'s {key}: {json.dumps(same.get(key))} → {json.dumps(row.get(key))}")
    out += [f"removed the {name(o.get('role'))}" for o in left]
    if not out and [r.get("role") for r in old or []] != [r.get("role") for r in new or []]:
        out.append("changed the order")
    return out


def propose(o, plan) -> str:
    """Keep the plan as a new version. Returns what the orchestrator is told."""
    problems = validate(plan, o.roles())
    if problems:
        raise ValueError("The plan wasn't kept:\n- " + "\n- ".join(problems))
    with o.lock():
        data = o.plan_file()
        n = len(data.get("versions") or []) + 1
        if n > hub_orch.MOST_VERSIONS:
            raise ValueError(f"The plan wasn't kept: it has {hub_orch.MOST_VERSIONS} versions, the most a session keeps. Ask the person in "
                             "the session how to go on.")
        data.setdefault("versions", []).append({"n": n, "at": time.time(), "by": "orchestrator", "plan": plan})
        hub_orch.write_json(o.path("plan.json"), data)
    if plan.get("alone"):
        return f"Recorded (version {n}): you work alone. Carry on; nobody needs to approve it."
    state = hub_orch.plan_state(o, hub_orch.person_now(o))  # the hub decides whether a small plan starts by itself, from its own setting
    if state["state"] == "approved" and state.get("small") and state.get("version") == n:
        return f"Kept as version {n}. It is a small plan and the person lets small plans start by themselves: launch the role now."
    lapped = overlaps(plan["roles"], o.meta.get("folder", ""))
    warn = "".join(f"\nNote: rows {a['rows'][0]} and {a['rows'][1]} may run at once and both touch {', '.join(a['paths'])}." for a in lapped)
    return (f"Kept as version {n}. It waits for the person, who reads it in Context Hub. End your turn now: you'll be told where the "
            f"approved plan is. Until then the hub refuses to launch a role.{warn}")


def main(args) -> int:
    o = hub_orch.from_env()
    if o is None:
        print("Not an orchestrator session started by Context Hub: there is no plan to keep.")
        return 1
    if not hub_orch.switched_on(o):
        print("The orchestrator is switched off in Context Hub: nothing was kept.")
        return 1
    if not (len(args) == 2 or (len(args) == 3 and args[1] == "--json")) or args[0] != "propose":
        print("Use: hub_plan.py propose <plan.json>   (in plan mode, where files can't be written: propose --json \"<the plan>\")")
        return 2
    try:
        if len(args) == 3:
            raw = args[2]
        elif args[1] == "-":
            raw = sys.stdin.read(100_001)
        else:
            raw = hub_orch.read_text_file(o, args[1], 100_000)
    except hub_orch.Unreadable as error:
        print(error)
        return 1
    if len(raw) > 100_000:
        print("That plan is too long: keep it under 100 KB.")
        return 1
    try:
        plan = json.loads(raw)
    except ValueError as error:
        print(f"The plan isn't JSON: {error}.")
        return 1
    try:
        print(propose(o, plan))
    except ValueError as error:
        print(error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
