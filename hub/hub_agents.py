"""What Claude is doing and which agents exist, read from its transcripts and agent files.

Transcripts grow by appending, so each one is read from where the last read stopped.
"""
import json, re, threading, time
from datetime import datetime
from pathlib import Path

import hub_models
import hub_turns as turns

HOME = Path.home()
KINDS = {"Read": "r", "Grep": "r", "Glob": "r", "WebFetch": "r", "WebSearch": "r", "ToolSearch": "r",
         "Edit": "e", "Write": "e", "NotebookEdit": "e", "Bash": "x", "Agent": "a", "Task": "a"}
TRACE_LIMIT = 64
TURN_TRACE = 60  # a prompt's own steps, as a string of trace kinds ("rrex!"), the newest
REPLY_LIMIT = 400  # Claude's last words in a prompt's turn
FILES_SHOWN = 8  # the files a subagent changed, by name; the rest are counted
# What a tool call counts as in a helper's tally (crew()'s helpers[].counts): reads, edits, commands, searches, other.
TALLY = {"Read": "read", "WebFetch": "read", "NotebookRead": "read", "Edit": "edit", "Write": "edit", "NotebookEdit": "edit",
         "Bash": "run", "Grep": "search", "Glob": "search", "WebSearch": "search", "ToolSearch": "search"}
PROMPT_LIMIT = 400  # the newest prompts a session keeps for its timeline
HELPER_LIMIT = 300  # and the newest helpers (background commands, monitors, loops, workflows)
EDIT_LIMIT = 4000  # and the newest file edits, by where they are in the transcript (hub_turns.py reads their text when asked)
NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
COMMAND = re.compile(r"<command-name>\s*(/?[^<\s]+)\s*</command-name>.*?<command-args>(.*?)</command-args>", re.S)
PHASES = re.compile(r"phases\s*:\s*\[(.*?)\]", re.S)
TITLE = re.compile(r"title\s*:\s*['\"`]([^'\"`]{1,60})['\"`]")
AGENT_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_digests, _lock = {}, threading.Lock()


def _name(path) -> str:
    return Path(str(path)).name or str(path)


def phrase(tool: str, given: dict) -> str:
    """One plain line about a tool call."""
    if tool == "Read":
        return f"Reading {_name(given.get('file_path', ''))}"
    if tool in ("Edit", "Write", "NotebookEdit"):
        return f"Editing {_name(given.get('file_path') or given.get('notebook_path', ''))}"
    if tool == "Bash":
        return str(given.get("description") or "Running a command")[:120]
    if tool in ("Grep", "Glob"):
        return f"Searching for {str(given.get('pattern', ''))[:60]}"
    if tool in ("Agent", "Task"):
        return f"Delegating: {str(given.get('description', 'a subagent'))[:100]}"
    if tool == "WebSearch":
        return "Searching the web"
    if tool == "WebFetch":
        return "Reading a web page"
    if tool == "Skill":
        return f"Using the {given.get('skill', '')} skill"
    if tool.startswith("mcp__"):
        return f"Using {tool.split('__')[1].replace('claude_ai_', '').replace('_', ' ')}"
    return tool


def model_id(raw) -> str:
    match = re.search(r"opus|sonnet|haiku|fable", str(raw or ""))
    return match[0] if match else ""


def _fresh(path: Path) -> dict:
    return {"path": str(path), "offset": 0, "trace": [], "tools": {}, "now": "", "said": "", "last": "", "model": "", "ran": "", "launched": {}, "title": "",
            # What the crew view draws (see "What Claude runs beside itself" in hub/README.md): your prompts, in order, and
            # everything Claude set going beside itself, by the tool call that started it.
            "prompts": [], "helpers": {}, "tasks": {}, "asks": {}, "wakes": [], "goal": None, "messages": [], "first": 0.0,
            # What each prompt changed (hub_turns.py): every edit that went through, as counts and the transcript offsets of
            # its call and result; an edit waits in "editing" for its result. "shell": a helper ran a command that may write.
            "edits": [], "editing": {}, "shell": False,
            # Its tool calls by what they count as (TALLY), and each model it ran in turn ({"ran", "at"}, a new one only
            # when it changes): "Ran on Opus 5.5, then Fable 5.2".
            "tally": {}, "rans": []}


def _first_line(text: str) -> str:
    line = next((row.strip() for row in text.splitlines() if row.strip()), "")
    return re.sub(r"[*`#]+", "", line)[:180]


