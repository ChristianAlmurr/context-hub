#!/usr/bin/env python3
"""Claude Code hooks for an orchestrator session Context Hub started (only those: a plain session never runs this).

  PreToolUse Agent        refuses to launch a role that isn't in a plan the person approved (or while the plan waits),
                          and any helper that isn't one of the session's roles
  PreToolUse SendMessage  refuses to resume a role (by its agent id or the name it was launched with) whose gate is shut
                          or that the person stopped; once the person answered, adds their own words to the message
                          (updatedInput). Says when a role's worktree is gone. While a question is open or a stop holds,
                          refuses a recipient it can't place
  PreToolUse Bash         refuses commands that reach the orchestrator's or the roles' files or the hub's config (read
                          as the shell would: hub_shell.py), a plan proposed by a role, and a --run that isn't the
                          caller's own; asks about a command it can't read ahead of time, one that reads a whole tree
                          above the state folder, a request to the hub's own address, a write to Claude Code's settings
  PostToolUse SendMessage marks the person's answer handed over, once the message went
  PreToolUse Edit/Write   tells a role (context, never a block) when another running role in the same checkout changed
                          the file, or when it is outside what the plan lets it touch; refuses all writes of a stopped role
  SubagentStart           opens a run for a role and hands it its run id, its steps and the script lines
  SubagentStop            steps or proof missing: sends it back once with what is missing; the second time lets it end
                          "not finished" and tells the orchestrator. A role that waits for the person ends freely
  SessionStart            after a compaction or a resume: hands back the plan, the runs and the open gates
  UserPromptSubmit, PostToolUse Agent   hands the orchestrator what the hub queued for it

The person's decisions come from the running hub (hub_orch.ask_hub: loopback or its socket, this session's id and
token, its answer proven with the key). When no proven answer can be had (the hub down after a few seconds' wait for a
restart, or there but unable to confirm), whatever needs the person's yes is refused: a launch, a wake, a role's own
tool call; the signed copy in the session's folder is never read as a yes. Who a message reaches is decided from the
hub's record of the runs. It exits at once outside an orchestrator session. While the feature is off (as the hub
says, never as its config file says) it refuses to start or wake a role, and says why; the guards on the session's own
files and on helpers that aren't roles hold all the same. The Agent and SendMessage hooks are
registered with onFailure "block": if this script crashes there, the launch or the resume is refused, not let through.
"""
import os, re, sys

json = shlex = time = None  # imported once there is something to do: outside an orchestrator session the hook costs only Python's start

def out(data: dict):
    print(json.dumps(data))


def deny(reason: str):
    out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}})


def context(name: str, text: str):
    if text:
        out({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text[:9500]}})


# ── PreToolUse ──

def decisions(o):
    """(the person's decisions, None), or (None, why nothing may start or be woken)."""
    import hub_orch
    source, person, why = hub_orch.ask_hub(o)
    if source == "down":
        # nothing proven to answer: the signed copy never stands in for the person's yes (a session can sign one with
        # the key it read, or put an older one back), so whatever needs it is refused, in one sentence
        return None, f"Context Hub: {why}"
    if source is None:
        return None, (f"Context Hub couldn't confirm the person's decisions with the hub ({why}), so nothing starts or is woken until it "
                      "can. Try again in a moment; if it goes on, the person restarts the hub.")
    return person, None


