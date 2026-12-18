# Orchestrator, roles, pull requests, learning and templates

The design for one loop: brief → orchestrator → roles do the work → a pull request, followed to the end → lessons →
better roles and a better next brief. Built in five phases, one branch and one pull request each, each on the one before.

This page is the engineering half: stored data, flows, gates, failures, decisions. The interface half is in
[`orchestrator/`](orchestrator/): `research.md` (what was studied), `ia.md` (the map before and after), `directions.md`
(the directions explored and the one chosen), `spec.md` (every screen and state, for builders), `motion.md`, the
clickable mock-up in `orchestrator/mockup/index.html`, and `decisions.md` (the designer's reasons).

## Where the build stands

Updated at the end of each phase. A fresh session reads this section first.

| Phase | What | Branch | State |
|---|---|---|---|
| 0 | Helpers in worktrees reach memory and start from the orchestrator's commit | `feat/orch-0-worktrees` | built, pull request open |
| 1 | Orchestrator, roles, Settings › Roles, Brief, evidence | `feat/orch-1-roles` | built, pull request open (on phase 0's branch) |
| 2 | Pull request tracker | `feat/orch-2-prs` | built, pull request open (on phase 1's branch) |
| 3 | Learning: evidence → proposals → did it help | `feat/orch-3-learning` | built, pull request open (on phase 2's branch) |
| 4 | Templates | `feat/orch-4-templates` | built, pull request open (on phase 3's branch) |
| after 4 | Paired devices: changes only from browsers paired at the Mac | `feat/orch-5-access` | built (on phase 4's branch) |
| 5 | Roles as full sessions; a role's view of memory | not in this build | see "Phase 5" |

**How the build is run.** The base is `origin/main` at `221dc71`. Work happens in a git worktree of its own
(`~/projects/ctx-orch`), never in the checkouts the installed hub and the kit's jobs run from. A lab hub from that
worktree runs on its own port, state folder, tmux socket and config (`hub/README.md`, "A second instance"). Nothing is
merged to `main` by an agent.

**What phase 2 must know** (from phase 1; details in `hub/README.md`, "Roles" and "Orchestrator").
- To send words to a session, now or when it is next free or resumed: `hub_orch.tell` / `queue_tell`. To wake one role:
  `POST /api/orch/<sid>/runs/<run>/resume` (refused while its question is open). To start one session as a role:
  `POST /api/sessions {role}`. Evidence has one writer, `hub_orch.evidence()`, and takes `pr`.
- A page never assumes a switch is on before `/api/settings` answered (`feature()` reads true until then), never draws
  an orchestrator's thing as the plain thing meanwhile, redraws from a poll only when its data changed and never under
  typed text or a press, and keys no object by a name from data. Phase 2 puts these in `hub/ui/kit.js` and checks them
  in `hub/tests/browser_kit.py` for every new page.
- Labs: a browser suite runs on a clean instance with a throwaway HOME and a stub `claude` in its `~/.local/bin`;
  seeding under a running hub reads as "changed outside the hub". `orch_browser_check.py --seed/--clear/--outside`.
- Not done, by decision: the designer's twelve notes after decision 119 (`orchestrator/decisions.md`), a server-side
  draft of plan edits, an independent re-attack of the three guard fixes (the reviewer's second pass was stopped by a
  model safety check). Unexplained: in a test, one tab reloaded twelve times never got `/api/settings` on its tenth load.
- `orch_browser_check.py`'s wall-clock bound on the "team appears" moment (600 ms) failed once in three runs on a busy
  Mac (630 ms; 460 ms on the page's own timeline).

**What phase 3 must know** (from phase 2; details in `hub/README.md`, "Pull requests").
- Evidence now also holds `pr-opened`, `pr-check-failed`, `pr-check-passed`, `pr-comment`, `pr-review`, `pr-conflict`,
  `pr-request` (with its final state), `pr-merged`, `pr-closed`, `pr-closed-why`, each with `pr`. Nothing reads
  evidence yet outside tests: phase 3 writes the first reader. No words from outside are copied into it.
- A new page uses `hub/ui/kit.js` (`hubKit.featureOn` reads off when the settings answer lacks the switch; text only;
  `own()` for keys from data; a redraw waits while a field has focus, so blur before painting an error) and passes
  `hub/tests/browser_kit.py`. A button that is rebuilt between press and release loses a real click: keep the element
  and change its label.
- What the person reads before a press must be what the press does: phase 2 does it with a `stamp` (see its contract).
  A proposal's Yes in phase 3 needs the same: the hub makes the old and new words itself and refuses a stale one.
- Labs: a second instance runs only the `gh` that `HUB_GH` names; a lab where sessions run needs a throwaway `HOME`
  with the stand-in `claude` (which must keep `~/.claude/sessions/<pid>.json`) and a made-up git identity.
  `tests/browser_kit.py lab <folder> setup|start|stop|clear`; other ports with `--port` and `--cdp`.
- `hub/tests/test_hub.py` and `worktrees_check.py` (both older) start real Claude sessions with the person's sign-in:
  not offline, not run in this build without a yes. `test_hub.py` once failed "the mode changes in a running
  session" on this branch (534 pass, 1 fail); `set_mode` is not changed by this build and it was not rerun.
- Not done, by decision 12 or left for the polish pull request: the designer's notes after its two passes
  (`orchestrator/decisions.md`), a `#/s/<id>/pr` address, removing a merged pull request's checkout from its page,
  a check-all route, `why` and `not_yours` on list rows (the page reads each closed record), web push.
- Not proven: the ask hook and rules in auto mode (its classifier is a model); a request to a live orchestrator on
  the real model; a ping reaching a phone (the store's `notify.sh` shows a macOS notification unless changed).
- An older weakness left as it is, for the owner to decide: `hub_data.live_claude` checks only that the tmux session
  exists, so "send review comments to a session" (`hub_diff.review`) can paste into a shell. The tracker's own sends
  check that Claude runs and is ready.

**What comes after phase 3** (details in `hub/README.md`, "Learning", and this phase's contract below).
- Phases 3 and 4 were built side by side from phase 2's branch, each by one builder, with one independent review and
  one designer pass each (the owner asked for speed: one or two QA rounds at most). Phase 4's branch has phase 3 merged in.
- A role changes only by the person's press: the hub makes the old and new words from the role as it is, refuses a
  change that would write a word it didn't show, and refuses a stale one. The hub's record of an answer is its own file
  under `<state>/learning/`; an `answered:` line in a proposal is a copy an agent could write and proves nothing.
- `hub_orch.lines_of` now skips a bad evidence line by itself, and the writer starts on a fresh line after a cut-off one.
- Page keys (`y`, `n`) that answer something must check the thing is in view and ignore a held key: `learn.js` does;
  `app.js` runs page keys on auto-repeat unless the page guards it.
- A browser check must never type into a role's own fields in a lab: the draft stays in the lab Chrome's storage
  across seeds. A step list must not end with a stray `y` on a Dreams page: it answers a memory change.
- `worktree_health_check.py` depended on the Claude Code installed that day; it now asks only for the proven version.
- Not done, by decision 12 or left for the polish pull request: a lesson spreading by itself once seen in two projects
  (Everywhere is the person's press), Home's "What happened" lines for learning, the lesson's motion moment, a
  taken-back lesson keeping its counts in the soft colour, the designer's notes (`orchestrator/decisions.md`, 150–155).
- Left as it is: the kit's reader splits a proposal on `\n` only; a project's lesson is counted from the time of the
  yes, since evidence rows carry only the role's overall version.
- Not proven: a real dream on the real model writing a `## Roles` section (it costs; the dream's side is tested through
  its files and checks); a running session keeping its role version across a yes on the real model.

**After phase 4** (details in `hub/README.md`, "Templates", and "Interfaces of phase 4" below).
- The finder gives the model only what the person typed, and code, not the model, decides what is kept: each quote
  found word for word in the session it names, three sessions on two days, no word in a one-project template that
  only another project has. The kit archive's `title:` is not always the person's words (it can be an agent's or a
  headless prompt), so it is never read; archive files are opened with `newline=""` so a tool's output with a CRLF
  blank line can't open a fake typed entry.
- A page that keeps an editable copy reads the current state inside the closure it hands to `hubKit.redrawIfChanged`;
  a held redraw otherwise paints what was true when it was held, over the typing.
- Blanks are named by data: `{constructor}` and `{__proto__}` are names like any (`own()`), and `{ }` is no blank.
- Not done, by decision 12 or left for the polish pull request: the matching line outside Brief, proposing an update to
  a kept template that is edited every time, answering a proposal from Home, the designer's notes (decisions 140–145
  and its report). A pattern is carried across runs only for lines the model quoted the first time.
- Not proven: Find patterns on the real model (one request, capped at $2.00; the stand-in answers in tests); the
  weekly run beyond its offline check.
- Whether phase 5 is needed is for the owner after using this: nothing in phases 1 to 4 needed a role to be a full
  session, and no role needed its own view of memory.

**The guard re-check of phase 1, done after phase 4** (commits `85c64c0`, `ec73380`, `77cbee5`, `64cf606` on this branch;
details in `hub/README.md`, "Orchestrator": what the guards prevent, detect and don't).
- The independent re-attack of phase 1's three guard fixes was stopped twice on Fable 5.2 by a model safety check and
  ran on Opus 5.5 with the owner's yes. Two of the three fixes did not hold; two fix rounds followed, the second not
  re-attacked by the reviewer (two rounds at most, by the owner's word).
- A hook believes the hub only with a proof (an HMAC over the session, a fresh nonce and the exact answer). Without a
  proven answer it refuses, after about three seconds' wait for a restart: the signed copy on disk may refuse, never
  allow. So with the hub down, an orchestrator's roles can't launch, wake or use tools until it is back (decision by
  the lead; the owner was told and may reverse it).
- A person's stop and a message's recipient are decided from the hub's record, never from a run file.
- The Bash guard (`hub/hub_shell.py`) reads a command as the shell does, refuses any word that spells a protected
  path whatever program it is given to, and answers "ask" for a path it can't work out or a recursive command rooted
  at home or `/` (2 of 117 ordinary commands ask). It is a second line: a script file or code that computes a path is
  not read ahead of time, and a session that has read the key can answer in the hub's place.
- Not checked: whether a session can switch its own hooks off through `.claude/settings.local.json` under Skip
  permissions; what real Claude Code does with "ask" for a helper.

## What Claude Code already does, and what the hub adds

The rule for the whole build: where Claude Code already does something, show it and steer it; don't build a second one.

| Need | Claude Code does it | The hub adds |
|---|---|---|
| Run a role | Subagents, defined for one session with `--agents '{…}'` (no file written); model, effort, tools and preloaded `skills` per agent | The roles themselves, their versions, and the copy a session started with |
| Run roles side by side, in worktrees | The Agent tool, `isolation: "worktree"` | Phase 0's repair, so a worktree has `memory/` and starts from the orchestrator's commit |
| Continue the same role | The parent resumes a subagent by its id, history intact, also after `claude --resume` | Remembering which id did which part, and for which pull request |
| See what runs | Transcripts, `subagents/`, a workflow's journal | Crew and Map already read these; they gain role, step, gate and handover |
| Stop a role finishing without proof | A `SubagentStop` hook can refuse, once | The hook, and the record of steps it checks against |
| Ask the person | Only the top-level session can | Gates: a role stops with a proposal, the hub holds the gate, the orchestrator resumes the role with the person's own words |
| A large repetitive job | Workflows, with the same agent definitions | Nothing new. A workflow can't ask the person, so the orchestrator splits it where an approval is due |

The hub builds no agent runner, no queue and no messaging between agents.

## Phase 0. Helpers in worktrees

Built on `feat/orch-0-worktrees`. Every claim below is a check in `agent-memory-kit/tests/test-worktrees.py`, which
drives the real `claude` (2.1.351 on macOS) against a stand-in for the model: offline, no cost, about 40 seconds.

**What was found on this Mac.** The four findings of the owner's table repeat. A helper gets `ORG.md`, the index and
the protocol at its start. Before the fix its worktree has no `memory/`, so it can't search or write memory, because
Claude Code turns git hooks off for the worktrees it makes and the kit's link was made by `post-checkout`. With a
remote whose default branch is behind, it starts from the remote's commit, not the orchestrator's.

**The fix.**

| Part | What it does |
|---|---|
| `worktree.symlinkDirectories: ["memory"]`, `worktree.baseRef: "head"` | Written into a repo's `.claude/settings.json` by the installer and by every sync (`merge_settings.py`). A repo's own directories and its own `baseRef` are kept |
| The hub's `--settings` | Every session the hub starts carries both keys itself, so an orchestrator's helpers start from its commit also in a project not yet synced. `--settings` wins over a project file that says otherwise (tested) |
| `scripts/worktree_context.py`, a `PreToolUse` hook on `Agent` | Uncommitted work never reaches a worktree. Before an isolated helper starts, the session is told how many changed and untracked paths it won't see, the first five by name (never contents, never a secret-looking name), and the commit it starts from. The same note is put at the end of the helper's own prompt (`updatedInput`), except in auto mode, where Claude Code may refuse a call a hook changed. It never blocks. One `git status` without optional locks; silent on a clean tree, outside git, and in a `no_vcs` repo, where it starts no git |
| An allow rule in `settings.local.json` | A helper in a repo where the kit isn't committed has no `scripts/` in its worktree; it is sent to the main checkout's `memwrite.py`, and that one command is allowed, quoted the same way in the rule and in the note |
| Health, **Helpers in worktrees** | Reads files only (no git; 30 projects in about 40 ms). Says which project lacks the settings and the one command that fixes it; what only a person can mend gets its own sentence and no command. Ends with the Claude Code version the tests last passed with, and says so when the installed one differs |
| `amk status` | The same check in a terminal |

**For phase 1.** The hook can only see `isolation: worktree` in agent files. Roles given with `--agents` have no
file, so the hub names them in `HUB_ISOLATED_AGENTS` (comma-separated) in the session's environment; phase 1 fills it.
The hub also sets `HUB_WORKTREE_BASE=head` there, so the hook tells a hub session the truth about where a helper starts.

**Covered** (each a test): a new project (installer, and the hub's New project), an existing project (sync, twice
changes nothing), Agent isolation, `claude --worktree`, `git worktree add` (the old hook still links), the kit not
committed, jj beside git, `no_vcs`, paths with spaces and apostrophes.

**What it can't do.**
- A jj repo with no `.git`: Claude Code refuses to make the worktree and the helper never starts. No `WorktreeCreate`
  hook was added: it would replace git worktrees for every repo.
- A `claude --worktree` session in a repo where the kit isn't committed has `memory/` but none of the kit's hooks.
  Claude Code itself refused writes to the shared checkout there in the tests; nothing of the kit's stands in the way.
- A foreground helper's launcher reads the note with the helper's result; the helper itself has it from the start.
- Health proves that the settings are there, not that Claude Code honours them. The test does that, and records the
  version it passed with.
- `hub/tests/worktrees_check.py` (older) starts real Claude sessions, so it is not offline.

**The stand-in** (`agent-memory-kit/tests/standin/`) answers Claude Code's model requests from a scripted scenario
and records every request, under a throwaway home, a dummy key and a sandbox that allows loopback only. Phases 1 to 4
use it for every test that needs `claude`. It shows what agents receive and what commands do, not how well a model works.

## Phase 1. Orchestrator and roles

### Stored data

| What | Where | Written by |
|---|---|---|
| A role, as it is now | `<config>/roles/<id>/role.json` | the hub, on the person's press only |
| Each version of it, with what changed, why and where the change came from | `<config>/roles/<id>/versions/<n>.json` | the hub |
| A project's own version of a role (only the parts that differ) | `<config>/roles/<id>/projects/<project>.json` | the hub |
| The copy a session started with: the roles, the compiled `--agents` JSON, the orchestrator's text, the brief | `<state>/orch/<sid>/` (`roles.json`, `agents.json`, `orchestrator.md`, `brief.md`) | the hub, at start; read again on resume |
| The plan, each version, and its approval | `<state>/orch/<sid>/plan.json` | proposed by the session through `hub_plan.py`; approved by the hub on the person's press |
| Each role run: its agent id, role, version, steps recorded, what each produced, gates, how it ended | `<state>/orch/<sid>/runs/<agent-id>.json` | the hub's hooks |
| A gate and its answer, in the person's words | `<state>/orch/<sid>/gates/<gate>.json` | opened by a hook, answered by the hub on the person's press |
| Evidence for learning (from this phase on) | `<state>/evidence/<project>.jsonl` | the hub |

`<config>` is the folder of the instance's `config.json` (as `sync/` already is), so roles are the person's settings
and a second instance has its own. `<state>` is the instance's state folder.

Roles are what agents run by, so they are the person's tier: every write goes through `the_person` and is logged in
`person-actions.jsonl`; sessions the hub starts get deny rules for the roles folder; and each `role.json` must be the
latest version file, byte for byte, or Health says a role was changed outside the hub. What this can't prevent is the
same as for the rest of the person's tier (`hub/README.md`, "Access"): a program running as you can write any file of
yours. It is detected, not prevented.

### A role

```
id, name, mark, use_when, draft
instructions            short: what it cares about, what good looks like, the person's examples
steps[]                 id, name, do, skill?, produces, gate: "go" | "check" (with a list) | "wait"
done[]                  the proof it must give
skills.always[]         loaded in full at the start (Claude Code's own `skills`)
skills.may[]            named in its text; needs the Skill tool, which the hub keeps in step
model, effort, tools    empty means Claude Code's default
limit                   the most characters its compiled text may have
version, changed, why, source
```

A role compiles to one Claude Code agent definition: `description` is its "use it when" line, `prompt` is its
instructions, steps, gates and proof written out, with how to record a step. A read-only role gets no write tools,
because Claude Code ignores a role's own permission mode while the session is in auto, accept-edits or bypass mode. A
role never has more permission than its orchestrator: a role's tools are cut to what the session's mode allows.
Claude Code's own `memory` field is never set: it would be a second memory outside the kit's checks.

Agents already in `~/.claude/agents` or a project's `.claude/agents` are listed as they are, read only. One can be
copied into a role; the file is never changed.

### How a session starts

An orchestrator is a normal Claude Code session:

```
claude "<the brief>" --settings <hooks> --name … --remote-control …
       --append-system-prompt-file <state>/orch/<sid>/orchestrator.md
       --agents "$(cat <state>/orch/<sid>/agents.json)"
```

`--append-system-prompt-file` keeps Claude Code's own instructions; `--agent` would replace them. On resume the same
two files are passed again, so a session keeps the roles it started with while the roles themselves move on.

**"Run as"** (the picker on New session). Decision: a hub role is run as a normal session with the role's text
appended, for the same reason. An agent file of the person's own still starts with `--agent`, as today, because its
frontmatter (tools, hooks, skills) only means what its author intended under `--agent`; the picker says that this
replaces Claude Code's own instructions and offers to copy it into a role.

### The flow, and who holds what

1. **Start.** From Home, New session, Brief or a project. The brief is saved as `brief.md` and stays the source of
   truth: every role is handed the file, never a retelling.
2. **Plan.** The orchestrator decides the smallest team, often nobody. With a team, it writes the plan through
   `hub_plan.py` (who, what, order, what each may touch, what proves it is done) and ends its turn.
3. **The plan gate.** The session needs the person. They edit, remove, add or approve, on any device. The hub writes
   the approved plan and tells the session where it is. A `PreToolUse` hook refuses to launch a role that is not in an
   approved plan. "Small plans start by themselves" is a setting, off by default, and what counts as small is fixed in
   code (one role besides a Reviewer, nothing outside the session's folder).
4. **Roles run** as subagents. A `SubagentStart` hook gives each its run id, its scratchpad name (one per helper, so two
   Coders never share one) and how to record steps. Each finished step is recorded through `hub_step.py`, with what it
   produced.
5. **A role's gate.** At a "wait for me" step the role records the gate with its proposal (a file) and ends its turn.
   The session needs the person, who answers in place. The hub keeps the answer and tells the orchestrator, which
   resumes the same role. A hook refuses to resume a role whose gate is still shut, and hands the resumed role the
   person's words from the hub's own file: only the person's answer opens a gate, never an agent's claim.
6. **Finishing.** A `SubagentStop` hook checks the role's steps and proof. Missing: it is sent back once, with what is
   missing. Still missing: the run ends as "not finished", never as done. It can't loop.
7. **Review and report.** The Reviewer gets the brief, its "done" and the result, not the builder's reasoning, and has
   no write tools. A finding goes back to the same builder, resumed. If code changed, one pull request opens.

### Interfaces between the parts (phase 1)

Three parts are built side by side, so what they share is fixed here. Change it here first.

**Files and owners.** `hub/hub_roles.py` (roles: store, versions, compile, skills, "what it receives", `/api/roles/*`).
`hub/hub_orch.py`, `hub/hub_plan.py`, `hub/hub_step.py`, `hub/hub_gate.py` (the run: start and resume, plan, steps,
gates, hooks, evidence, `/api/orch/*`). The kit (`agent-memory-kit/`): role in the archive and the write log, a
scratchpad per helper. `server.py` already sends `/api/roles/…` and `/api/orch/…` to each module's `route(method,
parts, query, body)`.

**A role's id** is a lowercase slug (`designer`). It is the agent's name in `--agents`, so hooks see it as `agent_type`.

**`hub_roles`, for the run:**

```
hub_roles.on() -> bool                                   the feature switch
hub_roles.snapshot(project, mode) -> {
  "roles":    [role, …]            each as stored, with its version, the project's differences applied
  "agents":   {id: {description, prompt, tools?, disallowedTools?, model?, effort?, skills?, isolation?}}
  "isolated": [id, …]              roles that work in a worktree of their own
  "missing":  [{role, skill, how: "always"|"may"|"step"}]   named skills that aren't installed
  "outside":  [id, …]              roles whose file was changed outside the hub; the session still gets the last version the hub wrote
}
hub_roles.RUNS = None | () -> {role id: runs in the last 30 days}      set by the run
hub_roles.wish(ids) -> text         the "use it when" lines of the roles the person ticked, for the orchestrator's text
```

A role may also carry `off` (left out of the snapshot), `worktree` (it works in a worktree of its own; the Coder
does) and, on a wait step, `wait_if` ("wait only if…"). A role's size limit counts its own text, not the hub's command
lines or its skills. `mode` is the session's permission mode: a role's tools are cut to what it allows. A role with no write tools gets
`disallowedTools` for Write, Edit and NotebookEdit as well, since a missing `tools` list means "all".

**What a compiled role is told to run** (the scripts are the run's; the role's text names them by absolute path):

```
python3 <hub>/hub_step.py done <step-id> --run <run> [--produced <a path, or a few words>]
python3 <hub>/hub_step.py wait <step-id> --run <run> --proposal <file> [--question <text>] [--option <text>]…
python3 <hub>/hub_plan.py propose <plan.json>            the orchestrator only
```

Words also go by file, so that no command ever asks for permission or is refused over its quoting (Claude Code checks
a command's quotes before it runs it, and a helper can't be asked): `--produced-file <file>`, `--ask <file>` (first
line the question, each next line a choice), `finding --text-file <file>`. The files are written with the Write tool
to `<state>/drafts/<sid>/`, the one folder outside a checkout that a session and its roles may write without asking.
In plan mode nothing can be written, so the plan goes as `propose --json "…"`.

`<run>` is handed to the role at its start by the hub's `SubagentStart` hook; a `PreToolUse` hook checks that the
`--run` a helper passes is its own (hooks are told `agent_id`). A plan is
`{summary, why, alone, roles: [{role, does, touches: [], done, after: [], worktree}]}`.

**What the hub puts in an orchestrator session's environment:** `HUB_ORCH` (the folder `<state>/orch/<sid>`),
`HUB_ROLES_FILE` (`<that folder>/roles.json`: `{id: {version, name, steps: [ids]}}`, read by the kit, read-only),
`HUB_ISOLATED_AGENTS` (phase 0's hook), `HUB_WORKTREE_BASE=head` (already there).

**The kit, with `HUB_ROLES_FILE` set and readable:** a helper's scratchpad is `agents/<role>-<first 8 of its agent id>/`;
`memwrite.py` takes `--role <id>@<version>` and `--step <id>` and writes them in its log row; the session archive's
header for a helper's run names its role and version. Without the variable, everything is as today.

**As built** (`hub/README.md`, "Orchestrator", has the tables of routes and hooks). The run id is the agent id. **The person's
decisions** are the hub server's own record (in memory and `<state>/orch-ledger/<sid>.json`, signed with
`<state>/orch-key`); `person.json` is a signed copy bound to the session, which may only refuse (a stop it
holds counts) and never allows: since the guard re-check the hooks ask the running hub (`GET /api/orch/<sid>/person?token=`,
with `HUB_ORCH_SERVER` and `HUB_ORCH_TOKEN` from the session's environment) and believe only an answer that carries the
hub's proof; with no hub, or any failure, the launch or the wake is refused. A
session whose tools are asked about can't write either file; one that may run commands without asking can, as any
program running as the person can: while the hub runs that is detected, put back, shown as "Changed outside the hub:
not your approval", written to evidence as `changed-outside`, in Health, and starts nothing; while the hub isn't
running it is not detected. Also not prevented: such a session deleting an open question's gate file (run and gate
files are written by the session's own scripts), editing its own settings file to drop the hooks, or doing the work
itself without a role; and any role with Bash, the Reviewer included, can change files with a command. Roles have the
same shape of guard: every version the hub wrote is in `<state>/roles-ledger.json` (signed with `<state>/roles-key`),
anything else is "changed outside the hub" and a session runs the hub's last version; a role or a project's version
left out of a team is said (`dropped`). In an orchestrator session only roles launch: a helper that isn't a role is
refused, before and after approval. A message to a role passes the gate whether sent by id or by name; a stopped role
whose question is open can't be resumed past it; "say what to change" withdraws an approval; the person's approval of
a new version lifts Stop everything. Each session has its own settings file (`<state>/orch/<sid>/settings.json`), which
allows writes to its own drafts folder only.
`plan-approved.json` is a readable copy. The folder also holds `team.json`, `launches.jsonl` and `tell.jsonl` (what
the hub queued for the session). A plan row may carry `reads`. `hub_step.py finding --run <reviewer run> --text …`
records a Reviewer's finding. Routes besides the plan and gates: `GET /api/orch/check` (roles and missing skills
before a start), `POST …/runs/<run>/stop`, `POST …/stop`. The hooks live in a settings file only orchestrator sessions
get (`claude-hooks-orch.json`); the launch and resume hook fails closed (`onFailure: "block"`), the others open.
Claude Code fires `SubagentStart` again on a resume, without `agent_type`; shows a hook's refusal to the model as
"hook error: <reason>"; and `SendMessage` is a deferred tool whose `message` a hook can rewrite.

**Evidence** is one JSON line per event in `<state>/evidence/<project>.jsonl`, written only by `hub_orch.evidence()`:
`{at, kind, project, session, brief?, role?, version?, step?, run?, pr?, by: "person"|"hub"|"reviewer"|"outside", text?, more?}`.
Kinds in phase 1: `plan-approved`, `plan-changed`, `plan-refused`, `gate-answered`, `step-sent-back`, `run-not-finished`,
`run-finished`, `run-stopped`, `run-resumed`, `review-finding`. `by: "outside"` marks words the person didn't write.

**What the pages read.** A session's row in `/api/state` carries `orch: {line, plan, needs, roles}` for orchestrator
sessions only: `line` is the sidebar's words; `plan` its state; `needs` every open need, oldest first (`{kind:
"plan", version, …}` or `{kind: "gate", gate, role, name, run, step, question, options}`); `roles` each role's
`{id, name, state, step, steps_done, steps}`. A session's files are read again only when its folder, `runs/` or
`gates/` changed (30 orchestrator sessions: 12.5 ms the first pass, 0.8 ms after). `GET /api/orch/<sid>` has the same
and each role's steps from the session's own copy (`team.json`), never today's role. Only a run that ended `finished`
is ever counted or worded as done. `POST /api/orch/<sid>/runs/<run>/resume` asks the orchestrator to wake that one
role (refused, with a sentence, when the session is closed or the run is working, waiting or finished). A stale
plan's refusal (409) carries the current `version`. A run also carries `woken` (when it was last resumed); the sweep
that marks working runs "stopped when the session closed" asks tmux again for that one session first, and ends
nothing when tmux can't say.

### Keeping quality when work changes hands

Written into the orchestrator's text and checked where code can check it: split by what can be built and checked
alone; resume before relaunch; hand over files (a mock-up and a list of decisions, research with sources); give each
role the goal, the person's own words, the files to read, its limits, what to return and what proves it is done; two
roles never edit the same files at once (the plan says what each may touch, the plan page marks an overlap, and a hook
tells a role when it edits a file another running role in the same checkout has changed).

### Memory

One memory per project, shared by every role. A fact, trap or decision goes to `project/*.md` as now; how a kind of
work is done here goes to a topic file such as `project/design.md`; a better way for a role to work anywhere is a
proposed change to the role (phase 3); what the person always wants stays in `ORG.md` and Steering. Helpers still
report what is worth keeping and the top-level session writes it once. The session archive and each write's log row
gain the role, its version and its step.

### Failures, each designed and tested

| What happens | What the hub does |
|---|---|
| A role fails, is stuck, or ends without a report | The run says so with its last step; the orchestrator is told and may resume it. Nothing is marked done |
| A role in a worktree waits for the person and is resumed later | The run keeps the worktree's path and branch. If Claude Code removed an unchanged worktree, the resumed role is told and starts from the branch |
| Two roles change the same file | Marked on the plan before approval; told to the role at the edit |
| The person stops one role | The orchestrator is told to stop that agent id; the run ends as stopped, its work kept |
| The session is closed, or the Mac restarts, while roles work | Runs still marked working become "stopped when the session closed". On resume the orchestrator is handed the list with each agent id |
| Usage runs out | The session's existing error state; plan, runs and gates are on disk and stand |
| The conversation is compacted halfway | A hook hands the plan, the runs and the open gates back after the compaction |
| Anything closes | Work is never deleted because something closed |

### How it meets Brief

Brief decides what is wanted, what proves it is done, the limits and the report, and whether to start plain or with an
orchestrator, and why. The orchestrator decides who does what, in which order. A role decides how its own part is done.
The writer is given the roles with their "use it when" lines, and the project's memory index and decisions, fenced as
notes and within a fixed size. Ticked roles are a wish the orchestrator follows or argues with. With an orchestrator,
the playbook techniques that would compete with it (subagents, agent team, workflow, batch, a review afterwards) are
left out, and the page says why. A brief keeps the link to its session, its roles and its pull request, and is kept
past the last 40 while its pull request is open.

### The trial

On by default since the owner's decision 10, and marked as a trial until it is proven: five real tasks, each run once
plain and once with the orchestrator, compared on the result, the person's corrections, time and usage
(`agent-memory-kit/eval`). The comparison is prepared with its cost stated and is never run without the person's yes.

## Phase 2. The pull request tracker

A tracker is a record of its own, `<state>/prs/<host>__<owner>__<repo>__<number>.json`. It starts when a pull request
is first seen and stays open until the pull request is merged or closed, whatever happens to the session.

- **Found by** the link Claude Code records in the transcript when a session opens one, else by a `gh pr create`
  answer in the transcript, else added by its link. Never by a branch name alone.
- **Holds** the pull request, its project, the sessions, the role run and the brief it came from, its status, what
  happened when, when GitHub last answered, and whether the person stopped tracking it (which asks nothing and can be
  undone).
- **Kept fresh** by a loop of its own in the server, which runs with no page open, only while the switch is on and a
  tracker is open: open pull requests only, many in one request, slower when quiet, backing off on errors. If `gh` is
  missing, signed out or offline, it says so once with the fix, shows the last known status with its time, and never
  guesses that something closed.
- **Pings** on a failed check, a pass after failing, a comment, a review, an approval, a request for changes, a
  conflict, a merge or a close; grouped when they arrive together; nothing for the person's own actions, for what
  happened before the hub first saw it, or twice for one event.
- **Buttons** build a message the person can read and edit first, and send it to the session that made the pull
  request, where the orchestrator wakes the same role by its id. When that role can't be woken, a new one starts on
  the branch with the brief, the diff and the tracker's history, and the hub says so. A busy session queues it.
- **Safety.** Comments and logs are written by others: fenced as data, never instructions; a comment from someone
  without write access is marked and goes to an agent only when ticked; nothing goes without the person's press. The
  agent may push to that branch; it may not merge, force-push or reply to people unless asked.
- **The end.** Merged: the tracker closes and the checkout is offered for removal. Closed without merging: one tap for
  why, with room for the person's words, or skip. Both are evidence for phase 3.

### Interfaces between the parts (phase 2)

Two parts are built side by side: the tracker (`hub/hub_prs.py`, every `.py`, `hub/README.md`) and its pages
(`hub/ui/prs.js`, `prs.css`, the hooks in other `hub/ui` files, the browser suite). What they share is fixed here.

**Switch:** `feature_prs`, "Pull requests", on. Off: every `/api/prs` route answers 404, the loop doesn't run, `gh` is
never started, `/api/state` carries no `prs`, and no page asks.

**The record,** `<state>/prs/<host>__<owner>__<repo>__<number>.json`, written only by the hub's server:

```
id            "<host>/<owner>/<repo>/<number>"; the page's address is #/pr/<owner>/<repo>/<number> for github.com
url, title, branch, base, author, draft
state         "open" | "merged" | "closed"          only ever from an answer of GitHub's
project, sessions[], run?, role?, role_version?, brief?     where it came from; a run only when the transcript says so
found         "transcript" | "command" (a role's gitOperation result) | "link"
first_seen, asked_at, answered_at, said   "ok" | "offline" | "no-gh" | "signed-out" | "not-found" | "not-checked"
checks[]      {name, state: "passed"|"failed"|"running", at, link, log?}     log: the useful lines, when failed
comments[]    {id, by, can_write, file?, line?, words, code?, at, open}
reviews[]     {by, can_write, state: "approved"|"changes"|"commented", at}
conflict      bool
waits         {for: "you"|"reviewer"|"checks"|"agent"|"draft"|"merged"|"closed", why, since}
events[]      {id, at, kind, text, by: "you"|"hub"|"outside", told?}       newest last; the id makes a ping once
requests[]    {at, kind: "fix"|"comments"|"conflicts"|"review", to, state: "sent"|"queued"|"started-new", session}
stopped       when the person stopped tracking (undone by clearing it)
why?          {reason, words, at} for one closed without merging
```

A record authorises nothing, so it is not signed (decision 13). Everything in it that GitHub or a transcript supplied
is text from outside: the pages set it as text, and an agent only ever gets it fenced.

**Found by,** in this order, and never by a branch name: a `pr-link` line in a hub session's transcript
(`{type: "pr-link", sessionId, prNumber, prUrl, prRepository}`, checked on this Mac with Claude Code 2.1.351); a
role's `gitOperation` result (`pr.action: "created"`) whose repository is the one its folder's git remote names; a
link the person pasted. A pull request under one session never shows under another. (Changed after review: the
`gh pr create` text source is gone, see the list below.)

**The loop** is a thread in the server. It runs only while the switch is on and a tracker is open and not stopped; it
asks about open ones only, all in one `gh api graphql` request, every minute while something moved lately and less
often when quiet, and backs off on errors. `gh` missing, signed out or offline changes `said` and nothing else.

**Routes** (`hub_prs.route(method, parts, query, body)`; writes are the person's):

```
GET  /api/prs[?project=]              {open: [row], history: [row], waiting, gh: {said, at, fix}}
GET  /api/prs/<host>/<owner>/<repo>/<n>   the record, plus to: who a request would reach and how
POST /api/prs {url}                   follow one by its link
POST …/check                          ask GitHub now
POST …/stop   …/follow                stop tracking, and its undo
POST …/message {kind, comments[]}     -> {to, text, attached}: the message as it would go. Sends nothing
POST …/send {kind, text, comments[]}  sends it; -> {state, session}
POST …/why {reason, words}            one closed without merging; also "skip"
row = {id, number, title, project, role?, state, draft, waits, said, answered_at, sessions[], stopped, host, owner, repo}
```

Added while building (additive; nothing above changed meaning):
- A row also carries `stopped` (a stopped one is in `history`), and `host`, `owner`, `repo` to build the page's address.
  `history` holds merged, closed, stopped and not-found ones, newest first; `open` the rest, waiting for you first, then
  oldest. `gh` also has `text` (gh's own words, for a tooltip) and `following` (how many are open).
- `GET` of one record also has `to_review` (who Review reaches), `made_by` `{session, title, orchestrator, alive,
  closed, folder, worktree}` (or `{session, gone: true}`), and `gh` `{said, at, fix}`. `to` is
  `{how: "orchestrator"|"session"|"new-role"|"new-session"|"reviewer", session, role?, name?, open, busy, text}`: `text`
  is the sentence the page shows. `POST …/message` answers `{to, text, attached, comments, rules}`: `comments` are the
  ids ticked by default (open ones from people who can write). An address that matches no record answers 404 with
  "That pull request isn't followed here."
- A record also keeps `head`, `pushed` (the last commit and its date), `ended_at` once merged or closed, and
  `requests[]` rows also hold `how`, `head`, the ticked `comments` and the attached `file`. `events[].told`: `true` once
  pinged, `false` for what never pings (yours, the hub's own, quiet kinds). A garbage answer from GitHub reads as
  `said: "offline"` (with gh's words in `gh.text`).
- Event kinds: `seen`, `check-failed`, `check-passed`, `comment`, `review`, `approved`, `changes`, `conflict`,
  `conflict-gone`, `merged`, `closed`, `reopened`, `draft`, `request`, `stopped`, `follow`.
- `POST …/check` answers at once `{ok, asking: true}`; the loop asks within a second and the record changes.
- `POST …/send` refuses with a sentence when something is typed in the target session (nothing can queue behind it);
  while it works, the message goes into Claude Code's own queue (`state: "queued"`).

Changed after the review of phase 2 (the routes keep their paths; these shapes are new or changed):
- **One id per pull request:** `id` and the record's file name use the host, owner and repository in lower case
  (`owner`, `repo` keep GitHub's spelling for display). A link or an address in other letter case is the same record.
  File names escape `_` as `%5F` (and `%` as `%25`) in each part, so `a_`/`_b` and `a`/`__b` are two files; records
  written before are read and renamed once. `POST /api/prs {url}` never writes over a record that is there.
- **Hosts:** github.com, plus the hosts gh is signed in to (gh's `hosts.yml`) and those the config's `github_hosts`
  lists. A link on another host is refused with a sentence. `gh` in `GET /api/prs` is the worst host's
  `{said, at, fix, text, following}` plus `hosts: {<host>: {said, at, fix, text, failures}}`; each host has its own
  backoff. `GET` of one record has `gh` for its own host.
- **`said`** may also be `"no-access"`: GitHub answered null with an error other than NOT_FOUND (no access, single
  sign-on, a partial answer). The record stays open; only `"not-found"` moves one to history.
- **`to`** also carries `can_send` (false: the page says `text` and offers no send; `…/send` refuses with the same
  sentence) and `claude` (Claude Code runs in that session's window). `how` may be `"none"`: a pull request of no hub
  project, where nothing can be sent. A session whose window shows a shell gets `can_send: false`.
- **`requests[].state`** may also be `"failed"`, with `why`: a session resumed for a request where Claude was not ready
  within 90 seconds. A resumed one says `"queued"` until the words reached Claude, then `"sent"`. `…/send` pressed
  twice with the same words within 5 seconds answers the first result and sends once. A stopped tracker refuses a send.
- **`waits.for: "agent"`** only while the session a request went to is working (the hub's own reading of it), the
  head unchanged; otherwise what GitHub says. The record's stored `waits` is GitHub's; `view` and rows give the live one.
- **`checks[]`** also carry `key` (`<app>:<workflow>:<name>`, numbered when two are alike; events and logs follow the
  key, the page shows `name`), `workflow`, and `failed_since` while a check that failed has not passed again.
- **Pings** go from events not yet told (so a stop of the hub between saving and pinging loses none; events older than
  a day are marked told without one) through the project store's `notify.sh`, else the hub's home store. `GET` of one
  record has `pings: {to, why}`: `to` the store's name or null, and `why` when null.
- **A pull request someone else opened** (a pr-link or a role's result for one whose GitHub author isn't the gh login)
  is set aside at GitHub's first answer: `stopped`, `not_yours: <author>`, event kind `not-yours`. `pr-opened` evidence
  is written at that first answer, for the person's own only.

Changed after the second review (pages and fixes):
- **What is sent is what was shown.** `POST …/message` also answers `stamp`: one opaque string over the head commit,
  the attached text, the ticked ids and who it reaches (`to.how`, `to.session`). `POST …/send` must carry it; when the
  record no longer gives the same stamp (the head moved, a comment was edited or resolved, the session went away, it
  was merged) the send is refused with 409 `{error, changed: true}` and nothing is recorded. The page then asks
  `…/message` again, keeps the words the person typed, and says what changed. A tick changed under an open message
  asks `…/message` again too.
- **A queued request always ends.** `requests[].state: "queued"` becomes `"sent"` when the hub sees the session take
  the words (a plain working session: its next turn; an orchestrator: the tell is handed over), and `"failed"` with
  `why` when it can't be known any more (the hub restarted during the wait, the session closed first). Two sends in
  flight for one pull request: the second waits for the first and gets its answer when the words are the same.
- **Evidence and the action log** say the request's final state, never "sent" for one that failed.
- **A failed check's log** is asked for again on later passes until it is there (three tries), every new failure gets
  one, and `…/message` never says a log is attached when none is.
- **Asks** in a session a request starts or resumes are held by a `PreToolUse` hook on Bash as well as by the rules:
  it reads the command as words and asks for any `gh` call outside a short list that only reads, and for any
  `git push` that is not a plain push of the current branch. What it still can't see is in `hub/README.md`.

Shapes the tracker added while building the list above (additive):
- `POST …/send` without a `stamp` answers 400 ("A send carries the stamp its message came with"); with one that no
  longer matches, 409 `{error, changed: true}`, also when a ticked comment is no longer on it.
- `requests[]` rows also keep `text` (the person's words, for evidence), `why` (with `failed`), and the hub's own
  bookkeeping while queued (`give`, `given`, `snippet`, `from`, `logged`): the pages need only `state` and `why`.
- `to.busy` may be `"asking"` (a question or permission prompt on its screen), with `can_send: false` and a `text`
  that says so. A send to an open idle session with no prompt on its screen is refused with a sentence, nothing recorded.
- `to` may be `{how: "session", session: <the follow-up session an earlier request started>}`, its `text` saying
  "To the follow-up session an earlier request started", while that session is open or resumable.
- `checks[]` may carry `log_tries` (fetches tried, three at most) and `cancelled: true` (a run cancelled; after a
  failure it is not a new one). The record keeps `failing` `{key: since}`, so a check that failed and passes after a
  pass with no checks still says it passed after failing.
- A record file whose times aren't numbers is read as unreadable (left as it is, said once in the log).

`/api/state`: a session's row carries `prs: [row]` when it has any, and the state carries `prs: {waiting, open}`. Both
come from memory; a page's poll never starts `gh`.

**A request** goes to the session that made the pull request. With an orchestrator and a known run, the orchestrator
is asked to wake that same role (`hub_orch.tell` / `queue_tell`, `resume_run`), also after the session was closed
(the hub resumes it). When the role's record is gone, or the session is, a new one starts on the branch with the
brief, the diff and the tracker's history, and `to` says so before the person sends. **Review** starts a fresh
Reviewer session (`POST /api/sessions {role}`), which reports to the person. What others wrote (a log, a comment) goes
as a file the agent reads, fenced as data from outside; the message itself is the person's, shown and editable first.
A comment from someone who can't write to the repository goes only when ticked. Sessions a request starts or resumes
ask before `gh pr merge`, a forced push, and `gh pr comment` / `gh pr review`.

**Pings:** one per pass for what arrived together, through the project store's `notify.sh` (as the Dream Catcher
does), with the hub's own words only (project, number, what happened), never a comment's. None for the person's own
actions (the `gh` login), for what was there when the pull request was first seen, or twice for one event.

**Evidence** (new kinds, one writer as before): `pr-opened`, `pr-check-failed`, `pr-check-passed`, `pr-comment`,
`pr-review`, `pr-conflict`, `pr-request`, `pr-merged`, `pr-closed`, `pr-closed-why`. Others' words are `by: "outside"`.

**Not in this phase** (decision 12): answering in place on Home (a row opens the page), the "nothing moved for a
week" note, the merge moment, letter keys on the page. Removing a merged pull request's checkout is offered only
through a removal the hub already has; otherwise the page says where it is.

## Phase 3. Agents that get better

The model doesn't change; what it is given does. Learning means the right change lands in the right place, and then
it is checked whether the mistake stopped.

- **Evidence** (kept from phase 1): what the person changed or refused at a gate, corrections in a session, what the
  Reviewer found, steps sent back, failed checks, review comments, pull requests closed without merging and how each
  was solved, errors that came back (the kit's ledger), and what worked. Each piece names its project, role, role
  version, step, brief and pull request. Words from pull request comments and logs stay marked as untrusted.
- **To the dream** as a file of its own in the batch, through the kit's redaction, since a dream reads only a digest
  of a helper's run and isn't told its role.
- **A proposal** through the dream and its page: a memory line, a step or proof or gate in a role, a skill or a better
  example, a test or a hook, a better template or a question for Brief. Seen twice, or once if severe or corrected by
  the person. When memory already held the lesson, one row stronger.
- **The person's yes** makes a new version of the role, with the old and new words, why and the evidence. Running
  sessions keep theirs.
- **Did it help.** The next ten runs where the change could have mattered are watched: "hasn't come back in 8 runs" or
  "came back twice", and then a proposal to make it stronger or take it out.
- **Shared roles, separate dreams.** A lesson changes a role for every project only when seen in two projects or the
  person says so; until then it is that project's. Project names, client names and code are taken out. A project can
  be kept out completely.
- **Better, not bigger.** A full role's proposal must also say what to merge or remove.

### Interfaces between the parts (phase 3)

Two parts are built side by side: the learning itself (the kit's dream files, `hub/hub_learn.py`, every `.py`, the
READMEs) and its pages (`hub/ui/learn.js`, `learn.css`, the hooks in `roles.js` and Home, the browser suite). The spine
only (decision 12): one evidence file for the dream, one new section in a proposal, the person's yes in the hub, one
counter. No new pattern finder, no new store, no signed record.

**Switch:** `feature_learning`, "Learning", on. Off: the dream is given no evidence file and proposes no role change,
every `/api/learn` route answers 404, no page asks, and a role's page shows no proposal and no "How it is doing".
Evidence itself is phase 1's and is still written while the orchestrator is on. `learning_skip` (a list of project
names, set per project on its Dreams page) keeps a project out completely: no evidence of it reaches a dream and
nothing from it is counted on a role's page.

**To the dream.** `collect_transcripts.py` writes one more batch file, `_roles.md`, through `scripts/role_evidence.py`
(new, in `kit-files.txt`). It reads, read-only, the hub's `<state>/evidence/<project>.jsonl` for this store's project
(found as the kit already finds the hub's config for `no_vcs`), only while the hub's `feature_learning` is on and the
project is not in `learning_skip`; without a hub, or off, no file is written and the dream is as today. Every text
goes through `redact.scrubber`. The file holds, per role: its id, version, size and limit, its steps (id, name, gate)
as they are now (`<config>/roles/<id>/role.json`, and the project's own version where there is one), then the evidence
rows since the last dream, oldest first, one per line: `<date> <kind> role@version step=<id> run=<8> pr=<n> by=<who>:
<text>`. Rows `by=outside` are fenced as text from outside. Then "What worked": runs that finished with nothing sent
back and no finding, and pull requests merged with no request sent. Then the lessons being watched (below), with
their counts, so a dream can propose to make one stronger or take it out.

**In the proposal** a new section, `## Roles (how a role works; your yes is given in the hub)`, after "Proposed
changes". An item:

```
- [ ] N. role:<id> — change — "<what would change, as an action>"
      why: <two sentences> · seen: <k>/<N> sessions · evidence: <session ids or evidence dates>
      row: <which row of the table: skipped | unskilled | never | unclear>
      change: <one JSON object, below>
      watch: <one JSON object: {"kinds": [...], "step": "<id>"?, "words": [...]?}>
```

`change` is one of `{"op":"gate","step":id,"gate":"check","list":[…]}` · `{"op":"gate","step":id,"gate":"wait"}` ·
`{"op":"step-add","after":id,"step":{id,name,do,produces,gate}}` · `{"op":"step-edit","step":id,"field":"do"|"produces","to":"…"}`
· `{"op":"done-add","text":"…"}` · `{"op":"instructions","old":"…","new":"…"}` (`old` empty adds a line) ·
`{"op":"skill","skill":"<name>","how":"may"|"always"|"step","step":id?}`, and may carry `"also":[change, …]` for what
is merged or removed when the role is full. A rule that must never be broken (a test or a hook) and an unclear request
(a template, a question for Brief) are written as "Needs you" lines, as today: text can't apply them.
`proposal_check.py` refuses a role item whose `change` doesn't parse, names no known role or step, repeats a declined
one, has fewer than two sightings unless its `why` names the person's correction or says "severe", or would take the
role past its limit without an `also`. `dream_apply.py` never applies one: its result is `yours`, "decided in the hub".
`dream.md` gains one step: read `_roles.md` if it is there, and for each trouble pick the weakest row that fits; when
memory already held the lesson, one row stronger.

**The person's yes** (`hub/hub_learn.py`; writes are the person's):

```
GET  /api/learn                         {proposals: [p], waiting}
GET  /api/learn/role/<id>               {proposals: [p], doing: {runs, cases[], words}, lessons: [l]}
POST /api/learn/<project>/<item>/yes    {scope: "project"|"everywhere"} -> {role, version, lesson}
POST /api/learn/<project>/<item>/no     -> counted as the dream's no (two noes: not proposed again)
POST /api/learn/lessons/<lesson>/undo   goes back to the version before (hub_roles.back), lesson marked undone
p = {id, project, proposal, role, name, title, why, seen, row, old, new, also[], evidence[], size: {used, limit, after},
     scope_default, stale, can: {project, everywhere}, said?}
l = {id, role, version, before, scope, project?, what, from: {project, proposal, at}, watch,
     since: {runs, came_back, cases[]}, words, undone?}
```

`old` and `new` are words the hub makes from the role as it is now and the change applied to it, never the dream's
own "old" text; `stale` when the change no longer fits (the step is gone), and then Yes is refused with a sentence.
A yes applies `change` to the role through `hub_roles.save` (everywhere) or `hub_roles.set_project` (this project),
with the source "dream" and the proposal's name as the why, so it is a version like any other, goes back with one
press, and running sessions keep theirs. `scope_default` is `"project"`; "everywhere" is the person's press (decision
12), refused when the new words hold a project's name. The item is ticked and closed in the dream's own ledger
(`dream/done`), so Apply leaves it alone. Proposals are read from the open proposal of each project's store with
`hub_data.read_dream` (section kind `roles`); nothing is copied.

**Did it help.** A yes writes `<state>/learning/lessons/<id>.json` (the `l` above, with `watch` from the item).
Counted when asked, from evidence, never stored: the next ten runs of that role at that version or later (in that
project only for a project's version) are `since.runs`; one "came back" when a run has an evidence row of a watched
kind (`review-finding`, `step-sent-back`, `run-not-finished`, `gate-answered` with a change, `pr-check-failed`,
`pr-review`), at the watched step if one is named, holding one of the watched words if any are. `words` is the
sentence: "Too early to say", "It hasn't come back in 8 runs", "It came back twice in 8 runs". After ten runs with a
return, `_roles.md` hands the lesson back to the next dream. This counts what the hub saw; it can't know that a
mistake nobody caught was made.

**How it is doing** (`doing`): each run of the role from evidence, newest first: accepted the first time (finished,
nothing sent back, no finding, no changed answer), sent back, changed by you, not finished. Under ten runs `words`
says so and gives no rate; no percentage at all in this phase.

**The pages.** A proposal is a sheet at the top of the role's page and one row on Home that opens it; the roles
list and the Settings nav carry a count; the Dreams page shows a role item as one card that links to the role's page.
`#/settings/roles/<id>/doing` is the new part of a role's page: "How it is doing", then "What it learned" with "Did it
help?" and "Go back to version n". Spec: `orchestrator/spec.md`, "Phase 3".

**Not in this phase** (decision 12): answering on Home, a lesson changing a role everywhere by itself once seen in
two projects, the lesson's motion moment, Home's "What happened" lines.

**Where the contract was silent (as built, by the builder of phase 3).** The simplest thing in each case:

- **On.** Learning is on when `feature_learning` and `feature_orchestrator` are both on; without roles nothing can
  change. `learning_skip` is a `projects` setting in group "team" under the switch; the Dreams page's switch sets it.
  The kit reads both from the hub's `config.json` (`HUB_CONFIG`, else `~/.config/agent-hub/config.json`); a store with
  no hub config gets no `_roles.md`.
- **The template.** The proposal template shows `## Roles …` only when the batch holds `_roles.md`; the items after it
  are numbered on. Without it the template is byte for byte as before. The instructions for using `_roles.md` are at its
  own head, and `dream.md` points at it in one sentence (it is held under 19,000 bytes). `_roles.md` also carries rows of
  no role (a pull request's) under "Not tied to a role".
- **More of `p`.** `stamp` (a hash of the item, the role's version, the old and new words, `also`, `weaker`, the
  change itself and the project's own version; the yes applies that very change, from the same read), `weaker` (what
  the change takes away from the role's checks, or ""), `plain` (the title and why pass the everywhere check), `stale_why`, `can.why_not`, `changed_since` (the role's `changed` is after the proposal's `written`),
  `version`, `written`, `watch`. `also[]` is `[{old, new}]` per extra change. `evidence[]` is `[{text, at, session,
  link}]`, made by the hub from its own evidence rows matched by the item's session ids, dates or run ids; never the
  dream's words. A token it can't find is said so. `link` is `#/s/<session>` only when that session is known here.
- **The yes** carries `stamp`; a different one is refused 409 with `reason: "stale"` and the stamp as it is now. A stale
  item, an answered one (`reason: "answered"`), one whose proposal closed (`"gone"`) and one of a project in
  `learning_skip` are refused. **Everywhere** is refused (`reason: "scope"`) when the change doesn't fit the role as it is
  everywhere (it fits only that project's own version) or its new words name a hub project.
- **The person's answers** are the hub's own file, `<state>/learning/answers.json`: `{"<project>/<proposal>/<item>":
  {said, at}}`. `p.said` comes from it alone. Undo of a yes while that proposal is open removes the answer, unticks the
  item and takes the `answered:` copy out (`reopened: true` in its answer, and the lesson, marked `reopened`, is no
  longer listed); once the proposal is applied or dismissed it can't reopen (`reopened: false`).
- **The dream's ledger** reads a copy in the proposal: the hub writes `      answered: yes in the hub, <where>, version <n>`
  under the item and ticks it, or `      answered: no in the hub` and leaves it unticked (under the store's write lock,
  open proposals only). `answered:` lines are left out of the kit's and the hub's item ids. When the proposal is
  applied or dismissed, the kit's record drops an answered yes, counts an answered no as one of the item's noes, and
  carries an unanswered role item to the next dream without a no (it isn't the person's no); none of them waits in the
  record. A role item's noes are held against `dream_proposal.role_key` (role, op, step, and the change's words in
  letters and digits), not its title. The Dreams page's tick refuses a line under `## Roles`. A dream's own
  `answered:` line is replaced by the hub's when the person answers. The hub reads a proposal's lines with
  `splitlines()`, as `hub_data.parse_proposal` counts them.
- **Seen once** passes `proposal_check` only with `seen: 1/N` and a line of its own: `corrected: "<the person's words,
  quoted>"` or `severe: <why>`.
- **Lesson `l`** also holds `name`, and for a project's change `own_version` and `own_before`. **Undo** of a project's
  change goes back to `own_before` through `hub_roles.project_back`, or clears the project's version
  (`hub_roles.clear_project`) when there was none; of an everywhere change through `hub_roles.back` to `before`. Either is
  refused (`reason: "moved"`) when the role changed since; History still has it. `undone` is the time.
- **Counting.** A run is the evidence rows of one `run` id. Its end, in this order: changed by you (a `gate-answered`
  whose text isn't the option as it was, `more.choice`), sent back (`step-sent-back` or `review-finding`), not finished
  (`run-not-finished`, `run-stopped`), accepted the first time (`run-finished`). A run with none of those is not counted.
  `since.runs` isn't capped at ten: the sentence goes on counting ("It hasn't come back in 12 runs"), the squares show
  the last 20. Ten runs or more: "14 runs. 9 were accepted the first time, 3 were sent back, 2 you changed." Rows of a
  project in `learning_skip` are never read. A lesson counts a run only when the run's first row is after the yes and
  each of its rows is at the lesson's version or later (evidence rows carry the role's version, not a project's own,
  so a project's lesson is held to the time of the yes). A bad line in an evidence file is skipped alone
  (`hub_orch.lines_of`), and `hub_orch.append_line` starts on a fresh line after a file cut off mid-line.

## Phase 4. Templates

- **The finder** reads only what the person typed: the archive's `**user**:` and `**user answer**:` lines, saved
  briefs, and each session's first task. A pattern needs three separate sessions on two different days, checked by
  code against the lines themselves, not taken on the model's word. With less, it says it hasn't seen enough.
- **Not a third pattern finder.** It shares the dreams' evidence and their record of what the person refused, and
  looks across projects.
- **It proposes, the person decides.** After two noes it stays away. A repeated job becomes a template; how a kind of
  work is done becomes a change to a role; a fact about one project becomes memory; what the person always wants
  becomes a suggestion for `ORG.md` or Steering.
- **Privacy.** Before the first run the person ticks which projects it may read, none ticked. A template belongs to
  the project it came from unless the pattern appears in several allowed projects or the person says so.
- **When.** On **Find patterns**. Weekly is a setting, off by default. Later runs read only what is new.

### Interfaces of phase 4

One builder builds both halves, so this is the list of what is stored and promised, not a split. The spine only
(decision 12). Files: `hub/hub_templates.py`, `hub/ui/templates.js`, `templates.css`, hooks in `brief.js`, Home and the
palette, `hub/tests/templates_check.py` and `templates_browser_check.py`.

**Switches:** `feature_templates`, "Templates", on; `templates_weekly`, "Look for patterns every week", off, under it.
Off: every `/api/templates` route answers 404, nothing runs, no page asks, Brief has two tabs as before.

**Stored.** A template: `<config>/templates/<id>.json` (the person's settings, like roles; saved by the person's press
or typing only): `{id, name, use_when, request, blanks: [{name, hint}], starts: "plain"|"orchestrator", roles: [],
done: [], project: <name>|null (null: every project), seen?: {sessions, days, projects}, quotes?: [{project, session,
date, words}], used, last_used, from: "proposal"|"brief"|"you", versions}`. Under `<state>/templates/`:
`allowed.json` (the projects the finder may read; empty until the person ticks), `proposals/<id>.json`, `noes.json`
(a pattern's key and how often it was refused: after two it is not proposed again), `cursor.json` (what was read, per
project), `runs.jsonl` (`{at, projects, sessions, lines, found, kept_out, cost, seconds, said}`).

**The finder** runs on the person's press (`POST /api/templates/find`), or weekly when that switch is on. It reads
only what the person typed, in the allowed projects, new since the cursor: the kit archive's `**user**:` and `**user
answer**:` entries, each session's first task, and the saved briefs' `task`. Never tool output, an agent's words, the
hub's own prompts, or what an orchestrator wrote to a role. Everything goes through the kit's `redact`. One `claude
-p` with no tools, no hooks, a system prompt file of the hub's, a JSON schema and a budget cap, as Brief's writer
runs; the lines are fenced as data. It is also given, per project, what the dreams record as refused twice, so it
doesn't propose the same again. **Code decides, not the model:** a pattern is kept only when each of its quotes is
found word for word in the lines of the session it names, the sessions are three or more, on two or more days;
otherwise it is dropped and counted in `kept_out`. With none kept, the run says it hasn't seen enough. A pattern
whose sessions are all in one project belongs to that project, and holds no words of another's; one seen in two or
more allowed projects is offered for every project. A pattern that is not a repeated job is shown as one plain line
saying where it belongs (a role, project memory, `ORG.md` or Steering) and changes nothing.

**Routes** (`hub_templates.route`; writes are the person's):

```
GET  /api/templates[?project=]        {templates, proposals, notes, allowed, projects, last, job?}
POST /api/templates/allowed {projects}
POST /api/templates/find              -> {job};  GET /api/templates/job/<id> -> {state, said, found?}
POST /api/templates/proposals/<id>/yes {edits?} -> the template;  …/no
POST /api/templates {from_brief: <id>} | {name, request, …}      keep a brief, or a new one, as a template
GET | PUT | DELETE /api/templates/<id>;  POST …/<id>/restore;  POST …/<id>/share {every: bool};  POST …/<id>/used
GET  /api/templates/match?project=&q=  -> {id, name}?     word overlap with name and use_when, in code; no model
```

**Using one.** Brief gets a third tab, `#/brief/templates` (`g t`), and a template's page `#/brief/templates/<id>`.
**Use it** opens `#/brief?t=<id>`: Brief's own page with the request filled in and each blank a field; nothing starts
by itself, and what starts is still Brief's Start. The palette (Go to) lists templates; New session links "From a
template". In Brief, when what is typed matches one, a single quiet line offers it. A proposal is a sheet on the
Templates page and one row on Home that opens it.

**Not in this phase** (decision 12): the matching line outside Brief, proposing an update to a template the person
keeps changing, answering a proposal on Home, a motion moment.

**What the build added where the contract was silent** (the simplest thing, 18 Dec 2026):
- Ids are ten hex characters the hub makes; anything else in an address is a 404, never a path. A template that isn't
  there is a 404 ("That template isn't here."), as is an unknown run.
- A template also holds `home` (the project it came from, for "Only in …" after sharing), `kept_at`, `edited` and
  `proposal` (the proposal it came from). `versions` is a list inside the file: before a change, the template as it
  was is kept there when the last change is ten minutes old or more (typing is one version), the last 30.
- Delete moves the file to `<config>/templates/removed/<id>.json`; `restore` moves it back.
- An answered proposal moves to `proposals/answered/<id>.json` with `answered: yes|no`. `POST
  /api/templates/proposals/<id>/undo` undoes a Yes: its template is moved aside and the proposal waits again.
- `noes.json` counts a refusal under the pattern's key and under `name:<its name's words, sorted>`, so a renamed key
  with the same words is still kept away.
- `notes.json`: the last run's patterns that aren't a repeated job, `{key, name, kind: role|memory|org, project, line}`.
- A run row also has `by` (you or weekly), `why` (`{reason: count}` of what was kept out), `notes`, `since` and
  `failed`. A run with nothing new runs no Claude and says "Nothing new to read since the last look." A failed run
  writes only its row: no proposal, no note, no cursor.
- `GET /api/templates` also answers `weekly`. `find` is refused with `reason: "none-ticked"`. `share` takes `{every:
  false, project}` to name another project. `match` answers `{}` when none fits.
- The cursor is per project: `{files: {<session file>: person lines read}, briefs: <newest brief time read>}`; what a
  run left out for room stays unread.
- In the pages, `#/brief/templates[/<id>]` is Brief's route with `tab: "templates"` (so the nav marks Brief), drawn by
  `ui/templates.js`; `#/brief?t=<id>` is Brief's own page with the template. `window.hubTemplates = {routeOf, page,
  tabFor, inBrief, needRows, needs, palette, keyGroup, chord, on, newSessionLink}`.

**What the review round changed** (18 Dec 2026, review 4 and the designer's pass):
- The finder never reads a session's `title:`; a session with no `**user**:` entry gives nothing. Archive files are
  read without newline translation, and a symlink is skipped.
- A saved brief and the session started from it are one session: by `link.session` (the hub session's
  `claude_session`), or a first typed message holding the brief's task within two days. That message is replaced by
  the brief's task. (The kit labels a Brief-started session's first message `**user**:`: slim.py `voice()` makes a
  message with origin kind "human", or with no origin and no system or sdk `promptSource`, the person's.)
- A pattern's `key` is the hub's, from its name (`key_of`); a kept template stores it, and a pattern whose key or name
  words are a template's or a waiting proposal's is kept out ("already kept or waiting"). Roles must be ids of the
  hub's roles. At most `PROPOSALS_MOST` = 5 proposals a run; the rest counted as "more than five in one run".
- Ownership: every project (`project: null`) only when two or more ticked projects each have two or more of its
  sessions; otherwise the project with the most, counting and showing only its quotes. The foreign-word check covers
  every kept or shown field and notes; dream-ledger words count as foreign for every project. `page(project)` filters
  notes by project.
- `ask_text`: a boundary `lines-<8 hex>` drawn per run (again while the text holds it); `<b-project name>` blocks
  holding `<b-session id day>` blocks and, last in each project's block, its dreams' refusals; one row per line, line
  breaks as ⏎. Redaction comes before the 1,500-character cut.
- `<state>/templates/pending.json`: `{name signature: {name, at, lines: [{project, session, day, at, words}]}}`, the
  checked lines of patterns dropped only for too few sessions or days, given again (marked "seen earlier") for 120 days,
  at most 40 patterns; a run row counts them in `earlier`. Written only by a run that succeeds.
- A run catches every exception and ends as failed in words; a job still "finding" past PATIENCE + 300 s is failed. A
  run that ends while Templates is off writes nothing but its row ("Templates was switched off while it looked.
  Nothing was kept.").
- `POST …/used` goes through `the_person`. A PUT sends only the fields the person changed.
- Pages: `inBrief(...).stops()` is asked by Brief before it sends; with an empty blank nothing is posted. The band's
  link is "Edit as text". New session's link sits in its quiet row (`.more-agents`).

## Paired devices (after phase 4)

Phase 1 left one gap open: any program running as the owner can call the hub's API with the sign-in header and
approve a plan "as the person" (hub/README.md, Orchestrator, "What this can't prevent"). This closes it. The spec is
`docs/design/orchestrator/spec.md`, "Phase 5. Paired devices", with decisions 160 to 173 in
`docs/design/orchestrator/decisions.md`; how it works and what it doesn't close is hub/README.md, Access, "Paired
devices".

- `hub/hub_access.py` holds the devices (a salted hash of each cookie, `<state>/access/devices.json`), the switch
  `access_paired_only` (a setting kept there, like the Dream Catcher's), the codes (in memory only), the attempts
  (`attempts.jsonl`) and the gate `server.py` asks before every route: with the switch on, a write without a paired
  device's cookie is 403 `{error, unpaired: true}`.
- The first code is shown only on the Mac's screen (osascript, its words on stdin), so the first pairing needs the
  person at the Mac. `HUB_PAIR_SHOW` replaces the dialog on a second instance only, for tests.
- The running hub's memory is the authority for the devices and the switch; a file changed outside it is put back
  with a line. Across a restart the files are believed.
- `<state>/access/` is a protected place (hub_shell `NAMES`, the orchestrator's and every session's deny rules).
- Pages: `hub/ui/access.js` and `access.css` (Settings › Access, the pairing block, the unpaired line before the
  press on a plan, a gate, a role or template proposal and Settings, after it everywhere else, Home's row).
- Tests: `hub/tests/access_check.py` (offline) and `hub/tests/access_browser_check.py` (a lab, a gallery with
  `--seed`).

## Phase 5. Only if the earlier phases show a need

Not built. Whether it is needed is said at the end of the build, from what phases 1 to 4 showed.

## Decisions

Each with its reason. Added to as the build goes.

| # | Decision | Why |
|---|---|---|
| 1 | The build's base is `origin/main` (`221dc71`), in a worktree of its own | The owner's hub and the kit's jobs run from other checkouts, which must not move |
| 2 | Roles live beside `config.json`, not in the state folder and not in a memory store | They are the person's settings for the whole hub; a store is one project's |
| 3 | A session keeps the compiled roles it started with | A role edited mid-run must not change a running team, and resume must hand back the same team |
| 4 | Gates are held by hooks and files the hub writes on the person's press | A model's word that "the person agreed" is not an approval |
| 5 | "Run as": a hub role is appended to Claude Code's instructions; a personal agent file keeps `--agent` | See "How a session starts" |
| 6 | Helpers for this build are defined per launch (model and effort named each time), nothing in `~/.claude` | The owner's files stay as they are |
| 7 | Hub sessions force `worktree.baseRef: "head"` through `--settings`, over a repo's own choice | An orchestrator's helpers must start from its commit, also in a project not yet synced. Outside the hub the repo's choice stands |
| 8 | The uncommitted-work hook informs and never blocks | Blocking a launch would stop work for something the session can put right itself |
| 9 | The kit's hook reads the hub config's `no_vcs` list, read-only | One list of repos where no git may start, not two |
| 10 | The four feature switches ship on; "small plans start by themselves" and the weekly pattern search ship off (owner, 17 Dec 2026) | The owner's words: "ship with all features switched on". The two settings act or spend without a press |
| 11 | No sidebar row for pull requests; a plan with no team doesn't stop to ask; a role proposal always offers "only in this project" (designer's defaults, owner said yes to the last, 17 Dec 2026) | See `orchestrator/decisions.md` |
| 12 | Phases 2 to 4 ship their spine first; a named list is deferred to one polish pull request after the whole story passes (owner said yes, 18 Dec 2026) | Phase 1 was built in about an hour and fixed for six: the time went to many surfaces per need and to rework. Deferred: answering a pull request, a role proposal or a template proposal in place on Home (each is a row that opens its one page); the "nothing moved for a week" note; a lesson changing a role everywhere by itself once seen in two projects (the person's "Everywhere" press does it); the "this matches a template" line outside Brief; proposing an update to a template the person keeps changing; the pull-request-merge and lesson motion moments; letter keys on the pull request page |
| 13 | How phases 2 to 4 are run: the independent review reads the backend before the pages are approved; the designer judges a complete build over one seeded gallery, twice; every new page passes one shared browser helper (`hub/tests/browser_kit.py`) before the designer sees it, and uses one shared UI helper (`hub/ui/kit.js`); two builders a phase; no new signed record (a tracker, evidence and a template authorise nothing: the person's press does) | The same three classes of bug were fixed once per file in phase 1: a redraw eating typed text or a press, names like `constructor` reaching Object.prototype, requests made while the feature is off |
| 14 | Pings with the hub's page closed: a loop in the server plus the store's `notify.sh` (owner said yes to the recommendation, 18 Dec 2026). Web push is not built | Web push needs signing and encryption the Python 3.9 standard library lacks, so it would mean a dependency; Remote Control notifies only for a running session |
| 15 | A session a pull request's button starts or resumes asks before `gh` calls that change anything and before any push that is not a plain push of its branch, by ask rules and a `PreToolUse` hook that reads the command as words | The owner's rule: the agent may push to that branch; it may not merge, force-push or reply unless asked. Patterns alone missed plain spellings (`git push -fu`, `gh pr -R a/b merge`). A script, an alias or a name built at run time still gets past: said in the README |
| 16 | What is sent is what was shown: a message carries a stamp of the head, the attached text, the ticks and who it reaches, and a send whose stamp no longer fits is refused | The independent review sent an unticked comment and another check's log by changing the record under an open message |
| 17 | A pull request is followed only from Claude Code's own `pr-link` line or a role's own `gh pr create` result for the folder's repository; one whose author isn't the signed-in login is set aside | Text that merely names `gh pr create` put a stranger's pull request under a session |