def _when(entry: dict) -> float:
    """An entry's time in seconds, 0 when it has none."""
    stamp = str(entry.get("timestamp") or "")
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if stamp else 0.0
    except ValueError:
        return 0.0


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(str(b.get("text", "")) for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def _prompt(digest: dict, entry: dict, content, at: float):
    """One thing said to Claude, as the timeline shows it. Yours (typed, queued, a slash command, an answer, a picture, a
    shell line, an interrupt) and what others sent (a loop waking it, another session) are told apart by entry["origin"]."""
    origin = (entry.get("origin") or {}).get("kind") if isinstance(entry.get("origin"), dict) else None
    if origin == "task-notification" or entry.get("isMeta"):
        return
    text = _text(content).strip()
    picture = isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "image" for b in content)
    kind, cmd = "prompt", ""
    if entry.get("isCompactSummary"):
        kind, text = "compact", "The conversation was summarised to make room"
    elif origin == "peer":
        kind = "peer"
        text = re.sub(r"<[^>]+>", " ", text).strip()
    elif origin not in (None, "human"):
        kind = "auto"
    elif text.startswith("<local-command-stdout>") or text.startswith("<local-command-caveat>") or text.startswith("<bash-stdout>"):
        return
    elif "<command-name>" in text:
        found = COMMAND.search(text)
        if not found:
            return
        cmd, args = found[1] if found[1].startswith("/") else "/" + found[1], found[2].strip()
        kind, text = "command", f"{cmd} {args}".strip()
    elif text.startswith("<bash-input>"):
        kind, text = "shell", re.sub(r"</?bash-input>", "", text).strip()
    elif text.startswith("[Request interrupted"):
        kind, text = "interrupt", "You stopped Claude"
    elif text.startswith("<"):
        return
    elif not text and not picture:
        return
    if kind == "command" and cmd == "/goal":
        args = text[len(cmd):].strip()
        digest["goal"] = None if args in ("", "clear", "off", "stop") else {"text": args[:600], "at": at, "checks": 0, "last": "", "last_at": 0.0}
    if kind == "command" and cmd in ("/loop",) and digest["wakes"] is not None:
        digest["loop_prompt"] = text[len(cmd):].strip()[:300]
    prompts = digest["prompts"]
    prompts.append({"n": (prompts[-1]["n"] + 1) if prompts else 1, "at": at, "ts": str(entry.get("timestamp") or ""), "kind": kind, "cmd": cmd,
                    "text": text[:600], "picture": picture, "steps": 0, "helpers": 0, **_turn_fields()})
    del prompts[:-PROMPT_LIMIT]


def _turn_fields() -> dict:
    """What a prompt's turn gathers as Claude answers it (the crew panel's detail): when its last reply came, the model
    that answered it first, its last words and its steps."""
    return {"end": 0.0, "ran": "", "reply": "", "trace": ""}


def _helper(digest: dict, tool_id, kind: str, title: str, at: float, **more) -> dict:
    helper = {"id": tool_id, "kind": kind, "title": title[:160], "at": at, "end": 0.0, "status": "running",
              "prompt": digest["prompts"][-1]["n"] if digest["prompts"] else 0, **more}
    digest["helpers"][tool_id] = helper
    if digest["prompts"]:
        digest["prompts"][-1]["helpers"] += 1
    if len(digest["helpers"]) > HELPER_LIMIT:
        for old in list(digest["helpers"])[: len(digest["helpers"]) - HELPER_LIMIT]:
            digest["helpers"].pop(old, None)
    return helper


def _notice(digest: dict, text: str, at: float):
    """A task Claude left running has ended: <task-notification> with its id, status and a one-line summary."""
    for body in NOTICE.findall(text or ""):
        task = re.search(r"<task-id>\s*([^<\s]+)", body)
        status = re.search(r"<status>\s*([^<\s]+)", body)
        summary = re.search(r"<summary>(.*?)</summary>", body, re.S)
        helper = digest["helpers"].get(digest["tasks"].get(task[1])) if task else None
        if helper is None or helper["status"] != "running" or not status:
            continue
        word = status[1].lower()
        helper["status"] = "done" if word in ("completed", "complete", "done", "success") else "failed" if word in ("failed", "error") else "stopped"
        helper["end"] = at
        if summary:
            helper["summary"] = summary[1].strip()[:300]