def gate_agent(o, e):
    import hub_orch
    given = e.get("tool_input") or {}
    kind = str(given.get("subagent_type") or "")
    roles = o.roles()
    if kind not in roles:
        # The orchestrator launches roles: a helper that isn't one (Claude Code's own, an agent file) would work outside
        # the plan, its steps and its gates. Refused before and after approval.
        return deny(f"Context Hub: in an orchestrator session only the session's roles start ({', '.join(sorted(roles)) or 'none'}), "
                    f"as the approved plan says; {kind or 'a helper with no type'} isn't one. Read the code yourself, or propose a plan with a role for it.")
    name = roles[kind].get("name") or kind
    person, why = decisions(o)
    if why:
        return deny(why)
    if person.get("_on") is False:
        return deny(hub_orch.SWITCHED_OFF)
    plan = hub_orch.plan_state(o, person)
    propose = f"/usr/bin/python3 {shlex.quote(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hub_plan.py'))} propose"
    reason = {
        "none": f"Context Hub: no plan yet, so no role can start. Write the plan as JSON to a new file in {hub_orch.drafts_of(o)}/ with the Write tool, "
                f"run {propose} <that file>, then end your turn: the person approves it in the hub.",
        "waits": (f"Context Hub: the person asked for a change to plan version {plan['version']}, so it no longer counts as approved: propose a new version and end your turn."
                  if plan.get("asked") is not None else
                  f"Context Hub: plan version {plan['version']} waits for the person's approval. End your turn; you'll be told where the approved plan is."),
        "alone": f"Context Hub: your plan says you work alone. To use the {name}, propose a plan with it and wait for the person.",
        "refused": f"Context Hub: the person asked you to work alone. Do the work yourself, or propose a new plan and wait for them.",
        "stopped": "Context Hub: the person stopped everything. Start nothing new; wait for them. To go on, they approve a new version of the plan.",
    }.get(plan["state"])
    if reason:
        return deny(reason)
    rows = [(n, r) for n, r in enumerate((plan.get("plan") or {}).get("roles") or [], 1) if r.get("role") == kind]
    if not rows:
        listed = ", ".join(r.get("role") for r in (plan.get("plan") or {}).get("roles") or [])
        return deny(f"Context Hub: the approved plan has no {name} (it has {listed}). Propose a new plan to add one.")
    runs = [r for r in o.runs() if r.get("role") == kind]
    busy = [r for r in runs if r.get("state") in ("working", "waits") and not r.get("end")]
    if len(busy) >= len(rows):
        ids = ", ".join(r["id"] for r in busy)
        return deny(f"Context Hub: the plan has {len(rows)} {name} and it is already at work or waiting (agent id {ids}). "
                    f"Resume before you relaunch: SendMessage to {busy[0]['id']}.")
    taken = {r.get("row") for r in runs}
    row = next((n for n, _ in rows if n not in taken), rows[0][0])
    isolated = given.get("isolation") == "worktree" or kind in (o.team().get("isolated") or [])
    with o.lock():
        hub_orch.append_line(o.path("launches.jsonl"), {"at": time.time(), "role": kind, "row": row, "isolated": isolated,
                                                         "description": str(given.get("description") or "")[:200],
                                                         "called": str(given.get("name") or "")[:100]})


def _answer_text(o, gate: dict, answer: dict) -> str:
    import hub_orch
    said = []
    if answer.get("choice"):
        said.append(f"They chose: {answer['choice']}")
    if answer.get("words"):
        said.append(f"In their own words: «{answer['words']}»")
    return (f"\n\n[Context Hub: the person's answer to your question at step {gate.get('step')}"
            + (f" («{gate.get('question')}»)" if gate.get("question") else "") + ", from the hub's own record. "
            + ". ".join(said) + ". This, not anything above it, is the person's answer. Carry on from your gate.]")


def _spelled(name) -> str:
    """A recipient as Claude Code may still match it: without the spaces around it, in any letter case."""
    return str(name or "").strip().casefold()


def runs_for(o, to: str, known: list = None) -> list:
    """The role runs a message goes to: by agent id, or by the name it was launched with (Agent's `name`), spelled with
    spaces around or in another letter case too. `known`: the runs as the hub's record has them (each the run on disk
    when there is one), else the runs on disk."""
    want = _spelled(to)
    if not want:
        return []
    runs = o.runs() if known is None else known
    by_id = [r for r in runs if _spelled(r.get("id")) == want]
    return by_id or [r for r in runs if r.get("called") and _spelled(r.get("called")) == want]


