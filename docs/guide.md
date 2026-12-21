# Claude Context Memory Hub: the full guide

Shared memory and a control room for Claude Code agents.

Claude Context Memory Hub (Context Hub for short) gives the Claude Code agents working on one project a memory they
share: plain markdown files in a private git repository, loaded into every session at start and written through one
guarded command. Once a day, if enough has happened, a "dream" reads the recent sessions and proposes what memory
should gain, change or lose; you tick what you agree with, and only that is applied. A local web page, the hub, runs
your Claude Code sessions in browser terminals and puts proposals, memory and "what needs you" in one place.

By [Christian Almurr](https://github.com/ChristianAlmurr). An independent project, not affiliated with or endorsed by
Anthropic.

![The hub's home page: what needs you, answered in place, what is working, and the projects](screenshots/home.png)

It is one person's tool, made public: built for daily use on one Mac, and macOS-only today. It starts real Claude
Code sessions (a dream is one), and those use your Claude plan or API credit like any other session.

## Contents

- [Why](#why)
- [Quick start](#quick-start)
- [A five-minute tour](#a-five-minute-tour)
- [How it works](#how-it-works)
- [Safety model](#safety-model)
- [Configuration](#configuration)
- [Commands](#commands)
- [Requirements and platform support](#requirements-and-platform-support)
- [Updates](#updates)
- [Uninstall](#uninstall)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Credits](#credits) and [Licence](#licence)

## Why

Agents on one project keep rediscovering the same traps: the test that needs an environment variable, the build that
runs out of memory, the decision someone already made and why. Each new session pays for it again. Claude Code's own
notes help one repository at a time, but nothing checks them and nobody approves them.

Context Hub keeps that knowledge in one place per project, says where every line came from, and puts a person between
what agents notice and what every later agent is told:

- **Memory is files.** A store is a folder of markdown with its own git history: `ORG.md` (your principles),
  `project/gotchas.md`, `decisions.md`, `architecture.md`, scratchpads, an inbox. Agents read it with the tools
  they already have.
- **Writes are checked.** One command writes memory: it refuses a line that looks like a credential or an
  injection, a line too long, or a line that says what another already says, and it commits every write with who
  wrote it and why.
- **Dreams propose, you decide.** The daily dream reads the sessions since the last one and writes a proposal with
  evidence for each item. Nothing reaches memory until you tick it. Your principles are yours alone: no agent and no
  dream can change them.

## Quick start

You need macOS, [Claude Code](https://docs.claude.com/en/docs/claude-code) signed in, `git`, `tmux` and Apple's
Python 3.9 or newer at `/usr/bin/python3` (it comes with `xcode-select --install`). `jj` and Tailscale are optional.

```sh
git clone https://github.com/ChristianAlmurr/context-hub.git
cd context-hub
sh install.sh --repo ~/code/my-app
```

`install.sh` checks the prerequisites, then asks before each thing it changes outside the clone:

- it writes the hub's settings to `~/.config/agent-hub/config.json` (mode 600), with a random key;
- it offers to link `~/.local/bin/amk` to the kit's command;
- it offers a launchd job, `ai.agent-hub`, that starts the hub at login (or you start it yourself with
  `/usr/bin/python3 hub/server.py`);
- with `--repo`, it creates a memory store `~/agent-memory/my-app` and attaches your repo to it. In the repo this adds
  `scripts/`, `.claude/` (the `/dream` command, two analyst agents, settings), a protocol block in `CLAUDE.md` and a
  `memory` link that git ignores. It commits nothing in your repo.

The hub lists and creates repos in one projects folder, `~/projects` by default; add `--projects ~/code` if yours live
elsewhere. It never uses `sudo`, and running it again keeps what is already set up. At the end it prints the address
to open once:

```
http://127.0.0.1:8491/?key=<your key>
```

Your browser keeps the key in a cookie, and from then on `http://127.0.0.1:8491` is the hub. Then, once per repo:

1. Start Claude there once and accept the trust dialog: `cd ~/code/my-app && claude`.
2. On the project's Memory page in the hub, choose **Write your rules** for your principles (`ORG.md`) and **Write
   Steering** for what matters in this project (the editor lifts the file's lock and puts it back). Until you write them, sessions are told they
   are missing instead of being given the placeholders.
3. Decide whether the kit's files belong in the repo's history. On your own repo, commit `CLAUDE.md`, `scripts/` and
   `.claude/` (the hub's project page has a Commit button). On a shared repo, see [Known limits](#known-limits).

To run dreams on a schedule, turn on **Automatic dreams** on the project's page in the hub (or run
`sh agent-memory-kit/schedule-dream.sh ~/code/my-app --hour 18`). An unattended dream needs a sign-in that lasts: run
`claude setup-token` yourself and save what it prints in `~/.config/agent-memory/oauth-token` with `chmod 600`. Dream
Hub never ships, creates or prints a token.

## A five-minute tour

**Make a project.** Press + beside Projects. Choose New folder or Existing folders (with a search when there are many),
and give it a name: that is enough. If you like, open "Tell Claude what matters" and write your Steering and your
principles; they are saved word for word, and an empty box is left for later. "Create will" lists what is made or
changed before you press Create, then shows each step as it is done. In a folder you have, your files stay as they are
and the kit's files are left for you to commit. The new project's page then offers a first session.

**Map the code, if you want.** "Map this codebase with Graphify" is off by default, in New project and in Project
settings. The first time, the hub asks before it downloads Graphify (18 MB, 160 MB on disk). It then scans in the
background, again when the code changes, and the project page says how it stands. Sessions are told how to look up what
a file holds, who calls a function and what a change reaches. Turning it off removes the map.

**Start a session.** Open the project in the hub, type a task in "What should Claude do in …?", pick a mode and a model,
press Start. The session runs in a tmux terminal in your browser; it keeps running if you close the tab. It starts with
`ORG.md`, Steering and the memory index already loaded, at most 9,500 characters.

**Let Claude suggest the setup.** In a project's New session, write what you want and press **Suggest a setup**. The
hub shows what it read about the project on the left (notes, memory, tests, folders, git, other sessions, pull
requests, your roles and skills; secrets never), and one call to Claude, capped at $1.00 and three minutes, suggests
how to run it: one session or an orchestrator, a goal or a loop, skills, a worktree, model, effort and mode, each with
why and where it read that. A picture shows what happens after Start. Change any part, then press Start. **Start
without it** (or `⌘↩`) starts straight away with your own defaults, and **Set it up myself** opens the full form
(Settings › Features › **Suggested setup**).

**Make the terminal yours** in **Settings › Terminal**: any font on your device, size and spacing, ten colour schemes or
your own colours, the cursor and the margin. A sample shows each change as you make it. Web links are underlined and open
on a click, and so does `localhost:5173`. When a session names a picture file, the picture shows beside its name; click it
to see it full size. **Back to the hub's look** undoes it all.

![A project's page: the question that needs you, the box to start a session, and what happened](screenshots/project.png)

**See what Claude runs beside itself.** When a session starts helpers, a pill appears in its header. Helpers include
subagents, a workflow in phases, background commands, monitors, a `/loop` that wakes itself, timers and a `/goal`. The
pill shows how many are working, how many failed, the workflow's phases, the loop's countdown and the goal's checks.
Click it for one pill per helper (a failed one first, in rose; click it for that helper's detail), what repeats and your
latest prompts. Helpers never send notices of their own: you hear from the session when it needs you. The **Crew** tab, beside Chat and
Terminal, shows each helper as a live tile, or, switched to **Map**, what each of your prompts started. Every prompt you
sent is a point on a timeline along the top; click one to go back to it in the chat. Both views fit the pane: one, two
or four panes, or a phone.

**Start an orchestrator** when a job is more than one piece. In New session choose **With an orchestrator**, or let
Brief suggest it. It is a normal Claude Code session that plans first: who does what, in which order, what each may
touch and what proves it is done. Often the plan is "nobody, I'll do it myself", and then it just starts. With a team,
the plan waits for you, in the conversation, on Home and on your phone: change a row, take one out, add a role, say
what to change, or approve. Only then do the roles start, as Claude Code's own helpers, and the **Crew** tab shows the
team: who is working, each one's step, who waits for whom, and what was handed over. When a role reaches a step that
waits for you, its question shows on Home; your answer goes back to the same role, with its history intact. Stop one
role or everything at any time; nothing is deleted because something closed. It is a trial (Settings › Features ›
**Orchestrator and roles**): a plain session looks and works exactly as before.

**Make a role yours** in **Settings › Roles** (`g r`). Four come as drafts: Designer, Coder, Researcher, Reviewer. A
role's page is its way of working, as a line of steps from start to finish, with where it waits for you and the skill
each step uses. Change any text in place, reorder steps by drag or keyboard, add skills from everything installed
(always loaded, or offered when needed), and read **What it receives**: the exact text the role gets at its start in a
project you pick. Every change is a version you can go back to, a project can have its own version where it must, and
**Try it** starts the role on a small job. New session's **Run as** starts one session as a role.

**Let a role learn.** When a dream sees a role make the same mistake twice (once, if you corrected it), it proposes a
change to the role, and the role's page opens with it: the words as they are now and as they would be, why, and what
it saw. **Yes** (`y`) changes it in that project, **Everywhere** for every project, **No** (`n`) leaves it, and Undo is
right there. Home shows it as a "Role proposal". Afterwards **How it is doing** on the role's page lists each run, and
**Did it help?** says whether the mistake came back: "It hasn't come back in 8 runs". A project can be kept out on its
Dreams page (Settings › Features › **Learning**).

**Follow a pull request to its end.** When a hub session opens a pull request, the hub starts following it and keeps
following until GitHub says it was merged or closed, also after the session is closed or the Mac restarted. Home and
each project's page list **Pull requests**, those that wait for you first; a session's panel has its own. A pull
request's page says in one headline what it waits for (you, a reviewer, checks, an agent at work), shows the failed
check with the useful part of its log, the open comments beside their code, and what happened when. Four buttons each
show you a message first, which you can edit: **Fix checks**, **Address comments** (the ones you tick), **Resolve
conflicts** and **Review** (a fresh Reviewer that reports to you and posts nothing on GitHub). The message goes to
the session that made the pull request; with an orchestrator, to the same role that did that part. Follow one that no
agent opened by pasting its link; **Stop tracking** asks nothing and can be undone. A ping reaches you with the page
closed, through the project store's `notify.sh` (Settings › Features › **Pull requests**; needs GitHub's `gh`).

**Start from a template.** A request you make often can be kept with blanks for what changes, and Brief's third tab,
**Templates** (`g t`), lists yours. **Use it** opens Brief with the request filled in and each blank a field; nothing
starts until you press Start. Keep any brief as one, or press **Find patterns**: after you tick which projects it may
read (none is ticked at first), it reads only what you typed there and proposes a template when you asked for the same
kind of thing in three sessions on two different days, showing your own words with their dates. **Yes**, **Edit
first** or **No**; after two noes it stays away. Go to and New session list templates too, and Brief offers one in a
quiet line when what you type fits it (Settings › Features › **Templates**; looking every week is a switch, off).

**Pair your browsers.** Any program on your Mac that runs as you can call the hub as you, and so answer a plan in your
name. At the Mac, open **Settings › Access** and press **Pair this browser**: the Mac shows a 6-digit code in a dialog;
type it into the page. That turns on **Changes only from paired devices**: from then on a browser you haven't paired
reads everything and changes nothing, and says so before you press. To pair your phone or another computer, press
**Pair another device** on a paired one and type its code on the new device. A request nobody finished shows on Home.
The first pairing needs the Mac's screen; removing the last device turns the protection off again (Undo for a few
seconds).

**One inbox for what waits on you.** The bell at the top of the sidebar counts what needs you (questions, permissions,
errors) in rose; when nothing does, it counts the finished turns you haven't read, in calm blue. Home leads with the
same list, so on Home the bell takes you to its first item; anywhere else, click it (or press `g i`) to answer a
question in place, read a finish or open its session, and **Mark all read** when you've seen enough. On a phone, Home
is the inbox and its tab carries the count. **Settings › Features › Inbox** turns it off.

**A status ring, to try.** **Settings › Appearance › Status ring (preview)** draws every session's state as one ring, the
same in every row, head, tile and the phone's top bar: empty when idle, an open arc with the moving orb inside while working,
filled rose when it needs you, a check when it finished (faint once you've read it), a cross for an error. It is off
until you turn it on.

**Mark done, mark unread.** A session's `⋯` menu (in the sidebar or its pane) has **Mark done**: it keeps running,
but folds into **Done** (with **Undo** in the note that says so) and stays quiet until it needs you again; a question or an error always brings it back, even
one that came and went while no page was open.
**Mark unread** puts a finish you have read back in Finished. On Home, a project's Overview or a sidebar row, `d` and `e` do the same (a project's Dreams are `g d`). Every
device sees the same marks. **Settings › Features › Mark done** turns it off.

**See what each prompt changed.** In the chat, a prompt that made Claude edit files gets one quiet line in its bubble:
how many files, and the lines added and removed ("2 files +7 −1"). Click it for the files and each edit's diff. It is read
from the conversation, so it covers Claude's edits and its helpers'; when Claude also ran commands, the changes say
so at their foot, since what a command changed can't be known. The timeline's card shows the same counts. Turn it off in
Settings › Features.

**Record a lesson.** When an agent hits a trap and finds the fix, the protocol in `CLAUDE.md` tells it to write one
line, with its evidence:

```sh
python3 scripts/memwrite.py read memory/project/gotchas.md          # prints HASH: <hash>
python3 scripts/memwrite.py write memory/project/gotchas.md --expect <hash> --agent main \
  --why 'two sessions hit it' --append <<'MEMWRITE'
- [2026-11-05] npm run build runs out of memory on the storefront → NODE_OPTIONS=--max-old-space-size=4096 (checked: build passes)
MEMWRITE
```

The write is committed in the store, logged in `CHANGELOG.md`, and the next session's index shows its title. If the file
changed since the agent read it, the write is refused as `STALE` and the agent reads again: several agents can write at
once without overwriting each other.

**See what changed.** On the project's Memory page, **History** lists every write, newest first: what it did, who made
it and why. Open one to see its diff. **Undo this write** asks once, then turns the write round through the same checked
command, so it is one more write in the history; your principles show their history with no Undo. **Check this memory**,
on the line that says what each session starts with, lists repeats, lines naming a file that is gone and lines nobody has
written to in 180 days, each linked to its line. It changes nothing. Turn both off in Settings › Features.

**The first dream.** Press **Dream now** on the project's Dreams page, or type `/dream` in a Claude session in the repo.
The dream collects the sessions since the last one (slimmed, with anything that looks like a credential removed), has
`transcript-analyst` subagents read them in parallel, checks memory against the code, and writes
`dreams/<date>-proposal.md`. A dream is a real Claude session and uses your plan or credit; how much depends on how
many sessions it reads. The daily check starts one only when one is due (by default after 7 days with at least 3
sessions, or 25 sessions, or 10 new memory lines, or 30 days with at least one session), and a day with nothing due
costs nothing.

**Decide a proposal.** The proposal shows one change at a time: the old words and the new, why, how often it was seen
and what it cost. Say yes (`Y`) or no (`N`) to each; **See all** shows them as a list. A yes ticks the change.

![A dream's proposal in the hub: one change, with the words that go and the words that come](screenshots/dreams.png)

**Apply.** Press Apply. A session runs `/dream apply`: the kit writes each ticked change as its own checked, committed
write, and records what became of every item. Changes to `ORG.md` or Steering are left for you: the hub gives you the
two commands (lift the lock, run `dream_apply.py --yours`, which shows each change and asks before writing). An item
you left unticked counts as a no; after two noes it is not proposed again.

**Delete a session** you no longer need, from its `⋯` menu. A warning says what will happen before anything does: you
can't resume or read the conversation in the hub afterwards; its transcript (and the hub's copy) moves to one folder in
the Trash, which Finder can put back until you empty it; a running session is stopped first; and whether the last dream
has already read it, so you know whether what it taught would be lost to memory. The kit's searchable archive copy is
kept. Keep is the default.

![The delete dialog: what goes to the Trash, and whether the memory kit has read the session](screenshots/delete.png)

## How it works

```
  you ── tick, apply, write ORG.md ─────────────┐
                                                 │
  ┌───────────── the hub (localhost web page) ───┼─────────────┐
  │ sessions in tmux · memory · proposals · needs you          │
  └──────┬──────────────────────────────▲────────┼─────────────┘
         │ starts                       │ reads  │
         ▼                              │        ▼
  Claude Code sessions ── memwrite.py ──► store: ~/agent-memory/<project>/  (its own git repo)
  in your repo           (guarded write)   ORG.md · STEERING · INDEX.md · project/*.md · CHANGELOG.md
         ▲                                 │ dreams/<date>-proposal.md
         │ session-start hook loads        │
         └──── ORG.md + Steering + index ◄─┘
                                           ▲
  daily check (launchd) ── run-dream.sh ── a dream: collect sessions → analysts → proposal
```

- **Stores and tiers.** A store serves one project, which can span several repos and their worktrees. `ORG.md` and
  Steering are yours (locked with macOS's `uchg` flag, denied to agents by settings and a Bash hook). `project/*.md`
  is written by agents through `memwrite.py` only. Scratchpads and the inbox are open to agents. `INDEX.md` is
  generated.
- **Loading.** A `SessionStart` and `SubagentStart` hook prints a short note, `ORG.md`, Steering and the index:
  pinned lines first with their cure, then the newest, in at most 9,500 characters. Agents grep for the rest.
- **Orchestrator and roles.** The hub runs no agents of its own. A role compiles to a Claude Code agent definition,
  given to the session with `--agents`; the orchestrator's short text is added with `--append-system-prompt-file`, so
  Claude Code's own instructions stay. The hub holds what Claude Code doesn't: the roles and their versions, the copy
  a session started with, the plan and your approval, each role's recorded steps, and its questions to you. Hooks check
  them: no role starts before you approve the plan, a role can't finish with a step or a proof missing (it is sent back
  once, then ends as "not finished", never as done), and only your answer, given in the hub, opens a question. One
  memory per project is shared by every role; the session archive and each memory write record the role, its version
  and its step. What you changed or refused, what a Reviewer found and what was sent back are kept as evidence for
  learning, in `<state>/evidence/`. More in [hub/README.md](../hub/README.md#orchestrator).
- **Learning.** The kit's collector gives a dream `_roles.md`, what the hub's evidence shows of each role, through the
  store's redaction. A change it proposes is an item of `## Roles` in the proposal, as JSON the hub applies itself; the
  old and new words you read are made by the hub from the role as it is now. Your yes is a new version through the same
  path as your own edits; a lesson is counted from evidence when you look. More in
  [hub/README.md](../hub/README.md#learning).
- **Pull requests.** A tracker is a file of its own in the hub's state folder, found from the line Claude Code writes
  in a session's transcript when the session opens a pull request, never guessed from a branch name. A light loop in
  the hub's server asks GitHub through `gh` about all open ones in one request, less often when nothing moves, and
  never guesses that one closed when GitHub can't be reached. What others wrote (comments, logs) is shown as text and
  reaches an agent only in a file fenced as data from outside, only after your press; a comment from someone who
  can't write to the repository goes only if you tick it. A session a request starts or resumes asks you before it
  merges, force-pushes, or comments on GitHub. More in [hub/README.md](../hub/README.md#pull-requests).
- **Templates.** A template is a file beside the hub's config, saved as you type, with its earlier versions. The pattern
  finder reads only the archive's lines you typed (and what you chose when asked) and your saved briefs, a brief
  and the session it started counted once, in the projects you ticked, new since its last run, through the kit's redaction, then asks Claude once
  with no tools and a $2 cap. Code, not the model, checks each pattern: every quote must be in your lines, three
  sessions on two days, no words of another project. More in [hub/README.md](../hub/README.md#templates).
- **Helpers in worktrees.** A helper that Claude Code starts in a worktree of its own (`isolation: "worktree"`, or
  `claude --worktree`) reaches the same memory and starts from the commit of the session that launched it. Two
  settings do it, written by the installer and by every sync: `worktree.symlinkDirectories: ["memory"]` and
  `worktree.baseRef: "head"`. Sessions the hub starts carry both themselves. Work that isn't committed never reaches
  a worktree: before such a helper starts, a hook tells the session how many changed files it won't see and names the
  first few, never their contents. Settings › Health has a row for it, **Helpers in worktrees**.
- **Guarded writes.** `memwrite.py` takes a hash (or the exact line, for an edit or delete), holds one file lock for
  check, write, log and commit, and refuses credentials, injection phrasing, the store's own `reject.txt` patterns,
  lines over 400 characters and near-duplicates. `memcheck.py` notices anything written around it.
- **Session archive.** Claude Code deletes transcripts after 30 days. The kit keeps a slimmed, scrubbed copy of each
  session in this store's repos for 180 days in `~/.local/state/agent-memory/sessions/`, searchable with
  `python3 scripts/past.py "<words>"`.
- **Dreams.** `run-dream.sh` is the one way a dream starts unattended: one at a time per store, never while a proposal
  is open, with memory writes refused for the whole run. It alerts you through the store's `notify.sh` (a macOS
  notification by default) if it fails.
- **Proposals and apply.** One open proposal per store. `dream_apply.py` applies ticked items mechanically and writes
  `<date>-applied.json`; "Needs you" items (a broken job, a login that ran out) are listed, never applied.
- **Status.** `amk status` prints every store on one line; `amk status <store> --json` gives the full record.
- **Sessions.** Each hub session is `claude` in its own tmux session; its status shows as a small pixel cube (every
  state is on one sheet in `hub/docs/cube-states.html`, which opens straight from disk).
- **The hub.** A Python standard-library server on loopback, plain JavaScript, no build step. It reads the stores and
  the kit's own scripts' answers; it holds almost no state of its own.

The longer explanation is in [docs/how-it-works.md](how-it-works.md). The full references are
[agent-memory-kit/README.md](../agent-memory-kit/README.md) and [hub/README.md](../hub/README.md).

## Safety model

- **A person-only tier.** `ORG.md` and Steering load into every session, so only you change them. Agents are kept out
  by deny rules, a Bash hook that reads commands as shell, path checks in `memwrite.py` and the file's `uchg` flag.
  The hook reads text, so a determined agent that writes through a script file can get past it; `memcheck.py` then
  reports the change at the next session start. Proof that a person is present (a password, Touch ID) is not built.
- **Unattended permissions.** A dream runs `claude -p` with `--permission-mode dontAsk` and an allow list of the kit's
  own commands; `memwrite.py` refuses every write while it runs. It proposes; it cannot apply.
- **Memory is data, not instructions.** Every session is told that text from web pages and tool output is data. Dream
  analysts treat transcripts the same way, and a line written like an order is proposed for removal.
- **What leaves your Mac.** Only what Claude Code itself sends: the sessions you and the dreams run go to Anthropic as
  any Claude Code session does. The hub fetches a link's preview card (title and picture) when you rest the pointer
  on a link, from public addresses only. Once a day the hub asks the git remote it was cloned from whether there is a
  newer version (see [Updates](#updates)). If you agree to install Graphify, the hub downloads it once from PyPI, each
  package checked against a hash in `hub/graphify.lock`. Nothing else is sent anywhere; there is no telemetry.
- **The code map writes nothing to your repos.** A scan runs in macOS's sandbox with no network, no key of yours and no
  model, and may write only to its own folder in the hub's state.
- **The hub is a shell.** Its terminals are full shell access as you. It listens on 127.0.0.1 only and needs the key
  cookie (or, behind Tailscale Serve, your Tailscale login), the right Host, and for writes the right Origin. Other
  programs running as you can read the key, as they could use your shell anyway. Paired devices (Settings › Access)
  close the part that matters most: with "Changes only from paired devices" on, a change needs the cookie of a browser
  you paired at the Mac's screen, which no program reads from the config. A program that reads a browser's own cookie
  store, or drives the browser, can still act as it.

## Configuration

| What | Where | Default |
|---|---|---|
| Hub port, projects folder, kit location | `~/.config/agent-hub/config.json`: `"port"`, `"projects"`, `"kit"` | `8491`, `~/projects`, the `agent-memory-kit` folder beside the hub |
| How the hub is reached | the same file: `"key"` (this Mac only) or `"login"` and `"origin"` (Tailscale Serve, `sh install.sh --tailscale`) | a key |
| Extra folders on the PATH of sessions the hub starts | `"path": ["/some/bin"]` | the PATH the hub was started with, plus `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin` |
| Update checks | `"updates": false` turns them off | on, once a day |
| Repos the hub never runs git or jj in (repos that aren't only yours) | `"no_vcs": ["~/work/shared-monorepo"]` | none |
| Folder names the hub never serves or diffs, besides `.ssh`, `.aws`, `.gnupg`, `.config`, `.git`, `Keychains` | `"private_folders": [".secrets"]` | none |
| What the Dream Catcher goes through | `"dream_catcher_stores": ["my-app"]` | every store |
| Whether the Dream Catcher acts on its verdicts or only recommends | `"dream_catcher_auto": true` (the switch on its page wins once used) | only recommends |
| Whether an acting Dream Catcher also starts by itself when something new waits | `"dream_catcher_start": false` to start it by hand only | starts by itself |
| The Dream Catcher's own store, and the model it runs on | `"dream_catcher_store"`, `"dream_catcher_model"` (`opus`, `fable`, `sonnet`, `haiku`) | `dream-catcher`, Claude's default |
| Launch presets (named sets of mode, model, effort, worktree and Code Mode) | Save as preset on New session; rename, reorder, make default or delete in Settings > New sessions > Presets (kept as `"settings": {"start_presets": [...]}`) | none |
| Models in the hub's picker | Settings > New sessions > Models (kept as `"settings": {"models": [...]}`) | Opus, Fable, Sonnet, Haiku (`MODELS` in `hub/ui/app.js` and `hub/hub_data.py`) |
| Theme, notifications and sound, new-session defaults, the sidebar | the hub's Settings page (the Settings row at the foot of the sidebar), kept under `"settings"` in the same file | today's behaviour |
| When a dream is due | the numbers at the top of `agent-memory-kit/scripts/dream_due.py` | see the tour |
| The daily check's hour | the hub's Automatic dreams switch, or `schedule-dream.sh <repo> --hour N` | a free evening hour |
| Where a dream may check facts about this Mac | `~/.config/agent-memory/places`, one folder per line | `~/projects`, `~/tools` |
| Alerts | `~/agent-memory/<store>/notify.sh <title> <body>` | a macOS notification |
| What a store refuses | `~/agent-memory/<store>/reject.txt`, one regular expression per line | nothing extra |
| A token for unattended dreams | `~/.config/agent-memory/oauth-token` (yours to create) | none |

Restart the hub after changing its config: `launchctl kickstart -k gui/$(id -u)/ai.agent-hub`, or stop and start
`hub/server.py`. What is under `"settings"` applies at once, without a restart. `python3 hub/server.py --check` says
what is wrong with the file (a key it doesn't know, a value of the wrong kind, a file that won't parse), each with a fix.

## Commands

The kit's commands, run from the root of your clone (or anywhere, with the whole path):

| Command | What it does |
|---|---|
| `sh agent-memory-kit/install-store.sh <store> <repo> [repo …]` | create a store (or add repos to one) and attach the repos |
| `sh agent-memory-kit/sync-kit.sh [store …]` | copy a changed kit into every attached repo, keeping each repo's Steering and settings |
| `sh agent-memory-kit/schedule-dream.sh <repo> [--hour N \| --remove]` | turn the daily dream check on or off (one launchd job per store, `ai.agent-memory.dream.<store>`) |
| `sh agent-memory-kit/run-dream.sh <repo> [--if-due]` | run one unattended dream now (or only if one is due) |
| `sh agent-memory-kit/retire-auto-memory.sh <store> [--undo]` | turn Claude Code's own auto memory off in the store's repos, once a dream has carried its notes over |
| `sh agent-memory-kit/link-worktrees.sh <store> <repo>` | link `memory/` into worktrees that already exist |
| `agent-memory-kit/bin/amk status [<store>] [--json]` | every store on one line, or one in full |
| `agent-memory-kit/bin/amk help` | all verbs: `read`, `write`, `edit`, `delete`, `undo`, `past`, `check`, `due`, `proposal`, `apply`, `where`, `attach`, `detach`, … |

In a repo with the kit, agents and you use `python3 scripts/<name>.py`: `memwrite.py` (read, write, edit, delete,
undo), `past.py` (search earlier sessions), `memcheck.py` (is the store intact), `dream_due.py` (is a dream due),
`dream_proposal.py` (the open proposal; `dismiss`, `withdraw`, `forget`, `done` are yours), `dream_apply.py`
(`--dry-run`, `--yours`), `own_notes.py` (Claude Code's own notes for these repos). In Claude Code: `/dream`,
`/dream 14`, `/dream apply`.

Tests: `sh agent-memory-kit/tests/test-kit.sh` runs every rule offline in a throwaway HOME (about seven minutes, no
cost). `agent-memory-kit/tests/test-live.sh` and the hub's `tests/test_hub.py`, `lifecycle_check.py`,
`status_check.py` and `browser_check.py` start real Claude sessions; see [hub/README.md](../hub/README.md#tests).
`python3 agent-memory-kit/eval/memory_proof.py` checks, for free, a test of whether the memory helps; with `--run --budget <dollars>`
it runs that test with real Claude sessions and spends money.

## Requirements and platform support

- **macOS**, with Apple's Python 3.9 or newer at `/usr/bin/python3`. Built and tested on one Mac with Python 3.9.6.
  Standard library only: nothing to `pip install`. The optional code map is the one exception: it needs Python 3.12,
  3.13 or 3.14 (`brew install python@3.14`), and the hub installs Graphify into its own folder when you agree.
- **Claude Code**, signed in. Sessions started by the hub use `--remote-control` so they can be followed from the
  Claude app; that depends on your account having Remote Control.
- **git**, **tmux** 3.2 or newer. Optional: **jj** (for jj repositories), **Tailscale** (to reach the hub from your
  phone or another computer), **Google Chrome** (only for the hub's browser test).

What is macOS-only: the `uchg` flag that locks `ORG.md` and Steering (`chflags`), launchd for the daily check and the
hub's job, `sips` for image thumbnails, `osascript` for the default alert, and some `lsof` output the hub parses. A
Linux port would need: `chattr +i` (which needs root) or another lock for the person's tier, systemd user timers in
place of launchd, another thumbnailer (or none), `notify-send` for alerts, and checking the `lsof`/`ps` parsing. None
of that is done.

## Updates

Once a day, when it starts, and when you press **Check for updates** in the `?` sheet, the hub asks the repository it
was cloned from (`git ls-remote` on your clone's `origin`) whether its default branch has moved. If it has, the hub
fetches that one branch to count the new commits and says so on every page, in a quiet "New version available" line at
the foot of the sidebar (on a phone, at the foot of the menu, with a dot on the menu button) with the count and
**Update**. The line stays through the update and says how it ended. **Later** hides it until something newer arrives. **Settings › About › Updates** says where things stand in words, and
has **Update now** when there is one to take, **See changes**, and **Check for updates now**. The `?` sheet shows the
commit and date you run.

![The update notice: three changes, with their subjects](screenshots/update.png)

Nothing is installed by itself: running new code from the internet without your click would be a risk. Press
**Update** in the notice, or run:

```sh
sh update.sh
```

It refuses, changing nothing, when your clone has uncommitted changes, has commits of its own, or can't reach the
remote; then the page says "Update by hand", why, and the command to run. A clone on another branch or a detached HEAD,
with nothing of its own, still updates with one press: it is moved to the default branch (your own copy of it
fast-forwarded, or a new one made that follows the remote's), and the branch you were on is left exactly as it was. If
your own default branch has commits the remote lacks, that is by hand too. Otherwise it moves the clone forward (`git merge --ff-only`), copies the kit into the
repos of every store when the kit changed (skipping a store whose dream is in progress, and saying so), lists the repos
whose kit files now differ so you can commit them yourself, and restarts the hub's launchd job if you installed it
(otherwise it tells you to restart the hub). Running sessions keep running: their terminals live in tmux. Run it again
and it says the hub is up to date.

**It doesn't seem to update.** Three things look the same from the page, and `sh update.sh` tells them apart:

- You ran `git pull` yourself. That brings the files, not the restart or the kit, so the hub goes on as the older
  version. `sh update.sh` finishes it; the page also offers **Restart the hub**.
- This Mac has two copies and the hub runs from the other one. `update.sh` names the copy it runs from.
- The copy has changes or commits of its own. `update.sh` and the notice name them, with the command to use.

When **Update** stops halfway, the notice says what stopped it. The whole output is in
`~/.local/state/agent-hub/update.log`.

What the check sends: a normal git request to your clone's `origin`, which reveals your IP address and that this copy
asked, as any `git fetch` does. Nothing about you or your projects. Brief reads Anthropic's
public list of commands the same way, about once a day when you open it. Turn it off with `"updates": false` in
`~/.config/agent-hub/config.json`. It also stays quiet when the hub doesn't run from a git clone, the clone has no
`origin`, or the remote can't be reached. Unattended dreams never check for updates.

## Uninstall

```sh
sh uninstall.sh
```

It asks before each step: the hub's launchd job, its tmux terminals, the daily dream jobs, the `amk` link, the
Tailscale Serve entry, the hub's settings and state, the kit's state and session archive. It keeps your memory stores
(`~/agent-memory`) and the kit's files in your repos, and prints how to remove those by hand.

## Troubleshooting

- **The hub says "Not yours."** Open the `?key=` address from `install.sh` once in this browser, or run
  `sh install.sh --new-key` for a new one. The address must be exactly the `origin` in the config (`127.0.0.1`, not
  `localhost`).
- **The hub doesn't start.** Read `~/.local/state/agent-hub/server.log`. A port in use: `sh install.sh --port 8500`.
- **A session shows "needs you" right after it starts.** Claude Code is asking you to trust the folder. Answer it in
  the terminal.
- **Sessions don't get memory.** Run `/hooks` and `/permissions` in Claude Code in that repo to see that the kit's
  settings loaded, and `python3 scripts/memcheck.py` to check the store.
- **The code map says it failed.** The project page says why, with Retry, which starts from nothing. The project itself
  is never affected. "Graphify can't run here" means no Python 3.12 to 3.14 was found.
- **Where is the code map for a project I already have?** Its **Code map** tab, or the switch in Project settings (the
  ⋯ beside its name).
- **Sessions don't mention the code map.** A repo attached before this version needs the newer kit: run
  `sh agent-memory-kit/sync-kit.sh <store>`.
- **A helper in its own worktree can't find `memory/`, or misses your last commits.** Settings › Health, **Helpers
  in worktrees**, names the project and the fix, usually `sh agent-memory-kit/sync-kit.sh <store>`.
  `agent-memory-kit/bin/amk status <store>` says the same in a terminal.
- **"Dream failed" alerts.** Usually the sign-in ran out: see the token step in the quick start. The dream's log is
  `~/.local/state/agent-memory/dream-<store>.log`.
- **`amk` says the Python on record has changed.** Run `amk interpreter record` after updating Xcode or Python.
- **`memcheck.py` or the hub says `ORG.md is not locked`.** See what changed with
  `git -C ~/agent-memory/<store> diff ORG.md`, then lock it again: `chflags uchg ~/agent-memory/<store>/ORG.md`.

## Roadmap

The kit was built as files copied into every repo. The plan, in
[agent-memory-kit/docs/one-kit-design.md](../agent-memory-kit/docs/one-kit-design.md), is "one kit, nothing in repos":
the kit installed once as a Claude Code plugin, each repo tied to its store by a git config key, nothing committed in
any repo.

| Step | | State |
|---|---|---|
| 1 | `bin/amk`, the store resolver, `amk status` | done |
| 2 | The hub reads `amk status` instead of its own copies of the kit's rules | not done |
| 3 | Scripts stop treating their own folder as a repo; Steering in the store (`STEERING.md`); dreams for a repo tied by its key alone | done |
| 4 | Plugin packaging and `amk install` (hooks, `/dream` and analysts from the plugin) | not done |
| 5–7 | Moving stores to the key, one at a time; cleaning the kit out of repos | not done |
| 8 | One hourly scheduler in place of one launchd job per store | not done |
| 9 | A machine-wide tier of memory shared by every store | not done |
| 10 | Removing the links, hooks and copy scripts | not done |

Until step 4, a repo tied by its key alone has no memory at session start and no `/dream` command; attach repos with
`install-store.sh` as the quick start does. Also not built: a Linux port, a real proof of presence for the person's
tier, and stores shared between machines (the lock is a local file lock).

### Known limits

- The kit's files live in each repo (until step 4). On a repo that isn't only yours, keep them untracked: the
  installer already keeps `memory/` and local settings out of git, and you can add the rest to `.git/info/exclude`.
  List such repos under `"no_vcs"` so the hub never commits there.
- One Mac. Agents on several machines would need a shared store with server-side compare-and-swap.
- The guard reads shell text; it cannot see inside a script file. Claude Code's sandbox is the way to prevent rather
  than detect such writes.
- Helpers in worktrees need git. In a jj repo with no `.git` beside it, Claude Code refuses to make the worktree and
  the helper doesn't start. A `claude --worktree` session in a repo where the kit's files aren't committed has
  `memory/` but none of the kit's hooks, so commit the kit first.
- Learning counts what the hub saw. A mistake nobody caught isn't counted, so "It hasn't come back in 8 runs" means
  nobody saw it come back. Under ten runs it reads as cases, never as a rate. A dream proposes; only your press changes
  a role, and a lesson changes it everywhere only when you say so.
- The orchestrator is a trial. Whether a team does better than one session on your work isn't shown yet: a
  comparison on five tasks of yours is prepared in `agent-memory-kit/eval/orchestrator_proof.py` (at most $30) and runs
  only when you start it. A team costs several times what one session does.
- An orchestrator's guards are hooks and files. A session that may run commands without asking (Skip permissions) can,
  like any program running as you, write those files: while the hub runs that is detected, put back and shown as
  "Changed outside the hub: not your approval"; while the hub isn't running it isn't detected. A role with a shell,
  the Reviewer included, can change files with a command. Auto mode wasn't tested with roles (it needs the real
  model). Claude Code deletes old transcripts after a while; a role whose transcript is gone can't be woken.
- Pull requests: the "ask before merging, force-pushing or commenting" rules reach only a session that a request
  started or resumed, not one that was already open, and they match commands, so `sh -c`, `eval`, an alias or a
  script gets past them; auto mode wasn't tested. Pings are macOS notifications unless you change the store's
  `notify.sh` to reach a phone; there is no web push. One made by someone else that a session only looked at is set
  aside, not followed. Only github.com and hosts `gh` is signed in to.
- Templates: a later pattern search reads only what is new, plus the checked lines of patterns it saw too few times
  yet (kept 120 days), so a pattern the model never quoted on its first sighting isn't carried over. A quote the model paraphrased is dropped, not fixed. A project
  whose store doesn't archive sessions gives only its briefs. Proposals are answered on the Templates page, not on
  Home, and Brief is the only place that offers a matching template while you type.
- A role that names a skill which isn't installed still starts without it. The hub warns on the role's page, before a
  start and in the plan, but can't make Claude Code refuse.
- Dreams cost usage. The due rule keeps them rare; raise its numbers if they find little.

More, with the reasons, in [agent-memory-kit/README.md](../agent-memory-kit/README.md#known-limits-honest).

## Credits

By [Christian Almurr](https://github.com/ChristianAlmurr).

Inspired by Anthropic's "The components of agent memory". Context Hub is an independent project, not affiliated with
or endorsed by Anthropic.

The hub bundles [xterm.js](https://github.com/xtermjs/xterm.js) and its fit addon (MIT) and the fonts Schibsted
Grotesk and JetBrains Mono (SIL Open Font License 1.1); their licences are in `hub/ui/vendor/` and
`hub/ui/fonts/OFL.txt`.

## Licence

[MIT](../LICENSE). Third-party files keep their own licences: see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