def _started(digest: dict, tool: str, tool_id, given: dict, at: float):
    """A tool call that sets something going beside Claude: a workflow, a loop's next wake-up, a timer, a monitor, a
    background command, a message to another agent, or a stop."""
    if tool == "Workflow":
        script = str(given.get("script") or "")
        name = re.search(r"name\s*:\s*['\"`]([^'\"`]{1,80})['\"`]", script)
        phases = PHASES.search(script)
        _helper(digest, tool_id, "workflow", name[1] if name else str(given.get("name") or "Workflow"), at,
                phases=TITLE.findall(phases[1])[:12] if phases else [], run="", summary="")
    elif tool == "ScheduleWakeup":
        digest["wakes"].append({"at": at, "reason": str(given.get("reason") or "")[:200], "delay": int(float(given.get("delaySeconds") or 0)),
                                "next": at + float(given.get("delaySeconds") or 0), "prompt": str(given.get("prompt") or "")[:200], "stop": bool(given.get("stop")), "tool": tool_id})
        del digest["wakes"][:-60]
    elif tool == "AskUserQuestion":
        questions = given.get("questions") if isinstance(given.get("questions"), list) else []
        first = questions[0] if questions and isinstance(questions[0], dict) else {}
        digest["asks"][tool_id] = {"at": at, "question": str(first.get("question") or "")[:600]}
        if len(digest["asks"]) > 64:  # questions never answered (an interrupted turn): the oldest go
            digest["asks"].pop(next(iter(digest["asks"])))
    elif tool == "CronCreate":
        _helper(digest, tool_id, "timer", str(given.get("cron") or "Timer"), at, runs=str(given.get("prompt") or "")[:300], recurring=bool(given.get("recurring")), next=0.0)
    elif tool == "CronDelete":
        for helper in digest["helpers"].values():
            if helper["kind"] == "timer" and helper.get("job") == str(given.get("id") or given.get("job_id") or "") and helper["status"] == "running":
                helper.update(status="stopped", end=at)
    elif tool == "Monitor":
        _helper(digest, tool_id, "monitor", str(given.get("description") or given.get("command") or "Monitor")[:160], at,
                until=at + float(given.get("timeout_ms") or 0) / 1000 if given.get("timeout_ms") else 0.0, command=str(given.get("command") or "")[:400])
    elif tool == "Bash" and given.get("run_in_background"):
        _helper(digest, tool_id, "command", str(given.get("description") or given.get("command") or "Command")[:160], at, command=str(given.get("command") or "")[:400])
    elif tool == "SendMessage":
        digest["messages"].append({"at": at, "to": str(given.get("to") or given.get("recipient") or "")[:80],
                                   "summary": str(given.get("summary") or given.get("message") or "")[:200],
                                   "prompt": digest["prompts"][-1]["n"] if digest["prompts"] else 0})
        del digest["messages"][:-80]
    elif tool == "TaskStop":
        helper = digest["helpers"].get(digest["tasks"].get(str(given.get("task_id") or given.get("id") or "")))
        if helper is not None and helper["status"] == "running":
            helper.update(status="stopped", end=at)


def _result(digest: dict, tool_id, block: dict, outcome, at: float):
    """What a starting call answered: the task id its end will be announced by, or that it failed to start."""
    helper = digest["helpers"].get(tool_id)
    outcome = outcome if isinstance(outcome, dict) else {}
    if tool_id in digest["asks"]:  # your answer to Claude's question is a prompt of yours too
        ask = digest["asks"].pop(tool_id)
        answers = outcome.get("answers") if isinstance(outcome.get("answers"), dict) else {}
        said = "; ".join(str(v) for v in answers.values() if v) or ("" if block.get("is_error") else _text(block.get("content")).strip())
        if said and not block.get("is_error"):
            prompts = digest["prompts"]
            prompts.append({"n": (prompts[-1]["n"] + 1) if prompts else 1, "at": at, "ts": "", "kind": "answer", "cmd": "", "text": said[:600], "picture": False, "steps": 0, "helpers": 0,
                            "question": ask["question"], "asked_at": ask["at"], **_turn_fields()})
            del prompts[:-PROMPT_LIMIT]
        return
    wakes = digest["wakes"]
    if wakes and wakes[-1].get("tool") == tool_id and outcome.get("scheduledFor"):
        wakes[-1]["next"] = float(outcome["scheduledFor"]) / 1000
    if helper is None:
        return
    if block.get("is_error"):
        helper.update(status="failed", end=at, summary=_text(block.get("content")).strip()[:300] if not isinstance(block.get("content"), str) else str(block["content"])[:300])
        return
    task = outcome.get("taskId") or outcome.get("backgroundTaskId") or outcome.get("id")
    if task:
        digest["tasks"][str(task)] = tool_id
        helper["task"] = str(task)
    if helper["kind"] == "workflow":
        helper.update(run=str(outcome.get("runId") or ""), summary=str(outcome.get("summary") or "")[:400], dir=str(outcome.get("transcriptDir") or ""))
        if outcome.get("workflowName"):
            helper["title"] = str(outcome["workflowName"])[:160]
    elif helper["kind"] == "timer":
        helper.update(job=str(outcome.get("id") or ""), title=str(outcome.get("humanSchedule") or helper["title"])[:160],
                      next=float(outcome.get("nextFireAt") or 0) / 1000, recurring=bool(outcome.get("recurring", helper.get("recurring"))))
        if not helper["recurring"]:
            helper["status"] = "running"
    elif helper["kind"] == "command" and not outcome.get("backgroundTaskId"):
        helper.update(status="done", end=at)  # it finished before it was sent to the background