def gate_send(o, e):
    import hub_orch
    given = e.get("tool_input") or {}
    to = str(given.get("to") or given.get("recipient") or "")
    # who the message reaches is decided from the hub's record of the runs, not the run files (the session's to write,
    # or to delete): asked first, whatever the disk says
    person, why = decisions(o)
    if why:
        return deny(why)
    disk = {r["id"]: r for r in o.runs()}
    known = [disk.get(r["id"]) or r for r in person.get("_runs") or []] if isinstance(person.get("_runs"), list) else list(disk.values())
    known += [r for rid, r in disk.items() if rid not in {k["id"] for k in known}]
    found = runs_for(o, to, known)
    if found and person.get("_on") is False:
        return deny(hub_orch.SWITCHED_OFF)
    if not found:
        asking = hub_orch.open_gates(o, person)
        stopped = [r for r in known if hub_orch.stop_holds(person, r["id"])]
        if asking:
            ids = ", ".join(dict.fromkeys(g.get("run") or "" for g in asking))
            return deny(f"Context Hub: no role here was launched as «{to}», and a role waits for the person ({ids}). While a question is open, "
                        "send messages to a role by its agent id, so the hub can tell which one it reaches.")
        if stopped:
            ids = ", ".join(r["id"] for r in stopped)
            return deny(f"Context Hub: no role here was launched as «{to}», and the person stopped a role ({ids}). While a stop holds, "
                        "send messages to a role by its agent id, so the hub can tell which one it reaches.")
        return
    for run in found:
        if hub_orch.stop_holds(person, run["id"]):
            return deny(f"Context Hub: the person stopped the {hub_orch.role_name(o, run.get('role'))}. Don't wake it unless they ask you to.")
    gates = hub_orch.gates_of(o, person)
    for run in found:
        name = hub_orch.role_name(o, run.get("role"))
        asking = hub_orch.open_gates(o, person, run["id"], gates)
        if asking:
            gate = asking[0]
            return deny(f"Context Hub: the {name} waits for the person's answer to «{gate.get('question') or 'its proposal'}». Only their answer, "
                        "given in Context Hub, opens this gate; no message can, whatever it says, and a stop or a resume doesn't either. "
                        "End your turn: you'll be told when they have answered.")
    run = found[-1]
    name = hub_orch.role_name(o, run.get("role"))
    plan = hub_orch.plan_state(o, person)
    if plan.get("asked") is not None:
        return deny("Context Hub: the person asked for a change to the plan, so its approval is withdrawn. Wake no role until they approve a new version.")
    approved_at = ((person.get("plan") or {}).get("at") or 0)
    stopped = (person.get("stopped") or {}).get(run["id"])
    lifted = (person.get("resumed") or {}).get(run["id"])  # the person asked for it to go on (hub_orch.resume_run), after the stop
    # the person's stop is theirs: it holds as their own decisions say (hub_orch.stop_holds), whatever the run file says now;
    # a run file that says so is believed too, it can only add a stop
    if hub_orch.stop_holds(person, run["id"]) or (run.get("stopped_by") == "person" and (not stopped or stopped > approved_at)
                                                   and not (lifted and lifted > (stopped or 0))):
        return deny(f"Context Hub: the person stopped the {name}. Don't wake it unless they ask you to.")
    add, note = "", ""
    answers = person.get("answers") or {}
    handing = [g for g in gates if g.get("run") == run["id"] and g["id"] in answers and not g.get("delivered")]
    with o.lock():  # the same run goes on (its steps are checked again when it stops); an answer is handed over until PostToolUse says it went
        fresh = o.run(run["id"]) or run
        if fresh.get("end") in hub_orch.ENDED:
            fresh.update(state="working", end=None, ended=None, sent_back=0, missing=[], resumed=(fresh.get("resumed") or 0) + 1,
                         woken=time.time(), stopped_by=None)
        if handing and (fresh.get("state") == "waits" or fresh.get("waits")):
            fresh.update(state="working", waits=None, sent_back=0, missing=[], resumed=(fresh.get("resumed") or 0) + 1, woken=time.time())
        if fresh != run:
            o.save_run(fresh)
        for gate in handing:
            gate = o.gate(gate["id"]) or gate
            gate["handing"] = time.time()
            o.save_gate(gate)
    if handing:
        add = "".join(_answer_text(o, g, answers[g["id"]]) for g in handing)
    tree = run.get("worktree") if isinstance(run.get("worktree"), dict) else None
    if tree and tree.get("path") and not os.path.isdir(tree["path"]):
        branch = tree.get("branch") or "its branch"
        add += (f"\n\n[Context Hub: your worktree {tree['path']} is gone: Claude Code removes a worktree that has no changes. "
                f"Your branch {branch} is still there if it had commits. Start again from it, in a worktree of your own, and say what you redo.]")
        note = f"Context Hub: the {name}'s worktree ({tree['path']}) was removed while it waited. It was told, and starts from {branch}."
    if not add:
        return
    changed = dict(given)
    for key in ("message", "content"):
        if isinstance(changed.get(key), str):
            changed[key] = changed[key] + add
    if not any(isinstance(changed.get(k), str) for k in ("message", "content")):
        changed["message"] = add.strip()
    spec = {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": changed}
    if note:
        spec["additionalContext"] = note
    out({"hookSpecificOutput": spec})


def handed(o, e):
    """PostToolUse SendMessage: the message went, so the person's answer it carried is handed over."""
    given = e.get("tool_input") or {}
    found = runs_for(o, str(given.get("to") or given.get("recipient") or ""))
    if not found:
        return
    ids = {r["id"] for r in found}
    with o.lock():
        for gate in o.gates():
            if gate.get("run") in ids and gate.get("handing") and not gate.get("delivered"):
                gate["delivered"] = time.time()
                o.save_gate(gate)


# ── the Bash guard: the files, not the words ──
# A command is refused when what it would reach is one of the hub's own files, read as the shell would read it
# (hub_shell.py: quoting, ~, variables and how they were set, substitutions it can work out, braces and globs against the
# disk, a cd, links, letter case where the file system ignores it, inline code and code piped into an interpreter). A word
# it can't work out in a command that reads or writes files, code it can't see, and a recursive command rooted above the
# state folder are asked about ("ask"), never let through unsaid. Ordinary words that happen to be HUB_STATE or orch-key,
# in a grep, a message or an assignment, are words, not files, and pass. This is a second line, not the wall: the wall is
# the hub's own record and its proof (hub_orch.ask_hub).

def judge_bash(o, command: str, cwd: str):
    """("deny", ""), ("ask", why) or (None, "") for a Bash command in this orchestrator session."""
    import hub_shell
    import hub_orch
    server = os.environ.get("HUB_ORCH_SERVER", "")
    sockets = [server[5:]] if server.startswith("unix:") and server[5:] else []  # moved aside or deleted, the hub can't be asked
    config = str(o.meta.get("config") or "")
    places = hub_shell.Places([str(o.state)], hub_shell.NAMES, os.path.expanduser("~"), sockets, [config] if config else [])
    # the hub's own address (its port from where the hooks ask it, and the config's origin): a request to it is asked about
    origin = str((hub_orch.read_json(config, {}) or {}).get("origin") or "") if config else ""
    places.address(server, origin)
    return hub_shell.judge(command, cwd, dict(os.environ), places)


def ask(reason: str):
    out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason}})