def _absorb(digest: dict, raw: bytes, is_subagent: bool, where: int = 0):
    try:
        entry = json.loads(raw)
    except ValueError:
        return
    if entry.get("type") == "custom-title" and not is_subagent:  # the name Claude shows, after a /rename or --name
        digest["title"] = str(entry.get("customTitle") or "")[:120]
        return
    at = _when(entry)
    if not is_subagent:
        if at and not digest["first"]:
            digest["first"] = at
        if entry.get("type") == "queue-operation" and entry.get("operation") == "enqueue":
            _notice(digest, str(entry.get("content") or ""), at)
            return
        if entry.get("type") == "user" and not entry.get("isSidechain"):
            content = (entry.get("message") or {}).get("content")
            words = _text(content)
            if "<task-notification>" in words:
                _notice(digest, words, at)
            if entry.get("isMeta") and entry.get("hookText") and words.lstrip().startswith("Stop hook feedback") and digest["goal"]:
                verdict = words.split("]:", 1)[1] if "]:" in words else words
                digest["goal"].update(checks=digest["goal"]["checks"] + 1, last=verdict.strip()[:400], last_at=at)
            if not (isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)):
                _prompt(digest, entry, content, at)
    if entry.get("isMeta") or (entry.get("isSidechain") and not is_subagent) or entry.get("type") not in ("user", "assistant"):
        return
    message = entry.get("message") or {}
    content = message.get("content")
    if not isinstance(content, list):
        return
    turn = digest["prompts"][-1] if digest["prompts"] and not is_subagent else None
    if entry["type"] == "assistant":
        digest["model"] = model_id(message.get("model")) or digest["model"]
        ran = hub_models.ran(message.get("model"))
        digest["ran"] = ran or digest.get("ran", "")
        rans = digest.setdefault("rans", [])
        if ran and (not rans or rans[-1]["ran"] != ran):
            rans.append({"ran": ran, "at": at})
            del rans[:-8]
        if turn is not None:
            turn.setdefault("end", 0.0)
            turn["end"] = max(turn["end"], at)
            if ran and not turn.get("ran"):
                turn["ran"] = ran
    for block in content:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text" and entry["type"] == "assistant":
            text = str(block.get("text", ""))
            line = _first_line(text)
            if line and not line.startswith("<"):
                digest["said"], digest["now"], digest["last"] = line, "", text[-4000:]
                if turn is not None:
                    turn["reply"] = text.strip()[:REPLY_LIMIT]
        elif kind == "tool_use":
            tool, given = str(block.get("name", "")), block.get("input") or {}
            digest["last"] = ""
            digest["tools"][block.get("id")] = len(digest["trace"])
            digest["trace"].append(KINDS.get(tool, "m"))
            tally = digest.setdefault("tally", {})
            tally[TALLY.get(tool, "other")] = tally.get(TALLY.get(tool, "other"), 0) + 1
            if turn is not None:
                turn["trace"] = (turn.get("trace", "") + KINDS.get(tool, "m"))[-TURN_TRACE:]
            digest["now"] = phrase(tool, given)
            if digest["prompts"] and not is_subagent:
                digest["prompts"][-1]["steps"] += 1
            if tool in turns.EDITS and turns.target(tool, given):
                if len(digest["editing"]) >= 64:  # results that never came (an interrupted turn): the oldest text goes
                    digest["editing"].pop(next(iter(digest["editing"])))
                digest["editing"][block.get("id")] = {"id": block.get("id"), "tool": tool, "path": turns.target(tool, given), "use": where, "given": given,
                                                      "n": digest["prompts"][-1]["n"] if digest["prompts"] and not is_subagent else 0}
            elif tool == "Bash" and turns.may_write(given.get("command")):
                if digest["prompts"] and not is_subagent:
                    digest["prompts"][-1]["shell"] = True
                elif is_subagent:
                    digest["shell"] = True
            if tool in ("Agent", "Task"):
                digest["launched"][block.get("id")] = {"tool": block.get("id"), "type": str(given.get("subagent_type") or "agent"), "what": str(given.get("description", ""))[:160],
                                                       "prompt": str(given.get("prompt", ""))[:4000], "result": None, "failed": False, "background": False,
                                                       "at": at, "end": 0.0, "asked": digest["prompts"][-1]["n"] if digest["prompts"] else 0}
                if digest["prompts"] and not is_subagent:
                    digest["prompts"][-1]["helpers"] += 1
            elif not is_subagent:
                _started(digest, tool, block.get("id"), given, at)
        elif kind == "tool_result":
            tool_id = block.get("tool_use_id")
            if block.get("is_error") and tool_id in digest["tools"]:
                digest["trace"][digest["tools"][tool_id]] = "!"
            edit = digest["editing"].pop(tool_id, None)
            if edit is not None and not block.get("is_error"):
                outcome = entry.get("toolUseResult")
                added, removed, exact = turns.counts(edit["tool"], edit.pop("given"), outcome)
                digest["edits"].append({**edit, "added": added, "removed": removed, "exact": exact, "res": where, "file": digest["path"],
                                        "made": isinstance(outcome, dict) and outcome.get("type") == "create"})
                del digest["edits"][:-EDIT_LIMIT]
            if not is_subagent:
                _result(digest, tool_id, block, entry.get("toolUseResult"), at)
            launched = digest["launched"].get(tool_id)
            if launched is not None:
                outcome0 = entry.get("toolUseResult")
                if isinstance(outcome0, dict) and outcome0.get("agentId"):
                    digest["tasks"][str(outcome0["agentId"])] = tool_id
                if not launched.get("end") and not (isinstance(outcome0, dict) and outcome0.get("status") in ("async_launched", "launched", "running")):
                    launched["end"] = at
                outcome = entry.get("toolUseResult")
                status = outcome.get("status") if isinstance(outcome, dict) else ""
                launched["background"] = status in ("async_launched", "launched", "running")
                launched["failed"] = bool(block.get("is_error"))
                if not launched["background"]:
                    body = block.get("content")
                    text = body if isinstance(body, str) else "\n".join(str(x.get("text", "")) for x in body or [] if isinstance(x, dict))
                    text = re.sub(r"\s*<tools-used-before-summary>.*?</tools-used-before-summary>\s*", "", text, flags=re.S)
                    launched["result"] = re.sub(r"^\s*\[[Hh]arness[^\n]*\]\s*$", "", text, flags=re.M).strip()[:6000]


def digest_of(key: str, path, is_subagent: bool = False) -> dict:
    if path is None or not Path(path).exists():
        return _fresh(Path("/nonexistent"))
    path = Path(path)
    with _lock:
        digest = _digests.get(key)
        size = path.stat().st_size
        if digest is None or digest["path"] != str(path) or size < digest["offset"]:
            digest = _digests[key] = _fresh(path)
        if size > digest["offset"]:
            with open(path, "rb") as handle:
                handle.seek(digest["offset"])
                chunk = handle.read()
            end = chunk.rfind(b"\n")  # a line still being written waits for the next read
            if end >= 0:
                where = digest["offset"]  # each line's place in the file, so an edit's text can be read again (hub_turns.read_line)
                for raw in chunk[:end].split(b"\n"):
                    _absorb(digest, raw, is_subagent, where)
                    where += len(raw) + 1
                digest["offset"] += end + 1
        return digest


def forget(sid: str):
    with _lock:
        for key in [k for k in _digests if k == sid or k.startswith(sid + ":")]:
            del _digests[key]


_meta_cache = {}  # a subagent's meta file, read again only when it changed: {path: ((mtime, size), meta)}


def _metas(transcript: Path) -> dict:
    found = {}
    for path in (transcript.with_suffix("") / "subagents").glob("agent-*.meta.json"):
        try:
            seen = path.stat()
            stamp = (seen.st_mtime_ns, seen.st_size)
            kept = _meta_cache.get(str(path))
            if kept and kept[0] == stamp:
                meta = kept[1]
            else:
                meta = json.loads(path.read_text())
                if len(_meta_cache) > 4000:
                    _meta_cache.clear()
                _meta_cache[str(path)] = (stamp, meta)
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        found[meta.get("toolUseId")] = {**meta, "agent": path.name[len("agent-"):-len(".meta.json")]}
    return found


def _status(launched: dict, meta: dict) -> str:
    if launched["failed"]:
        return "failed"
    if meta.get("finished") is True or launched["result"] is not None:
        return "done"
    return "running"