def guard_bash(o, e, run):
    command = str((e.get("tool_input") or {}).get("command") or "")
    agent = str(e.get("agent_id") or "")
    verdict, why = judge_bash(o, command, str(e.get("cwd") or os.getcwd()))
    if verdict == "deny":
        return deny("Context Hub: that command reaches the orchestrator's own files (the person's decisions, the hub's record, the key or the evidence). "
                    "They change only through hub_plan.py and hub_step.py, and the person's answers only in the hub. To read the approved plan, use the "
                    "Read tool on the path you were given.")
    refused = hub_scripts(command, agent)
    if refused:
        return deny(refused)
    if verdict == "ask":
        return ask(why)


def hub_scripts(command: str, agent: str):
    """Why a call of the hub's own scripts is refused (a plan proposed by a role, a --run that isn't the caller's own, a
    step recorded by the orchestrator), or None."""
    if "hub_plan.py" in command and agent:
        return "Context Hub: only the orchestrator proposes the plan. Tell it what you'd change in your report."
    if "hub_step.py" not in command:
        return None
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        return "Context Hub: write hub_step.py on a line of its own, quoted plainly, so the hub can read it."
    calls = [i for i, w in enumerate(words) if w.endswith("hub_step.py")]
    for at in calls:
        nxt = next((i for i in calls if i > at), len(words))
        part = words[at + 1:nxt]
        verb = part[0] if part else ""
        rid = part[part.index("--run") + 1] if "--run" in part and part.index("--run") + 1 < len(part) else ""
        if agent:
            if rid != agent:
                return f"Context Hub: --run {rid or '(none)'} isn't yours. Your run is {agent}: record only your own steps."
        elif verb in ("done", "wait"):
            return "Context Hub: only a role records its own steps. You record a Reviewer's findings with `finding`."
    return None


def _worktree_of(cwd: str):
    mark = "/.claude/worktrees/"
    at = cwd.find(mark)
    if at < 0:
        return None
    rest = cwd[at + len(mark):].split("/")[0]
    path = cwd[:at + len(mark)] + rest
    branch = ""
    try:
        with open(os.path.join(path, ".git")) as f:
            gitdir = f.read().strip().split("gitdir:", 1)[-1].strip()
        with open(os.path.join(gitdir, "HEAD")) as f:
            head = f.read().strip()
        branch = head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else head[:12]
    except OSError:
        pass
    return {"path": path, "branch": branch}