def _live(state: str, alive: bool) -> str:
    return "stopped" if state == "running" and not alive else state


def _loop(digest: dict, alive: bool) -> dict:
    """The loop, if Claude is pacing itself (ScheduleWakeup) or a timer repeats: its wake-ups and the next one."""
    wakes = digest["wakes"]
    if not wakes:
        return None
    last = wakes[-1]
    waiting = alive and not last.get("stop") and last["next"] > time.time() - 90
    return {"wakes": [{"at": w["at"], "next": w["next"], "reason": w["reason"]} for w in wakes[-24:]], "count": len(wakes),
            "next": last["next"] if waiting else 0, "reason": last["reason"], "prompt": digest.get("loop_prompt") or ("" if last["prompt"].startswith("<<") else last["prompt"])}


def counts(sid: str, transcript, alive: bool) -> dict:
    """How many subagents this session started and how many are still going, and what else runs beside it: a workflow,
    a loop, background commands and the goal. Small, as every session's row carries it."""
    if transcript is None:
        return {"running": 0, "total": 0}
    digest = digest_of(sid, transcript)
    launched = digest["launched"]
    metas = _metas(transcript) if launched else {}
    doing = [a["what"] for tool, a in launched.items() if _status(a, metas.get(tool, {})) == "running"] if alive else []
    # The sidebar nests the latest few under the session's row: running first, then the newest, each with its state.
    rows = []
    for tool, a in reversed(list(launched.items())):
        state = _status(a, metas.get(tool, {}))
        rows.append({"id": tool, "what": a["what"] or a["type"], "type": metas.get(tool, {}).get("agentType") or a["type"], "state": state if alive or state != "running" else "stopped"})
    rows.sort(key=lambda r: r["state"] != "running")
    helpers = [h for h in digest["helpers"].values() if _live(h["status"], alive) == "running"]
    flows = [h for h in digest["helpers"].values() if h["kind"] == "workflow"]
    flow = flows[-1] if flows else None
    out = {"running": len(doing), "total": len(launched), "doing": doing[:4], "list": rows[:6],
           "busy": {kind: sum(1 for h in helpers if h["kind"] == kind) for kind in ("workflow", "command", "monitor", "timer") if any(h["kind"] == kind for h in helpers)},
           "prompts": len(digest["prompts"]) and digest["prompts"][-1]["n"],
           # a workflow, command, monitor or timer that failed in the last hour: the strip turns rose until it is old news
           "failed": sum(1 for h in digest["helpers"].values() if h["status"] == "failed" and (h.get("end") or h["at"]) > time.time() - 3600)}
    if flow:
        out["flow"] = {"title": flow["title"], "state": _live(flow["status"], alive), "phases": flow.get("phases", [])}
    loop = _loop(digest, alive)
    if loop:
        out["loop"] = {"next": loop["next"], "from": loop["wakes"][-1]["at"] if loop["wakes"] else 0, "count": loop["count"], "reason": loop["reason"][:120]}  # from: when it last went to sleep, for the ring
    if digest["goal"]:
        out["goal"] = {"text": digest["goal"]["text"][:160], "checks": digest["goal"]["checks"]}
    return out


def subagents(sid: str, transcript, alive: bool) -> list:
    """Each subagent, newest first, with what it was asked, what it reported and what it did."""
    if transcript is None:
        return []
    metas, out = _metas(transcript), []
    for tool, launched in digest_of(sid, transcript)["launched"].items():
        meta = metas.get(tool, {})
        status = _status(launched, meta)
        row = {"id": tool, "type": meta.get("agentType") or launched["type"], "what": launched["what"], "prompt": launched["prompt"], "result": launched["result"],
               "status": status if alive or status != "running" else "stopped", "now": "", "said": "", "trace": [], "tools": 0, "model": model_id(meta.get("pickedEffortModel") or meta.get("model")),
               "ran": hub_models.ran(meta.get("pickedEffortModel") or meta.get("model"))}
        if meta.get("agent"):
            detail = digest_of(f"{sid}:{meta['agent']}", transcript.with_suffix("") / "subagents" / f"agent-{meta['agent']}.jsonl", True)
            row.update(now=detail["now"], said=detail["said"], trace=detail["trace"][-TRACE_LIMIT:], tools=len(detail["trace"]))
            row["model"] = detail["model"] or row["model"]
            row["ran"] = detail.get("ran") or row["ran"]
            row["counts"] = dict(detail.get("tally") or {})
            row["files"], row["files_more"] = _files(detail["edits"])
        out.append(row)
    out.reverse()
    return out


def _files(edits: list) -> tuple:
    """The files a subagent changed, in the order it first changed them, each with its lines added and removed: the
    first FILES_SHOWN, and how many more."""
    files = {}
    for e in edits:
        one = files.setdefault(e["path"], {"path": e["path"], "added": 0, "removed": 0})
        one["added"] += e["added"]
        one["removed"] += e["removed"]
    shown = list(files.values())
    return shown[:FILES_SHOWN], max(0, len(shown) - FILES_SHOWN)


def _flow_agents(sid: str, transcript: Path, flow: dict, alive: bool) -> list:
    """A workflow's agents, from its journal (started, then a result), each with its label and phase. Only the ones
    still working are read for what they do now: a finished workflow's transcripts can be hundreds of megabytes."""
    run = flow.get("run") or ""
    folder = transcript.with_suffix("") / "subagents" / "workflows" / run if run and re.match(r"^[A-Za-z0-9_-]{1,80}$", run) else None
    if folder is None or not (folder / "journal.jsonl").exists():
        return []
    agents, order = {}, []
    try:
        lines = (folder / "journal.jsonl").read_text(errors="ignore").splitlines()[-2000:]
    except OSError:
        return []
    for raw in lines:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        agent = str(row.get("agentId") or "")
        if not re.match(r"^[A-Za-z0-9_-]{1,80}$", agent):
            continue
        if row.get("type") == "started" and agent not in agents:
            agents[agent] = {"id": agent, "label": str(row.get("label") or "")[:80], "phase": str(row.get("phase") or "")[:60], "status": "running",
                             "result": "", "now": "", "trace": [], "tools": 0, "model": "", "ran": ""}
            order.append(agent)
        elif row.get("type") in ("result", "failed", "error") and agent in agents:
            agents[agent]["status"] = "done" if row.get("type") == "result" else "failed"
            agents[agent]["result"] = str(row.get("result") or row.get("error") or "")[:1200]
    flow_state = _live(flow["status"], alive)
    for agent in order:
        a = agents[agent]
        if a["status"] == "running" and flow_state != "running":
            a["status"] = "stopped"
        try:
            meta = json.loads((folder / f"agent-{agent}.meta.json").read_text())
            a["model"] = model_id(meta.get("pickedEffortModel") or meta.get("model"))
            a["ran"] = hub_models.ran(meta.get("pickedEffortModel") or meta.get("model"))
        except (OSError, ValueError):
            pass
        if a["status"] == "running":
            detail = digest_of(f"{sid}:wf:{agent}", folder / f"agent-{agent}.jsonl", True)
            a.update(now=detail["now"], trace=detail["trace"][-TRACE_LIMIT:], tools=len(detail["trace"]))
    return [agents[a] for a in order][-60:]


def _all_edits(sid: str, transcript) -> tuple:
    """Every edit of the session, each with the prompt it belongs to: Claude's own, then its subagents', which count for
    the prompt that started them. And the prompts whose subagents ran a command that may write."""
    digest = digest_of(sid, transcript)
    edits, shell = list(digest["edits"]), set()
    if digest["launched"]:
        metas = _metas(Path(transcript))
        for tool, launched in digest["launched"].items():
            agent = metas.get(tool, {}).get("agent")
            if not agent or not launched.get("asked"):
                continue
            detail = digest_of(f"{sid}:{agent}", Path(transcript).with_suffix("") / "subagents" / f"agent-{agent}.jsonl", True)
            edits += [{**e, "n": launched["asked"], "helper": True} for e in detail["edits"]]
            if detail["shell"]:
                shell.add(launched["asked"])
    return edits, shell


def changed(sid: str, transcript) -> dict:
    """What each prompt changed, by its number: {"files", "added", "removed", "shell"}. A prompt that edited no file
    isn't in it, even when it ran commands: what a command changed can't be known."""
    if transcript is None:
        return {}
    edits, shell = _all_edits(sid, transcript)
    out = {}
    for e in edits:
        if not e["n"]:
            continue
        one = out.setdefault(e["n"], {"files": set(), "added": 0, "removed": 0, "shell": False, "helper": False})
        one["files"].add(e["path"]); one["added"] += e["added"]; one["removed"] += e["removed"]
        one["helper"] = one["helper"] or bool(e.get("helper"))
    shell |= {p["n"] for p in digest_of(sid, transcript)["prompts"] if p.get("shell")}
    own = digest_of(sid, transcript)["edits"]
    if len(own) >= EDIT_LIMIT and own[0]["n"]:  # the oldest edits were let go: a prompt that far back would be undercounted, so it says nothing
        out = {n: one for n, one in out.items() if n > own[0]["n"]}
    for n, one in out.items():
        one["files"] = len(one["files"])
        one["shell"] = n in shell
    return out