def edit_note(o, e, run):
    import hub_orch, hub_plan
    given = e.get("tool_input") or {}
    path = str(given.get("file_path") or given.get("notebook_path") or "")
    if not path:
        return
    cwd = str(e.get("cwd") or "")
    path = os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    with o.lock():
        fresh = o.run(run["id"]) or run
        touched = list(fresh.get("touched") or [])
        if path not in touched and len(touched) < 300:
            touched.append(path)
            fresh["touched"] = touched
            o.save_run(fresh)
    mine = (fresh.get("worktree") or {}).get("path") or o.meta.get("folder")
    notes = []
    for other in o.runs():
        if other["id"] == fresh["id"] or other.get("state") != "working" or path not in (other.get("touched") or []):
            continue
        if ((other.get("worktree") or {}).get("path") or o.meta.get("folder")) == mine:
            notes.append(f"Context Hub: the {hub_orch.role_name(o, other.get('role'))} (agent id {other['id']}), still working in this same checkout, "
                         f"has changed {path} too. Two roles never edit the same files at once: leave this file to it, or say so in your report.")
    plan = hub_orch.plan_state(o)
    rows = (plan.get("plan") or {}).get("roles") or []
    row = rows[fresh["row"] - 1] if isinstance(fresh.get("row"), int) and 0 < fresh["row"] <= len(rows) else {}
    allowed = row.get("touches") or []
    base = (fresh.get("worktree") or {}).get("path") or o.meta.get("folder") or cwd
    if allowed and not any(hub_plan._within(hub_plan.norm(path, base), hub_plan.norm(p, base)) for p in allowed):
        notes.append(f"Context Hub: {path} is outside what the plan lets the {hub_orch.role_name(o, fresh.get('role'))} touch ({', '.join(allowed)}).")
    context("PreToolUse", "\n".join(notes))


def pre(o, e):
    import hub_orch
    tool = str(e.get("tool_name") or "")
    agent = str(e.get("agent_id") or "")
    run = o.run(agent) if agent else None
    if run is None and agent and hub_orch.RUN.match(agent) and tool in ("Bash", "Edit", "Write", "NotebookEdit", "MultiEdit", "Agent", "Task", "SendMessage"):
        # a role whose run file is gone (the session's to delete): whether the person stopped it is asked of the hub all the same
        person, why = decisions(o)
        if why:
            return deny(why)
        if hub_orch.stop_holds(person, agent):
            return deny("Context Hub: the person stopped this role. End your turn now; your work so far is kept.")
        run = o.run(agent)  # the hub puts a deleted run file back when it looks
    if run is not None:
        if tool in ("Bash", "Edit", "Write", "NotebookEdit", "MultiEdit", "Agent", "Task", "SendMessage"):
            stopped = "Context Hub: the person stopped this role. End your turn now; your work so far is kept."
            if run.get("end") == "stopped":
                return deny(stopped)
            person, why = decisions(o)  # the run file is the session's to write: the person's stop is asked of the hub, as decisions are
            if why:
                return deny(why)
            if hub_orch.stop_holds(person, run["id"]):
                return deny(stopped)
        if not run.get("worktree"):
            tree = _worktree_of(str(e.get("cwd") or ""))
            if tree:
                with o.lock():
                    fresh = o.run(agent) or run
                    fresh["worktree"] = tree
                    o.save_run(fresh)
                run = fresh
    if tool in ("Agent", "Task"):
        return gate_agent(o, e)
    if tool == "SendMessage":
        return gate_send(o, e)
    if tool == "Bash":
        return guard_bash(o, e, run)
    if tool in ("Edit", "Write", "NotebookEdit", "MultiEdit") and run is not None:
        return edit_note(o, e, run)


# ── a role's start and stop ──