def turn_edits(sid: str, transcript, n: int) -> tuple:
    """One prompt: (the prompt, its edits in order, whether it ran a command that may write)."""
    if transcript is None:
        return None, [], False
    digest = digest_of(sid, transcript)
    prompt = next((p for p in digest["prompts"] if p["n"] == n), None)
    edits, shell = _all_edits(sid, transcript)
    return prompt, [e for e in edits if e["n"] == n], bool(prompt and prompt.get("shell")) or n in shell


def crew(sid: str, transcript, alive: bool) -> dict:
    """Everything the crew view and the map draw for one session: Claude itself, your prompts in order, its subagents,
    workflows with their phases and agents, background commands, monitors, timers, the loop, the goal and messages."""
    if transcript is None:
        return {"lead": None, "prompts": [], "helpers": [], "loop": None, "goal": None, "messages": []}
    digest = digest_of(sid, transcript)
    lead = {"now": digest["now"] if alive else "", "said": digest["said"], "model": digest["model"], "ran": digest.get("ran", ""), "trace": digest["trace"][-TRACE_LIMIT:],
            "tools": len(digest["trace"]), "at": digest["first"], "models": list(digest.get("rans") or [])}
    helpers = []
    for row in subagents(sid, transcript, alive):
        launched = digest["launched"].get(row["id"], {})
        helpers.append({"id": row["id"], "kind": "agent", "title": row["what"] or row["type"], "type": row["type"], "status": row["status"],
                        "at": launched.get("at", 0.0), "end": launched.get("end", 0.0), "prompt": launched.get("asked", 0), "now": row["now"], "said": row["said"],
                        "trace": row["trace"], "tools": row["tools"], "model": row["model"], "ran": row.get("ran", ""), "result": (row["result"] or "")[:1500], "asked": row["prompt"][:1500],
                        "background": launched.get("background", False), "counts": row.get("counts", {}), "files": row.get("files", []), "files_more": row.get("files_more", 0)})
    for helper in digest["helpers"].values():
        out = {k: v for k, v in helper.items() if k not in ("dir",)}
        out["status"] = _live(helper["status"], alive)
        if helper["kind"] == "workflow":
            out["agents"] = _flow_agents(sid, Path(transcript), helper, alive)
            seen = [a["phase"] for a in out["agents"] if a["phase"]]
            out["phases"] = list(dict.fromkeys([*helper.get("phases", []), *seen]))[:12]
        if helper["kind"] == "timer" and out["status"] == "running" and not helper.get("recurring") and helper.get("next") and helper["next"] < time.time():
            out["status"] = "done"
        helpers.append(out)
    helpers.sort(key=lambda h: h.get("at") or 0)
    goal = dict(digest["goal"]) if digest["goal"] else None
    import hub_settings  # here: the settings module reads the hub's data, which imports this one
    made = changed(sid, transcript) if hub_settings.value("feature_prompt_changes") else {}
    prompts = [{**p, "changed": made[p["n"]]} if p["n"] in made else p for p in digest["prompts"][-PROMPT_LIMIT:]]
    return {"lead": lead, "prompts": prompts, "helpers": helpers[-HELPER_LIMIT:], "loop": _loop(digest, alive),
            "goal": goal, "messages": digest["messages"][-40:], "alive": alive, "now": time.time()}


def _parse_definition(path: Path, source: str):
    try:
        text = path.read_text(errors="ignore")
    except OSError:
        return None
    fields, body = {}, text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            body = parts[2].strip()
            for line in parts[1].splitlines():
                if ":" in line and not line.startswith((" ", "\t")):
                    key, value = line.split(":", 1)
                    fields[key.strip()] = value.strip().strip("\"'")
    name = fields.get("name") or path.stem
    if not AGENT_NAME.match(name):
        return None
    return {"name": name, "description": fields.get("description", "")[:400], "model": fields.get("model", ""), "tools": fields.get("tools", ""), "source": source, "body": body[:8000]}


def definitions(repos: list) -> list:
    """The agents you can start or delegate to here: the project's, then your personal ones."""
    found = {}
    for folder, source in [*((Path(r) / ".claude" / "agents", "project") for r in repos), (HOME / ".claude" / "agents", "personal")]:
        for path in sorted(folder.glob("*.md")) if folder.exists() else []:
            agent = _parse_definition(path, source)
            if agent and agent["name"] not in found:
                found[agent["name"]] = agent
    return list(found.values())