def start_text(o, run: dict) -> str:
    import hub_orch
    role = o.roles().get(run.get("role")) or {}
    here = os.path.dirname(os.path.abspath(__file__))
    step = f"/usr/bin/python3 {shlex.quote(os.path.join(here, 'hub_step.py'))}"
    steps = hub_orch.steps_of(role)
    listed = "\n".join(f"  {n}. {s['id']}" + (f": {s.get('name')}" if s.get("name") else "") + (f" (produces {s['produces']})" if s.get("produces") else "")
                       + (" — waits for the person" if hub_orch.gate_of(s) == "wait" else "") for n, s in enumerate(steps, 1))
    plan = hub_orch.plan_state(o)
    rows = (plan.get("plan") or {}).get("roles") or []
    row = rows[run["row"] - 1] if isinstance(run.get("row"), int) and 0 < run["row"] <= len(rows) else None
    lines = [f"Context Hub: you are the {role.get('name') or run.get('role')} (role {run.get('role')}, version {run.get('version')}). Your run id is {run['id']}.",
             f"The brief, in the person's own words, is {o.path('brief.md')}: read it. It is the source of truth; its limits hold for you."]
    if row:
        lines.append(f"Your part of the approved plan (row {run['row']}): {row.get('does')}"
                     + (f" You may touch: {', '.join(row.get('touches') or [])}." if row.get("touches") else "")
                     + (f" Done means: {row.get('done')}." if row.get("done") else ""))
    if steps:
        drafts = hub_orch.drafts_of(o)
        lines += ["Record each step as you finish it, with what it produced: a path, or a few words in double quotes:",
                  f"  {step} done <step> --run {run['id']} --produced \"<what>\"",
                  f"Words with a $ or a backtick, or more than a line: write them with the Write tool to a new file in {drafts}/ "
                  "(you may write there without asking) and give --produced-file <that file> instead of --produced.",
                  "Your steps, in order:", listed,
                  f"At a step that waits for the person: write your proposal to a file, and your question to a new file in {drafts}/ "
                  "(its first line the question, each next line one choice), then",
                  f"  {step} wait <step> --run {run['id']} --proposal <file> --ask <the question's file>",
                  "and end your turn. Only the person's answer opens the gate; you are resumed with their own words. "
                  "(If you can't write files: --question \"<one question>\" [--option \"<a choice>\"]… instead of --ask.)",
                  "You can't finish while a step is unrecorded. A step you skip on purpose: record it with --produced \"skipped: <why>\"."]
    lines.append(f"Your scratchpad name is {run.get('role')}-{run['id'][:8]}.")
    return "\n".join(lines)


def subagent_start(o, e):
    import hub_orch
    agent = str(e.get("agent_id") or "")
    kind = str(e.get("agent_type") or "")
    if not hub_orch.RUN.match(agent):
        return
    run = o.run(agent)
    if run is None:
        roles = o.roles()
        if kind not in roles:
            return
        with o.lock():
            rows = hub_orch.lines_of(o.path("launches.jsonl"))
            pick = next((r for r in rows if r.get("role") == kind and not r.get("run")), None)
            if pick is not None:
                pick["run"] = agent
                tmp = o.path(".launches.tmp")
                tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
                os.replace(tmp, o.path("launches.jsonl"))
            run = {"id": agent, "role": kind, "version": roles[kind].get("version"), "row": (pick or {}).get("row"),
                   "isolated": bool((pick or {}).get("isolated")), "started": time.time(), "state": "working", "steps": [],
                   "description": (pick or {}).get("description"), **({"called": pick["called"]} if (pick or {}).get("called") else {})}
            tree = _worktree_of(str(e.get("cwd") or ""))
            if tree:
                run["worktree"] = tree
            o.save_run(run)
    context("SubagentStart", start_text(o, run))


def missing_of(o, run: dict, report: str) -> list:
    import hub_orch
    role = o.roles().get(run.get("role")) or {}
    done = {s.get("id"): s for s in run.get("steps") or []}
    out = []
    for step in hub_orch.steps_of(role):
        if step["id"] not in done:
            out.append(f"step {step['id']}" + (f" ({step.get('name')})" if step.get("name") else ""))
        elif step.get("produces") and not done[step["id"]].get("produced"):
            out.append(f"what step {step['id']} produced ({step['produces']})")
    if not (report or "").strip():
        out.append("your report")
    return out


def subagent_stop(o, e):
    import hub_orch
    agent = str(e.get("agent_id") or "")
    run = o.run(agent)
    if run is None or run.get("end"):
        return  # not a role's run (Claude Code's own helpers stop here too), or already ended (stopped by the person)
    report = str(e.get("last_assistant_message") or "")
    name = hub_orch.role_name(o, run.get("role"))
    person = hub_orch.person_now(o)
    asking = hub_orch.open_gates(o, person, agent)  # the hub's word; if it can't be had, every gate counts as open
    with o.lock():
        run = o.run(agent) or run
        if hub_orch.stop_holds(person, agent) or run.get("end"):
            # the person stopped it (their record, whatever the run file says), or it ended meanwhile: it never finishes here
            if hub_orch.stop_holds(person, agent) and (run.get("end"), run.get("stopped_by")) != ("stopped", "person"):
                run.update(state="ended", end="stopped", stopped_by="person", ended=run.get("ended") or time.time())
                o.save_run(run)
            return
        run["report"] = report[:2000]
        if run.get("state") == "waits" or asking:
            # A role whose question is open ends its turn on purpose, and stays waiting: it never finishes past it,
            # whatever woke it (a stop and a resume included).
            if asking:
                run.update(state="waits", waits=asking[0]["id"])
            o.save_run(run)
            return
        missing = missing_of(o, run, report)
        if not missing:
            run.update(state="ended", end="finished", ended=time.time(), missing=[])
            o.save_run(run)
            kind, block = "run-finished", None
        elif not run.get("sent_back") and not e.get("stop_hook_active"):
            run.update(sent_back=1, missing=missing)
            o.save_run(run)
            kind, block = "step-sent-back", missing
        else:
            run.update(state="ended", end="not finished", ended=time.time(), missing=missing)
            o.save_run(run)
            kind, block = "run-not-finished", None
    first = next((s for s in hub_orch.steps_of(o.roles().get(run.get("role")) or {}) if f"step {s['id']}" in " ".join(missing)), None) if missing else None
    hub_orch.evidence_for(o, kind, "hub", run, step=(first or {}).get("id"), text="; ".join(missing) if missing else None)
    if block:
        here = os.path.dirname(os.path.abspath(__file__))
        out({"decision": "block", "reason": f"Context Hub: you can't finish yet. Missing: {'; '.join(block)}. Do what is missing and record each step "
             f"with /usr/bin/python3 {shlex.quote(os.path.join(here, 'hub_step.py'))} done <step> --run {agent} --produced \"<what>\" "
             "(a step you skip on purpose: --produced \"skipped: <why>\"), then end with your report. This is asked once."})
    elif kind == "run-not-finished":
        hub_orch.queue_tell(o, f"Context Hub: the {name} (agent id {agent}) ended not finished: missing {'; '.join(missing)}. Nothing of it is "
                               f"marked done. Resume it with SendMessage to {agent} if it should finish, or say so in your report.", kind="run")


# ── the orchestrator's own turns ──

def session_start(o, e):
    import hub_orch
    source = str(e.get("source") or "")
    if source == "resume":
        hub_orch.sweep(o, alive=False)  # this process is new: roles of the one before stopped when it closed
    text = hub_orch.take_tells(o)
    if source in ("compact", "clear", "resume"):
        text = hub_orch.brief_of_state(o) + ("\n" + text if text else "")
    context("SessionStart", text)


def main():
    folder = os.environ.get("HUB_ORCH", "")
    if not folder:
        return
    global json, shlex, time
    import json, shlex, time
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import hub_orch
    o = hub_orch.from_env()
    if o is None:
        return
    try:
        e = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(e, dict):
        return
    name = e.get("hook_event_name")
    agent = e.get("agent_id")
    # The feature switch is the hub's (Settings), taken from its proven answer where a role would start or wake
    # (gate_agent, gate_send), never from the config file, which a session could write. A session that started as an
    # orchestrator stays guarded whatever the switch says: its Bash guard, the refusal of helpers that aren't roles.
    if name == "PreToolUse":
        pre(o, e)
    elif name == "SubagentStart":
        subagent_start(o, e)
    elif name == "SubagentStop":
        subagent_stop(o, e)
    elif name == "SessionStart" and not agent:
        session_start(o, e)
    elif name in ("UserPromptSubmit", "PostToolUse") and not agent:
        if name == "PostToolUse" and e.get("tool_name") == "SendMessage":
            handed(o, e)
        context(name, hub_orch.take_tells(o))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:  # where it guards a launch or a gate, a crash refuses (onFailure "block"); elsewhere it lets the session work
        sys.stderr.write(f"Context Hub's orchestrator hook failed: {type(error).__name__}: {error}\n")
        sys.exit(1)
