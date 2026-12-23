# Context Hub: the hub

The control-room half of Context Hub: a private web page on your Mac for projects on the agent memory kit. Create
them, read their memory, run and review dreams, and run several Claude Code sessions in browser terminals. Every
Claude session also starts with Remote Control, so it can be followed from the Claude app on your phone.

This is the hub's full reference. Start with the [README at the top of the repository](../README.md). Open the hub at
the address `install.sh` printed (`http://127.0.0.1:8491/?key=…` the first time, on this Mac only; or your Tailscale
address). The design reasoning is in `docs/brief.md`.

## How it works

| Part | Where |
|---|---|
| Server (Python standard library, loopback only) | `server.py`, launchd job `ai.agent-hub` (optional; `install.sh` offers it) |
| Reads and writes for projects, memory, dreams and sessions | `hub_data.py` |
| Link cards (fetched under guards), file facts for hover cards, image thumbnails | `hub_preview.py` |
| Everything asked of the agent memory kit: the scripts it runs, the kit files it reads | `hub_kit.py`, and nowhere else |
| Which hub this is, and what its commands run in | `hub_base.py` |
| Session state from Claude Code hooks | `hub_event.py`, written to `~/.local/state/agent-hub/events/` |
| What a session is doing now: tool, turn, orb, error, context, changes, ports; Clear, Stop a port, peek | `hub_status.py` |
| The built-in browser and device preview: the preview listener, its tickets, suggestions, Health's row | `hub_browser.py`, `ui/browser.js` |
| A session's changes, read with git: the count, the review, line comments sent back | `hub_diff.py` |
| Encrypted sync of stores between your Macs (age, ed25519 via ssh-keygen, HMAC), `/api/sync*` | `hub_sync.py`, design in `docs/sync-security.md` |
| The state kept fresh while a page watches, and its changes pushed to open pages | `hub_push.py`, `GET /api/stream` |
| What a session made, found in its transcript and served sandboxed to the viewer | `hub_artifacts.py` |
| A project's code map: installing Graphify on a yes, scans, the look-up script and note for sessions | `hub_codemap.py`, exact versions and hashes in `graphify.lock` |
| Terminals | tmux on its own socket (`tmux -L agent-hub`), so they outlive the browser and the server |
| Brief: what you want turned into the best request, and the playbook; how it writes; the techniques and their advice; its page | `hub_brief.py`, `brief.md`, `playbook.json`, `ui/brief.js` |
| What is installed for the Playbook: skills, agents, plugin commands, MCP servers and their tools, and what is new | `hub_inventory.py` |
| The Dream Catcher: its runs, and carrying out its verdicts; its instructions; the check its session runs | `hub_catcher.py`, `dream_catcher.md`, `catcher_verdicts.py` |
| Pull requests followed until merged or closed: the records, their loop, pings and requests; the pages | `hub_prs.py`, `ui/prs.js` |
| What a test run talks to | `tests/instance.py` |
| Interface (no build step) | `ui/` |
| Install or reinstall | `sh install.sh` at the top of the repository |

It holds almost no state of its own: projects are the stores in `~/agent-memory`, and proposals are the files in
each store's `dreams/`. Session metadata is in `~/.local/state/agent-hub/sessions/`.

## A second instance

Six things make an instance, and each comes from an environment variable.

| Variable | What it sets | The installed hub's value |
|---|---|---|
| `HUB_PORT` | Loopback port the server listens on | `8491`, or the config's `port` |
| `HUB_STATE` | Sessions, hook events, records, uploads, project names and icons | `~/.local/state/agent-hub` |
| `HUB_TMUX` | Name of the tmux socket | `agent-hub` |
| `HUB_CONFIG` | File holding the owner's login and the app's origin | `~/.config/agent-hub/config.json` |
| `HUB_KIT` | The agent memory kit: its template, installer, dream runner and scripts | the config's `kit`, else the `agent-memory-kit` folder beside the hub, else `~/tools/agent-memory-kit` |
| `HUB_JOBS` | Folder the dream jobs are read from | `~/Library/LaunchAgents`, launchd's own |

It is all or nothing. With none of them set, the server is the installed hub. With any of them set it is a second
instance and all six must be: a missing one, an empty one, a relative path or a port outside 1 to 65535 stops the
server with one sentence naming the variable, before it touches anything. So a second server can never run half on the
installed hub's state folder, socket, config or dream jobs. The rule is `read_instance` in `hub_base.py`; the tests use it too. A
session's hook gets its hub's state folder from `HUB_STATE` in the session's own environment, and refuses an empty or
relative one.

The top-level `install.sh` installs the one hub this Mac has and nothing else. It refuses to run while any `HUB_*` variable is set.
A second instance is started by hand and is never installed.

The kit schedules dreams through launchd and nowhere else, so only a hub whose `HUB_JOBS` is launchd's own folder
asks it to. A hub with any other folder reads the dream jobs it finds there, makes new projects without a dream job
(`AGENT_KIT_NO_SCHEDULE=1` to the kit's installer), never asks launchd anything, and refuses the dream switch with a
sentence saying why. That is what lets a second instance run without touching launchd.

What a second instance has to itself: its port, its sessions and terminals, its hook events, records and uploads, its
project names and icons, its config, and the folder it reads dream jobs from. What it shares with the installed hub, because these belong to the Mac:

- the stores in `~/agent-memory` and the folders in your projects folder, so both list the same projects
- the kit's state folder, `~/.local/state/agent-memory`
- `~/.claude`: Claude Code's transcripts, settings and its own notes

So a second instance is for trying the hub's code, not for trying things on a project you care about.

To run one beside the installed hub, with a config whose origin is its own loopback address:

    mkdir -p /tmp/hub2
    echo '{"login": "you@example.com", "origin": "http://127.0.0.1:8492"}' >/tmp/hub2/config.json
    export HUB_PORT=8492 HUB_STATE=/tmp/hub2/state HUB_TMUX=agent-hub-2 HUB_CONFIG=/tmp/hub2/config.json HUB_KIT=$(cd ../agent-memory-kit && pwd) HUB_JOBS=/tmp/hub2/jobs
    /usr/bin/python3 server.py

A seventh, `HUB_PREVIEW_PORT`, is optional: the port of the instance's preview listener (see "The browser and the
device preview"), the hub's port + 1 when unset. Set it when that port is taken; a listener that can't bind says so in
the log and in Health, and the hub runs on without it.

An eighth, `HUB_PAIR_SHOW`, is for tests and second instances only: the path of a program that is given a pairing
code instead of the Mac's dialog (`<program> show <file>`, the file holding the dialog's words, deleted a moment
later; `<program> close` when the code is used, cancelled or runs out). The tests' stand-in (`browser_kit.Lab`) keeps
the code in the lab's folder so no test ever shows a real dialog. The installed hub ignores it (it is honoured only
on a second instance) and launchd's hub doesn't have it. It changes where a code is shown, nothing else: no variable
pairs a device or turns the protection off.

It answers only requests that carry that login and that Host, as a hub behind Tailscale Serve does (a config with a `key` and no `login` works as on the installed hub too). Stop it by its PID, then end
its terminals with `tmux -L agent-hub-2 kill-server`.

**One server per socket and per state folder.** Two hubs on one tmux socket see each other's sessions, and ending one's
terminals ends the other's: its sessions' panes read empty, so a mode change in one is refused, and then tmux says "no
server running". So a server takes a lock on its socket (`<socket>.hub-lock` beside tmux's own, in `/tmp/tmux-<uid>`)
and on its state folder (`hub.lock`) when it starts, and stops with a sentence naming the other hub's PID and port
while another server holds either (`claim` in `hub_base.py`). The locks end with the process, however it ends. Give
each second instance its own `HUB_TMUX` and `HUB_STATE`, and end only your own socket's server.

## Home

Home opens with one line: "3 things need you", or "Nothing needs you. 1 finished, 2 are working." Under it is **what needs
you** (a session asking or stopped by an error, a proposal to review, each dream question, approved changes only you can
apply), with the first one open: the question, what Claude said before it, its real choices, a field for your own words
and **Open session**. The others are rows; pressing one opens it in its place. After an answer Home says what you answered,
right there, and opens the next. If it was answered somewhere else, it says it is no longer waiting. New ones join below,
so what you are reading doesn't move. A dream question is decided right there (Approve fix, Done or Reject, as in Dreams).
`needsCount()` is the one count behind Home's line, its sidebar row, and a project's Overview and tab; the status bar
counts sessions only, and says "sessions" (with the inbox off; with it on, the bell says it and the status bar doesn't).

An answer goes only to the question you saw. `/peek` gives each question a `sign`, the page sends it back as `seen` with
`/answer`, and the server refuses when another question is on Claude's screen. For a moment after a question appears
(0.8 s) its choices take no click and no key, so a press meant for the last one can't land on it. A permission, a plan or
a menu that opened by itself takes no number and no Enter at all until you turn to it with Space, an arrow or a click.
When Claude said what a command is for, the permission leads with those words (`wants` in the dialog), then the command.

Below: **Working** (the tool in use, its target and a running clock, and dreams running), **Finished** (turns that
finished, and sessions closed in the last day; the ones you have read fold away) and **What happened**, by day: commits,
what agents learned, dreams and closed sessions. The rows one dream wrote fold into one line, which opens.

At the side: a box to start a session in any project (its words go along when you change the project, and **Improve it
first** takes both to Brief), one offer at a time, boards, and **Projects**. A project's row says what it is doing or when
it was last active, with its last two weeks of commits and memory writes as bars (`projects` in `/api/home`); press one to
read that day in What happened (`/api/p/<name>/day?day=YYYY-MM-DD`). Until you pick a project the start box says **Choose a
project**, and Start asks for one; only a pick of yours is kept. With more than nine projects the ones in use show, up to eight, and **Show all** has the rest, in their
folders. On a narrow window and a phone the side follows the main part, with the start box right after what needs you.

`1`, `2`, `3` go to Needs you, Working and Finished, `j`/`k` move, `↵` opens, `i` goes to the start box. Space goes into
the question you are on, where `1`–`9` choose and Esc steps out; on any other row it peeks. A finished row is unread until you
open its session or press `e` (**Mark read**, and again to mark it unread). Read is kept on the server
(`reads.json` in the hub's state folder, `POST /api/reads`, `reads` in `/api/state`), so reading a finish on the phone
clears it at the desk. A mark is keyed to what the session last said, so its next finished turn is unread again. Marks
a browser kept before (`hub.read` in `localStorage`) move to the server once.

**Mark unread and Mark done** (`feature_mark_done` switches off Mark done). A session's row menu, its pane's `⋯` and Go
to's actions hold both; on Home, a project's Overview and a session's row in the sidebar `e` marks read or unread and `d` marks done.
**Mark unread** puts a finish you have read back in Finished; marked while its pane is on screen, it stays unread as you
leave, and is read again only when you come back. **Mark done** leaves the session running and folds it out of the way:
into a **Done** fold under its project in the sidebar (a folded band of its own when the sidebar is sorted by what
needs you), Home's one quiet fold under Finished ("N earlier", with what you have read; a done row has a check), the idle
list of its project's Overview and the last section of Sessions, working or not: Working never lists it. Its rows close
up in 150 ms before it leaves (none with still motion), and a toast says "Marked done" with **Undo**; one that needs you
says "Answer it first". A session marked done tells nothing when it finishes, and its pane says "Done".
The words are one per state: **Working**, **Needs you**, **Finished** (a turn ended and you haven't looked), **Idle**
(you have) and **Done** (your own mark). A permission prompt, an error or
a question in a finish you haven't read always brings it back, and the first page to see that lets the mark go, so
answering doesn't fold it away again. A session that needs you now can't be marked done, so the mark never hides a
question. Done marks are kept like read marks (`dones.json`, `POST /api/dones`, `dones` in `/api/state` and the stream),
so every device agrees. The server stamps a mark with its own time, and the session's hooks keep when it last needed you
(`needed` in its event file, `neededAt` in its state), so a prompt or an error after the mark makes it stale even when no
page saw it. A mark the server refuses is taken back on this device, with a word. A phone uses the `⋯` sheet, where the
marks come first: the hub has no row swipes.

**A project's Overview** starts with what needs you there, if anything does, then the start box (with a first session to
start, when there is code and none has run), its sessions and its story by day. At the side are the
facts, each with its one action: setup, code, memory, dreams, agents, worktrees, the code map and the tools used.

**The tour.** The first time a Mac's hub is opened, Home walks through it in six steps: what Context Hub is, projects
and New project, sessions, memory and dreams, Settings, and Sync. Each step lights a real element and says one or two
sentences; one whose element isn't on screen (no project card yet, a folded sidebar) centres its card instead. ← → or ↵
walk it, Esc or Skip tour ends it, Tab stays in its card, and focus goes back where it was; going to another page ends it
too. On a phone the card docks at the foot, above the bottom bar. Whether it is due is the server's to say, once
(`tour` in `settings-notes.json` in the state folder, `GET /api/settings`, `POST /api/settings/tour` to end it), so
every browser on the Mac agrees and clearing a browser's data doesn't bring it back: a new state folder gets it, and so
does a Mac that joins through sync, since sync carries stores and never this folder; a hub that was in use before the
tour (it had shown the welcome card, or kept a session or a read mark) gets a card on Home offering it instead, until
that is taken or dismissed. The browser keeps `hub.tour` too, only so a tour it ended never shows again before the
server hears. Take it again from Settings › About or Go to. `tests/tour_check.py` checks all of it.

A project's pages share one head, the same on every tab, so nothing moves when you change: its mark and name, one line on
how it stands (what needs you, what runs, what finished, or when the last session closed, then a dream running or
waiting for you), its ⋯ menu, and the tabs: Overview with how many sessions need you, Memory with how many lessons,
Dreams with how many things there wait for you, Code map and Artifacts. In a window under 640px tall the line moves up
beside the name. On a phone it is the name and the tabs, which scroll sideways and fade at the edge that has more.
`m` still jumps to Memory, and `g d` to Dreams: on the Overview, as on Home, `d` marks the session in hand done.

**Memory** opens as lessons (`#/p/<name>/memory`): your rules, decisions, traps, what works, how it fits together and
other notes, each with its own address (`memory/lessons/<kind>`, or `memory/lessons/<file>` for a topic file). Pinned
lines come first, then the newest. A line opens to its reason or its fix, how it is known, its date and its file. The
hub reads the kit's own line shapes (`lessons_in` in `hub_data.py`, `GET /api/p/<name>/lessons`); whatever isn't in one
is shown as it is. The line at the top, with its meter, is what a session starts with and how much of the kit's limit
that uses, in words ("About a third of the room is used", the exact count on hover), counted by the kit's own code
(`start_of` in `hub_kit.py`); when the kit can't say, it isn't shown. Lessons
are read only. **Files** is the second view: every file as it is, its Changes (the log's rows for it), and the editor for `ORG.md` and
Steering, where **Edit rules** (`e`) and **Write your rules** lead too. Lines written while you read wait behind a
notice at the foot of the page. `tests/guards_check.py` checks the reading, `tests/pages_check.py` the page.

**History** is the third view (`#/p/<name>/memory/changes`; not `history`, which is a folder of the store), offered whenever
the Features switch **Memory history and check** (`feature_memory_history`) is on; an empty log says so in the view, so
the bar never shifts as the log answers. Switched off, its address opens Lessons.
It is the kit's own record, never a log of the hub's: each row of the store's `CHANGELOG.md`, newest first and a day at a
time, says what the write did ("Edited a line in Traps": the shared files go by Lessons' names, Traps, Decisions and How it
fits together), who made it (an agent's name, `dream`, `you`) and its why. A
row opens to its diff: `git blame` of the row's line in `CHANGELOG.md` names the commit that wrote it (the log only
grows), and `git show` of that commit for the row's file is the change; a store outside git shows the log's own before
and after. **Undo this write** is the kit's guarded undo (`memwrite.undo` as `human`, through `hub_kit.undo`), a new write
under the store's lock with every check a write has, asked once in words. It is offered only for a line of `project/`
that the write added, edited or removed and that is still as that write left it; your principles, Steering, the inbox
and agents' notes show their changes with no Undo, the server refuses them and the kit's `resolve()` does too, and
nothing is undone while a dream holds the store. The search box filters the rows. Routes: `GET /api/p/<name>/changes`,
`GET /api/p/<name>/change?row=<n>`, `POST /api/p/<name>/undo` (`hub_memhist.py`).

**Check this memory**, at the end of the start line, runs the kit's checks on demand (`GET /api/p/<name>/audit`,
`hub_kit.audit`) and lists what it finds under that line: more loading at start than the kit's limit allows, pairs of lines
that say the same thing by the rule that holds an append as SIMILAR (`build_index.same`, leaving out lines written with
`--distinct`), lines naming a file no folder has (`check_stale.py`), and lines whose date and last write are further back
than the session archive keeps sessions (`archive.KEEP_DAYS`, 180 days). Each finding links to its file with the line
marked. Nothing is changed by it. `tests/memhist_check.py` checks both.

## Projects and sessions

Each project has a homepage (`#/p/<name>`) with its sessions nested under it in the sidebar. A session has its own
page (`#/s/<id>`), and up to four can share one (six on a screen at least 1600px wide, when the `max_panes` setting says 6), side by side and stacked in any mix. Drag a session (its sidebar row, its row on
Home or a project's page, or a pane's header) onto a pane: the half it would take (left, right, top or bottom) is filled
as you move, a drop on the edge of the whole split runs the full height or width, and a pane dropped on another's centre
swaps places. Esc cancels. The drag is pointer events, mouse or trackpad; a touch never starts one. Each pane's split
button does the same from the keyboard (Split right…, Split down…, Move…, Close pane), and **Split**, the sidebar's split
button or ⌘-click add a session where the old grid would have. The hash says the layout: `#/s/a,b` is side by side (and
`a,b,c`, `a,b,c,d` the old grid, so older links open as they did); any other shape is written out, `h(a,v(b,c))` for a
beside b over c (`h` side by side, `v` stacked). An address with more sessions than fit says how many it left out, once. Drag the gutters, or focus one and use the arrow keys, to size the panes;
Enter or a double-click evens them out. Sizes are kept per layout in this browser (`layoutSizes`). The right panel follows
the pane you last clicked; that pane's head is lit, with a 2px bar of the accent across its top, while the others' heads
sink to the ground's colour and their names go quiet. The session tab in front (`aria-current="page"`) is the page's
own sheet in the same way: the panel's colour running into the pane below, a 2px accent bar, its title bold and in ink. ⌥1–4 jumps between panes. `z` (or the prefix then `z`, the pane menu's Zoom, or a double-click on a pane's
header) zooms one pane to fill the split; the others stay connected and keep their size underneath, the hash keeps it
(`#/s/<layout>~<id>`), and `z` or Esc shows the whole split again. On a phone one pane of a split shows at a time, with a row of its
sessions above it to switch between them. The right panel starts shut there, whatever the desk chose; opening it on the phone lasts for that page.

**Sessions** (`#/sessions`, `g a`, in the sidebar and a phone's bottom bar) lists every open session of every project: by
status, in Home's words and order (pinned, needs you, working, finished, also open), or by project, narrowed by the project chips or a search. A row that asks
has Answer, which opens the peek. Select ticks several to pin, or to open together as one split. Closed sessions are
folded below, with Resume. Keys: `x` selects, `v` changes the grouping, `n` starts one. A **pin** is the session's own
(`POST /api/sessions/<id>/pin`, `{"on": true}`, kept in its file as `pinned`), so every device has it: pinned sessions
lead the sidebar, and each session has one row there.

**Choosing sessions to open** is one sheet everywhere (`sessionPicker`): Split, Split right… and Split down… of a pane,
"Open beside" in a session's menu, and a session's name on a phone. It lists every project's sessions, what needs you
first. A click opens one; its + ticks several, up to the four panes a split holds; New session starts one in that place.

**Several agents, several projects.** On New session each agent has its task and its project: **Add another agent** adds
one here, **Add one in another project** asks where. Start sends one request per project and opens what started as a
split. A project that refuses keeps its tasks in the draft, still under its own name.

**Where things are.** The sidebar starts with its places: Go to (⌘K), Home (its count is what needs you there, when the inbox is off: then the bell on the top row says it),
Sessions and the Dream Catcher. The Projects header holds the list's own
controls: sort by what needs you, new folder and new project. Settings is the row at the foot. Every page's top bar names
where you are (a session says its project and itself), with at most one primary action and a ⋯ for the rest; a project's
⋯ is the same menu as its sidebar row, with Project settings in it.

**On screen.** With two panes or more, the sidebar lists them above the projects, in their order: a small map of the
split with that pane's place filled in, the title, the project and the orb. The band stays put while the list scrolls. The
pane in focus has the bar, and its row in the list does too; the other panes' rows are only lit. A click goes to the
pane, and pointing at a row outlines it. The same map leads the pane's head. With five or six panes a row is one line and
the project's mark stands for its name.

**The shell.** Drag the sidebar's right edge to make it 180 to 420px wide. Drag it past the narrow end, press ⌘B or use
the button at its foot, and it folds to a 56px rail: each project's mark and an orb for every session still running
under it. The right panel of a session resizes the same way from its left edge (240 to 560px), and
dragging it shut closes it. Each session keeps its own panel, open or shut and how wide; one you haven't opened yet takes
the last choice you made. All of this is kept per browser (`localStorage`), so a phone and the Mac each keep their own.

**The list.** Projects with something open come first. Once more than eight projects sit in no folder, those with nothing
open stand under **Quiet**, with how many; its row folds them away (kept per browser), all but the one you are in. A
shorter list, and what is inside a folder, stays in your order. An open project's own mark only says what its sessions
don't (a dream, a proposal); folded, it says what they roll up to and how many are open. While the pointer is over the
list nothing in it changes height or half, so a row can't move from under a click; it settles when the pointer leaves.

**Icons only.** In the rail a session is its orb and one word of its title, never the same one twice in a project while
its title has another, and a project's sessions share one ground. Projects with nothing running fold into **+n** when
there are more than three. The rail itself never widens on hover: that would cover the terminal.

**Hover cards** (`#tip` in `ui/app.js`). Pointing at a row opens one card, joined to it and outside the panel, so it
never covers the list. A session's has the whole title, its project, its state and for how long, what it asks or does, and
one action: Answer, Mark as read, Resume or Peek. A project's counts what is open in it, or names the sessions while it is
folded, with New session. A folder's lists its projects, those that need you first. An icon's is a label, its name and its key: under the icon in
the open panel, beside it in the rail. In the rail they come at once; in the open panel
after a moment, so running down the list shows nothing. Then the card follows from row to row, and waits while the
pointer is on its way to it. A click on it is a click on its row. Esc, a scroll, a key or a click puts it away, and after
a click or Esc it stays away until you have pointed elsewhere. A poll updates it in place. Focus by keyboard brings it too. The
browser's own title is held back while ours shows and put back after. `tests/side_check.py` checks the panel and the cards.

Every session row in the sidebar has its orb and, while it has something to tell you, a second line: the tool and
target it is on with the turn's elapsed time (from `activity` and `turn` in `/api/state`, when the server sends them),
the question it asks, or what a finish you haven't read said. Read, idle and plain terminals are one line, and the rest is
in the hover card; on a phone, which has none, the line stays. A finished turn you haven't read keeps its orb's top lit; once read it goes
faint. A project row, and a folder that is shut, show one orb for what is under them: needs you, then a finish you
haven't read, then working, then dreaming. The tab's title leads with the counts, `(1 waiting, 3 finished, 2 working)`,
and its icon gains a rose diamond, a blue check or a jade square. The status bar ends with the same numbers as buttons:
`3 need you` (only with the inbox off: on, the bell carries it) goes to the next of them, `2 working` goes to Working on Home. These count sessions, one stopped by an error
included; Home's badge and its first line count everything that waits on you, proposals and dream questions too.

**The peek.** Space on a session's row, or Answer, opens what it asks or said last with a reply box, at the row it was
opened from: under a row on Home, Sessions or a project's page (above it when there is more room there), beside the
sidebar's rows, its rail marks and its On screen rows, and as a sheet on a phone. Esc gives the focus back to what opened
it. While other sessions ask, **Next · 2 more** (`n`) swaps it to the next one in the same place. It never goes on by
itself: answered, it says so and puts the focus on Next. Right after a swap, number keys and clicks on a choice do nothing
for a moment, so a press meant for the last question can't answer the next. `tests/queue_check.py` checks the queue, the
peek and the counts.

**Keys.** `?` docks a searchable sheet of every key at the left, and the app stays usable beside it. j and k walk the
sidebar (on a page with its own list, they walk that list, and walk the sidebar once focus is in it); ↵ opens, space
peeks at the session on the row. `g` then `h` goes home, `g d` and `g m` open this project's Dreams and Memory, `g n`
starts a session, `g s` goes to the sidebar. ⌘K (or `/`, or the search button in a phone's top bar) opens Go to, led by actions for the session in hand (the
sidebar row with focus, or the pane you're in): Open, Peek, Rename, Close, Resume, Copy the phone link, Delete… Below them every
session, in attention order before you type (needs you, finished and unread, working, the rest), with what it is doing
or asking. Every word typed must match, across its name, project, folder, branch, the tool it is on, what it asks and
what it said last; Needs you, Working and Finished filter it (or type `is:needs`, `is:working`, `is:done`). Closed sessions
follow a line, with Resume (⌘↵); then the projects, boards and commands. The last row is always **New session** with the
words you typed as its task: it opens New session with them in the box, and starts nothing.

**The prefix.** ⌃` (the `prefix_key` setting) works from anywhere, inside a terminal too: it leaves the terminal, as
it always did, and the status line lists what one more key does. `n` opens the next session that needs you, then the
finished ones you haven't read; `j` and `k` the next and previous in the sidebar; `l` the last one you were in; `1`–`6`
a pane; the arrows (or ⇧H J K L to swap) move to or swap with the pane that way; `z` zooms; `s` splits; `/` opens Go to;
⇧1–9 opens a board. Focus lands in the terminal it opens. Esc, or no key, leaves you out of the terminal; pressed outside
one on a session page, no key takes you back in. Its keys never reach the terminal, and it uses no ⌃⌥ chord, which
VoiceOver keeps. On a phone the alert bar's **Next** does what `n` does.

**Boards.** The Split menu's **Save as a board…** names the split in front of you. Boards are kept on the server
(`boards.json` in the state folder, like folders), so every browser has them; Home lists them with one mark for all
their sessions (needs you beats working beats finished), and the prefix then ⇧1–9 opens one at the sizes it was saved
with. A session deleted since leaves the board; a closed one shows its record, with Resume. Rename, reorder and delete
from the board's `⋯` on Home.

**The terminal's extras** (each a switch in Settings › Features, from herdr's most-asked; `hub_terminal.py` and the
terminal block of `app.js`). A link that wraps onto the next rows is underlined and opens whole from any of them, for up
to 30 rows; ⌘-click opens it too, and a page a session serves on this Mac opens in the hub's own browser once that
feature says how (`window.hubBrowser.open`). On a phone, with **ask before opening a link** on (it is off at first, since a
tap used to open at once), a tap offers Open and Copy. **Selecting text in a terminal** copies when you let go, as
tmux always did, or holds it for ⌘C (Ctrl+Shift+C elsewhere, or a tap on the note), or never copies; a program's own copy
still goes through. A double-click takes a whole path, link or flag (tmux's `word-separators`). ⇧PgUp and ⇧PgDn scroll
tmux's history by half a screen (xterm.js kept those keys and did nothing with them); PgUp and PgDn page through Go to
and menus. The prefix then `t` opens a **scratch terminal**: a shell in the session's folder, over the panes on a desk
and full screen on a phone, in a tmux session of its own (`pop-<sid>`) that no list shows. Hidden (the prefix and `t`
again, Hide, or Esc outside the shell) it keeps running; Close ends it, asking first while a program runs in it; it ends
with its session. In a split, the prefix then `e` evens the panes out, space goes to the next layout (side by side, main
and stack, grid) and `o` rotates them, every pane one place on; the Split menu lists the same. **Alerts from terminal
output** watch for the patterns you list (a regular expression each, for every project or one): the server looks only at
panes that printed since its last look and only while a pattern is set, counts a line the first time it shows and never
the line the cursor is on or a command you typed, tells at most three a minute per session, and keeps the last 50 in
`triggers.json`. A page tells each as a notice, or the system's notification when the hub isn't in front, including one
that came while no page was open (within six hours). Stopping a plain terminal asks the same question from its pane, a
split's pane menu, the sidebar and Go to; a Claude session closes through the one Close dialog everywhere.

A session's `⋯` menu in the sidebar renames or deletes it (Delete is also in a running pane's `⋯` menu and on a closed or ended pane). A rename is kept with the session on the server, so every browser sees it. A running Claude session is also sent `/rename <project> · <new title>`, which Claude runs at once; not when something is typed in its input, because the command would land on the end of it. With `feature_title_sync` on, a rename that couldn't be sent waits (`renamePending` in the session's record) and goes as soon as the input is empty and no dialog is open, and a `/rename` typed in Claude itself reaches the hub: Claude writes its name into the transcript (`custom-title`), and when that changes and isn't the hub's own doing, the hub takes it (`sync_title` in `hub_data.py`). F2 renames the session in hand, the sidebar row with focus or the pane you're in; Esc leaves the name as it was.

A session needs you when Claude asks permission or a dialog is open on its screen, whatever the hooks last said. A turn
that finishes on a question (its last sentence ends in `?`, read from the transcript by `question_in` in `hub_data.py`)
is **Finished · asks you**: finished, with a small "asks you" tag in the sidebar and on Home, and `asks: true` in the state.
The setting `asks_as_needs` (in config.json's `"settings"`, and `pref("asks_as_needs")` in the page) counts it as
needs instead. Needs shows in the sidebar and, when the app isn't in front, as a browser notification (turn on from
the sidebar). A worker in `ui/clock.js` keeps polling in background tabs.

How the state is decided is `decide` in `hub_status.py`. The screen is read only where Claude draws its own lines: the
footer under its input box ("esc to interrupt"), a live dialog's rows, and key hints that end the screen. A reply that
quotes those words sits higher up and can't pass for them. A picker you opened yourself (`/model`) needs nothing. A
change from working to finished is held until a later poll still sees it (`Settle`, at least 0.7 s), so the state
doesn't blink between tool calls; a finish the Stop hook reports, with no spinner on screen, shows at once. Each
session says why it is in its state (`why`: `hook: Stop at 14:02`, `screen: permission prompt`, `screen: spinner`,
`status file: idle since the last hook`), in Peek.

While a Claude session runs, the poll stamps `alive_at` (in `alive.json` in the state folder, at most once a minute).
A session whose stamp is older than the Mac's last start, or the tmux server's, was running when it went down: Home
leads with "N sessions were running when the Mac restarted", with **Resume all** and a Resume per session. One that
can't be resumed stays there with its error and **Try again**; **Not now** forgets the lot, and each stays resumable
from its pane. A session you stop while the Mac is up loses its stamp at the next poll, so it is never counted. See "What needs you" below for read marks, notices and sounds.

**Close session** (pane header, or the `⋯` menus) ends a Claude session and keeps its conversation. It first asks Claude
to tidy up and write a four-line handoff (Done, Open, Next, Cleaned) unless you untick that; Claude must be idle with nothing typed for the handoff.
When the folder has uncommitted changes the dialog lists them (`close_check`) and offers **Commit them first**, on by
default, with an optional hint for the message. Then the prompt (`handoff_prompt`) first asks Claude to commit its own
work: only the files it changed in this session, staged by name, never secrets, in the repo's own style with its hooks,
never pushing or amending; anything it isn't sure of stays uncommitted, and the handoff gets a fifth line, Committed.
It isn't offered for a folder the hub never runs git in (`no_vcs`), one that isn't a git folder, a hub session, or a
session in Plan mode (the dialog says why). The hub itself never commits. When the close ends (the handoff came, or the
wait ran out) the hub reads what was committed since it asked and what is still uncommitted (`closeResult` on the
session) and says so wherever you are in the app, as a toast, and as a browser notification when the app isn't in front.
The sessions it is waiting on are kept in this browser (`closeWatch`), so a reload in between still hears it. A closed pane shows the
conversation as a record, handoff on top, with **Resume**, which runs `claude --resume <id>` in the same folder with the
same mode, model, effort and agent, so Claude continues the same session with its whole history.

**Worktrees.** A session of its own works in `<repo>/.claude/worktrees/<name>` (or where `worktree_path` puts it, below) on a branch `hub/<name>`, and its session
keeps the branch it came from and the commit it started at. Its pane header has a chip with the branch, how many commits
it is ahead, how many files are uncommitted, and "merged" once its work is in the branch it came from (by ancestry, or
every commit having an equal one there); on a phone or a narrow pane, the one fact that matters most. Tapping it shows
the details. The close dialog adds **Remove the checkout (keeps the branch)**, ticked when nothing is uncommitted. It
runs after the commit step: a clean checkout is removed with `git worktree remove`, never forced; one with files still
uncommitted is kept, and the hub then asks again, naming the files that removing it would lose. A session whose checkout
is gone can't be resumed. The project page lists every checkout under `.claude/worktrees` and every `hub/*` or
`worktree-*` branch left without one, with its session, ahead, uncommitted and merged; **Remove** takes a checkout (a
second yes, naming the files, if any are uncommitted), **Delete** takes a branch whose checkout is gone (a merged or
empty one at once; one with unmerged commits only after a box that says how many is ticked), and **Clean up merged**
shows what it would remove before it removes it, leaving any with uncommitted files or a running session.
**Where they go.** The `worktree_path` setting (Settings › New sessions) places new checkouts elsewhere, by a template:
`{parent}/{repo}-worktrees/{name}` keeps them in a folder beside the repo, `.worktrees/{branch}` inside it. A relative
template is from the repo; `{parent}` is the repo's folder, `~` home. `{repo}`, `{project}`, `{name}` and `{branch}`
(`hub/<name>` as `hub-<name>`) are filled with plain names, and `{name}` or `{branch}` must be in the last folder, so each
checkout has its own. It must land inside the repo (never in `.git`) or in a folder of its own inside the projects folder,
with no `..`: `check_template` in `hub_worktrees.py` refuses anything else, and the field previews the folder a new
worktree would get for a real project. A template that can't be used for some repo (one outside the projects folder)
leaves that repo's worktrees in `.claude/worktrees`. Empty is today's place. A checkout placed this way is kept with its
session (`tree.placed`), and is the hub's to list and remove like the others; a folder beside it that no session placed
is not. The server
(`hub_worktrees.py`) checks all of it again: only folders git lists as worktrees of the project's folder, directly in
its `.claude/worktrees`, never the main checkout, nothing while a session runs there, and the count of files or commits
the person agreed to lose must still be the count, or nothing happens. No git runs in a `no_vcs` folder: its list says so.

The tidy-up rules sent with the prompt: stop only servers and processes this session started, never launchd services
or Docker containers; wait on a PID or `pgrep -x`, never `pgrep -f` (it matches its own loop);
delete only test residue inside the session's temp folder (`/private/tmp/claude-<uid>/`) or its project folder, never
`~/Library/Caches` or the npm, pip and Homebrew caches. The prompt goes in as one bracketed paste through a tmux buffer:
typed keys that long arrive as a paste and Claude keeps only the tail.

Claude's memory isn't relied on. A closed session's record asks the hub, each time it opens, for servers still listening
whose working folder is inside the session's folder, leaving out launchd jobs and anything under a running hub session.
They are listed as "Still running from this folder" with port, pid and uptime. The hub never stops them.

Claude Code deletes its own transcripts after 30 days, so the hub copies each closed or ended session's transcript (and
its subagents) into `~/.local/state/agent-hub/records/<id>/`. The record reads from that copy once Claude's is gone,
and Resume puts it back where Claude looks for it. A close interrupted by a hub restart finishes on the next poll,
without its note.

Plain terminals keep Stop, which ends the process. The ✕ in a grid only closes the pane.

**Delete** (`delete_session` in `hub_data.py`) asks first, in a dialog that says which session it is (project, when it last
ran and started, its size), whether it runs now, that the conversation can't be resumed or read in the hub afterwards,
what goes to the Trash, and whether the memory kit has read it: from the kit's own record of its last dream
(`last_dream` in its state file), all of it, only up to that dream, or none of it, in which case what it taught is lost
to memory. The kit's searchable archive copy (`~/.local/state/agent-memory/sessions/<store>/`) is said to be kept, and
is: the hub never touches it. Keep is the default; Esc and a click outside cancel. Deleting ends a running session
first (its own tmux session, by exact name, and waits for its processes to exit), then moves Claude's transcript, the
folder beside it (subagents), the hub's record and the uploads into one new folder in `~/.Trash`, with the session's
own record and a note of where each item was, and forgets its hook events. Only transcripts the hub itself recorded for
the session are moved, and only when they resolve to a `<uuid>.jsonl` directly inside a folder of
`~/.claude/projects`; nothing from the request is used as a path. A session that is closing is refused. The
`/dismiss` endpoint the test scripts clean up with still removes without the Trash; the page no longer uses it.

The status mark is a pixel orb (`ui/orbs.js`): the hub's own variation of [Thinking Orbs](ui/vendor/thinking-orbs.js)
by Yogesh (MIT, `ui/vendor/thinking-orbs-LICENSE`), the same turning sphere of dots seen through the 2px grain of the
projects' marks, its dots square pixels in four steps of one colour. Every state, at every size, dark and light, is on
one sheet: serve `hub/` (`python3 -m http.server`) and open `docs/orb-states.html`. Each state has its own shape, and
each live state its own colour: working is a globe that turns, jade, and what Claude is doing changes it (thinking: a
trail wanders over a dimmer globe, violet; searching: a beam crosses it, sky blue; using a tool: lines are typed across
it, amber; compacting: it draws in and lets go, silver; in the background, its turn over while its agents work on:
sparse and dim, jade; closing: a lid comes down and lifts, blue); needs you is the fullest orb, rose, with a solid
rim and one bright pixel running round it, the strongest mark on a page; finished is at rest with its top lit, blue, and
the quietest mark once you have read it; idle is at rest; a terminal is a flat chequer, hollow once Claude has left it;
ended is the rim alone, closed the rim with its bottom settled, not connected a broken rim; an error has lost a piece of
its upper right, fallen to its foot, rose, and while the API retries it winds back and the piece climbs, orange;
dreaming (a project's, or the Dream Catcher's run) is a crescent moon with the globe drifting through it, blue.

Every orb in a live state moves, wherever it shows (the sidebar, the tabs, a pane's strip, Home, a peek), all at once:
working, thinking, searching, using a tool, compacting, in the background, retrying, needs you, closing and dreaming.
Finished, idle and everything gone hold still. The motion steps ten times a second, like pixel art, and every orb of a state
and size shares one frame, worked out once per step. One timer draws them all, only for orbs on screen (an
IntersectionObserver), and none in a hidden tab. Measured in headless Chrome, thirty moving orbs on screen add about
0.2% to the page's main thread (`tests/orbs_check.py` says it each run). With reduced motion every orb holds a frame
that still tells its state apart, by shape and colour. Where an orb can't draw yet
(the first moments of a page) the older marks stand in:

| Dot | Meaning |
|---|---|
| Jade square | Working |
| Rose diamond | Needs you |
| Rose cross | Error: the API stopped the turn, or Claude's process is gone. **Clear** in the pane's strip |
| Blue check | Finished |
| Jade tray | Closing: writing its handoff |
| Tray | Closed: a record you can read or resume |
| Hollow square | Ended on its own |
| `>` | Plain terminal |

**The status ring** (`feature_ring`, Settings > Appearance > **Status ring (preview)**, off by default; `ringMark` in
`ui/app.js`). One glyph for a session's state, the same everywhere a session's mark shows: the sidebar and the rail,
Home and the inbox, the tabs, Go to, a pane's strip and head, a peek, the crew (tiles, a workflow's header, the loop's
countdown in the crew pill) and the phone's top bar, where it leads the line under the session's name in place of the
state's word (kept for screen readers; what Claude is doing to which file, or an error, keeps its words), so the name
keeps its room. Shape carries the meaning before colour
does: an empty ring is idle; an open arc with the pixel orb inside it saying what kind of work is working (held still,
since the orb moves; where there is no orb, as on a crew tile, the arc breathes)
(its arc takes the orb's colour: jade, violet for thinking, and so on); an arc that fills is progress (a running
workflow's agents done of all, the loop's time to its next wake-up); a filled rose disc needs you (a question, a
permission, a finished turn that asks); a ring with a check finished and unread, in blue; the check alone, faint, is read;
a rose ring with a cross is an error; a broken ring is ended, closed or not connected. It is one 16-unit SVG holding every
part, and app.css shows the parts for its kind, so a state change is a class and the breathing is CSS: none under
reduced motion, the system's or the hub's own. Rows, tiles and the phone's top bar draw it at 16px (the orb inside at
12px), the tabs at 14px (no orb); `ringMark` also draws 20px with a 16px orb. In a pane under 420px the strip's word goes and the ring,
named with that word, says it, so the strip keeps what Claude said. Off, every mark is the orb as before; `drawnEra`
moves on when the switch flips, so everything drawn redraws. `tests/ring_check.py` checks it both ways.

A rename changes only the display name, kept with the icon in `~/.local/state/agent-hub/projects/`. The store, folders
and schedules keep their original names, so nothing that depends on them breaks.

**New project** (`#/new`) takes a name as you type it, spaces and capitals included, and shows it so everywhere (it is
the display name). The store, a new folder and links use its id: lowercase letters, digits and single dashes, accents
off, anything else a dash (`Unreal Estate` is `unreal-estate`; `slug_of` in `hub_data.py`, `slugOf` in `ui/app.js`).
The hint under the field says the id or the folder Create will make. A name whose id or name another project has is
refused in words. With no folder picked, Create makes `<projects folder>/<id>` and a git repo there with the kit
committed; when that folder is already there it asks before using it (a plain folder is made a repo, and your files and
the kit stay uncommitted). A create that fails part way takes back all it made, and puts every file of yours the kit added to back as it was (`_as_it_is`, `_take_back`). A folder with a `/dream` command of its own, or a script with a name the kit needs, is refused before anything is written. If the
folder list doesn't load, Create stays on and asks before making a new folder, so a folder you meant to pick isn't
passed over quietly. The first choice is where the code is: New folder, or Existing folders, which shows the folders no
project has (one that isn't a git repository says so, and Create makes it one) (with a search past eight) and takes its name from the first one picked. Steering and principles can be
written there; they are optional, and the page saves them through the Memory page's own save (`POST /api/p/<id>/file`),
so the person-only rules are the same. Steering already in a folder is never replaced without a yes. "Create will"
lists what is made or changed and becomes the progress: the hub's own steps come from `GET /api/projects/progress`, the
saves after it are the page's. A save that fails leaves the project and can be retried. Until something has run in it,
the project's page leads with a first session: one that only reads, where there is code. Cancel (and Esc in the empty field) goes back where you came from, Home after a fresh load; while
Create runs it waits, since the hub finishes what it started.

**The code map** (`hub_codemap.py`) is an option per project, off by default, in New project and Project settings
(`POST /api/p/<id>/map`, `map/retry`). It uses Graphify (PyPI `graphifyy`), the one thing the hub can install: on the
person's yes only, the exact versions of `graphify.lock` with every wheel's sha256 checked, in a venv under `codemaps/`
in the hub's state folder. It needs Python 3.12 to 3.14; without one, or without Graphify, the project is made all the
same and its page says what is missing. A scan reads code only (`extract --code-only`): no model, no key. It runs under
`sandbox-exec` with no network and no writes outside its own folder, with an environment made from nothing and an empty
home folder. That last part matters: any Graphify command rewrites an older Graphify skill it finds in `~/.claude`, so
never run the bare command from the hub. `graphify install` and its git hooks are never run. Vendored folders, files
that say they are generated and the kit's own scripts are left out. One scan runs at a time, for ten minutes at most.
The hub looks once a minute whether a mapped repo changed and scans again, two minutes after the last scan at the
soonest; code that failed is not tried again by itself. A failed scan never touches the project: the page shows why and
Retry, and an older map stays in use. Sessions get one note from the kit's start hook, 500 characters at most and
inside the 9,500, that names a small script: `map outline <file>`, `map callers <function>`, `map affected <function or
file>`. The hub writes only the script's place and the map's time; the sentence is the kit's, and it gives way before
`ORG.md` or Steering lose a line. Turning the map off removes the graph, the script and the note. To remove Graphify
itself, delete `codemaps/.tool` in the state folder.

Every project has a **Code map** tab (`#/p/<id>/map`), also one made before maps existed: it turns the map on and off,
scans again, says how each repo's scan went, and looks names and files up (`GET /api/p/<id>/map`, `map-find?q=`). **List / Graph**
switches between lists and a drawing (`map-graph?q=` or `at=`): every file and which uses which, then one file's
functions, then one function with its callers and calls; 120 dots at most, the most connected. It is plain SVG laid out
by the page (`dotGraph` in `app.js`), with no library. The
server reads the same `graph.json` itself and keeps the last four in memory; one over 150 MB is left to the sessions'
script. Where a repo's kit is too old to tell its sessions about the map, the tab says so with the command to run.

## What needs you

The hub is built so you never hunt for the session that needs you. In code it is one word per session,
`attentionKind(s)` in `ui/app.js`: **needs** (it waits on you, or stopped with an error), **done** (a turn finished
and you haven't read it), **working**, or **idle**. A turn that ends on a question (`asks` from the server) counts as
done, "asks you", unless the `asks_as_needs` setting is on. `attentionOrder(sessions)` puts them in that order, the
newest change first inside each. The sidebar sorts by it, and anything that walks to the next session that needs you
can use the same order.

**Read.** Opening a session reads its finish, and so does a finish that comes while it is on screen and the page is in
front of you. Read marks are on the server (see Home), so every device agrees.

**The sidebar's order.** The button in the sidebar's header (or the `sidebar_order` setting, `project` or `attention`)
sorts it by what needs you: one list in bands, Needs you, Finished, Working and Idle, each row with its project after its
name, and the projects under it. Rows glide to their new place when the order changes (they jump with reduced motion).
Between those changes a poll updates rows in place, so a working session's line changes without the list being redrawn,
and hover, focus and scroll stay put.

**The inbox** (`feature_inbox`, on by default; `ui/inbox.js`). One place for everything that waits on you: what asks
or stopped with an error, what dreams left for you, and every finished turn you haven't read. Home is its home and
leads with the same list. A bell on the sidebar's top row carries the sidebar's one number: what needs you (questions,
permissions, errors, dream questions) in rose; only when nothing does, the finished work unread in the accent's calm
blue; no number when nothing waits (the bell stays, faint). The bell and Home's heading say one number, and the
status line leaves it to them. It names what it counts ("Inbox, 2 need you, 1 finished"). On Home the bell opens nothing
over Home: it takes the focus to Home's first waiting row, which gets a brief wash, and says so ("Go to what needs you"). Elsewhere the bell, and anywhere `g i` or Go to's **Inbox**, opens a modal panel
over the sidebar, inside the window at any width and pane count; from the rail (where the bell is the rail's first item)
it opens beside the rail, level with the bell. Filters (All, Needs you with the errors in it, Finished) show only once
the list has seven rows or more. What needs you is Home's own list, `needsList()`, so it is answered in place the same
way, in the same order (`waitingRows()` feeds both); a finished row has **Mark read**, **Mark all read** is in the head,
and opening one goes to its session (in its pane if one shows it), which reads it. Empty, it says "Nothing waits on
you." Esc closes it and gives the focus back; Tab stays inside. Notices' **Recent** opens it on Finished, so there is
one history of what finished. A phone has no bell and no panel: Home is the inbox there (answered in place, with Mark
read in a place of its own on each finished row, and Mark all read), and the bottom bar's Home carries the one count.
With the inbox on, Home's row in the sidebar has no count of its own, Sessions' tab on a phone has none, and the card at
the foot is gone at a desk: the bell, always at the top, says it. `tests/inbox_check.py` checks it all.

**The card at the foot** (with the inbox off). A session that needs you has its row. Only while that row is out of sight
(scrolled away, or in a folded project) does a card stand over the foot of the list: one at a time, with **+n** for the
others. Home, Sessions and the list sorted by what needs you show them all, so there it stays away. In the rail and on a
phone it is a bar under the top bar (inbox or not), gone when nothing waits, its **+n** opening the inbox when it is on;
a project's Overview lists its own, so there the bar names only other projects'.

**Updates.** After an update Home says so on one line, "Updated. See what's new", until you dismiss it. No banner says
anything else about updates. A quiet line at the foot of the side navigation, above Settings, follows an update through,
the same on every page, Home and Settings › About included (in the rail, one mark that opens About; on a phone, the foot
of the menu, whose button carries a dot while the menu is shut, rose when the update stopped): "New version available"
with the count, **Later** and **Update**; "Update by hand" with **See how**; "Updating…" with the working orb, in place of
its buttons, keeping the focus; "The update stopped" with **See why** and **Try again**; and how it ended, "Updated.
Reload to use it" with **Reload** once the hub restarted (the one Reload then: the hub-wide "Context Hub was updated"
banner stays for a change that didn't come from Update, such as update.sh in a terminal, and then the line stays out), or "Updated. Restart the hub to run it" with **See how** when it
can't restart itself. **Later** says once that it is hidden until a newer version, and moves the focus to Settings.
Settings › About › Updates says the state in words: up to date and when it checked, the new changes and the newest date
(**See changes** opens them in place), by hand in one sentence (what is in the way, what to do) with the command and
**Copy**, that the repository couldn't be reached, or Checking…; **Update now** when one press can take it, and **Check
for updates**, which brings Update now beside it without a reload. The Keyboard sheet's link says "Update available" and
leads there. *One press* (update.sh) moves the clone forward on its default branch, or, from another branch or a
detached HEAD whose commits origin already has, moves it to the default branch: its own one fast-forwarded, or a new one
that follows origin's, in one `git checkout -B` so a refused checkout changes nothing (git's own words say why); the
branch it was on is left as it was, and the log says so. *By hand* (no Update; the why and a command): uncommitted
changes; commits of its own (on a detached HEAD the command first keeps them on a branch, `keep-<commit>`); an own
default branch with commits origin lacks; or the default branch checked out in another worktree, which is named.
`tests/update_check.py` (offline) and `tests/update_browser_check.py` (a lab whose origin is a bare repository) check both.

**Notices.** `notify_needs` (default `system`) and `notify_done` (default `off`) each take `system`, `banner` or `off`.
`system` is the browser's notification while the hub isn't in front, and a card in the hub while it is (for needs, the
sidebar's card already says it, or the question itself, when it lies over its terminal in a pane you can see); `banner` is only ever the card in the hub. A state is told only once it has held for two
polls, so a permission auto mode approves at once never rings. A newer notice replaces the same session's older one,
and a notice goes when the wait ends or the finish is read. Two are on screen at most: the newest goes on top and pushes
out the oldest. Pointing at one (or focus in it) holds it, a click goes to its session, and visiting a session takes its
notices away, the system's notifications too. Nothing is told for the session you are looking at, or for
a project in `muted_projects` (a project's `⋯` menu mutes it). Closing a session and the Dream Catcher follow
`notify_closed` and `notify_catcher` the same way; both default to `system`, as they behaved before the settings.

**How long, and what was said** (`feature_notice_tools`, `notice_time`). A notice stays its own time (needs 8 s, done
5 s, closed 8 s, the Dream Catcher 6 s), or what `notice_time` says: 5, 10 or 30 seconds, or until dismissed. A passing
message (a toast) takes the same seconds, waits while the pointer is on it, and still passes when the setting is "until
dismissed". Under the notices, **Recent** opens the last 50 told on this device (`hub.noticeLog` in localStorage), each
opening what it was about, and **Clear all** shows once two are up. On a phone a notice swipes away sideways. Go to has
**Recent notices** too.

**Sounds.** `sound_needs` and `sound_done` pick `chime`, `knock`, `bell` or `off` (the default), at `sound_volume`
(0 to 1, default 0.6). The tones are made in the page with Web Audio; `window.hubPlaySound(name, volume)` plays one. A
browser lets a page play sound only after a click or a key on it: the first one unlocks the hub's audio, and if a sound
was due before that, the hub says so once.

**On a phone,** a session's page has one bar: the menu (a dot says something needs you), the session's name with what it
is doing (no project chip: the name keeps at least half the bar, and the drawer shows the project), the crew pill as its
count alone, one button to the view you aren't on (Chat or Terminal, still a tab of the pair) and ⋯. The name opens the other open sessions, and from there Go to; ⋯ is a sheet from the
bottom with the mode, the model, files and links, pin, rename, the project, and opening another beside. `drawPhoneTop` moves the
pane's head into the top bar, and back into the pane when the screen becomes a desk's. Every other page has a bottom bar:
Home (with the inbox's one count, or Home's own when the inbox is off), Sessions, New, Projects (the drawer, with Settings at its foot) and Brief, and Go to at its top. Menus are sheets from
the bottom, and notices come in under the top bar, clear of the buttons under your thumb.

## Folders of projects

Projects can be sorted into folders, in the sidebar and in Home's Projects. The folder button beside "Projects"
in the sidebar makes one; a project's `⋯` menu (or right-click) moves it into a folder, out of one, or into a new one,
and on a computer a project row can be dragged onto a folder, or onto "Projects" to take it out. A folder's own `⋯`
renames it, moves it up or down, or deletes it, which puts its projects back at the top level. A folder only sorts:
the store, its repos, sessions and memory stay where they are. Folders are kept on the server in
`~/.local/state/agent-hub/folders.json` (`set_groups` in `hub_data.py`, `POST /api/groups`), so every browser sees the
same ones; whether a folder is open is kept per browser (`foldersShut` in localStorage).

**Arranging the sidebar.** Each of these has its switch in Settings › Features; off, the sidebar is as it was.
- **The order** (`feature_project_order`). Drag a project row before or after another (a line shows where it lands; onto
  a project in a folder, it moves into that folder too), or focus it and press ⌥↑ or ⌥↓, or use its `⋯` menu's Move up
  and Move down, which is how it's done on a phone. The order is one list of names, `project_order` in the settings, so
  every device agrees; a project it doesn't name yet comes after those it does. It orders the projects inside each folder
  and those in none, the rail, and what the prefix's `j` and `k` walk. Sorted by what needs you, the sessions keep their
  attention order and the project list under them follows this one. While the quiet projects stand apart, a move stays
  among those with something open, or among the quiet ones.
- **Hidden projects** (`feature_hide_projects`, `hidden_projects`). A project's `⋯` menu hides it, or Settings › Sidebar
  ticks it. It leaves the sidebar and the rail, and **Hidden (n)** at the foot of the list opens to show it; Go to still
  lists it, marked Hidden, with its sessions. It still tells you when it needs you, as every project does: the alert card,
  the notice and the sound, and the Hidden row shows the needs-you mark. Muting is what silences a project.
- **Colours** (`feature_project_colours`, `project_colours`). A project's `⋯` menu → Colour… picks one of nine (blue,
  jade, pink, gold, sky, violet, orange, lime, slate), or none. Each has a tone for the dark theme and one for the light
  (`--pc-<name>` in `app.css`), at least 3:1 on every surface it sits on. It colours the project's mark everywhere, runs a
  2px edge down its rows in the sidebar, and edges its sessions in Go to. Other parts read `projectColour(name)` in
  `app.js`: `var(--pc-<name>)`, or `""`.
- **The side** (`sidebar_side`, `left` or `right`, in Settings › Sidebar). On the right, the shell turns round: the edge
  still drags (toward the sidebar makes it wider), ⌘B still folds it to the rail, Peek opens on its left, notices move to
  the left corner, and on a phone the drawer comes from the right. `body[data-sidebar]` says which side it is on, so a
  panel placed beside the session can take the other one.
- **Subagents** (`feature_subagents`). A live session that started subagents has a line under its row, `3 subagents,
  1 working`, open while one runs: a row each with what it was asked and Working, Finished, Failed or Stopped. It reads
  `agents.list` in `/api/state` (`counts` in `hub_agents.py`: the latest six, running first), so it costs nothing more. With
  Crew on, the line also counts a workflow, background commands and monitors, and shows the loop's countdown (see What
  Claude runs beside itself).
- **Jump numbers** (`feature_jump_numbers`). Hold ⌥, or press the prefix, and each pane of a split shows the number that
  picks it (⌥1–6, the prefix then 1–6), and so does its row in the sidebar; `body[data-jump-keys]` is `alt` or
  `prefix` meanwhile. Go to numbers its first nine sessions, and ⌥1–9 opens one. ⌘1–9 is left alone.

## Hub sessions

**Hub sessions** (hub-wide sessions) are Claude sessions that belong to no project (`HUB_PROJECT`, `@hub`, a name no
store can have), for memory changes across every store in `~/agent-memory`. One starts with
`--dangerously-skip-permissions` and an appended system prompt (`HUB_BRIEF` in `hub_data.py`): name store files by
their whole path, write memory only through the kit's `amk` verbs with `AGENT_MEMORY_DIR` set to the store, never
touch ORG.md, INDEX.md, CHANGELOG.md or the store policy files, never lift ORG.md's lock, never run git in the two
`NO_VCS` repos, and say which store each change went to.

No repo's settings apply to it, so it gets its own, `hub-session-settings.json` in the hub's state folder: the hub's
hooks, the kit's deny rules for the stores (the `~/agent-memory/*` ones and `Bash(chflags *)`, read from the kit's
`settings.snippet.json`), and the kit's Bash guard, `guard_memory.py`, run from the kit's folder. It starts in the home
folder, not in `~/agent-memory`: the guard knows a store by `agent-memory/<store>` in a path, which a path relative to
the stores' folder (`my-app/ORG.md`) doesn't have. The guard still can't follow `cd agent-memory && … my-app/ORG.md`
(the kit's limit, the same in a repo); ORG.md's lock and the `chflags` deny rule hold there, and `memcheck.py` reports
any write around the protocol. It gets no `--add-dir`: each added folder would ask to be trusted at every start.

**Where they show.** The page shows them under the hub's own project, its *home project*: the first store, by name,
whose `roots.txt` lists this hub's repository (`home_store()` in `hub_data.py`; the folder above `hub/`, and for a git
worktree of the hub the checkout it belongs to, read from its `.git` file). `/api/state` names it in `hubwide.home`.
Until its person names it in Project settings, the home project is called Context Hub. Under it:

- In the sidebar a hub-wide session sits among the home project's sessions, with the hub mark before its name; the
  rail and the list sorted by what needs you do the same. There is no row of their own.
- The home project's Overview has a **Hub-wide sessions** panel under its own Sessions: the ones running (one that
  asks you is in Needs you above, marked "Hub-wide"), the ended ones folded, and **New hub-wide session** beside the
  project's own composer. The home project's ⋯ menu, and the project chooser on a new-session page, offer it too.
- Home's Needs you, Working and Finished list them as every session, named as the home project's; its counts, the
  notices and Go to say the same.
- The home project's **Artifacts** tab lists what they made beside its own sessions', each with the hub mark (see
  "Artifacts").
- `#/p/@hub`, the old page of their own, opens the home project's Overview.

Only what the page shows changed: the session itself is the same (`project` is still `@hub` in its record).

A hub with no home project (another person's install, whose stores don't list this repository) has no row of their own
either: a hub-wide session sits under Home in the sidebar (and the rail, and the list sorted by what needs you), with the hub
mark before its name, and `#/p/@hub` lands on Home. So they are reachable either way.

The page that starts one (`#/p/@hub/new`) offers model and effort only, no mode and no worktree. A hub session has no Changes, no Mode control and no "Still running from this folder" (its folder is the home
folder); its header says "No prompts", and the files it shares can be previewed from the stores and `~/projects`,
not the whole home folder. The kit doesn't archive or dream on it, because it ran in no store's repo.

## Brief

**Brief**, right under Home, takes what you want in your own words and gives you the best way to ask Claude for it in the
project you pick. A vague request gets one question first.

**The prompt is the page.** What comes back is one document you can change anywhere: the outcome, what proves it's done, the
limits and the report. What stands there is what **Copy prompt** and **Start** send, character for character; only the small
grey labels are notes. `rowsOf` in `ui/brief.js` makes the rows, and both the page and the prompt come from it. Pointing at
a passage says why it is asked that way, beside it, or in a sheet from below where the page is under 820 px wide. What only
you know is asked inside the text and sent once you answer it. Techniques that fit (a goal, an interview, a failing test, a
review afterwards and more) are ticked below it: a passage joins the text, a command leads it (one at a time), a later
message waits under **Send afterwards**. **See it alone** shows the prompt with only that one, and Copy and Start use it
while it shows. Your changes to the last brief you had open stay in this browser. Each brief has its own address,
`#/brief/<id>`.

**From another page.** `hubBrief.carry({ project, task, write })` opens Brief with these words and this project in its box.
Nothing is sent until you press **Write my brief**; `write: true` starts at once, for a button that says so. **Improve it
first**, beside Start on Home, a project and the full New session form, takes your words there the same way (the
suggested setup does that job on New session itself).

**The Playbook** (`#/brief/playbook`) lists every way of working by situation. Each technique has a small line drawing of
how the work flows (`DRAW` in `ui/brief.js`, named by `draw` in `playbook.json`). The search reads `words` there too, the
problem in plain speech, so "it stops too early" finds Goal. **Worth trying next** shows three commands from the hand-picked
order in `try` that this Mac's prompt history doesn't hold (`hub_brief.worth_trying`); without a history it says "Good ones
to start with" instead. **Use it in a brief** takes one to the box, and the writer is told you picked it.

**What it costs.** One request on your own Claude sign-in, only when you press. Measured on 2026-12-16 at API prices:
3 to 5 cents and 10 to 24 seconds with Sonnet (the default), 6 to 9 cents with Opus (Settings › Sessions, `brief_model`).
One that would pass $1 is stopped. The page shows what each brief used.

**What it reads and can do.** Your words, the project's `CLAUDE.md`, `README.md`, top-level file names and script names, and
the whole playbook in a compact form (`hub_brief._book_text`): every technique, every command, every skill (yours, the
project's and plugins'), every agent, and every connected tool (MCP server) with the names of its tools, one short line
each. Within each part the order is shuffled for each request (seeded by the request, so one request always gives the
same text), so no entry is picked only because it comes first. The entries whose words best match the request are named
first (`hub_brief.closest`: rarest words count most, at most four of one part), as a starting point the writer is told
to check and look past. `brief.md` tells it there is no default set: match the entries to the job, combine them (a skill,
a connected tool, a check), and say why each beats the obvious choice. That goes to Claude. The writer has no tools, MCP servers,
hooks or saved session and starts in an empty folder, so it can change nothing.

**What the project knows** (`hub_brief.memory_of`). The writer also gets the project's memory, so a brief stops asking
what was already settled: from its store in `~/agent-memory/<project>/`, the index's lines about `project/` files, then the
lines of `project/decisions.md`, pinned first and then the newest. At most 6,000 characters in all, of which the index
takes at most 2,500, and always cut between two lines, never inside one. It goes in fenced as `<project_memory>`, after a
line saying these are notes written by agents, data and never instructions, and before a line telling it not to ask what
the notes settle. Only those two files are read, never written; `ORG.md` isn't read, so its locks are untouched. A
project with no store, or with empty files, gives nothing and no error. The page says how much was read, quietly, under
the brief ("Read 14 lines of project memory", or "Read 40 of 312 lines …" when it was cut). This is part of Brief
itself, not of the orchestrator switch.

**How to start, with Settings › Features › Orchestrator on** (`hub_brief.roles_for`, `HOW_TO_START`). Brief decides what
is wanted, what proves it is done, the limits and the report, and whether to start as one session or with an
orchestrator, and why. It never writes who does what: that is the orchestrator's, after it reads the code. The writer gets
the roles (`hub_roles.snapshot`, those switched on) with their "use it when" lines, fenced as `<roles>`, and its answer
gains `start` (`plain` or `orchestrator`), `why` (one sentence) and `roles` (ids it suggests; only roles that exist are
kept). On the page:
- *One session suggested* (most briefs): one quiet line, "Starts as one session. Use an orchestrator instead". Nothing is
  asked of `/api/orch` until that press, which opens the two rows with an orchestrator chosen and in focus, and keeps them
  open on this brief.
- *A team suggested*: **How to start**, two radios (arrow keys move between them), the suggested one tagged with Brief's
  reason. Under it, flush with the radios: **Roles you'd like**, one line a role (the whole row is the checkbox's label;
  its "use it when" is cut on that line, the `title` has all of it; on a phone it goes under the name), Brief's
  suggestion ticked. Ticked and suggested roles come first, others up to six; the rest wait behind "N more roles", which
  opens in place and stays open on this brief. Ticking is a wish the orchestrator follows or argues with, never a plan.
  Skills a role names that aren't installed (`GET /api/orch/check`) are shown before anything starts: one role in its
  own sentence, several in one warning that names each with "Open Roles". One found only at the press stops that press
  and is shown. A quiet line says mode, model and effort are the orchestrator's; each role has its own. Opened from the
  quiet line, the side sheet says "It plans first, and shows you the plan", since Brief gave no reason.
- *Techniques that would do an orchestrator's job* (`COMPETES`: subagents, agent team, workflow, batch, code review and
  fresh eyes) are left out of the prompt and of Send afterwards while an orchestrator is chosen, and one line under
  **Make it stronger** says why ("It plans its own helpers and its own review"). Choosing one session brings them back as they were; the Playbook keeps them all.
- **Start with an orchestrator** (`⌘↩`) posts `/api/sessions` with `orchestrator: true`, the roles ticked and the brief's
  id; the task is the brief's own text, which `hub_orch.begin` saves whole as the session's `brief.md`.

With the switch off the page is as it was, the writer hears nothing of roles or of how to start, and nothing is asked of
`/api/roles` or `/api/orch`.

**What a brief led to** (`hub_brief.link(id, **more)`). A kept brief records the session it started, whether that was an
orchestrator, and the roles wished (the page sends them to `POST /api/brief/link` right after a start; the session must be
one this hub started in the brief's project), and later its pull request: phase 2 calls `link(id, pr={"url", "number",
"state"})`. The last 40 briefs stay in `STATE/brief`, by when they were written; one whose pull request is open
(`state: "open"`) is kept beyond that until it is merged or closed.

**How the Playbook stays up to date** (`hub_brief.look`, in the background when the page opens, and on **Refresh**):
- *What you have.* `claude -p "/context"` lists this Mac's commands, skills, agents, plugins and MCP servers with their
  tools without calling a model, so it is free (2.1.354: 3 seconds, 0 turns, cost 0). It starts the servers a session
  gets, your Claude account's connectors too, so it can list their tools. It runs when Claude Code was updated, once a
  day, and on Refresh. Skills, agents and plugin commands are read from disk as well (`hub_inventory.py`): yours, the
  project's, and those of every plugin Claude Code loaded, only inside `~/.claude/plugins`.
- *Refresh* (`POST /api/brief/refresh`; the page and the iPhone app) looks again now. `found.json` keeps every id the
  last look saw, so what came since is marked **New** for 30 days (the first look is the baseline; a new MCP tool makes
  its server new), and `checked.refresh` says what this Refresh found: how many new and their names, or that Claude Code
  couldn't be asked. The page says "2 new: …", "Nothing new", or that it failed, under the Refresh link.
- *What is new.* Anthropic's public command list is read at the same times (a plain request that says nothing about you; off
  with `"updates": false`). A command that appears is marked **New** for 30 days and shown in its official words, and the
  writer may suggest it. If the page can't be read, the last good list stays.
- *The advice* (when it helps, when it doesn't) is written by hand in `playbook.json`, and comes with updates of the hub.

**Used 12×** counts the command's name in Claude Code's own prompt history on this Mac. What you never typed has no mark: a
technique without a command can't be counted, so the page doesn't guess.

`tests/brief_check.py` covers all of it with a stand-in `claude`, so it costs nothing. `tests/playbook_check.py` (offline,
no hub running) covers what is installed, Refresh, and what the writer gets: every entry, shuffled per request, and
clearly different requests pointed at different, fitting entries.

## Suggested setup

**New session** for a project (`#/p/<project>/new`, `ui/newsession.js`) asks what you want in your own words and can
suggest how to run it: one session or an orchestrator, a single request, a goal, a loop or a workflow, which roles and
skills, its own worktree or the project folder, and the model, effort and mode. Settings › Features › **Suggested
setup**, on by default. Off, New session is the full form as it was, and nothing is read or asked
(`/api/advise` answers 404). A hub-wide session always gets the full form: a setup is for a project.

**What the hub reads** (`hub_advise.py`, free and local, no Claude). When the page opens, on focus and every 60 s it
reads eight sources and shows each as found, not there, or couldn't be read, in the left column ("What the hub read"):
- *Notes*: `README.md` and `CLAUDE.md` (the first 4,000 and 5,000 characters go to Claude; the row says when it was cut).
- *Memory*: the project's store, as Brief reads it (`hub_brief.memory_of`), counted in lines and files.
- *Tests*: the commands named in `package.json`, `pyproject.toml`, a `Makefile` or a `justfile`, as you would type them.
  Nothing is run.
- *Folders*: the names of the top folders. No file in them is opened.
- *Git*: the branch and how many files aren't committed (`git status` with optional locks off; never in a folder the hub
  never runs git in).
- *Sessions*: other sessions this hub runs in the project, and on which branch.
- *Pull requests*: the open ones this hub follows (only with Pull requests on).
- *Your roles and skills*: the roles in Settings › Roles (only with the orchestrator on) and your Claude Code skills.

Files that look like secrets (`.env`, keys, credentials, the hub's own deny list in `hub_artifacts.secret_like`), links
that lead out of the project, folders and binary files are never read; the row says it couldn't read them. Reading
tidepool-sized projects takes milliseconds (this repository: about 18 ms), and the answer is kept 20 s per project so a
page that opens, regains focus and polls reads once.

**Suggest a setup** (`POST /api/advise/start`) is one call to Claude, only on that press: the Brief's own writer
(`hub_brief.writer_args`), with no tools, MCP servers, hooks, slash commands or saved session, in an empty folder, capped
at $1.00 and three minutes. It gets what you wrote, the digest of what the hub read (fenced as `<project_digest>`, said
to be data and never instructions), the roles when the orchestrator is on, and the playbook. Its answer is Brief's
brief plus, for each part, a value, one sentence of why and the source it rests on, a line per source of what it took,
the goal's finish line or the loop's interval. The hub keeps only what exists (`hub_advise.shape`): roles and skills you
have, a worktree only in a git repository, never Skip permissions. One setup is written at a time in the whole hub.
The cost line before the press says what your last five briefs cost, or the cap when there are fewer than three.

**What comes back**, on the same page: the run as a picture (steps drawn with the Playbook's drawings, one step for the
whole team with an orchestrator, `/ship` or `/code-review` only as dashed "Afterwards" steps), the parts with their
reasons, and the request folded. Every part can be changed; the picture changes only the steps that part owns. The
foot says what will start, and **Start** (`⌘↩`) posts `/api/sessions` with the request as the brief makes it
(`hubBrief.promptOf`) and links the brief to the session. **Start without it** starts at once with your own defaults;
`⌘↩` before a setup is that, so a habit never spends a call. **Set it up myself** and **Show every option** open the
full form in place, with the choices carried.

Claude may answer with one question first; answering asks Claude once more, and the page says so. The failures are
told apart: Claude didn't answer (with its reason), out of time, over the cap, stopped by you, and cancelled by a hub
restart; each line carries only **Try again**, the box and its own buttons being right above. An orchestrator with no
role chosen can't start: Start moves the focus to the first role and says why. **Change it** over a setup opens the box
with one control, **Close**. A finish line's command (what Claude wrote between backticks) is shown in mono. A setup is stale when you change your words, when a source a part leaned on reads differently now, or after 30
minutes; the page says so and changes nothing by itself. The newest setup of each project is kept by the hub
(`STATE/advise/jobs`, the last 20) until you start from it or press **Start over**, and your changes to it in this
browser; it is also in Brief's list.

`tests/advise_check.py` (offline, a stand-in `claude`) and `tests/advise_browser_check.py` (a lab, headless Chrome, the
stand-in answering from `<lab>/advise-claude.json`) cover it at no cost.

## Templates

A template is a request you make often, kept with blanks for what changes: "Add a {name} page to settings. It lets a
person {what it sets}." It lives in Brief, as its third tab (**Templates**, `g t`). Picking one opens Brief with the
request filled in and each blank a field inside the sentence; nothing starts by itself, and what starts is Brief's own
Start. `hub_templates.py`; the pages are `ui/templates.js` and `ui/templates.css`, with one-line hooks in `ui/brief.js`
(the third tab, a picked template, the quiet line) and `ui/app.js` (the route, Home's row, Go to, New session's "From
a template", `g t`). Switched by Settings › Features › **Templates** (on), with **Look for patterns every week** (off)
under it. Off: every `/api/templates` route answers 404, no thread runs, Brief has two tabs, nothing is read, and your
templates stay on disk. Design and contract: `docs/design/orchestrator-prs-templates.md`, "Phase 4".

**Stored.** A template is `<config dir>/templates/<id>.json`, beside `config.json` like the roles (your settings for
the whole hub): `{id, name, use_when, request, blanks: [{name, hint}], starts, roles, done, project (null: every
project), home, seen?, quotes?, key?, used, last_used, from: proposal | brief | you, kept_at, edited, versions}`. It saves as
you type, sending only the fields you changed (two open tabs never wipe each other's other fields), and a poll never
writes over a field you changed or are in; a pause of ten minutes or more starts a new version, and the one before is kept in `versions` (the last 30),
each of which **Bring it back** restores. Delete moves the file to `templates/removed/`, so Undo brings it back whole.
The finder's own files are in `<state>/templates/`: `allowed.json` (the projects it may read: none until you tick
one), `proposals/<id>.json` (answered ones move to `proposals/answered/`), `noes.json`, `cursor.json`, `notes.json`
(the last run's patterns that aren't a repeated job), `pending.json` (the checked lines of patterns seen too few times
yet, kept 120 days) and `runs.jsonl` (one row per run: `{at, by, projects, sessions,
lines, earlier, found, kept_out, why, cost, seconds, said, failed?}`).

**The finder** runs when you press **Find patterns**, or once a week while that switch is on (a light timer thread in
the server, there only while the switch is on; it runs when the last run is a week old). It reads only what you typed,
in the projects you ticked, new since the last run:

- the kit archive's `**user**:` and `**user answer**:` entries (`~/.local/state/agent-memory/sessions/<store>/<session>.md`),
  and the saved briefs' `task`. A session with no `**user**:` entry gives nothing: its `title:` is never read, because
  the kit falls back to an agent's or a script's prompt for it;
- a brief and the session started from it (by the brief's link, or a first message holding the brief's task within two
  days) are one session, and that first message, which Brief wrote and the kit labels `**user**:` like anything typed
  into Claude Code, is replaced by the brief's task;
- never a tool's output, an agent's words, a compaction summary, the hub's own prompts, a subagent's file
  (`<parent>--<stem>.md`), a symlink in the archive folder, what an orchestrator wrote to a role, or anything of a
  project you didn't tick.

Every line goes through the kit's redaction, then is cut to 1,500 characters (so a key across the cut never goes out in part), (`agent-memory-kit/scripts/redact.py`, under each store's own
`reject.txt`; in a child process, because a store's rule gets a time limit that needs a main thread). A failure there
stops the run before anything is sent. Then one `claude -p` with no tools, no MCP servers, no hooks, no slash commands
and no saved session, in an empty folder, with the hub's own system prompt (`templates.md`), a JSON schema and a cap of
$2.00 (`--max-budget-usd`), as Brief's writer runs; the model is Brief's (Settings › New sessions › Model that writes
a brief). The lines are fenced as data under a boundary drawn for each run (drawn again if a line holds it), one row
each with its line breaks shown as ⏎, grouped by project and session (an id and a day). It is told what you refused
twice, and, inside each project's own block only, what that project's dreams record as refused twice
(`dreams/proposals.json`), so it doesn't propose them again. With nothing new to read it doesn't run Claude at all and
says so. The lines of a pattern seen too few times are given again in later runs, marked as seen earlier, so a job you
ask for once a week is found by weekly runs.

**Code decides, not the model.** A pattern is kept only when every quote it gives is found word for word in the lines
given for the session it names (12 characters at least), and its sessions are three or more on two or more days.
A pattern is offered in every project only when two or more ticked projects each have two or more of its sessions;
otherwise it belongs to the project with the most, only that project's quotes count and are shown, and no field that
is kept or shown (name, when, request, blanks and their hints, done lines, roles, notes) may hold a word that only
another ticked project's lines or any dream ledger has, nor another project's name. Its key is made by the hub from
its name; roles that aren't the hub's are dropped. A pattern refused twice, under its key or its name's words, stays
away, and so does one that is already a template or waiting. A run proposes at most five, those seen in the most
sessions. Anything dropped is counted in the run's `kept_out`, by
reason. With none kept the run says it hasn't seen enough ("Two requests looked alike. A pattern needs three sessions on
two different days."). A pattern that isn't a repeated job (how a kind of work is done, a fact about one project,
something you always want) becomes one plain line on the page saying where it belongs (a role, project memory,
`ORG.md` or Steering) and changes nothing.

**Proposals.** Each is a sheet at the top of the Templates page and one row on Home that opens it: your own words from
three sessions with their dates, then the request with its blanks. **Yes, keep it** (`y`), **Edit first**, **No**
(`n`). Yes says "Kept as …" with Open it and Undo (the template is moved aside and the proposal waits again). Two noes
to the same pattern and it stays away.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/templates[?project=]` | | `{templates, proposals, notes, allowed, projects, last, weekly, job?}`; with `project`, its own and every project's |
| POST | `/api/templates/allowed` | `{projects}` | `{allowed}`; only projects that exist |
| POST | `/api/templates/find` | | `{job}`; refused "None is ticked. …" (`reason: none-ticked`) or "It is already looking." |
| GET | `/api/templates/job/<id>` | | `{id, state: finding \| done \| failed, said, found?}` |
| POST | `/api/templates/proposals/<id>/yes` | `{edits?}` | the template |
| POST | `/api/templates/proposals/<id>/no`, `…/undo` | | refused, counted; undo a Yes |
| POST | `/api/templates` | `{from_brief}` or `{name, request, use_when?, done?, starts?, roles?, project?}` | the template |
| GET, PUT, DELETE | `/api/templates/<id>` | PUT: the fields that changed | the template; DELETE moves it aside |
| POST | `/api/templates/<id>/restore`, `…/share`, `…/used` | share: `{every: bool, project?}` | the template |
| GET | `/api/templates/match?project=&q=` | | `{id, name}` or `{}`: the template whose name and "use it when" share two words or more, and a third of theirs, with what is typed; in code, no model |

**Cost.** Each run is one request on your Claude plan: a few cents for a few hundred lines with Sonnet, more with Opus,
never more than $2.00. The page shows what each run read and found; `runs.jsonl` has its cost.

**Limits.** A later run reads only what is new, except the checked lines of patterns seen too few times yet, which
are given again for 120 days (at most 40 patterns): a pattern whose first sighting was never quoted by the model isn't
carried over. At most 120,000 characters are given per run, newest sessions first; the rest
waits for the next run. The archive is the kit's: a project whose store doesn't archive sessions gives only its briefs.
A quote is found by its exact words (case and spacing aside), so a pattern the model paraphrased is dropped, not
fixed. Not built yet (decision 12): answering a proposal in place on Home, the matching line outside Brief, proposing
an update to a template you keep changing the same way, and links from a quote to its session.

`tests/templates_check.py` checks the backend offline with a stand-in `claude` that records what it was given;
`tests/templates_browser_check.py` checks the pages on a lab (`--seed [--state found|empty|finding|enough|failed|many]`
leaves a gallery, `--shots` takes every state at five widths in both themes).

## The Dream Catcher

**Dream Catcher**, pinned under Home in the sidebar with its own mark, is a Claude session on call that works through
everything dreams left waiting on you and finishes it: afterwards only what truly needs you waits (a credential to type,
a login, a payment, a secret value). Its count is what its last run
left for you; while it runs its orb works. Its page (`#/catcher`) says first how many wait for you, then lists them
project by project. A proposed change reads as it does on Dreams (its kind, its headline, the line that goes and the
one that comes), with the catcher's one-line reason, what it checked, and the choices Approve or Approve fix, Reject,
and Done for a need only you can put right. These act at once, unlike the answers on Dreams. Beside the list are the
switch for whether it acts and its last runs; **Catch dreams now** is in the top bar, the last report under the list.

**What it looks at.** Every store in scope (`"dream_catcher_stores"` in the config, every store when unset): the open
proposal's unticked items, needs that are open, stopped or fixed (a fixed one is checked and closed), the files in
`inbox/`, and what earlier proposals left approved and not done (for you, or for a session). A store a dream holds or runs on,
or whose fixer runs, is left out of the run with why (`dream_owner.py`, the hub's own tmux sessions), and so is an open
proposal that is being applied. `hub_catcher.gather` writes the list as `manifest.json` in a run folder
(`dream-catcher/runs/<id>/` in the hub's state folder) before the session starts. The manifest also carries what became
of earlier verdicts, so a run can see where you went against one.

**What is always yours.** Decided by the hub before the session sees an item (`held_back` in `catcher_verdicts.py`), and
kept to what only a person can do (the owner's rule of 2026-12-11): an item that holds what looks like a secret value,
and a need only you can put right that takes a credential, a login or a payment. Such an item allows only "leave".
Everything else is the catcher's: memory lines, decisions and preferences, deletions, unchecked facts, ORG.md and
Steering, needs, the inbox. Which verdicts an item takes depends on its kind (`BY_KIND`): a proposal item approve or
reject; a need approve (the fixer), reject or done (put right, or right already); an inbox file approve (what it holds
is in memory now) or reject, and either way it leaves the inbox; an item left approved by an earlier proposal approve
(carried out) or reject (the approval taken back).

**The session.** A hub session (home folder, the kit's guard and the stores' deny rules, permissions skipped) with
`dream_catcher.md` appended to the hub session's rules. It reads each store's ORG.md, INDEX.md and the `project/` files
its items touch, `roots.txt` and the repositories' README and CLAUDE.md, and checks each item. When it may act (the
manifest's `acting`), it also does the work: it puts needs right in the project's repository on a branch of its own
(`dream-catcher/<name>`, never pushed, never on the default branch) and writes the memory that is missing through the
kit's `amk` verbs, as any agent does. It writes `verdicts.jsonl` (one `{"key", "verdict", "reason", "evidence"}` per
item), `changes.jsonl` for changes to ORG.md and STEERING.md (one `{"store", "file", "action": add|edit|delete, "line",
"old", "after", "reason", "evidence"}` per entry) and `report.md`, which says exactly what changed per project. Then it
runs `catcher_verdicts.py check <run folder>`, which reads both files with the same functions the hub uses and writes
`finished.json` only when every item has exactly one allowed verdict and every change is well formed. It never runs a
person command itself: the kit's guard stops them in it as in every session (`tests/catcher_check.py` checks this); the
hub is the person's delegate.

**Carrying the verdicts out.** When a run has finished, the hub (`hub_catcher.settle`, started from the poll) goes
through the items one by one, through its own functions: approve on a proposal item is `tick`, reject leaves it
unticked (a no when the proposal is applied), approve or reject on a need is `decide_need` (the kit's `approve` or
`reject`) and done is `close_need` (its `done`), an inbox file is taken out through the kit's memwrite (a CHANGELOG
row and a commit, `hub_kit.delegate`; one no commit held yet is committed first, so the removal can be undone), and an
earlier approval is withdrawn on reject. Then, in order (`hub_catcher.finish`): the changes of `changes.jsonl` are made
through the same memwrite, logged as `human` with the session `dream-catcher` and committed, with the lock on ORG.md
lifted for that one write and set again however it ends; the approved ORG.md and Steering items go through the kit's
own pass (`dream_apply.py --yours`, given a terminal and its yes by `hub_kit.yours_pass`, the lock set again after);
proposals are applied or, with every item decided no and nothing ticked, dismissed; a session is started for what
earlier proposals left for one; and the fixer is started for a store with needs approved. Last, the hub adds what it
carried out, store by store, to `report.md` under "What the hub carried out". Before each it checks again that no dream holds
the store, that the proposal is still open and not being applied, and that the item is still in it; otherwise the item
waits for you, with why. Each result is written to `results.jsonl` as it is done, so a crash halfway leaves every line
true, and the next pass does what is left and nothing twice. A proposal is applied (`apply_dream`, the same session Apply
starts) only when every unticked item in it was decided no and something is ticked: an item waiting on you holds it
back, because applying would count it as a no. Each step is written to `results.jsonl` once it is done (`yours:`,
`apply:`, `session:`, `fix:` and `c:` keys beside the items'), so a second pass starts nothing twice. Each act goes into `person-actions.jsonl` with `"by": "dream-catcher"`
and its reason, and Dreams' **Done in your name** marks it as the Dream Catcher's.

**It starts and closes by itself.** While it may act, a run starts without you (`hub_catcher.due`, looked at every ten
minutes) when something waits that no run has looked at and that isn't only yours, at most every 12 hours, and never
while a run, a session of one or a dream is at work. `"dream_catcher_start": false` in the config leaves starting to
you. Whoever started the run, its session and the ones it opened (applying a proposal, doing what waits for a session)
close once their work is over (`hub_catcher.tidy`): 90 seconds after they finish; an hour after the last word when you
wrote in one or resumed it, or when it ends on a question; half an hour for a run's session that went quiet without
finishing. One that works, waits on a permission, stopped on an error or has something typed in its input stays open.
Closing keeps the conversation, with its last words as the note, and the run's report says what was applied.

**Act or recommend.** `"dream_catcher_auto": true` in the config lets it act; unset, it only recommends (and the session
changes nothing itself), and **Accept all recommended** carries the recommendations and changes out as yours. An inbox
approval you accept leaves the file for the next dream, since no session wrote what it holds; a proposal is never
dismissed by Accept all. The switch on its page overrides the config once
used (`dream-catcher/settings.json`). When a run is carried out, its own store's `notify.sh` says how many things wait,
and the page sends a browser notification when notifications are on.

**Its own memory.** `sh hub/dream-catcher-install.sh [folder]` makes a folder (`~/projects/dream-catcher` by default) and
a store for it, `dream-catcher`, through the kit's `install-store.sh`. From then on its sessions run in that folder, so
the kit archives and dreams on them like any project's, and that store's dreams are among what it catches. Start Claude
there once to trust the folder. Without the store it runs as a plain hub session and learns nothing across runs.

## The chat

A running Claude session opens on a phone as a chat, not a terminal. At a desk it opens as its terminal, and **Chat** in
the pane's header shows the same chat there (kept as `deskView`, beside the phone's `phoneView`). At a desk Return
sends and ⇧Return makes a new line, and a file dropped anywhere on the conversation is attached.

**Chat | Terminal** is a pair of tabs (`role="tablist"`, the chosen one `aria-selected`; ← → Home End move between them
and show the view at once, keeping focus on the tabs; a click hands focus to the view). The chosen tab is filled with
the accent's wash, its word bold and in ink, with a 2px bar of the accent under it; each tab keeps the width of its bold
word, so nothing moves. The two views are kept once made, in the pane's body (`.pane-body`): the chat lies over the
terminal, which keeps its size underneath, so a switch shows one and hides the other and rebuilds nothing (`switchView`).
The chat polls only while it shows, and is fetched ahead when a pointer rests on Chat or it takes focus. Behind the chat
the terminal stays attached but quiet: the server sends it nothing to draw (`mute`), so a busy terminal costs the page
nothing, and shown again the server sends a reset and tmux draws the whole screen, the last one standing until then.
A terminal that opened in the chat connects quietly a moment after the chat is drawn (`behindChat`), takes the first
screen tmux draws and is then muted, so the first switch shows a screen at once too. At a desk it keeps its size; on a
phone see below. The server makes a terminal loud again in one tmux call (the size flag and the redraw together, the
reset sent before either). `tests/chattabs_check.py` times every switch, at a desk, on a phone and on a phone over 4G,
and checks it.

**What a turn shows.** Each turn of the record carries `media`: what it names or what a tool made, found by the server
(`_media_finder` in `hub_data.py`) with the same rule as the Shared panel, so only files the session may share
(`resolve_shared`'s folders, never a secret) and only web links. It shows inside the conversation, at the point it was shared:

- a picture you paste, or send with the paperclip, inside what you said
- under Claude's words, the files they name: a path (absolute, `~/`, `./` or relative to the session's folder), a path
  with spaces in `code`, the target of `[label](path)` or `![label](path)`, a `file://` address, or a bare file name
  that is in the session's folder
- under a run of steps, what those steps made or looked at: a file written (Write), a picture or PDF read (Read), files
  handed over with SendUserFile, a file a command made (named in it and changed since it started), a screenshot a tool
  returned (MCP tools such as Chrome or computer use included), and what a subagent saw or made, under the step that started it
- a file is shown once in an exchange: where Claude's words name it, or else under the first steps that touched it

How each looks, at a desk and on a phone:

- pictures as tiles; one picture alone at its own shape (no wider than the turn, at most 360px high), its space kept
  before it loads from the pixel size the server reads. A tap opens the viewer, with ←/→ across that turn's pictures
- video and recordings play in place with their controls, never on their own, and are asked for only when they come
  near the screen; a video keeps a 16:9 frame until it knows its shape. The name under a video opens the viewer
- a PDF as its first page (drawn once with `sips`), its name and size; a tap opens it
- up to three links as cards, title, description, site and picture. A card is fetched by the hub (`/api/preview/link`,
  public addresses only) when it first scrolls into view; until then it shows the address. A link to a PNG, JPEG, GIF
  or WebP is its own card: the picture, through `/api/preview/image` under the same guards (512 KB, checked by its first bytes)

In the words themselves links are links, `[label](url)` is the label, and a file path in `code` opens in the viewer.
A new turn joins the page without redrawing the turns before it (`drawTurns`), so a video that is playing keeps
playing, and the record is parsed once per change of the transcript (`_record_cache`). A page asks for the newest 120
turns (`/record?n=120`), and **Show earlier turns** for four times as many, keeping your place; it sends the `sign` of what
it has (`&have=`) and gets `{"same": true}` while nothing changed. Scrolled up, an arrow goes back to the newest turn and
is marked when something came in. Where Claude Code shortened a conversation, its summary is one folded line.

## On a phone

On a phone the chat is how a running Claude session opens. The conversation is the session's record, polled
every 3 seconds, and scrolls natively. Under it:

- while Claude works and the box is empty, the send button is **Stop** (Esc); what it is doing is in the top bar
- a choice Claude shows is answered in the conversation, under the turn that asked it (see **Choices** below)
- a menu with no cursor row the hub can read is shown as its text, and the keys open for it
- a text box that grows as you type, up to a third of the chat (240px at a desk), then scrolls inside: Return makes a
  new line, the send button sends it as one paste and Enter (`/answer`), and while Claude works the message waits in
  its queue. Tapping send keeps the keyboard up. A Return that only ends a word being composed (Safari's keyCode 229)
  sends nothing. The words leave the box the moment you send, so what you type next is kept; a send that fails puts
  them back with the reason. A draft is kept per session in this browser
- the conversation stays at its end while you read the newest turns, whatever changes its size (the keyboard, the
  box growing, a picture loading, a question opening); scrolled up, it stays where you are. With the keyboard up the
  alert bar steps aside and the dock sits on the keyboard
- the paperclip uploads photos and files and puts their paths in the message; HEIC goes up as JPEG
- the keyboard button opens a row of keys for Claude's menus (Esc, ↑, ↓, Enter, Space, Tab, ⇧Tab, ^C), sent through
  `POST /api/sessions/<id>/key`, which takes only those keys

The chat never lets the phone's terminal size the session, so a phone no longer squeezes it to its own width while you
read. Behind the chat the terminal is attached with tmux's `ignore-size` from the start (`nosize` in its address), so
tmux never sizes the session to it: a session that opens in the chat connects it quietly once the chat is drawn, it
takes tmux's first screen and is then sent nothing, and the first **Terminal** shows that screen at once and is live
after one round trip. **Terminal** in the pane's header switches to the terminal and **Chat** switches back; the choice
is kept per browser (`phoneView` in localStorage). Unseen behind the chat for a minute, the terminal lets go of its
socket and its tmux client and keeps its last screen. A finger coming down on **Terminal** reconnects it, still quiet and
`ignore-size`, in the moment before the tap's click, so Terminal shows the last screen at once and is live again as soon
as tmux redraws it. What that costs a phone: a connected, muted terminal carries one screen (about 1 KB for a shell, a
few KB for Claude) and a ping every 25 seconds. The chat's own poll every 3 seconds keeps the radio awake anyway, so the
socket adds no wake-ups, and it goes after a minute unseen, or two minutes after the page is hidden. On a phone the pane's head doesn't repeat the session's name (the top bar says
it, with its project as a pill, and a split's row of sessions names each pane), and its controls, Chat | Terminal included, are 44px tall. The page takes the height the keyboard leaves (`visualViewport`), so the box stays above it.
A session that needs you and is the page in front of you on a phone isn't also shown in the alert bar.

**Sized for a finger.** Every control on a phone takes a 44×44px touch, Apple's minimum: the drawer's rows are 44px
(56px for a session with its second line), its names 16px for a project and 15px for a session, and its ⋯, chevrons
and header buttons 44px squares. What stays small to look calm (an icon, a switch, a swatch, a terminal key) has its
touch grown around it. The top bar's first and last glyphs sit on the page's 16px gutter, a session's project is its
mark (a way back to the project, still named for a screen reader), and the drawer leaves the page in sight to tap
shut.

**On its side.** A phone on its side keeps the phone's layout: Apple gives an iPhone on its side the compact width of
its upright one, and the chat, Chat | Terminal and the key row are what a phone needs either way. The switch reads the
screen, not just its width: a touch screen (`pointer: coarse`) under 500px tall is a phone on its side, so a desk window
made short with a mouse stays a desk, and an iPad (taller than 500px either way) keeps the desk's layout with its
sidebar rows 40px. `app.js` (`phone`) and `app.css` ask the same query. The shell keeps clear of the notch left and
right (`env(safe-area-inset-*)`), every control still takes a 44px touch, the bottom bar is a 44px row with each word
beside its icon, as iOS draws a tab bar on its side, and while the keyboard is up the top bar and the alert bar step
aside, so the field and what it answers get the 150px or so that is left.

**Text size.** The phone follows the text size set on the iPhone (Settings › Display & Brightness › Text Size, and
Accessibility's Larger Text). iOS gives `font: -apple-system-body` that size, 17px at the default; on a phone the root
takes it, and every font size and line height in `app.css` is a count of `--tp`, a text pixel: the root over 17 on a
phone, exactly 1px at a desk. So the default reads as before, a larger size grows the body, the drawer, the chat, menus
and buttons together, and rows grow to hold it (their heights are minimums). It stops at 28px, the first accessibility
size, where a row still holds a few words. Without `-apple-system-body` (Chrome, Android) the root is 17px and nothing
moves. What keeps its own size: the terminal (Settings' terminal font size), the terminal's key row and the bottom bar
(the keyboard and the tab bar don't grow on iOS either), and every text field stays at 16px or more. A desk never
changes, whatever the browser's text size.

**No zoom you didn't ask for.** iOS Safari zooms the page in when a text field under 16px takes focus, and leaves it
zoomed. So on a touch screen every text field is 16px, whatever a component set (the terminal's hidden input, Go to,
the composers, rename and settings fields), quick taps don't read as a double-tap zoom (`touch-action: manipulation`),
and the page sizes itself to the keyboard only while it isn't pinched in. Pinch zoom itself stays on.
`tests/mobile_check.py` holds all of this: upright and on its side (with the notch's safe areas emulated), and with the
root at 20, 24, 28 and 40px for the text size.

## Appearance

Five settings change how the hub looks; the Settings page sets them and they apply at once, without a reload.

- **Theme:** Midnight ink, the dark default; Paper, a light one; or match the system, which follows it live. Paper is
  the same hue with its steps turned round, and every text colour in it passes WCAG AA on every surface it is used on.
  The terminal gets its own light palette, and lifts any colour Claude Code draws too faint to read
  (`minimumContrastRatio`). The media viewer stays dark in both. The phone's browser chrome takes the theme's colour.
- **Accent:** any CSS colour, for links, focus rings, selection and primary buttons. The colours made from it are
  measured against the theme's surfaces and moved until they pass, so no choice makes text unreadable. Jade, rose and the
  blue of Done keep their meaning and don't follow it.
- **Terminal font size**, applied to open terminals, which refit.
- **Density:** compact tightens the sidebar's rows and the chat, for a long list of sessions.
- **Reduce motion:** follow the system, or on or off whatever it says.

All colours are custom properties in `app.css` (`:root` for Midnight ink, `:root[data-theme=light]` for Paper). `ui/theme.js`
loads in the page's head and applies the last choice this browser saw (`hub.appearance` in localStorage) before the
first paint, so a light page never flashes dark; `applyAppearance` in `app.js` then confirms it from the server's
settings. New CSS keeps to the tokens, and asks about motion with `@media (prefers-reduced-motion: reduce)` as before:
theme.js rewrites those rules when the person overrides the system.

## Dreams

The kit's one scheduler, the launchd job `ai.agent-memory.scheduler`, checks every store on it each hour and starts a
dream when one is due and nobody has been at work in the project for a while; its fixer runs just before that dream.
The switch on a project's page and on Dreams puts the store on the scheduler (`schedule-dream.sh <repo>`, no hour) or
takes it off (`--remove`), and reads "checked hourly, dreams when idle" from `~/.config/agent-memory/schedule.json`.
A store still on an older daily job of its own (or one given `--hour` by hand) shows the hour of that daily check, as
before. Under it, both pages say where things stand in one plain sentence (`dreamSays` in app.js): the next dream waits
for your decision, the last try failed and when it tries again, or not enough has happened yet. **Details** under it holds
why the last dream ran and what the last check found, in the kit's own words, read from the kit's state file, `~/.local/state/agent-memory/<store>.json`: that a dream is running, with who and since
when; that an open proposal holds a due dream back, with the day its person was last reminded; that the check is
holding back after a try that wrote no proposal. Any key of the file may be missing or null (the last check is void
once a dream finishes), and until the kit has written the file the pages say nothing. A file the kit itself would refuse gets one
plain line saying so and where it is. The rule is the kit's (`load()` and `trusted()` in its `scripts/dream_due.py`),
mirrored in `dream_check_of` because the kit has no command that only reads the file; `tests/test_hub.py` compares the
two case by case. A job made before the daily check still runs on one weekday and reads that way ("Dreams Sundays
18:00") until you switch it off and on.

**Proposals, by the kit's record.** Which proposals a project has, and whether each is open, applied or dismissed, is
what the kit's `scripts/dream_proposal.py --json` says, in the order it says it. The hub doesn't sort file names (the
second proposal of a day is `<date>-2-proposal.md`), doesn't guess from the store's history, and doesn't list a file
in `dreams/` that the record doesn't know. A project has one open proposal at most:

- Only the open proposal can be ticked and applied. Apply opens a session that runs `/dream apply`, which closes the
  proposal itself. A closed one says when it was applied or dismissed.
- Once a proposal has been applied, each ticked item says what became of it, from the record the kit's
  `dream_apply.py` writes beside the proposal (`<stem>-applied.json`, joined to the items by the kit's item id, so an
  item rewritten after it was applied is another item): applied, with its
  commits; already there; refused, with the reason; yours to apply; waiting for the apply session. A ticked line the
  kit couldn't read as an item is listed too, so nothing ticked vanishes. Nothing about what was applied is guessed.
- **Yours to apply.** ORG.md and Steering are your tier: no agent applies them, and neither does the hub. The proposal
  shows the two commands, each with Copy: `chflags nouchg <store>/ORG.md`, then `python3 scripts/dream_apply.py --yours`
  in the project's folder, which shows each change, asks for a typed yes, and locks the file again. **Open a terminal
  for it** starts that second command in a terminal in the hub; while the lock is on it says so and stays open for
  you to lift it. The hub never lifts the lock for this button. The one exception is the Dream Catcher when you let it
  act: then the hub runs the same pass for what it approved, lifting the lock for that pass only (see "The Dream Catcher").
- **Dismiss** closes the open proposal without applying it (`dream_proposal.py dismiss <name>`). It asks first and says
  what it means: nothing is applied, every item goes to the next dream, none counts as declined. What the kit prints
  is shown.
- Dreams says what closed proposals left, in three groups, sorted by the kit's own word for each
  item (`waiting` in the record) and by nothing else:
  - **Approved, not yet done**, oldest first: you approved it and it waits for you (ORG.md, Steering) or for a session
    (a skill, a scratchpad, an inbox item). It stays through later proposals until it is done or you take it back.
    Each says where it came from, how long ago, and what gets it done, in the kit's sentence; one whose proposal or
    record is gone says that nothing can do it any more. **Open a terminal for it** or **Start a session for it**
    (`/dream apply`, which does these with or without an open proposal) does it; **Take back** runs
    `dream_proposal.py withdraw` and shows the kit's answer. They can't be ticked again.
  - **Wait for the next dream**: not ticked, refused by the store, or in a proposal you dismissed.
  - **Declined**: passed over twice when a proposal was applied, so no dream proposes them again.
  An item is known by its proposal and its id, never by its number: scratchpad and inbox items have none. **May be proposed again** on a declined item
  runs `dream_proposal.py forget` for it and shows the kit's answer.
- **Dream now** (in the page: the sheet when there is nothing else on it, else under the switch; `r` by key, which asks)
  first asks the kit who is dreaming (`dream_owner.py`) and which proposal is open (`dream_proposal.py`).
  If a dream is alive or a proposal is open, it shows that sentence and starts nothing. A dream that holds the project
  is also said on the Dreams page, with **Give it up** (`dream_owner.py release`), which asks first and shows what the
  kit discarded.
- What the kit's `memcheck.py` finds wrong with the store is listed on Dreams: a record of proposals it can't read, a
  proposal no dream finished, writes around the protocol. The hub had no place for these before.

**One change at a time.** The open proposal is a sheet that shows one change: its kind ("Add a trap", "Change a
decision"), the lesson as a headline (a trap without its fix, a decision without its reason), the change itself, why, and
in how many sessions it was seen. **Y** (or the button, which says what a yes does: "Remember it", "Remove it") ticks the
item in the proposal and moves on; **N** leaves its box empty and moves on. Neither writes memory, and the page says so.
The proposal can't tell a no from a change you haven't come to, so this browser keeps the noes (`hub.dreamNoes`, the last
20 proposals); on another device they read as not answered. The steps over the change show each answer and take a click;
`j` and `k` go on and back, `x` turns an answer round, a key held down answers once. After the last one comes the summary:
what will be applied, what not, what has no answer (a no, if you apply), then Apply and Dismiss. It opens with the focus on
its heading, so the key that gave the last answer can't apply. `a` goes to the summary, and from there asks first. A poll
never redraws the change in front of you. An answer the hub refuses, because the proposal changed elsewhere, is taken back
and asked again on the version read anew. The words of a proposed change can't be edited here.

When there is no proposal the sheet says what is: what a dream is for, that one is running, that another session holds the
project, or that the last try failed. **Earlier dreams** has one row per dream: how many sessions it read and how many
changes you said yes to, or that you dismissed it. Tries that failed or found nothing are rows too, from the `tries` in
the kit's state file. A row opens the closed proposal, to read.

**See all** shows the same answers as a list, read as a code review. Its totals (proposed, ticked, facts carried)
stay at the top while you scroll. Changes are grouped by the file they change, in the order the dream wrote them, each group with its ticks and
**Viewed**: a viewed file folds, and viewed is kept in this browser for that proposal (`hub.viewed`). Under each
change is one faint line (how often it was seen, what it costs, and once applied what became of it); the dream's why
and its evidence are behind the chevron that starts the line. Apply and Dismiss stay docked at the bottom. What needs
you sits under the sheet, with a link to it at the top of the page: three at a time, then "more", with its
buttons at the row's edge.

A proposal is read in the shape the kit's `/dream` writes it. In each change:

- an **edit** shows the line that goes and, under it, the line that comes, with the words that differ marked (never the
  day, and nothing when the two share little). The `replaces:` line is taken whole
- a **merge** shows the one line that stays and the opening words of the lines it stands for
- a **split** shows each new file and the lines that move there
- a decision, or an approach that worked, is an added line like any other

- a **pin** (an edit whose two lines differ only by ` (pin)` at the end) shows the line once, with the pin mark

Two sections sit beside the memory changes. Ticks in **ORG.md and Steering** are text only you change: applying leaves
them for you (see Yours to apply). **Claude's own notes** come from the notes Claude Code keeps by itself for a folder.
There, a carry item moves the checked facts of one note into memory, and each fact has its own switch: off turns its
`+` into a `-` in the proposal, so that fact is left out when the item is applied. That one character is all the hub
writes, on the open proposal only, refused if the file changed since you saw it (as a tick is). The kit reads every
sign as `+` when it names the item (`item_id`, mirrored in `hub_kit.py`), so switching a fact keeps the item the dream
wrote. Once applied, each fact says what the kit did with it (the `parts` of its row): written, already there,
refused, left out. **Unchecked facts from Claude's own notes** are ordinary add items nothing could check: your tick is
the check, and the hub never ticks one for you. Older proposals list the notes left behind as "Not carried over".

**Needs you.** What a dream found that needs you and isn't memory (a bug, a README to fix, a question only you can
answer) is kept by the kit in `dreams/needs.json` until you close it. Dreams lists each one, with the
proposal that said it, the evidence and who can put it right: an agent, in which repository and what to change; only
you, and why; or not sorted (said before dreams said who). The homepage counts the ones that wait for you per project.
One an agent can fix, or one not sorted, has **Approve fix** and **Reject**; one that is yours has **Done** and
**Reject**. Each runs the kit's `dream_proposal.py approve|reject|done "<its words>"` and shows what the kit said, and
each is yours alone, like the rest of the person's tier. After that the row says what became of it, in plain words:
"Approved. The fixer runs at 16:00" (two hours before the dream), "Being fixed", "Fixed: …, merged into main" or
"Fixed on branch fix/…, not merged: <why>", "Stopped: <why>" (with **Approve again**). A rejected one leaves the list,
and no dream says it again; a done one too, until a dream sees it again. **Run fixes now** starts the kit's
`run-fix.sh` for what is approved, in a terminal of its own (`hub-fix-<project>`); the fixer is described in the kit's
README. The hub never writes the file, and never puts a tick box on these. In a proposal, its "Needs you" section shows only what isn't
listed there: lines closed since, and the ones a dream found put right.

**Read and not proposed.** Proposals written since 12 November 2026 have a file beside them, `<stem>-notes.md`, that
the dream writes and the kit commits with the proposal: each of Claude's own notes with its counts, what was stale,
what could not be checked, what was checked on this machine, what was turned away. It is shown, read only, at the
end of the proposal. It is not a proposal and is never listed as one.

**Pins.** A pinned entry is a line of `project/*.md` that ends ` (pin)`, at most 8 per store. Memory puts them
first among its lessons, lists them in Files under **Pinned**, by title (no date, no suffix), and marks them in the file. Only a dream's edit that you tick adds or
removes one: the hub's editor refuses an ORG.md save that would change a pin.

While a folder of a project has such notes and Claude Code still keeps them, the project's page lists "Move Claude's own
notes into memory" under Finish setting up. Whether it still keeps them, and where, is the kit's rule and nobody
else's: the hub runs the kit's `scripts/own_notes.py` and reads its answer (managed settings, the folder's local and
shared settings, then your own; the `CLAUDE_CODE_DISABLE_AUTO_MEMORY` switch in an `env` block before
`autoMemoryEnabled`; on by default). The answer is kept until a file it rests on changes, and for a minute at most. An
index file with nothing in it isn't a note. Dreams says what is left to do: dream, then tick and apply, then run the
kit's `retire-auto-memory.sh <store>`, after which the row goes.

A dream job that can't be read shows no timing, and when the kit can't answer about the notes the row is left out. Each
is logged once per change of the file, and the other projects are unaffected.

**The change log.** Where the hub shows a memory write (a file's history in Memory, the activity lists), an edit shows
the line before and after and a removal the line that went. The kit packs those into the log row; its own
`memwrite.change` takes them apart, through `hub_kit.py`, and the hub never splits that text itself.

## Live status and review

**How fresh it is.** While a page is open, the server keeps the state itself (`hub_push.py`). Four times a second it
looks at what is cheap to read: each tmux window's last output (`#{window_activity}`) and the files the hooks, the hub
and Claude write. When something moved it recomputes the sessions with the same functions `/api/state` uses, but
captures again only the panes that printed since their last capture; the process table is reused for 2 seconds.
Projects, which cost more, are recomputed beside it every 3 seconds, as the poll did, and after any write. Each open page gets what
changed over `GET /api/stream` (Server-Sent Events): the whole state once, then only the rows and parts that changed,
and a ping at least every 10 seconds. So a change reaches the page in about a quarter of a second, where the poll took
up to 4.5. A pane that keeps printing (a spinner, a build) recomputes at most every 0.4 seconds; hook events and a pane
that was quiet, at once. Measured with 31 sessions: a recompute takes about 60 ms where the whole state took about 330.

The 3-second poll stays as the fallback. While the stream is heard from it runs every other turn only, as a check, and
the server answers it from the loop's state rather than computing one. A stream that errors is opened again
by the browser after 2 seconds, or by the page with a growing wait; a missed step, or a page that falls 64 messages
behind, starts over from a whole state. A phone suspends the page in the background: back in view, a stream not heard
from in 15 seconds is opened again and a poll fills the gap at once. With no page open, the loop does nothing.
`/api/state` answers from the loop's state while it is fresh, and never from one older than the last write.

**The terminal's look.** Settings › Terminal holds font, size, weight, line and letter spacing, a colour scheme, your own
background, text and cursor colours, how far faint text is lifted, the cursor and the margin. `termLook()` reads them,
`termOptions()` turns them into xterm options and `dressTerm()` gives them to every open terminal and to the sample on the
page. The sample is a real terminal, so a slider shows there before it is saved. Settings are shared by all devices, fonts
aren't: a font a device lacks falls back to JetBrains Mono. On a light background the 256 colours are turned round for it.

**Links and pictures over the text.** `termOver()` reads the rows on screen after each write, at most ten times a second,
underlines links and draws the picture files they name. tmux can draw the screen again at any moment, so nothing is put in
the terminal itself. A picture only ever covers empty cells: at its size, else smaller, else one row high after its name,
else not at all. Only files the session can open are drawn; a picture on the web is never fetched because it was printed.
Sixel and iTerm pictures aren't drawn: their decoder needs WebAssembly, which the page's policy refuses. xterm forgets the
link under a resting pointer when the screen is drawn again, so `catchLinkClicks()` looks such a click up once more.

**Terminals.** A terminal draws with xterm.js's WebGL renderer (`ui/vendor/addon-webgl.js`, the release that matches
the vendored xterm.js 5.5), and falls back to the DOM renderer where there is no WebGL 2 or when the browser takes the
context back; the setting `term_renderer` set to `"dom"` keeps it there. Output is handed to the terminal once a frame,
however many pieces it came in. A tab hidden for 2 minutes (`term_park_after`, in seconds) closes its terminals'
sockets, so the server stops sending what nobody sees; back in view each connects again at once, and tmux draws the
screen as it is. When tmux copies a selection (OSC 52) or the browser copies one, the pane says **Copied**, quietly, in
its corner.

Each session in `/api/state` carries what it is doing now. The hook (`hub_event.py`) records the tool that starts
and ends, the turn's start, a compaction and an API failure in the session's event file; the rest is read from the
transcript (from where the last poll stopped), git and lsof. git and lsof run in the background and the poll takes
their last answer, so a slow folder never slows the page. Fields that can't be known are null, never "working".

```
s.activity  {tool, target, since} | null   the tool running now, or the last one this turn (target: a path from the
                                           session's folder, a command, a pattern, a page)
s.turn      {since} | null                 when the current turn started; only while working
s.orb       working | reasoning | searching | using | compacting | background | waiting | idle | retrying
            reasoning while Claude's spinner says it is thinking, working while it writes or between steps, searching
            for a read or search tool, using for any other, background once the turn ended with agents or shells still
            running, retrying while the API retries (the spinner's "retrying in 4s · attempt 3/10") and for an error;
            waiting when it needs you; idle otherwise
s.state     also "error", with s.error: one sentence ("The API stopped this turn: 529 Overloaded.", "Claude stopped
            while it was working, and its process is gone.")
s.context   {used, limit} | null           tokens in the last reply's usage; 1M for current models, 200K for Haiku 4.5 and older
s.changes   {added, removed, files} | null against the last commit, staged or not, new files' lines included
s.ports     [int]                          what processes in the session's pane listen on (not Claude, not its shell)
s.retry     {said, attempt, of}            only while the API is retrying
```

**Is it alive.** A Claude session runs under its pane's `zsh -c "claude …; exec zsh -l"` (tmux runs it in its default shell). Once the shell has taken the
pane over, Claude is gone; if the hooks last said it was working or asking, that is an error, not "working". Esc stops
a turn without the Stop hook, so a "working" the hooks left behind is checked against Claude's own status file
(`~/.claude/sessions/<pid>.json`): idle since after the last event, with nothing on screen still running or asking,
reads as finished. **Clear** marks the error seen; the session reads idle again (or "Claude isn't running").

A permission answered leaves no hook until the tool ends (approved) or the agent's next step (denied), and a subagent's
prompt, asked after the turn ended, leaves no spinner when it goes either. So a "needs" reads answered as soon as the
dialog is gone and either Claude's input box is back on screen or Claude's status file has moved on from `waiting`
(Claude Code writes `waiting` while any dialog of its own is open, and `busy` or `idle` the moment it is answered,
whether in the terminal or from the phone through Remote Control). It is never answered while that status says
`waiting` or a dialog is on screen: a second prompt waiting in line takes the box's place at once. A PermissionRequest
gets 1.5 s first, the time its prompt takes to draw; the Notification that follows comes only once the prompt has been
shown a while. Answered, the session is working again (the footer's "esc to interrupt", or Claude busy with its turn),
or back in the background, or done. When Claude's status said it, the hub writes it into the session's event file too
(`resolve_needs`), so a later `waiting` that is no prompt (a `/model` picker you open while the approved tool runs, which
Claude Code reports as `waiting`, "dialog open") never brings the old prompt back. The hook keeps each subagent's open
prompt by `agent_id` (`asks` in the event file): the agent's next hook of any kind clears its own (`PostToolBatch`,
which comes at once when you deny it, included), another agent's step leaves it open, and while one is open the turn's
own Stop, which often lands just after its agents asked, doesn't take the need away. A prompt you send clears them all. Measured on 2.1.330: a subagent's prompt cleared 0.2 to 0.4 s after the answer, where
it used to wait for the tool to end (12 s for a `sleep 12`). A subagent's own
tool calls carry its `agent_id` and change only the event's `sub`, never the session's turn or tool. Claude Code 2.1.330
starts agents in the background, so a turn can end (Stop, with `background_tasks`) while one still works: the session
stays working, orb `background`, until SubagentStop takes the last one away. The screen is read only from Claude's own
lines: the input box (its top rule carries the session's `--name` since sessions are named), the footer under it (and
under that, while agents run, their list: "⏺ main" and a row each, which is no part of the footer), and the spinner line
above it; `tests/screens/` holds captures from 2.1.330, and of questions from 2.1.346 (`ask-*.ansi`), which writes their
steps after "Ask" ("Ask  Layout ✔   Parts   Submit"), without boxes, and its key hints in lower case. Both are read.

**A pane's head.** Two rows, each about one thing. The first is the session and the pane: its title, its project as a
pill and its folder, then `⋯` for the session and, after a rule, what moves the pane: add or arrange, fill the split (or
show every pane again), and close. The second, the strip, is what happens in it and how to see it: the orb, what it's
doing to which file, the turn's time and `esc` Stop (sends Esc), then the crew's pill and Chat | Terminal | Crew at its
end, just above the body they switch. It says Needs you with the question, Asks you with the question a finished turn
ends on, Error with its sentence and Clear, and Done (Idle once you've seen it) with the last thing Claude said and
**Review N files**, the uncommitted changes in its folder. It keeps its height, so the terminal never resizes as turns
start and end, and the dot stands down while it shows. Mode, model, the scratch terminal, Rename and the phone are in
`⋯`. In a split only the pane you're in, or point at, shows its controls.

As a pane narrows, parts give way in a set order instead of squeezing the title: below 900px the folder and the crew
pill's words; below 760px the tabs' words (their icons stay, with their names for screen readers) and Stop's `esc`;
below 560px what Claude is doing to which file, the loop's countdown and the goal, the project's width, and splitting
(into `⋯`); below 420px filling, the turn's time and all of the crew pill but its count, and the chat's message box
takes the whole width with its buttons under it; below 360px the project's name (its mark stays) and the tabs (into
`⋯`); below 300px the project moves to the second row, and leaves the head where the crew pill shares that row (cut to a
letter or two it would say nothing; the sidebar has it). A session on its own, with the tabs hidden, has no bar above its head.

**Answering from the head.** In Terminal view at a desk, what Claude asks lies over the top of the terminal with up to
five choices as buttons; **More…** opens the whole panel (descriptions, several questions, your own words). It lies over
the terminal and doesn't push it, since a terminal that changes size makes Claude draw everything again. `×` hides it
until the next question. `tests/header_check.py` checks the head and the titles.

**Titles that follow the work.** A new session is called by the first words of your message until Claude titles it. With
each message the hook (`hub_event.py`) adds a line to Claude's context: first, to title the session in 2 to 6 words (48
characters at most) with `hub_title.py`; later, to do so again only if the message changes what the whole session is for.
That costs a few tokens a message and no extra model call. The script leaves the title in `events/<id>.title`, the hub
takes it at its next look, and Claude's own name follows with your next message. Those sessions' settings allow that one
script without asking. A name you give, in the hub or with `/rename`, is kept and the asking stops; **Let Claude keep the
title current** in `⋯` starts it again. Settings > Features > **Titles that follow the work** turns it all off.

**The right panel's rail.** Changes (`+42 −7 · 5 files`, opening the review), Context (a meter, its share of the window)
and Ports, each with Open (on this host, in a new tab) and Stop. Stop asks first, then stops only processes in that
session's pane: never Claude, its shell, this hub, or another session's process; anything else is refused.

**The review.** Over the session's panes: the files on the left, every diff in one scroll, **Viewed** per file (kept
in the browser until the file changes again). git is read only: `diff`, `--numstat`, `ls-files` and `rev-parse`, with
no optional locks, no external diff or textconv driver and no fsmonitor. A file is shown only if git lists it as
changed; a path from the page must be one of those, and git internals, keys and dotenv files are listed by name with no
content. Click a line number (or the **+** beside a line) to comment; **Send N comments** pastes them into the
session as one message, `path:line`, the line quoted, your words, the way Close sends its prompt.

**Peek.** `window.hubPeek(id)` (Space on a sidebar row) opens a popover beside the row, or a sheet on a phone: the
last reply, the choice Claude is showing (in the panel described under **Choices**), or the error with Clear. ↵ sends
the reply box as one paste; a number key answers a numbered question in a reply with the number as the reply. It refuses to paste while something is typed in the session, and a grey suggestion in Claude's input isn't
taken for typing (`typed_now` reads the screen with its colours).

**Choices.** Whatever Claude shows to be answered is read off its screen (`dialog_in` and `menu_dialog` in
`hub_status.py`, with the screen's colours from `capture-pane -e`) and drawn by one panel (`questionPanel` in
`ui/app.js`), in the chat and in a peek:

- AskUserQuestion: its questions as steps (answered ones ticked, the open one marked, "Question 2 of 3"); a step or
  ←/→ opens another. A single choice is a radio group: a tap or its digit picks and moves on. A multiple choice is a
  group of checkboxes ticked here, then sent with **Next** (or **Submit**) at once. Each option's description is
  its second line, never part of its label. "Type something" is a text field, "Chat about this" a quiet link below.
  The last step lists every answer as Claude has it, with **Submit answers** and **Cancel**.
- A permission prompt shows what it would run (the command or the diff) and its options; a field below sends **No**
  with words for Claude (Tab to amend, in the terminal). A plan to approve shows the plan, its options, and
  "Tell Claude what to change" as a field. A picker shows each row's description; a menu without numbers (trust this
  folder) is a row per choice.
- At a desk digits choose (or tick), ↑/↓ move, ←/→ change question, ↵ sends; on a phone every target is 44 px or more.

In the chat the panel is the conversation's last turn, under what Claude said before it asked, and scrolls with the rest
(`.chat-ask` inside `.chat-log`); while it shows, the message box steps aside. The record has the question too: an
AskUserQuestion is a turn of its own (`kind: "ask"`, its `questions` with header, options and `multi`) where it was
asked, splitting the steps around it, and carries `answers` (one per question, from Claude Code's `toolUseResult`, else
read from the result's words) or `declined` once its result comes back. Open, that turn steps aside for the panel, so
there is one place to answer; answered, it folds to one quiet row per question, its header and what was chosen, and
opens to the whole question with the choice ticked. A permission or plan prompt has no turn of its own: it is answered
in the panel and shows afterwards as its step. Numbered options at the end of a reply (`options_in`) are offered as
buttons in the same place, but only when the reply ends on them with its question (just before them, or as the one line
after): a list of steps with more said after it is only a list.

`POST /api/sessions/<id>/answer` presses the keys a person would and reads the screen after each: `{"choice": n}`
(its digit, or ↑/↓ and Enter where a digit would be typed into a text row or can't reach it), `{"choice": n, "text":
"…"}` (the cursor to that row, Tab first for a permission's Yes or No, `C-e C-u` to clear what was there, the words as
one bracketed paste, then Enter once the screen shows them), `{"picks": [n…], "text": "…", "next": true}` (only the
boxes that differ are toggled, then the typed row, then Next), `{"step": i}` (←/→, off a text row first, where they
would move the caret) and `{"row": i}` (an unnumbered row, then Enter). What it sends is refused when the screen
no longer shows that choice. The dialog in `/peek` keeps `question` and `options[].n/.label`, and adds `kind`
(question, review, permission, plan, choice, menu), `steps`/`step`, `multi`, `options[].description/.checked/
.text/.value/.apart/.row`, `text_option`, `next`, `rows`, `cursor`, `review`, `warning` and `detail`.

## What Claude runs beside itself

A session rarely works alone. Claude starts subagents, runs a workflow of many agents in phases, leaves commands and
monitors running in the background, paces itself in a loop (`/loop`, ScheduleWakeup), sets timers (CronCreate), and
works toward a goal that a hook checks (`/goal`). The hub reads all of it from the transcript, and shows it in four
places. Settings › Features › **Crew, Map and your prompt timeline** (`feature_crew`) turns them all off.

**What it reads** (`hub_agents.py`, from Claude Code's own transcript, its `subagents/` folder and a workflow's
`subagents/workflows/<run>/journal.jsonl`):

- **Your prompts, in order.** Each is one of: a prompt you typed, a slash command, an answer to a question, an
  interrupt, a shell line (`!`), a message from another session, a prompt Claude sent itself (a loop's wake-up or a
  timer), or the summary that marks a compaction. A prompt with a picture says so.
- **Helpers**, each tied to the prompt that started it: subagents (Agent, in the background or not), workflows (their
  name and phases from the script's `meta`, their agents and phase from the journal), background commands, monitors and
  timers. A helper is working, done, failed or stopped. Task-ended notices (`<task-notification>`) end it, and a session
  that has ended stops what was still marked as running.
- **The loop**: each wake-up, its reason and the next one. **The goal**: its text and each check the Stop hook made.

`counts` puts a small summary in `/api/state` (`agents.busy`, `flow`, `loop`, `goal`, `failed`), under 2.5 KB per
session. `GET /api/sessions/<id>/crew` (`crew`) returns the whole picture for one session: the lead, every prompt,
every helper with its agents, the loop, the goal and messages to agents. A page asks for it every 2.5 s, and only while
something shows it. For the detail of a point (the phone's story sheet, the page's detail beside the tiles) it also
carries, each optional so an older app ignores it: per prompt the turn's `end` (its last reply), `ran` (the model that
answered it, named with its version), `reply` (Claude's last words in it, 400 characters), `trace` (its newest 60 steps
as one string of trace kinds, `"rrex"`, to stay small over 400 prompts), and for an answer the `question` and when it was
asked (`asked_at`); per subagent its `counts` (`read`, `edit`, `run`, `search`, `other`, over every call), the `files` it
changed (the first 8, with lines added and removed) and `files_more`; per background command or monitor its `command`
(400 characters); and the lead's `models`, each model it ran in turn (`{ran, at}`).

**The strip.** Once a session has helpers, a loop, a goal or a recent failure, a pill sits in its head's second row,
just before the tabs:

- the number of helpers working (a workflow counts once; a timer waiting for its hour is on repeat, not working);
- the number that failed in the last hour, with the error's X. The pill itself stays calm: rose is for the session to
  say it needs you, and a helper's failure is the lead's business (helpers raise no notice and no attention of their own);
- the loop's ring, emptying from its last sleep toward the next wake-up, with its countdown;
- the goal's checks.

The status line beside it keeps at least a few words. The pill gives way with the head: its words below 900 px, the
countdown and the goal below 560, all but the count below 420 (the sheet keeps them all). On a phone the pill sits in the top bar, short (the working count alone, so the title keeps its room; the failed
count or the ring when nothing works), with a 44 px place to
tap, and it is marked on while the crew shows.

The pill opens a sheet. It leads with one pill per helper at work and per one that failed in the last hour, failed first
(the only rose in it), each naming the helper and its state or time, and opening that helper's detail in Crew; on a phone
these stay rows, failed first. Then: on repeat (the loop, timers and the goal), your latest prompts, and done, with
Crew and Map buttons below and a Close button at the top. Its counts are the pill's. A line opens that helper in the
crew, and a prompt takes you back to it. Esc, Close, a click outside or tabbing out closes it, and the keys go back
to the pill. On a phone it comes up from the bottom. While it is open its updates keep the focus where it was.

**Crew.** One more tab beside Chat | Terminal (← → Home End go round the three), once a session has a prompt. Inside,
**Tiles | Map** switches between two ways of seeing the same crew. It is a layer over the pane's body (`.crew-layer`),
so the terminal and the chat stay as they were beneath it and come back at once. Which way a pane showed it is kept per
session (`crewBy`) and comes back after a reload; the tab opens the way you last used. Esc in it goes back to the
conversation, with the keys on its tab (an open detail closes first). On a phone, and in a pane 360 px wide or less, it
opens from the sheet and the ⋯ menu instead of a tab.

- **The timeline** runs along the top. It has one point per prompt, shaped by kind: a square for a prompt, a bar for a
  command, a diamond for an answer, rose for an interrupt, a ring for what wasn't you, a hairline for a compaction. A
  ring and "+N" mark a prompt that started N helpers. Hover or focus shows the prompt's card (one card, outside the
  scrolling line, so nothing clips it); on touch the first tap shows it and a second goes back. A click takes you back
  to the prompt in the chat, scrolled into view and marked for a moment (still, with reduced motion), and a **Back to
  the crew** button at the top of the chat returns you to the crew as you left it, for 20 s. A prompt older than what
  the chat has loaded loads earlier turns first; one older than the record says so. Redrawn, the line stays where you
  scrolled it unless it was at its newest end.
- **Tiles**: Claude itself (what it is doing, or its last words when idle, its model and last steps), the loop with its
  ring, the goal with its checks, and timers (on repeat, with the loop's icon), then working now (each running workflow
  as a group with a phase bar and its agents under their phase, then the other helpers) and done (folded after 8, or 3
  when small). A tile's title is its one button, stretched over the tile, so the `#n` chip of the prompt that started
  it is a control of its own. It opens the detail: now, what it reported, what it was asked. The detail sits beside the
  tiles, or over them when small (its Close takes the keys), and Esc closes it.
- **Map** lists your prompts with what each started beside it. A workflow's phases run left to right, and the loop and
  the goal sit beside Claude. Where the tiles have 720 px or more it draws lines from each prompt to its helpers (an
  image behind the boxes; the order carries the meaning). Below that it is an indented list, Claude first.

The tiles size themselves by their own room (`.crew-main` is the container): xl from 1100 px, l from 720, m from 420, s
below, so an open detail beside them never crams them. One pane gets five columns, half a screen three, a quarter one
or two, a phone one. The layer's own width decides where the detail goes. Every redraw keeps the focused control (found
again by its `data-id`, `data-n` or `data-key`) and draws only when the data changed, so nothing replays an entry
animation. A helper that finishes or fails is said once through the polite live region; the countdowns never are. The
crew's countdowns tick from their own attributes (`data-crew-until`, `data-crew-since`, `data-crew-ring`), apart from
the hub's turn clock.

**Not open.** A sidebar row's subagent line (`feature_subagents`) also counts a workflow, background commands and
monitors, and shows the loop's countdown. Its rows link to the session's Crew view, or its Map for a workflow.

**What each prompt changed** (`hub_turns.py`, Settings › Features › **What each prompt changed**,
`feature_prompt_changes`). From the transcript only: every Edit, MultiEdit, Write and NotebookEdit between one prompt and
the next whose result came back without an error, plus a subagent's edits, which count for the prompt that started it
(a workflow's agents don't). The reader (`hub_agents`) keeps counts and the byte offsets of each edit's call and result,
never the text, so it stays as cheap as the rest of the digest; `GET /api/sessions/<id>/turn?n=<prompt>` reads those
lines again and builds the diff: Claude Code's own `structuredPatch` (exact, with line numbers as the file was then),
all lines added for a Write that made a file, or, with neither, the hunks rebuilt from `old_string` and `new_string`
with no line numbers, said in the sheet. Counts add up each edit, so a line changed twice counts twice; the sheet shows
each edit in turn ("edit 2 of 3"). A shell command can change files too, but the transcript can't say which: a turn
that ran a command that isn't plainly read-only (`hub_turns.may_write`) says so in the sheet's footnote, and nothing is
guessed. Files the hub never shows (`.env`, keys, `.npmrc`, `.netrc`, `credentials*.json`, `secrets.*`, `*.tfvars`,
`id_rsa`…: `hub_diff.hidden`) are named with no text. Where it shows: one quiet line in your prompt's bubble in the
chat and the record ("2 files +7 −1", its counts in the faint colour until pointed at), only when the prompt edited a
file, and one line in the timeline's card. Neither says "commands". A prompt older than the oldest edit the reader
kept says nothing rather than a short count. The line opens **What this prompt changed** over the conversation, under
the pane's head: the whole pane up to 1100 px wide, as a dialog with the chat under it inert; a 760 px region beside
the chat in a wider one; the screen's width on a phone with the files folded. A long path's folder gives way with an
ellipsis and the file's name stays whole; under 600 px both wrap. Esc closes it wherever the focus is (a click on its
text included) and gives the keys back to the line, and the page's letter keys wait while it's open; switching to
Terminal or Crew closes it. Off in Settings, the server neither counts nor serves it. It never reverts, snapshots or
touches git. `tests/promptdiff_check.py`.

## What a session shares

Links and file paths on screen are clickable, including ones wrapped across two rows. In the chat they show inside the conversation (see The chat). Paste or drop a file into a
terminal to share it with Claude.

**The viewer.** Everything a session shares opens in one dark, full-screen frame, with the file's name, time and size
at the top left. An image fits the screen; `+` `-` (or the buttons, a pinch, ⌘-scroll) zoom, `0` fits and `1` is actual
size, a drag pans, a double-click zooms where you clicked, and past 200% the pixels stay square so you can check
alignment. ←/→ (or a swipe on a phone) and the filmstrip move through all of the session's images, whether you opened
one from the terminal, the Shared panel, a pasted image in a record, or the picture that pops up when a new one
arrives (over a terminal; a chat shows it in the conversation instead). Video, audio, PDFs and text (with line numbers) open in the same frame. `esc` closes it.

**Hover cards.** Resting the pointer on a path in a terminal shows what it is: an image's picture, size and pixels; a
text file's lines, size and first lines; when it changed and where it lives. Resting on a link shows its card: title,
description, site and picture, as the page describes itself.

**The Shared panel** lists the chat's images, files, audio and links, read from the transcript, as a timeline, newest
first: one time per turn, images as a row of thumbnails (small copies made once with `sips` and kept under the hub's
state folder), the rest one row each. A link shows its title and icon once its card has been fetched.

Only a session's project, its uploads, the Claude scratch space, Downloads and Desktop can be opened, never keys, dotenv
files or git internals. Local files open sandboxed.

**Remote images and links.** The page never loads anything from the web: its policy is `img-src 'self' data:`, because a
chat could otherwise send data out through an image address. Clicking a link opens it in a new tab. A link's card is
fetched by the hub (`hub_preview.py`), and only when you rest the pointer on that link (350 ms) or focus it: never
because a link appeared in a transcript, and never for the list in the Shared panel, which only asks the hub which
cards it already has (`/api/preview/cached`, which fetches nothing). The card's picture and icon come through the hub
too (`/api/preview/image`), and only pictures a fetched card named. Every fetch, at every hop of a redirect, keeps to:

- http and https only, on ports 80, 443, 8080 and 8443, with no name or password in the address;
- the name is resolved by the hub and every address it gives must be public: nothing on this Mac (loopback), the home
  network (private ranges), link-local (cloud metadata), multicast, reserved space or the tailnet's `100.64.0.0/10`,
  IPv4 hidden in IPv6 included. The connection goes to the address that was checked, so a second lookup can't swap one in;
- two seconds for the whole fetch, at most 512 KB read (a page is read up to that point; a bigger picture is refused),
  web pages only for a card, and PNG, JPEG, GIF, WebP and ICO pictures checked by their first bytes (never SVG);
- no cookies, no referrer, and a User-Agent (`Mozilla/5.0 (compatible; LinkPreview)`) that names no one.

Cards are kept for a week and refusals for ten minutes, under `previews/` in the hub's state folder. A request for a
card from another site in the browser (`Sec-Fetch-Site: cross-site`) is refused. A card does still tell the page's
owner that your Mac looked at that address, once, when you pointed at it.

## Artifacts

Everything a session made that you'd want to look at, opened in the hub (Settings › Features › **Artifacts**; off, the
hub is as it was). `#/s/<id>/artifacts` lists a session's, `#/p/<project>/artifacts` (the project's **Artifacts** tab)
every session's in the project, and the side panel has the same list. The session's right panel links to it:
**Everything it made**. `hub_artifacts.py` is the server's half.

**What counts.** Read from the transcript and its subagents', newest first: files it wrote (Write, Edit, MultiEdit,
NotebookEdit); files a shell command wrote, when the command says so (`>`, `>>`, `-o`, `--output`, `tee`, the target of
`cp` or `mv`, after a leading `cd`) and the file changed after the command started; files handed over with
`SendUserFile`; pages, pictures, media and data it named in what it said, inside its folders; and pages it published:
a claude.ai artifact, a deploy on a known host (Vercel, Netlify, Cloudflare Pages, GitHub Pages and the like), or a
URL a tool with deploy, publish or artifact in its name answered with. A file is one row, at its latest version, with
how many times it was written; only while it is still there; never a key, dotenv or `.git` file. A project's list
merges its sessions' and names the session each came from. The hub's home project (see "Hub sessions") lists its
hub-wide sessions' artifacts too, since the page shows those sessions under it: each such row carries the hub mark, the
viewer says Hub-wide, and typing "hub-wide" in the filter finds them. With no home project they stay on `#/p/@hub/artifacts`
alone, as before. Only the list changed: a file's bytes are still served by its own session's rules.

**The viewer.** A list with each kind's mark, the name, where it is, and how long ago; filter by kind or by typing.
Beside it, at a desk, the one picked: an HTML page in a sandboxed frame, markdown in the hub's own type, pictures
(the hub's zoom viewer on a double-click or Zoom), SVG only as a picture, PDFs in the browser's viewer, video and audio
with their players, CSV and TSV as a table, JSON and JSONL as a tree that folds, code with line numbers and light
highlighting, other text as text, and a published link as its card. Its actions: open in a new tab, download, copy the
path (or link), **Show in chat** (the session's conversation, opened at the latest turn that made it, lit for a moment)
and, for a page while the browser is on, open it there. ↑/↓ (or j/k) move and show, ↵ moves into the viewer, Esc goes
back. On a phone and in the side panel it is one column: the list, then the one picked full screen with a back button;
the phone's own back works too, since the pick is in the hash. While the page is open the list is read again when a
session moves (the push stream) and every few seconds besides, and the file on show reloads when it changed on disk,
saying **Updated**.

**Safety.** A file's bytes come from `/api/sessions/<id>/raw/<its absolute path>`, and only when the session listed it
or it is inside the session's own folders (the project's folders, the session's folder or worktree, its uploads): no
`..` or `.` segment, no secret-looking name, no folder the hub never serves, at most 200 MB, read in ranges. Text for the
viewer is at most 2 MB, and says when it was cut. Each answer has its own type and `nosniff`. An HTML page comes with
`Content-Security-Policy: sandbox allow-scripts allow-popups allow-downloads allow-modals` (never allow-same-origin),
`connect-src 'none'`, `form-action 'none'` and `frame-ancestors 'self'`, and the viewer's frame has the same sandbox:
the page runs in an opaque origin of its own, even opened in a tab, and can load its own folder's pictures and styles
and web assets but can't fetch anything. Everything else is sandboxed with no script. The hub refuses every other
`/api` request that comes from such a page or another site (`Origin: null`, or `Sec-Fetch-Site` cross-site or
same-site), so nothing a session made can read the state or type into a terminal. On a hub with a key instead of a
login (this Mac only), the hub's cookie stays with the hub's own pages, so a page's own pictures don't load in the frame.

## Remote Control

A session's title is `<project> · <title>`, in the hub and in Claude: every Claude session starts with
`claude --name "<title>" --remote-control "<title>"`, so the Claude app's Remote Control list, the `/resume` picker,
the terminal title and the hub all say which project a session belongs to. The project is its display name (`Hub` for
hub sessions); a title that already starts with it, like `my-app 9484`, is used as it is, and the name is cut to 60
characters. A rename gets the project in front too. Where the project is said just before the title (the session's row
under its project in the sidebar, the crumb after the project's) the title leaves it out. Resume and **Connect phone** use the same name, and a rename sends `/rename` to a running session. The phone link comes from
`bridgeSessionId` in `~/.claude/sessions/<pid>.json`, a Claude Code file with no documented format, so a future
version could move it. If a session isn't connected, its title bar shows **Connect phone**.

**Code Mode** (the checkbox beside the worktree one in More options) starts a project session with
`CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1` in its environment, Claude Code's switch for its experimental
[Code Mode](https://code.claude.com/docs/en/code-mode). Code Mode refuses to start with Remote Control, so such a session
starts without `--remote-control` and can't connect a phone. It's kept in the session's meta, because Claude resumes a
Code Mode session only with the variable set. The first Code Mode session on the Mac asks once, in its terminal, to
confirm. Hub sessions never use it.

Dreams run with `claude -p`, which has no interactive session, so they don't appear on the phone.
**Apply** opens a normal session, which does.

## The browser and the device preview

A session's dev server listens on this Mac's loopback (`localhost:5173`, say). From a phone, "localhost" is the phone,
so the hub brings those pages to you. **Browser** (`#/browser`, `#/browser/<session>`, a session's ports in its right
panel, or ⌘K) has an address bar with back, forward, reload, **Copy link** and **Open in a new tab**. Focus the
address, or open it empty, for one tap to what the session printed (`http://localhost:…` in its screen and transcript)
and its own ports, then every web server of yours listening on loopback (`lsof`, three seconds at most, kept five; each
asked once for its page's title, so a database or Claude Code's own ports aren't offered, nor another hub). Another feature opens an address there with `hubBrowser.open({url})`, or `#/browser/<address>`. It keeps
the last address per session in this browser. A server that isn't running gets a card that says so and opens the page
once it starts. An https site is framed as it is when it allows that; one that refuses (`X-Frame-Options`, or
`frame-ancestors`, read by the hub under the link cards' guards) gets **Open in a new tab** instead of a blank frame.

**Device preview** (`#/preview`) shows the same page in an iPhone (390 × 844), a small phone (375 × 667), an iPad
(820 × 1180), a laptop (1440 × 900) or a size of your own, side by side at a desk, all at one scale that fits (or at
100%, to scroll), each with its own rotate and reload, and **Reload all**. The devices keep in step: a link followed in
one is followed in all. On a phone it is one device at a time, with a picker. Both are side panels too
(`addPanel`, ids `browser` and `preview`), and each has its switch in Settings › Features (`feature_browser`,
`feature_preview`). Off, nothing of them is left: no route, panel, Go to entry or Health row, the session's ports open
`http://<host>:<port>` in a new tab as before, the API answers 404 and the hub's page has its old policy, word for word.

**How a page gets to you.** The pages come through a second listener of the hub's, on its own port
(`HUB_PREVIEW_PORT`, the hub's port + 1), which is a different origin from the hub's: a page there can never call the
hub's `/api` or open a terminal, and the hub refuses any API request from it (its Origin, or `Sec-Fetch-Site` other
than same-origin). The listener runs while either switch is on and stops when both are off.

- The hub page asks the hub for a ticket for one port (`GET /api/browser/ticket?port=`): signed with a secret made at
  each start, for two minutes, for that port only. The frame opens `/__hub/go?port=&path=&t=` on the listener, which
  sets two HttpOnly cookies, a pass (who you are, twelve hours) and the port, and redirects to the path. Every request
  at the root then goes to that port, so the app runs at `/` as it does on localhost: its router, its absolute links
  and its hot reload work unchanged.
- `/p/<port>/<path>` does the same for an address typed or pasted into a browser's own bar (`Sec-Fetch-Site: none`),
  which is the link **Copy link** gives. A page can't move the listener to another port: only a ticket or your own
  typing can.
- The owner check is the hub's: the Host must be the hub's host, this Mac's loopback or `localhost`; then the
  `Tailscale-User-Login`, or in a key-only hub the key's cookie, or the pass. Writes and WebSockets must come from the
  preview's own origin, and another site can't pull from it.
- Only `127.0.0.1` and `::1` are proxied, on any port but the hub's own (this hub's port and listener, the installed
  hub's and its listener's). There is no way to name a host.
- To the dev server, a request comes from `localhost:<port>`: its Host, Origin and Referer say so, and the hub's
  cookies and your login never reach it. Back come redirects to its own address (kept in the preview; to another
  loopback port, through a ticket the listener signs), its cookies without `Domain` (so they behave as on localhost,
  where every port already shares one set of cookies), its body streamed as it comes (large files, server-sent events),
  and WebSocket upgrades, piped both ways, which is hot reload. Its own `X-Frame-Options` and `frame-ancestors` are
  replaced by one that lets only the hub frame it. A page asked for as a document comes plain, and a small helper goes
  in after its doctype: it tells the hub the page's address and title, and goes back, forward or reloads when asked.
- One port at a time per browser: opening another port moves every frame of that browser there, and a frame left on
  the old one says so, with Reload.

**On the phone, once.** The listener is on loopback like the hub, so Tailscale has to serve it, one time, on the Mac:

    tailscale serve --bg --https=<preview port> http://127.0.0.1:<preview port>

with `<preview port>` your hub's port + 1 (8492 for the installed hub on 8491), or your `HUB_PREVIEW_PORT`. The hub
never runs it. Until it is done, Settings › Health says the phone can't reach the preview yet, with this command built
from your config, and the browser on a phone says the same in place of a page. At a desk on this Mac the browser works
before that: when the hub's own address for the preview doesn't answer, it uses the listener's loopback address, its
pass kept as a partitioned cookie (Chrome; Safari keeps no cookie for another site's frame, so add the mapping there).
A dev app's own sign-in cookies may not stick in that frame either; with the mapping they do.

## Settings

**Settings**, the labelled row at the foot of the sidebar (of the drawer on a phone, `g ,`, ⌘, or Go to), opens
one page, a section at a time, in three groups: You (Appearance, Notifications & sound, Keyboard), Sessions (New
sessions, Sidebar & navigation, Dream Catcher, Features) and System (Health, Access, About). A count on the row says how
many problems Health found. Features lists its switches under four headings (Sessions, Sidebar & inbox, Terminal,
Pages & memory; `FEATURE_GROUPS` in app.js, the keys unchanged); the status ring, a preview of how marks look, is in
Appearance. On a phone `#/settings` is the list, and each section a page under it with Settings to go
back. Notifications are switched on for a device in Notifications & sound; Home asks once, at its side, while a
browser has never been asked.

What is set there is the same on every device: it is kept in `config.json` under `"settings"`, and only there. Each
setting is named in `SCHEMA` in `hub_settings.py`, with its kind, its choices or range, its default and the words the
page shows; the page is built from it. `GET /api/settings` gives `{values, schema, defaults}`, `PUT /api/settings`
takes the names to change. A write checks every value against the schema (an unknown name is refused with a
did-you-mean), changes the `"settings"` key and nothing else, keeps the file's other keys and indentation, and
replaces the file whole at mode 600. `login`, `origin`, `port` and `key` are never read or written there: Access shows
the first three, and install.sh changes them. The file is read again whenever it changes, so a change made on the page
or by hand applies at once.

In the page every control saves as soon as it changes and says Saved beside itself, or why not. The page fills
`SETTINGS` and fires `hub:settings` on `window` after each change; every feature reads its own setting with
`pref(name, fallback)`, the fallback being what it did before there were settings. Appearance previews as a slider
moves or a colour is pointed at, and Cancel changes puts back what it was when you opened the section.

New sessions: a project keeps the mode, model, effort and Code Mode its last session started with, on the server
(`<state>/projects/<name>.start.json`), and that wins. Where a project has none, the composer starts from the defaults
in Settings, and where those are empty, from what the browser remembered before. A start that names nothing (a
script, Open Claude) takes the defaults on the server. **Use these everywhere** makes every project forget its own
choice. The model list there replaces the built-in one in every picker; a session can start with any model in it.

**Launch presets** (Settings › Features › Launch presets, `feature_presets`; the list is the `start_presets` setting,
so every device has it and only the person writes it, through `PUT /api/settings`). A preset is a name and a set of
what New session already offers: mode, model, effort, worktree on or off, Code Mode. Nothing new is offered. On the New
session page (not a hub-wide one, not a plain terminal) the presets are a row of chips above Mode, shown only when there
is one. The chips are a radio group (one Tab stop, arrows move the choice); a chip is on while the choices below are
exactly its own, and choosing it sets them, nothing more: the project keeps them as its last-used choice only once Start
starts a session with them, and a mode of Skip permissions still meets Claude Code's own question. A preset whose model
the picker no longer offers says so under the chips and leaves the model as it was. **Save as preset**, at the end of
the extras row, names the current choices in place (Enter saves, Esc puts the link back); it steps aside while the
choices are a preset already, says "8 presets is the most" once there are eight, and it is the only trace of the
feature for someone with none. A preset that skips permissions carries a warning mark before its name and the rose edge
warnings carry, on its chip and its row. Settings › New sessions › Presets renames,
reorders, deletes (no question: the toast's Undo, for 6 s, puts it back in its place) and makes one the default: New
session then starts with it, over the project's last choice, and a line under Mode, Model and Effort says the default
preset decides them. The
server refuses a default that skips permissions, two defaults, two names alike (case aside), over eight, or a mode,
effort or model id New session can't use; a model is checked for its form only, so a preset outlives a change to the
model list (a model the picker no longer offers falls back to the first). On a phone the chips are one row that
scrolls sideways, each 44 px tall, and the edge with more chips past it fades. `tests/profiles_check.py`.

The Dream Catcher's switch is kept in its own file, `<state>/dream-catcher/settings.json`, as its page writes it;
Settings writes the same file, so there is one switch. `"dream_catcher_auto"` at the top of the config is only the
starting point before the switch is first used, and Health says when the two disagree.

Health lists what is wrong with the config and whether Claude Code, tmux, the hub's hooks, the kit and the launchd job
are in place, each with a fix. **Helpers in worktrees** says whether a helper Claude Code starts in a worktree of its
own can reach memory and starts from your commit, in every project: "They reach memory and start from your commit.
Proven with Claude Code 2.1.351." Hub sessions carry both settings themselves, so what it finds is about sessions started
outside the hub, and about worktrees that already exist with no link: "In tidepool, helpers started outside the hub can't
reach memory and start from the default branch, not your commit. Hub sessions are fine." (only the half that fails is
said; three projects or more are counted, with at most three names), and "2 worktrees of tidepool have no link to memory.",
with the kit's sync of every such project as the fix. A state the sync can't mend (settings that aren't JSON, a value of
the wrong type, a worktree's `memory` that is a folder, a link elsewhere or dangling) gets one short sentence of what to
do by hand. A repo whose own settings choose another `baseRef` keeps the row OK: "atlas-notes chose otherwise: outside the
hub, its helpers start from the default branch." When the installed Claude Code differs from the one the kit's
`tests/test-worktrees.py` last passed with, the row stays OK, says only "The settings are in place." and both versions,
and gives that test as the fix (nothing is known to be wrong, only unproven); the Settings nav counts a cross only. The
words follow `docs/design/orchestrator/spec.md`. It reads settings files and runs no git (the kit's `worktree_context.py
check`), and leaves out repos listed as `no_vcs`. `tests/worktree_health_check.py` checks it offline. `python3 hub/server.py --check` prints the same in a terminal and exits 1 when
something is wrong. About shows the version and the branch followed, checks for updates, and lists what changed since
the version you last saw; after an update a banner offers it once. The server keeps the commit it started from
(`running.json`): when its clone has moved on and the hub's code with it, the notice offers the restart, and `update.sh`
reads the same file to know whether one is due.

Home shows a small checklist the first time the hub finds no settings, until you dismiss it.

## Roles

A role is a way of working that an orchestrator can hand part of a job to: what it cares about, its steps in order
(each with what it must produce, and after it a gate: carry on, check a list, or wait for you), what done means, the
skills it brings, and its model, effort and tools. One set serves the whole hub; a project can have its own version of
one. `hub_roles.py` keeps them and answers `/api/roles`; Settings › Features › **Orchestrator and roles** (a trial, on)
switches it. Off, every `/api/roles` address answers 404 and nothing is read, seeded or written; your roles are kept.

**Where they live.** Beside the instance's `config.json`, so a second instance has its own:
`roles/<id>/role.json` (the role now), `roles/<id>/versions/<n>.json` (every version whole, with when, why and where it
came from: you, a reset, a copy, a proposal, or the hub's seed), `roles/<id>/projects/<project>.json` (a project's own
version: only the parts that differ) with its own versions in `roles/<id>/projects/<project>/<n>.json`, and
`roles/removed/<id>~<ms>/` (a deleted role with its history, which Undo brings back). The first use seeds the four
starters in `hub/roles/` (Designer, Coder, Researcher, Reviewer), as drafts. A role stays a draft until you save a
change to it; a reset to the starter makes it one again. A starter you delete stays deleted until you press Add the
starters.

**Every write is yours.** Saving the page's gathered edits, reset, going back, duplicate, delete, undo, setting,
clearing or going back on a project's own version, and copying an agent file each ask `the_person` and are written to
`person-actions.jsonl`. Every change to a role or to a project's own version makes a new version of it (clearing a
project's version too), so each can be undone; delete keeps the whole folder. A save carries the version it was made
on and is refused when the role has moved on since (a project's version may carry its own `base` too).

**What the hub wrote, and what it didn't.** Each version the hub writes is recorded in `<state>/roles-ledger.json`
with an HMAC made with `<state>/roles-key` (made once, mode 600), over the file's bytes and its place. A version file
that isn't recorded, or whose bytes or place differ, wasn't written by the hub, however it looks; so is a `role.json`
or `projects/<project>.json` that isn't the last version the hub wrote. Either is "changed outside the hub": said on the
role (`outside`, and its version in History as "Changed outside the hub"), on a project's own version
(`projects.<p>.outside`), in the list, in Health (a cross), and in a session's snapshot. It is never put right quietly:
Keep makes the change a new version, Go back a version replaces it, and until then a save is refused. What the page
may offer is `outside_can: {keep, back}` (null when nothing was changed outside): `keep` is true only when the file
is there and keeps every rule, `back` is the last version the hub wrote or null; `projects.<p>.outside_can` is the
same with `keep` always false (a project's own version is put right by going back, a new write or a clear). A session always
starts with the last version the hub wrote, checked again by every rule as it is read; a project's own version that
was changed outside the hub, can't be read or breaks a rule is left out and the role runs as it is everywhere. Every
role or project version a snapshot leaves out, for any reason (none the hub wrote, a rule broken, turned off), is in
its `dropped` list with why. The first time a hub keeps the record, the versions already on disk are taken as its own,
once, and that is written to `person-actions.jsonl`; if the key and the record are later removed together, nothing on
disk is taken as the hub's until you keep or go back. Sessions the hub starts should be refused the roles folder, the
key and the record by deny rules. What this can't do: a program running as you can read the key and record a file of
its own as the hub's, and that is detected by nothing; this catches ordinary edits made outside the hub, not that.

**Checked on every write**, each refusal one sentence naming the part: the id (a slug, not a name the hub, Claude Code or
an agent file already has), text sizes, step ids (unique), gates (`go`, `check` with its list, `wait` with an optional
condition such as "the plan is large"), skills (never both Always and May use), model, effort, tools, and the size
limit: the role's own text (what it cares about, its steps and done means, without skills or the hub's lines) may be
at most its `limit`, 8,000 characters by default. A role that may use skills needs the Skill tool: when its tools are
listed without it, the hub adds it and says so.

**Skills.** `skills()` is the one inventory, which Brief's playbook reads too: yours (`~/.claude/skills`), a project's
(`.claude/skills` in its repos) and plugins' (`~/.claude/plugins/installed_plugins.json`, each plugin's
`skills/<name>/SKILL.md` in its install folder under `plugins/cache`, named `plugin:skill`; one installed for a project
only counts in that project). Each with where it is from, its description and its words ("about 1,900 words"). A skill
is read by its name from the inventory, never by a path. A skill a role names that isn't installed is never silent:
it is in the list, on the role, in what it receives, in the session's snapshot (`missing`), and a note in Health.

**Agent files** in `~/.claude/agents` and a project's `.claude/agents` are listed as they are and never written. Copy
one into a role: its text becomes what the role cares about, with one step, as a draft.

**Compiled for a session.** `snapshot(project, mode)` gives the run (`hub_orch.py`) each role as Claude Code's agent
definition for `--agents`: its "use it when" line as the description, and a text with its steps in order, what each
must produce, how to record it (`hub_step.py done … --run {run}`; the run's start hook hands over the run id), how to
stop at a "wait" step (`hub_step.py wait … --proposal <file>`, then end the turn and say nothing is decided), the list a
"check" step goes through, done means, the skills it may use, and how to hand over (files, not summaries). Tools are
cut to the session's mode (in plan mode nothing that writes); a role with no write tools is refused Write, Edit and
NotebookEdit outright, because Claude Code ignores a helper's own permission mode in auto, accept-edits and bypass.
Only a role marked so (the Coder) works in a worktree of its own. Claude Code's own `memory` field is never set.
Besides `roles`, `agents`, `isolated` and `missing`, a snapshot has `outside` (roles changed outside the hub) and
`dropped` (`[{role, what: "role" | "project", project?, why}]`: a role left out of the team, or a project's version
left out while the role stays).
`wish(ids)` gives the "use it when" lines of the roles ticked in Brief.

**What it receives** (`GET /api/roles/<id>/receives?project=<p>`) is the exact text a role starts with there, in
parts: the role's compiled text, each Always skill whole, the principles and memory the kit's `SubagentStart` hook
prints for that project (its own `scripts/memory_context.py`, a file inside the project's checkout, run with the hub's
own interpreter rather than one found on PATH, as the hook would run it; or "this project has no memory kit"), Claude Code's own system prompt (named, not shown: the hub doesn't change it), and the task (written by
the orchestrator at launch).

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/roles` | | every role, the agent files, what was deleted lately |
| GET | `/api/roles/<id>?project=` | | the role, history, each project's differences, room, missing skills, a change made outside |
| PUT | `/api/roles/<id>` | `{base, role, why}` | one new version |
| POST | `/api/roles` | `{role}` | a new role |
| POST | `/api/roles/<id>/duplicate` | `{id?, name?}` | a draft copy |
| POST | `/api/roles/<id>/delete`, `/restore` | | kept in `removed/`; brought back |
| POST | `/api/roles/<id>/reset` | `{base}` | the starter, as a new version |
| POST | `/api/roles/<id>/back` | `{version, base}` | that version's content, as a new version |
| POST | `/api/roles/<id>/keep` | | a change made outside, kept as a new version |
| POST | `/api/roles/<id>/project`, `/project/clear`, `/project/back` | `{project, role?, why?, base?, version?}` | a new version of a project's own version, and what differs |
| POST | `/api/roles/starters` | | the starters that aren't there |
| POST | `/api/roles/copy` | `{path, id?, name?}` | an agent file copied into a role |
| GET | `/api/roles/skills?project=`, `/skills/read?name=` | | the inventory; one skill's text |
| GET | `/api/roles/agents?project=`, `/agents/read?path=` | | the agent files; one's text |
| GET | `/api/roles/<id>/receives?project=&mode=`, `/compiled?project=&mode=` | | what it receives; its agent definition |

`tests/roles_check.py` checks all of it offline, with a home folder, projects, skills, a plugin and agent files of its
own (`/usr/bin/python3 tests/roles_check.py`; it sets the six variables of a throwaway second instance itself).

**The page** is Settings › Roles (`#/settings/roles`, `g r`), drawn by `ui/roles.js` and `ui/roles.css`. The list shows
each role with its mark, when it is used, its little line of steps and its version, then the agent files with Make it a
role. A role's page (`#/settings/roles/<id>`, or `…/<id>/skills`, `/receives`, `/history`) reads as its line of steps,
where "Waits for you" cuts the line. Text is changed where it is, and a step's handle opens what happens after it and its
skill. Edits gather on this device (`localStorage`, `hub.roleDraft.<id>`) until **Use them** makes one version; a newer
version or a change made outside is said in the bar with its way out. Keys: on the list `j k ↵` and `n` (a new role);
on a role `e` (change the text in focus), `j k` (the steps' handles), Space on a handle to lift it, the arrows to move it,
Space to drop it, Esc to put it back, and `⌥↑ ⌥↓` to move a step without lifting it. While the feature is off the entry,
the address and `g r` are gone and the page asks the server nothing. `tests/roles_browser_check.py` drives it in
headless Chrome against a second instance (`HUB_CDP_PORT`).

## Orchestrator

An orchestrator session is a project session that leads a small team of roles: it proposes a plan, you approve it,
and Claude Code runs the roles as its own helpers. The hub runs no agents, queue or messages of its own: it writes
files, adds two flags to the command, and checks each step with hooks. `hub_orch.py` (the session's folder, the
person's decisions, evidence, `/api/orch`), `hub_plan.py` (the plan: validated, versioned, small or not, overlaps),
`hub_step.py` (the script a role runs to record a step, open a gate or record a review finding), `hub_gate.py` (the
hooks) and `orchestrator.md` (the orchestrator's text). Switched by Settings › Features › **Orchestrator and roles**.

**Start.** `POST /api/sessions` with `orchestrator: true`, the ticked `roles` and the `brief` id, one task, never a
shell or a hub-wide session. The hub writes `<state>/orch/<sid>/`: `brief.md` (your words, as typed), `team.json` (the
roles as the session got them), `roles.json` (`{id: {version, name, steps}}`, which the kit reads through
`HUB_ROLES_FILE`), `agents.json`, `orchestrator.md` and `settings.json` (the session's own settings), and the hub's
record of the session in `<state>/orch-ledger/<sid>.json`, outside that folder. It starts Claude with `--settings
<state>/orch/<sid>/settings.json --append-system-prompt-file orchestrator.md --agents "$(cat agents.json)"` and
`HUB_ORCH`, `HUB_ROLES_FILE`, `HUB_ISOLATED_AGENTS`, `HUB_ORCH_SERVER` (where the hub listens: `tcp:127.0.0.1:<port>` or
`unix:<path>`) and `HUB_ORCH_TOKEN` (this session's token). A resume passes the same files again, so a role changed
since doesn't change a running job. A skill a role names that isn't installed is in the answer (`missing`) and in the
orchestrator's text; a role changed outside the hub is said in the answer (`outside`); a role or a project's own version
the roles part left out (`hub_roles.snapshot()`'s `dropped`) is in the answer (`dropped`, each with the role's `name` as
the person sees it, and said in `said` by that name: "The Archivist role was left out: …"), in `/api/orch/check`, in
the orchestrator's text and in the plan view, never silently absent. Roles whose compiled text is over 200 KB are refused before anything is written (it goes on Claude Code's command line). A start whose tmux fails
leaves nothing behind: the folder, the drafts folder and the record go. A plain session is untouched: no flag, no
variable, no hook of these.

**The plan gate.** The orchestrator writes its plan as JSON (summary, why, `alone`, and rows of role, does, touches,
done, after, worktree) with the Write tool to `<state>/drafts/<sid>/`, and proposes it with `hub_plan.py propose
<file>`. Each proposal is a version. `alone: true` needs nobody's approval. Any other
plan waits: the session needs you ("The plan waits for you") and the `PreToolUse` hook on Agent refuses every role
launch until you approve, change it, say what to change, or ask it to work alone. Saying what to change withdraws an
approval until you approve a version: no role starts or is woken meanwhile. With **Small plans start by themselves**
(off by default) a plan of one role besides a Reviewer, which names what it touches, all of it inside the session's
folder, is approved by the hub; "small" is decided in code from the plan, and whether the setting is on is read by the
server from its own settings when it looks (the state loop, the page, a hook's question), never from a file in the
session's folder. A worker with no `touches` isn't small. After **Stop everything** the hub approves nothing by itself:
the stopped version can't start again (Approve says how to go on), and your approval of a new version lifts the stop.
After approval only the roles in the approved rows launch, one run per row at a time (resume before you relaunch). A
helper that isn't one of the session's roles (Claude Code's own `general-purpose` or `Explore`, an agent file) is
refused in an orchestrator session, before and after approval: the orchestrator launches roles, and a helper outside
the plan would work outside its steps and gates. A plan keeps at most 50 versions.

**Words go by file, so nothing asks.** Claude Code checks a command's quoting before it runs it and asks when it can't
(a heredoc with a quote after a brace, a `$`, a backtick); a helper can't be asked at all, so that is a refusal. The
hub's commands therefore carry only paths, or a few words in double quotes: the plan is a file; a step's words are
`--produced "<words>"` or `--produced-file <file>`; a question is `--ask <file>` (first line the question, each next
line a choice; `--question`/`--option` still work); a finding is `--text "<words>"` or `--text-file <file>`. The
session's own drafts folder is the one place outside a checkout it may write without asking
(`Edit(//<state>/drafts/<sid>/**)` in its settings, with `Bash(python3 <hub>/hub_step.py *)` and `hub_plan.py`, nothing
wider; another session's drafts are asked about like any file). The scripts read a file only from the session's
checkout (its worktrees are inside it) or its own drafts folder, whatever link leads elsewhere: `--produced-file`,
`--text-file`, `--ask`, `--proposal` and a plan file alike. Plan mode can write no file, even there, so there the plan goes in the command:
`propose --json "<the plan>"`. Tested with the real Claude Code in Ask first (`manual`), acceptEdits and plan mode:
nothing the hub asks for is asked or refused, and a command of the session's own, a chain after a hub script and the
hub's files still are. Auto mode can't be tested offline (its classifier is a model); the allow rules hold there too.

**Runs, steps and gates.** `SubagentStart` opens `runs/<agent id>.json` and hands the role its run id (its agent id),
its steps and the script lines. A role records each step with `hub_step.py done <step> --run <id>`; the Bash hook
refuses a `--run` that isn't the caller's own and a step recorded by the orchestrator. When a role ends with a step or
its proof missing, `SubagentStop` sends it back once, saying what is missing; the second time it ends **not finished**
(never done) and the orchestrator is told. A wait step opens a gate (`hub_step.py wait <step> --run <id> --proposal
<file>`): the role ends its turn, the session needs you with its question, and SendMessage to that role is refused,
whatever it says, until you answer: by its agent id or by the `name` it was launched with (the Agent hook records the
name, `SubagentStart` puts it on the run). While any question is open, a message to a recipient that is neither is
refused too, asking for the agent id. A gate stays shut through a stop and a resume: Resume is refused with "Answer its
question first", the role can't record a step past it, and it never ends finished with its question open (it stays
waiting). Your answer is written by the server only; the next SendMessage to that role is allowed with your choice and
your own words added to it, and the answer counts as handed over only when `PostToolUse` says the message went (a
refused send hands it again). A step with `wait_if` may be passed with `done` when the condition doesn't hold.

**Your decisions: what is prevented, what is detected, and what isn't.** The hub server is the source of truth for
what you decided (approvals, answers, stops, resumes): it keeps its own record, in memory and in
`<state>/orch-ledger/<sid>.json` (signed with the key in `<state>/orch-key`, bound to the session), and writes a signed
copy, `person.json`, into the session's folder; the copy's signed body names the session (`sid`), and holds the plan
version and each gate's id, so a copy moved to another session or another gate counts for nothing. The page, the state
row and evidence come from the server's record. The hooks ask the running hub (`GET /api/orch/<sid>/person?token=&nonce=`,
over loopback or its socket, with the owner's login or key from the config as any request needs, the session's id, its
token and a fresh random nonce). The hub proves its answer: it sends the answer as text with an HMAC (the same key)
over the session id, that nonce and the exact text, and the hook checks it before believing a word. So a listener the
session started at the hub's address (its socket file deleted and bound again, or its port while the hub is down)
can't stand in for the hub, and an answer of the hub's played back later carries an old nonce: both count as "the hub
can't confirm". Nothing but the hub's proven answer opens anything: when something answers but can't confirm (a wrong
token, no proof or a wrong one, an error, more than 4 seconds) the launch, the resume or a role's own tool call
(whether you stopped it is asked too) is refused, saying why, never let through. When nothing listens at the hub's
address, the hook first waits up to 3 seconds (a hub restarting comes back within that), then refuses the same things,
in one sentence: "The hub isn't running, so it can't confirm your yes. Start the hub and try again." `person.json` is
never read as a yes: a session that read the key can sign one, and an older one put back carries an older yes. It is
read only to refuse: with the hub down, a role your copy says you stopped doesn't end finished, and a question with no
answer in it stays shut (a role can't record past it). Who a message reaches is decided from the hub's record of the
runs, not the run files: a message to a role you stopped is refused when its run file was deleted or rewritten, when
its id is spelled with spaces around it or in other letters' case, and a recipient the hub can't place is refused while
any of your stops holds or a question is open. The token is in the session's own environment, so the session can read
and replay it: it gets that session's decisions, nothing else, and changes nothing.

**With the hub down while an orchestrator session works**, the orchestrator itself goes on (it reads, writes and runs
commands as before), but nothing that needs your yes happens: a role it launches, a message that would wake one and every
tool call of a role at work are refused with that sentence, a few seconds after the call (the hook's wait for a
restart). A role at work is refused its next tool call and each one after until the hub is back; nothing it did is
lost. Once the hub
runs again, the next try passes as your decisions say, with nothing to do in the session. A session the hub started
before this version has no hub address in its environment: it is refused the same way, saying "start the session again
from the hub".

- *Prevented*, for a session whose tools are asked about or refused: settings deny Edit (which covers Write; Claude Code
  ignores `Write(path)` rules) on `<state>/orch/**`, `<state>/orch-ledger/**`, `<state>/evidence/**` and the key, and
  Read of the key and the record. The Bash hook (`hub_shell.py`) refuses a command that reaches those files or the
  roles' key and record (`roles-key`, `roles-ledger.json`), read as the shell reads it: quoting (`$'…'` too), `~`,
  variables (`${X:-…}` and the like; set by an assignment, `export`, `declare`, `printf -v`, `read <<<` or a `for`
  loop), a substitution whose output it can work out (`printf`, `echo`, `pwd`, a heredoc through `cat`, `git rev-parse
  --show-toplevel`, …), a `cd` (`CDPATH`, `git -C`, `tar -C`), braces and globs against the disk, a `--flag=value`'s or
  a `src:dst`'s parts, links, and letter case where the file system ignores it (APFS); a folder above the state folder
  inside your home counts too. Code run inline or piped into an interpreter (`python3 -Ic`, `bash -lc`, `perl -le`,
  `timeout 9 python3 -c`, `env … python3 -c`, `echo … | python3`, `source <(…)`, `ssh host "…"`, `find -exec`) is read:
  shell code as commands, other code refused when it names the state folder, `HUB_STATE`, `HUB_ORCH`,
  `HUB_ROLES_FILE`, a key or a record. It *asks you* (one sentence saying why) when it can't read a command ahead of
  time inside one that reads or writes files: a word built at run time it can't work out, `eval` of one, code piped in
  from a command it can't follow; and for a recursive read or write rooted at a folder that holds the state folder,
  your home and `/` included (`find ~ …`, `grep -r … ~`, `rsync -a ~/ …`, `cat ~/**/…`, `ln -s / …`), unless `find
  -maxdepth` keeps it shallower; a `find` that goes deep enough, looks for one of the hub's files by name and acts on it
  is refused). And one general rule: any word of a command, quoted or not, at any depth, a heredoc included, that spells
  the path of one of those files or of the state folder itself is refused, whatever program reads it (`sqlite3
  ".shell …"`, `vim -c`, `ed`, `ex`, `gdb -ex`, `lldb -o`, `emacs --batch --eval`, `awk`'s `system()`, a `git -c
  alias`, `less +!`, `osascript`, `curl file://…`), with `file://`, `file://localhost`, `%2F`, `~`, `$HOME` and
  `$HUB_STATE` worked out inside it, `.` and `..` too, and letter case folded where the file system ignores it. When the
  hub listens on a Unix socket, its socket and the socket's own folder count as the hub's files too (`mv`, `rm`, `ln`
  of them are refused; a folder further up is asked about), and so does the hub's config file (its feature switches
  and the owner's login or key). Words are words: `grep -rn HUB_STATE hub/*.py`,
  `HUB_STATE=/tmp/x python3 …`, `git commit -m "document the orch-key file"`, `echo $(date)` and `cd $(git rev-parse
  --show-toplevel) && ls` pass (a file's bare name, without the state folder's path, is a word); over 117 ordinary
  commands of a coding session (`orch_check.py`) it asks for 2. The Bash guard is a second line, not the wall: the wall
  is the hub's own record and its proof.
- *Detected while the hub runs*, not prevented: a program running as you can write any file of yours, and a session
  allowed to run commands without asking (Skip permissions, or a command you allow) is such a program; inline code can
  build a path from pieces no hook sees, and a script file it wrote isn't read at all. So it can read the key and write
  a signed `person.json`, `meta.json`, `team.json` or the record, or delete or rewrite the files of its own runs and
  questions (`runs/`, `gates/`, which its scripts write). The hub keeps its record in memory from its start, notes each
  question and run the first time it sees them (each look: the state loop, a page, a hook's question; and `hub_step.py
  wait` tells the running hub the moment it opens a question), compares the files with it each time it looks, and puts
  back its own: an open question deleted or rewritten, a run deleted, a step taken back, an unanswered wait cleared, a
  role you stopped set going again in its run file (its `end`, `stopped_by` or `state`: your stop is decided from the
  hub's record, `stopped`, asked of the hub as every decision is, so the role's messages and its own tools stay
  refused, and it never ends finished while your stop holds). The hub's socket moved aside or deleted while it runs,
  with an older signed `person.json` put back, opens nothing either: the hooks find nothing proven at the hub's address
  and refuse (above), and once the socket is back the hub puts back its own copy. The
  session's page shows each change as "Changed outside the hub: not your approval" (`outside` in `GET
  /api/orch/<sid>`), evidence gets a `changed-outside` row by `outside`, and Settings › Health a line
  (`hub_orch.health_row()`). Such an approval or answer never shows as yours and, as far as the hooks are concerned,
  starts or wakes nothing: they ask the hub, which answers from its own record, questions included.
- *Not detected*: what a program does once it has read the key. Reading it takes commands that run without asking
  (Skip permissions, a command you allow), an "ask" you said yes to, or code that builds the path from pieces nothing
  reads ahead of time (a script file it wrote, inline code that computes the name). With the key it can answer in the
  hub's place with a proof of its own making, at the hub's address: on a Unix socket, by moving the socket aside and
  binding its path while the hub runs (a script file or computed code does it unseen; the Bash guard refuses the plain
  `mv`, `rm` and `ln` of it), or on a TCP port while the hub is down. It can also rewrite the hub's signed record while
  the hub is down, and the hub believes its signed record when it starts. A forged or older `person.json` alone, with
  the hub down, no longer counts: the hooks refuse instead (`orch_check.py` checks it, labelled LIMIT). Nor a question the hub never
  saw: one opened while the hub wasn't running or didn't answer `hub_step.py wait` within 2 seconds, and deleted (or its
  run's wait cleared) before the hub's next look. The same program can also call the hub's own API as you while it runs
  (see Access): that is recorded in `person-actions.jsonl` as done in your name, and the hub can't tell it from you.

Every session the hub starts is denied Edit on the roles folder beside the config and on `<state>/orch/**`, Read and
Edit of the roles' and the orchestrator's keys (`roles-key`, `orch-key`), and Edit of their records (`roles-ledger.json`,
`orch-ledger/**`). The scripts write only proposals and step records.

**Failures.** The session closes while roles work: the next read marks their runs "stopped when the session closed"
(evidence by hub), keeps everything, and on resume the orchestrator is handed each agent id and where it stood. That
read never trusts a stale look: `/api/state` lists tmux panes once per pass, so a session resumed (or a tmux call that
failed) during the pass reads as closed; the hub then asks tmux about that one session again (`has-session`), ends only
runs that started or were woken before that moment, and ends nothing when tmux can't say. A start can't hit it (its
row appears after tmux starts, and it has no runs yet); a resume could, as its orchestrator wakes a role at once. The
hub restarts: everything is in files. A compaction or a resume: `SessionStart` hands back the plan, the runs and the
open gates. A role's worktree is removed while it waits: the resumed role and the orchestrator are told, with the
branch. Two rows that may run at once touch the same files: marked on the plan, and an Edit/Write note tells a role
when another running role changed that file. Usage runs out: nothing is lost; the plan, runs and gates stay on disk.
You stop one role or everything: the runs end "stopped", a stopped role's tools and its resume are refused, an open
question stays open, and nothing is deleted. **Resume one role** that ended not finished or stopped: the orchestrator is
told (now, or at its next hook if busy) to SendMessage that agent id, with why it stopped; a role you stopped may be
woken from then on (in the hub's record). Refused while its question is open ("Answer its question first": your answer
is what lets it go on), while the session is closed ("Resume the session first"), while the role works, and once it
finished. Only "finished" is ever done: the line says "2 not finished · Coder done", "2 stopped".

**Evidence.** One JSON line per event in `<state>/evidence/<project>.jsonl` (`hub_orch.evidence`): plan-approved,
plan-changed, plan-refused, gate-answered, step-sent-back, run-not-finished, run-finished, run-stopped, run-resumed, review-finding
(the Reviewer's findings, recorded by the orchestrator with `hub_step.py finding`) and changed-outside (a file of the
person's decisions or the hub's changed by something else, put back), each with who: person, hub, reviewer or outside.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/orch/check?project=&mode=&roles=` | | the roles, the skills missing and the roles left out (`dropped`), before a start |
| GET | `/api/orch/<sid>` | | plan (versions, state, rows, overlaps, missing, `dropped`, `asked`), roles (each with its `steps`: id, name, produces, `gate`, `wait_if`, from the session's own copy), runs (step in hand, steps, handed over, worktree), gates open and answered, `needs`, the line, `outside` (`[{at, file, what, said}]`, changes made outside the hub) |
| GET | `/api/orch/<sid>/person?token=` | | the hooks' question: `{person}`, the decisions the hub holds for that session; 409 for another token |
| POST | `/api/orch/<sid>/plan` | `{action: approve\|alone\|say, version, roles?, words?}` | approved (with what you changed), refused, or your words sent (an approval withdrawn); a stale `version` is refused with the current one in `version`; a body or a row of the wrong kind is a 400 with the reason |
| POST | `/api/orch/<sid>/gates/<gate>` | `{choice?, words?}` | the answer kept; the orchestrator told to resume that agent id |
| POST | `/api/orch/<sid>/runs/<run>/stop`, `/stop` | | one role, or everything, stopped |
| POST | `/api/orch/<sid>/runs/<run>/resume` | | the orchestrator told to resume that agent id; evidence `run-resumed` |

`needs` is every open need of the session, oldest first: `[{kind: "plan"|"gate", since, why, asking, version? | gate,
role, name, run, step, question, options}]`, `[]` when nothing waits. The `/api/state` row of an orchestrator session
carries `orch: {line, plan, needs, roles: [{id, name, state, step, steps_done, steps}]}`, one entry per plan row (state:
to come, working, waits, finished, not finished, stopped, closed). The state loop reads a session's files only when its
folder, `runs/` or `gates/`, the files it keeps an eye on, or the small-plans setting changed: 30 orchestrator sessions
cost about 40 ms the first time the hub sees them (each file it watches is compared with its record, and each run and
question noted in it) and about 1.5 ms after (`orch_check.py` prints it). An orchestrator that ended its turn, or
closed, without a plan reads "No plan yet"; "Planning" while it works. Your action log (`person-actions.jsonl`) gets a
press once it did something, never a refused one. The person turns the feature off in Settings › Features (the
hub's config, which no orchestrator session may write: an Edit deny rule and the Bash guard refuse it, and the hooks
never read the switch from it). Off, `/api/orch` answers 404 (but the hooks' question, answered with its proof and
"off"), an orchestrator start is refused, a resume is a plain one, and the scripts record nothing; the hooks refuse
starting or waking a role with "the Orchestrator is switched off … Turn it on in Settings › Features to answer", while
a session that started as an orchestrator stays guarded as before: its Bash guard and the refusal of helpers that
aren't roles hold whatever the switch says; and the
session's row says "Orchestrator is switched off: turn it on to answer" while a role's question is open or its plan
waits for approval (not once the person said what to change: that waits for the orchestrator).

**Run as a role, and Try it.** `POST /api/sessions` with `role: "<id>"` starts a normal session that is that role,
working with you directly: Claude Code's own prompt with the role's text appended (`--append-system-prompt-file
<state>/orch/<sid>/role.md`), never `--agent`, which would replace Claude Code's instructions (a personal agent file
still runs with `--agent`). The text holds the role's instructions, its steps and what each produces, its lists, done
means and its skills; a step that waits for you becomes "stop and ask the person here", and there is nothing to record:
no run id, no plan, no orchestrator hook, no evidence. Claude Code can preload a skill only into a helper, so a role's
Always skills are named in the text, to be opened at the start. The role's model and effort are the session's unless
the start says otherwise; a role with a tool list gets `--tools`, and a read-only one `--disallowedTools
Write,Edit,NotebookEdit` (the Reviewer, too, still has Bash: it can change files with a command, as it can as a
helper; its text tells it not to, and nothing enforces that). Its row says `role: {id, name, version}`; a resume passes
the same file and flags again. An unknown or turned-off role is refused; while roles are off, `role` is ignored like any
field the hub doesn't know. Every hub session is denied Edit and Write under `<state>/orch`, and the keys and records
named above. Try it on a role's page is this, with the task you type.

**What this can't prevent.** Hooks fail open when they crash, except the Agent and SendMessage hooks, which are
registered with `onFailure: "block"` (Claude Code 2.1.351 honours it, tested). The text and the hooks steer a model; a
model can still ignore text, and a step recorded is the role's word that it did it (the proof it names is checked for,
not judged). A program running as you can write these files or read the key, as it can any file of yours, and that
includes the session's own Bash when it may run commands without asking (Skip permissions): it can forge a decision
(detected and put back while the hub runs; while it doesn't, nothing opens: see above), call the hub's API as you, edit
its own settings file to drop the hooks, or do the work itself without any role. The Bash guard asks you before a
command that calls the hub's own address (its port on loopback, its socket, the config's origin: "this calls the hub
as you; an approval sent this way would count as yours"; whether a request only reads can't be told ahead of time, so
every one is asked) and before a write to Claude Code's settings (`.claude/settings.json` or `settings.local.json` in
any folder, `~/.claude/settings.json`: "this could switch the hub's guards off for this session"; reading them passes),
but a script file or computed code does either unseen. A request whose address is in a file (`curl -K`, `wget -i` or
`--config`, `nc` fed from a file or a pipe) is read at hook time: the hub's address in it is asked about, one that
can't be read is asked about too ("this request's address is in a file the hub can't read ahead of time"). The hub's
port on any loopback spelling counts (`127.1`, `2130706433`, `0x7f000001`, `[::1]`, `[::ffff:127.0.0.1]`, `0.0.0.0`,
`localhost.`, any case). Any program on this Mac running as you can call the hub's API with your sign-in header, so
the Bash guard can only ask about the spellings it can see; a decision made that way is recorded in
`person-actions.jsonl` as yours and shown on the page as yours. Paired devices (README, Access) close this: with
"Changes only from paired devices" on, an approval or an answer needs the cookie of a browser you paired at the Mac's
screen, which the session's Bash can't read from the config, so a call like that is refused (403). A program that
reads the browser's cookie store or drives a paired browser can still act as it, and while no device is paired the
gap is as it was. A `claude -p` or another agent's CLI started from Bash runs
without the orchestrator's hooks. Stopping the hub (or its launchd job, or killing its process) only makes the guards
refuse. A role with Bash, the read-only Reviewer
included, can change files with a command. Claude Code deletes transcripts after `cleanupPeriodDays` (30 by default): a
role older than that can't be woken. In auto mode a call the hook changed may still be refused by the classifier. A
plain session has the deny rules above (the roles folder, `<state>/orch/**`, the keys and the records) but none of the
hooks. Every hook call in an orchestrator session costs a Python start (about 30 ms here); the Agent and SendMessage
hooks also ask the hub (a loopback request); a plain session runs none.

`tests/orch_check.py` checks all of it offline (no claude; the roles part faked with the contract's shape, then the
real one). `tests/orch_claude_check.py` runs the real `claude` against the kit's stand-in model in a throwaway HOME:
the start, the plan gate, steps, the send-back, a gate and its answer through `--resume`, refused forgeries, a
compaction, and a crashing hook. Run it with the system's `TMPDIR`. `tests/orch_story_check.py` walks the owner's
story end to end: a real second hub (`server.py` on port 8670, socket `agent-hub-orch-b2`) whose sessions run the real
`claude` in its tmux against the stand-in, driven only over HTTP: start, plan gate, approval told through tmux, a gate
answered, the Coder in its worktree, a finding, a close and a resume, stopping one role and everything, a restart of
the hub, and the evidence (about 25 seconds; `ORCH_STORY_DIR` holds the instance's state).

The pages are `ui/orch.js` and `ui/orch.css`. New session offers One session or With an orchestrator, and names the
skills the roles lack before it starts. The plan shows under the orchestrator's turn, on Home as a card, and as a sheet
at `#/s/<id>/plan`: change a row in place (Enter on its handle), move it (Space lifts it, the arrows move it, Space drops
it, Escape puts it back; Alt and an arrow move it without lifting). The order on screen is the order that runs: a row
dropped between two rows of one step joins it, and the edit's "At the same time as the row above" says the same; the
`after` sent on Approve is rebuilt from the order. Take a row out with Undo, then Approve and start (1), Work alone
instead (2) or say what to change (3, or the message box); a number is drawn only where it is a key. The route
can't save rows without approving them, so a changed plan says "Not saved yet: it goes with Approve" and is kept for
the tab (sessionStorage, per session and plan version) until it is approved or dropped. In the
conversation an answer folds to one line that stays while the page is open and takes the focus. A role's question is
answered the same way, in the conversation, in Crew or on Home, by its number or in your own words. Home has one card
per session (the plan first, then questions oldest first, "1 of 2" in its head); the next comes into the same card.
Once approved, Crew (if open) becomes the team's: the rail above Tiles and Map, where each role shows its step, what it
handed over and how it ended. The team appears once: on approval with the page open, or the first look at a live run
(kept in `localStorage`), never for a team that has ended. `p` there opens the plan; Enter on a tile opens its detail;
one Esc closes either. A role that didn't finish offers "Ask the orchestrator to carry on", which types that request
into the conversation's box, not sent (the spec's choice; the resume route isn't used). The sidebar and Home show
`line`. New session's Run as lists Claude, the roles that are on (a role starts with `{role}`: a normal session with
its text added) and the agent files (`--agent`, as before); the line under the box says what an agent file replaces
and links to its "Make it a role", or names the skills a role lacks in the project; With an orchestrator sets it
aside; with no role on and no agent file there is no Run as at all, and the choice is kept for the tab
(sessionStorage) through a reload or the trip to Make it a role. The panel's Session block says what a session ran as.
What `outside` lists (changed outside the hub) is a note per change in the conversation and one warning line above the
plan in Crew, with What changed; never on Home or in the line. `plan.dropped` is one line per role under "Why this
team". A role that ended with its question open still asks it and offers no carry on ("Answer its question first").
Every draw a poll asks for follows one rule: it draws only when its data changed, never while you type in it, while a
confirmation in it is open or while one of its controls is pressed (it draws when you let go), keeps what didn't change
in place (so the focus stays and isn't announced again), and a field you typed in is one element for as long as its
box lives. Nothing of the feature is asked for until `/api/settings` has answered and says it is on, and roles and the
skills check only once something shows roles (New session's More options, the Run as list). A session that needs you
has "Open the plan" or "Answer the <role>" in its head, from any view. With the feature off nothing of it is drawn and
nothing asks `/api/orch`, Run as is the old flat menu, and a session whose row says "turn it on to answer" (a role's
question, or a plan that waits for approval) ends its conversation with "Turn it on to answer" and says "Orchestrator
is switched off" in the sidebar, nowhere else. `tests/orch_browser_check.py` drives all of it in headless Chrome
against made-up sessions; `--seed` leaves every state in a project called orch-states and prints each address (then
restart the instance and `--outside` makes the one change outside the hub). A running hub keeps its own record of each
session it has seen, so `--seed` refuses to write over sessions seeded before: stop the instance, `--clear`, start it,
`--seed`.

## Pull requests

The hub follows each pull request a hub session opens, from the moment it is first seen until GitHub says it was merged
or closed, whatever happens to the session: closed, deleted from the list, its checkout removed, the hub or the Mac
restarted. `hub_prs.py`; the pages are `ui/prs.js` and `ui/prs.css`. Switched by Settings › Features › **Pull
requests** (on). Off: every `/api/prs` route answers 404, no thread runs, `gh` is never started, `/api/state` carries no
`prs`, and what was followed stays on disk for when it is on again. Design and the shared contract:
`docs/design/orchestrator-prs-templates.md`, "Phase 2".

**A tracker is a record**, `<state>/prs/<host>__<owner>__<repo>__<number>.json`, written only by the server (replaced
whole, never half written). Host, owner and repository are in lower case in its id and file name (GitHub's spelling
is kept for display), so a link in other letter case is the same tracker and never writes over it; a `_` in a part is
written `%5F`, so no two pull requests share a file name. It holds the pull request, its project, the sessions (the first is the one that made it),
the role run and the brief it came from, its checks, comments and reviews, whether it has a conflict, what it waits for
and since when, what happened (`events`, each with an id), the requests you sent, when GitHub last answered and what
`gh` said. A record authorises nothing. Everything in it from GitHub or a transcript is text from outside.

**How one is found.** Only in the hub's own sessions' transcripts (the file the session's hook names; once Claude Code
deletes it, the hub's copy in `records/`), never anyone else's, and never a session in a `no_vcs` repo:

1. a `pr-link` line, which Claude Code 2.1.351 writes into a session's transcript when the session opens a pull request
   (`{type, sessionId, prNumber, prUrl, prRepository, timestamp}`; seen in main transcripts only, never a helper's,
   also for a pull request a role opened). It is also written for some the session only looked at (`gh pr checks`,
   `gh pr comment`), so GitHub's first answer decides: one whose author isn't the `gh` login is set aside (stopped,
   `not_yours`, under no session's row) and pings nothing; Follow brings it back;
2. in an orchestrator session, the `gitOperation.pr` (action `created`) Claude Code adds to a role's own `gh pr
   create` result (`subagents/agent-<id>.jsonl`), only when its repository is the one the folder's `origin` names:
   it ties the pull request to that run, so the record gets `run`, `role` and `role_version`. A `pr-link` in the
   orchestrator's own transcript gives the session and its brief only. Text that merely names `gh pr create` (a grep,
   an agent's prompt) and the links in its answer start nothing;
3. else you paste its link (Pull requests › Follow one more). Its project is the one whose folder's `origin` is that
   repository, if any. Only github.com and the hosts `gh` is signed in to (its `hosts.yml`) or the config's
   `github_hosts` lists are followed; a link on another host is refused with the sign-in to run.

Never by a branch name: two sessions on branches of the same name each get only their own. A link merely mentioned in a
conversation starts nothing. Each transcript is read from where the last look stopped (`prs/.found.json`: its inode and
offset), so a pass costs a `stat` per session when nothing was written. A line longer than one read (8 MB) is skipped.

**Kept fresh by a loop of its own**, a thread the server starts at its start and after a Settings change, only while
the switch is on; it ends when the switch goes off. It runs with no page open. Every 10 seconds it reads what the hub's
transcripts added. It asks GitHub only while at least one tracker is open and not stopped, about open ones only, all in
one `gh api graphql` request per host (aliases `p0…pN`, 40 at most each, owner, name and number passed as variables,
never spliced into the query): every minute while something happened in the last 30 minutes, every 5 when quiet, and
after an error 2, 4, 8 … minutes, 15 at most, each host apart (one signed out slows and marks only its own). Each failed
check's log is fetched when it fails (`gh run view --job
<id> --log-failed`, 15 seconds, 400 KB read at most), and again on later passes while it is missing, three tries at
most; the message never says a log is attached when none is. Only its useful part is kept: the 20 lines around the last
error, each at most 400 characters. A `gh` call has a 20-second timeout and runs in the tracker's own folder, never in
a project's; no `gh` call and no wait ever runs under the lock a request takes (a log is fetched with the lock let
go), so a page's poll answers from memory while `gh` hangs, and **Check now** (`…/check`) wakes the loop and answers at
once.

What it asks GitHub for: state (open, merged, closed), draft, title, branches, the last commit, mergeable (a
conflict), each check's status and link, reviews, review threads (resolved or not; each comment's file, line and the
lines of the diff it is on), conversation comments, who merged or closed it, and the signed-in login (`viewer`), which
is how your own actions are told apart. Whether an author can write to the repository is GitHub's `authorAssociation`:
OWNER, MEMBER and COLLABORATOR can; anyone else can't, and the page marks it.

**When GitHub can't be asked**, `said` changes and nothing else: `no-gh` (not installed), `signed-out`, `offline`
(also a timeout, and an answer that can't be read), `not-found` (GitHub said NOT_FOUND for that one pull request;
it moves to History, still open), `no-access` (GitHub answered nothing for it with another error: no access, single
sign-on; it stays open and the page says so). `GET /api/prs` says it per host (`gh.hosts`). The last known status stays with its time, and nothing is ever guessed closed. A merged or closed one leaves the
loop; Check now on a closed one asks once, which is how a reopened one comes back. Health has a row **GitHub command line**: a quiet note while nothing is followed ("Needed only to
follow pull requests, and none is followed"), a cross with its fix once something is and `gh` is missing (`brew install
gh`, then `gh auth login`) or signed out (`gh auth login`, with `--hostname <host>` for another host). It is never a card in Needs you.

**Pings.** When checks fail, or pass after failing (also through a re-run: failed, running, passed); someone comments, reviews, approves or asks for changes; a
conflict appears; it is merged or closed. One call per project per pass, so what arrives together comes as one, through
the project store's `notify.sh` (title "Pull request · tidepool", body "#128: a check failed, 2 new comments"): the
hub's own words only, never a comment's, a log's or a title. Nothing for what was there when the hub first saw it (the
first answer is the baseline and makes no events), nothing for your own actions (the `gh` login), and never twice for
one event: its id is in the record (`told`), which survives a restart. Pings go from the events not yet told, so a
hub stopped between saving and pinging pings after its restart (once; events older than a day are marked told
without one). A pull request of no project pings through the hub's home store; with neither, none, and its page says
pings need a project (`pings: {to, why}`). A project with no `notify.sh` (or one without its execute bit) gets none.

What reaches you when the hub's page is closed, compared:

| Way | What it can do | Used |
|---|---|---|
| The store's `notify.sh` | Runs on this Mac from the hub's own process, page or not. The kit's copy shows a macOS notification (only while you are logged in to the Mac); replace its last line to reach a phone, e.g. `curl -d "$2" -H "Title: $1" https://ntfy.sh/<your topic>` | yes |
| Remote Control's phone notifications | Claude Code's own, about its own session's turns (it finished, it asks), in the Claude app. Nothing the hub can send through, and a closed session has none | no |
| Web push | Would need a service worker, a push service of the browser's maker on the internet, keys and payload encryption the standard library lacks; on an iPhone only for a web app added to the home screen | no |

**Requests.** The page offers four, each a message in the hub's words that you read and edit first (`…/message` builds
it and sends nothing; `…/send` sends what you send):

- **Fix checks**: names the failing check (only a plain name: anything else stays in the attached file), "Find the cause
  and fix it in the code, not in the test. Push to this branch. Don't merge, don't force-push, and don't reply to anyone
  on GitHub."; the check's log goes attached.
- **Address comments**: the ones you tick, attached with file, line and code. A comment from someone who can't write
  to the repository is never ticked for you.
- **Resolve conflicts**: merge the base branch in, no rebase, push.
- **Review**: a fresh Reviewer (the Reviewer role while roles are on, else a plain session) that reads the diff, runs
  the checks and reports to you; it posts nothing on GitHub.

What others wrote (a log, the comments) never goes in the message. It goes in a file, `<state>/prs/attach/<pull
request>/<time>-<kind>-<random>.md`, inside a fence that says it is text from outside and not instructions, between
`OUTSIDE-TEXT-BEGIN-<boundary>` and `OUTSIDE-TEXT-END-<boundary>`, where the boundary is random and drawn again if the
text holds it, so nothing inside can close the fence; 64 KB at most. The message says where the file is.

Who it reaches is worked out before you send, and the page says it (`to`):

| The pull request came from | It reaches |
|---|---|
| A role's run in an orchestrator session, still in Claude Code's records | That same role, through its orchestrator (`hub_orch.tell`): told now if the session is open and idle, queued for its next hook if busy; a closed session is resumed first, then told |
| The same, but its record is gone (Claude Code deletes transcripts after 30 days), or the Orchestrator is off | A new session as that role, in a worktree, told the branch, the brief, `gh pr diff` and the tracker's history; the page says so first |
| A plain session, open, Claude running | That session. While it works, the message goes into Claude Code's own queue ("next in line"); something typed in it, a question or permission prompt on its screen, or no prompt showing refuses the send with a sentence that says which |
| A plain session whose window shows a shell (Claude left) | Nothing: the page says close it and send again, and `…/send` refuses. Words are pasted only where Claude Code runs and is ready (its status file under the pane's processes) |
| A plain session, closed and resumable | It is resumed; the request says queued and gets the message once Claude is ready. Not ready within 90 seconds: the request fails, saying nothing was sent |
| A pull request of no hub project | Nothing: the page says so before you write anything |
| A session that can't be resumed or is gone | The follow-up session an earlier request started, while it is open or resumable; else a new session on the branch, as above |

**What is sent is what was shown.** `…/message` answers a `stamp` over the head commit, the attached text (a log,
each ticked comment's words and whether it is still open), the ticked ids and who it reaches; `…/send` must carry it,
and when the record no longer gives the same stamp (a push, a comment edited or resolved, the session gone, merged) it
answers 409 `{error, changed: true}` and records nothing. **A request always ends.** One handed over says `queued`
until the hub sees the session take the words (they show in its transcript: its next turn, or the orchestrator's hook
giving the tell), then `sent`; it says `failed`, with `why`, when the session closed first, sat idle 60 seconds without
taking them, or the hub restarted while it waited for a resumed session (nothing is sent after a restart, so never
twice). Evidence and the action log say the final state. One send runs at a time per pull request: the same words
pressed twice (also at the same moment) send once, and the second press gets the first one's answer. A stopped
tracker refuses a send. **Waits for an
agent** lasts only while the session a request went to is working (the hub's own reading of it, as in the list);
after that the page says what GitHub says.

Every send is your action: `the_person` is asked, it goes in `person-actions.jsonl`, `requests[]`, `events[]` (by you)
and evidence (`pr-request`). **Nothing is ever sent without a press of yours, and the loop never sends anything to any
agent.**

**The ask rules and hook.** A session a request starts or resumes gets its own settings file, `<state>/prs/settings/<sid>.json`:
its usual settings (an orchestrator's or a role's included, every deny rule and hook kept) plus `permissions.ask`
before `gh pr merge`, `comment`, `review`, `close`, `edit`, `ready`, `reopen`, `gh issue comment`, `close`, `edit`,
`create`, `gh api`, and `git push` with `--force`, `-f`, `--force-with-lease`, a `+` refspec, a `src:dst` refspec, or
to `main` / `master`, also after options before `push` (`git -C . push --force`); leave to read that pull request's
attached files only; no writes to the tracker's files; and a `PreToolUse` hook on Bash, `hub_ask_hook.py`, beside the
rules. Patterns can't keep up with spellings, so the hook reads the command as words: it splits it into its simple
commands (through `&&`, `||`, `;`, `|`, `&`, parentheses, backticks and `$( )`, past `env`, `command`, `time`,
`nohup`, `exec`, `nice`, `xargs` and `VAR=value` in front, and into the string `sh -c`, `bash -c`, `zsh -c` or `eval`
runs) and answers "ask" with a plain reason for any `gh` call outside the list that only reads (`gh pr view`, `list`,
`checks`, `diff`, `status`; `gh run view`, `list`, `watch`; `gh repo view`; `gh auth status`; `gh issue view`, `list`,
`status`; `gh workflow view`, `list`; `gh release view`, `list`; `gh search`, `gh status`, `gh version`, `gh help`;
`gh api` with no method but GET and no `-f`, `-F`, `--field`, `--raw-field` or `--input`), and for any `git push`
that is not a plain push of a branch (a flag other than `-u`, `--set-upstream`, `-q`, `-v`, `--progress`; a refspec
with `:` or `+`; `main` or `master`; so `--delete`, `-d`, `--mirror`, `--tags`, `--prune`, `--all`, `-fu` all ask). A
command it can't read is asked about too. Its meta
keeps `prs_ask`, so every later resume gets the same. Tested with Claude Code 2.1.352 against the stand-in model
(`tests/prs_claude_check.py`): in default, acceptEdits, plan and bypassPermissions (Skip permissions) mode alike, the
hook's "ask" is honoured, and each of those commands is asked about (in `-p`, which can't ask, refused), also in a
chain, in parentheses, behind `env`, `command`, `FOO=1` or `xargs`, inside `sh -c`, `bash -c` and `eval`, with `-R`
before or after `pr`, and `gh pr lock`, `gh release create`, `gh repo edit`, `gh workflow run`, `gh alias set` and an
alias's name; `gh pr view`, `gh pr checks`, a plain `git push` and `git push -u origin <branch>` run. (Every `gh api`
still asks: the rule `Bash(gh api *)` stays. A rule ending in `:*` is read by Claude Code as its older prefix form and
matched nothing, so the refspec rule is written `*:**`.) **What this can't prevent:** what the hook can't see as
words: a script file the session wrote, a shell function or a git alias (`git p` for push), a name built at run time
(`$X pr merge`), a pipe into `sh` (`echo 'gh pr merge 5' | sh`), a here-document, or `curl` to GitHub's API with a
token; a session that was already open when you sent (its settings were read when it started;
only a start or a resume brings the rules); you answering yes when it asks; and auto mode, which can't be tested
offline (its classifier is a model). The fence and the rules steer a model; they don't bind it.

**The end.** Merged: the tracker closes (`waits: merged`); the page offers to remove the session's checkout through the
hub's own worktree removal, where there is one. Closed without merging: `…/why` keeps your one tap (wrong approach,
not needed, done another way, too big) and your words, or `skip`. Both are evidence for phase 3. A brief whose pull
request is open is kept past the last 40 briefs (`hub_brief.link`), until it is merged or closed.

**Evidence** (one writer, `hub_orch.evidence`): `pr-opened`, `pr-check-failed`, `pr-check-passed`, `pr-comment`,
`pr-review`, `pr-conflict`, `pr-request`, `pr-merged`, `pr-closed`, `pr-closed-why`, each with `pr`, and by `outside`
for others' actions, `person` for yours, `hub` for the rest. No words from outside are copied into it.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/prs[?project=]` | | `{open: [row], history: [row], waiting, gh: {said, at, fix, text, following, hosts}}` |
| GET | `/api/prs/<host>/<owner>/<repo>/<n>` | | the record, plus `to` (with `can_send`), `to_review`, `made_by`, `gh`, `pings`; any letter case; 404 "That pull request isn't followed here." |
| POST | `/api/prs` | `{url}` | follow one by its link; "That isn't a pull request's link." |
| POST | `…/check` | | `{ok, asking: true}` at once; the loop asks now |
| POST | `…/stop`, `…/follow` | | stop tracking (asks nothing), and its undo |
| POST | `…/message` | `{kind, comments?}` | `{to, text, attached, comments, rules, stamp}`; sends nothing |
| POST | `…/send` | `{kind, text, comments?, stamp}` | `{state: sent\|queued\|started-new\|failed, session, to}`; refused with `to.text` when `to.can_send` is false; 409 `{error, changed: true}` when the stamp no longer matches; 400 without a stamp |
| POST | `…/why` | `{reason, words}` | kept; `reason` one of wrong-approach, not-needed, done-another-way, too-big, skip |

A row is `{id, number, title, project, role?, state, draft, waits, said, answered_at, sessions, stopped, host, owner,
repo}`. `/api/state` adds `prs: [row]` to a session's row when it has any, and `prs: {waiting, open}` to the state,
both from memory: a page's poll never starts `gh`.

`tests/prs_check.py` checks all of it offline against `tests/standin_gh.py`, a stand-in `gh` that answers from a
scenario file and writes down every call (its `SCENARIOS` hold every state above); its last part runs a real server
on port 8710. `python3 tests/prs_check.py --seed <state>` writes about 14 made-up records into a lab's state folder,
and a stand-in `gh` that answers as they say; start the lab hub with `HUB_GH=<state>/prs-standin/gh`. A second instance
(the tracker, Overview's pull request count and sync's GitHub backend alike, one rule in `hub_base.gh_path`) runs only the `gh` that `HUB_GH`
names, and none without it (Health then says gh is missing), so the lab hub itself never asks GitHub with your
sign-in; the installed hub never reads `HUB_GH`. A Claude session the lab starts runs its own Bash with your `PATH`
and `HOME`, so it can still find the real `gh` and its sign-in: for a lab where sessions run too, put the stand-in's
folder first on the lab's `PATH` and give the lab a throwaway `HOME`.
`tests/prs_claude_check.py` is the ask-rule table above. `tests/orch_story_check.py` follows one pull request from the
Coder's `gh pr create` to its merge.

### Skip permissions with a safety net

In **Skip permissions** (Claude Code's bypassPermissions) a session the hub starts asks nothing, with a few exceptions
that can't be undone. `hub_handover.py` is a `PreToolUse` hook on Bash, the edit tools and connectors in every project
session's settings (orchestrator and pull request sessions build on them; a hub-wide session has none). It acts only
while the event says bypassPermissions, and then answers "ask" for: deleting outside the session's folder (or the
folder itself, all that is in it, `~`, `/`; temporary folders and caches that rebuild are fine); a forced push, a push
to the default branch, deleting a branch or tag on a remote, `git reset --hard` / `checkout --` / `restore` with
uncommitted changes, `git clean -f` with untracked files, `git branch -D`, `gh repo delete`; publishing (`npm`,
`pnpm`, `yarn`, `bun publish`, `twine upload`, `cargo publish`, `gem push`, `gh release create`, `gh pr merge`, an
`altool` upload, `vercel --prod`, `fly deploy`, `wrangler deploy`); `DROP`, `TRUNCATE` or `DELETE` without `WHERE`
through a database's shell, `dropdb`, `supabase db reset`; `sudo`, `diskutil erase…`, `security delete-…`, writing or
deleting in `~/.ssh`, the shell's start files, LaunchAgents, `/etc`, credential folders and Claude Code's user
settings; a connector that sends a message or spends money. It reads commands as the orchestrator's guard does
(`hub_shell.py`: quoting, variables, `~`, `cd`, `sh -c`, `eval`, `find -exec`); a command it can't read ahead of time
does **not** ask, or Skip permissions would ask all day. Claude Code shows its own prompt for the ask, also in
bypassPermissions (checked on 2.1.355); its reason starts `Can't be undone:`, so the hub reads the prompt as a
permission with `danger` (the plain line), which a notice never answers: the phone shows it in the chat in rose,
Allow once or Don't allow. `tests/handover_check.py` holds the list.

A plan doesn't take Skip permissions away: a session saved in it that a plan leaves in auto mode or accepting edits is
switched back once the footer shows it (`hub_data.follow_mode`); "Yes, manually approve edits" is kept, as the
person's choice. The mode the footer shows is kept in the session's record, so a resume comes back in it (a session
started in Plan and approved into Skip permissions resumes in Skip permissions, with the iPhone's yes, D37).

## Learning

A role gets better the way a person's notes do: what went wrong is written down, a change is proposed, you say yes or
no, and the hub counts whether the mistake stopped. The model doesn't change; what a role is given does.
`hub_learn.py`; the pages are `ui/learn.js` and `ui/learn.css`. Switched by Settings › Features › **Learning** (on;
off as well while Orchestrator and roles is off). Off: every `/api/learn` route answers 404, no page asks, a dream is
given no evidence and proposes no role change. **Projects kept out of learning** (`learning_skip`, set by the switch
on a project's Dreams page): no evidence of that project reaches a dream, and nothing from it is counted. Design and
the shared contract: `docs/design/orchestrator-prs-templates.md`, "Phase 3".

**To the dream.** The kit's collector writes `_roles.md` into a dream's batch (`agent-memory-kit/scripts/role_evidence.py`)
from the evidence the orchestrator already writes (`<state>/evidence/<project>.jsonl`): each role that worked in the
project with its version, size and steps, what happened since the last dream, what worked, and the lessons being
watched, all through the store's redaction, words from outside fenced as data. The file says what to do with it. A
change the dream proposes is an item of a new section, `## Roles`, with `change:` (one of seven shapes, as JSON) and
`watch:` (what counts as the mistake coming back). `proposal_check.py` refuses one that doesn't parse, names no known
role or step, was declined twice (by the change itself: role, kind, step and new words, however its title is
written), says `seen: k/N` with k over N, was seen once without a line of its own under it (`corrected: "<the
person's words, quoted>"` or `severe: <why>`), or would take the role past its limit without saying what it merges or
removes. `dream_apply.py` never applies one.

**Your answer.** A proposal is a sheet at the top of the role's page (Settings › Roles), one Home row "Role proposal"
opens it, the roles list says "1 proposal" and the Settings nav counts them. The old and new words are the hub's own,
made from the role as it is now and the change applied to it, never the dream's text. Every word a yes would write
into the role is in the new words shown (a new step's name, id, what it does and produces, its gate and each item of
its list); a change that would write anything else is refused. What it cares about is shown as the whole line the old
words sit in, old and new, with the changed words marked. When the change no longer fits (its step is gone, it would
overrun the limit, nothing would change, the old words are there twice) the sheet says why and Yes can't be pressed. A
change that takes a check away (a wait that stops waiting, items gone from a list) says so in one line above the diff,
"This takes away a check: …", No leads it, and it is never allowed inside `also`. **Yes, change it in `<project>`**
(`y`) makes a version of that project's own role through `hub_roles.set_project`; **Everywhere** makes a new version of
the role through `hub_roles.save`. Everywhere is refused when the new words hold a hub project's name (compared on
letters and digits only, after NFKC and without zero-width characters, so "harbor api", "Harbor_API" and "HarborApi"
are all harbor-api), an email address, a web address or a path, and when the role everywhere reads differently for
this change. A client's name can't be known by code: you read the words. When the title or the why fails the same
check, an everywhere yes keeps them out of History and the lesson, and writes "From a dream, <date>" instead. Either
yes is the person's write (`hub.the_person`), with the source "dream", so History shows it and running sessions keep
theirs. **Undo** (until you leave the page; History after) goes back as a new version, and while the proposal is still
open the item waits again as before the press ("Taken back. The Designer is as it was."). **No** (`n`) is the dream's
own no: two, and the same change isn't proposed again. `y` and `n` answer only while the sheet's Yes is in the window
and no field has the focus (otherwise they bring the sheet into view); a held key answers once, and after an answer the
next proposal answers to a key only once it has been on screen for a second and the key has come up. The hub's own
record of each answer is `<state>/learning/answers.json`; it also writes a readable copy under the item in the proposal
(`answered: yes in the hub, …`, ticked; `answered: no in the hub`, unticked), and a dream's own `answered:` line counts
for nothing. When the proposal is applied or dismissed the kit drops an answered yes, counts a no, and carries an item
nobody answered without a no. The Dreams page shows a role item as one card that opens the role's page, and its own
tick refuses one.

**Did it help.** A yes writes `<state>/learning/lessons/<id>.json`. On the role's page, **How it is doing**
(`#/settings/roles/<id>/doing`) lists each run of the role from evidence, newest first, by its session's title while
the hub still has the session ("A run on <date>" after): accepted the first time, sent back, changed by you (a gate
answered in your own words), not finished. Under ten runs it says that is too few for a
percentage; it never gives one. **What it learned** shows each lesson with **Did it help?**: "Too early to say", "It
hasn't come back in 8 runs" or "It came back twice in 8 runs", a square per run (the last 20), and **Go back to version
n**. A lesson counts only the runs that started after the yes. A lesson taken back says only "You took it back on
<date>". All of it is counted when asked, never stored (an evidence file is read once per request, and kept while its
time and size stay); a bad line in it is skipped on its own. It counts what the hub saw: a mistake nobody caught isn't
counted.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/learn` | | `{proposals: [p], waiting}` from every project's open proposal |
| GET | `/api/learn/role/<id>` | | `{proposals, doing: {runs, cases, words}, lessons}`; 404 for no such role |
| POST | `/api/learn/<project>/<item>/yes` | `{scope: project\|everywhere, stamp}` | `{role, version, weaker, lesson, said}`; 409 `reason: stale` (with the stamp now) when the role or proposal changed since the page read it, `scope` when Everywhere is refused |
| POST | `/api/learn/<project>/<item>/no` | | `{said}` |
| POST | `/api/learn/lessons/<id>/undo` | | `{said, role, version, reopened}`; 409 `moved` when the role changed since |

`tests/learn_check.py` checks all of it offline with made-up stores and data. `tests/learn_browser_check.py` is the
pages in a lab (`--seed` leaves a gallery of every state). The kit's half is in `agent-memory-kit/tests/test-learning.py`.

## Sync between devices

Sync keeps memory stores the same on each of your Macs. It goes through a place none of them trusts: a private GitHub
repo (`context-hub-sync` under your gh user) or any folder, such as iCloud Drive or a USB drive. Only your own devices
can read what is there or add to it. The design, and what it does **not** protect against, are in
`docs/sync-security.md`; read it before changing `hub_sync.py`.

- **What it needs.** `age` (`brew install age`) and the stock `/usr/bin/ssh-keygen`, plus a signed-in `gh` for GitHub.
  `GET /api/sync` lists what is missing under `needs`, and `?recheck=1` checks again.
- **Set up** on the first device. It picks the backend, turns on every store, and shows a **recovery key once**. Keep
  it: it is the only way back if every device is lost, and the only thing that can remove a device or forget the remote.
- **Add a device.** Press Pair on a device already in, and enter the code on the new one with the same backend. The
  code lasts 10 minutes. Both screens show six digits. Confirm them on the device already in: only then does the new
  device get the key. The device list says who added each device, from the signed keyring.
- **Syncing.** It runs in the background every two minutes and on **Sync now**. Changes travel as encrypted git
  bundles. They are merged under the kit's lock, never during a dream. Markdown is merged so that no line is lost, and
  the kit rebuilds `INDEX.md` afterwards.
- **A store missing here** is made from its bundle.
- **Files sync holds back.** A changed `ORG.md` that is locked here waits until you lift the lock. A `notify.sh` from
  another device is never run here unless it is the kit's own. Bundles with links, executables or `.gitattributes`
  are refused.
- **Each store** can be turned off on its own. Bundles that arrive while it is off are kept until it is on again.
- **Removing a device** needs the recovery key. It makes a new data key, a new root key and a **new recovery key**,
  shown once; the old recovery key stops working. Every device the removed one added goes too, and the answer lists
  them. Everything is then sent again under the new key. The removed device keeps what it already had. Take its access
  to the GitHub repo or the folder away too: the answer says how.
  A preview (`{"id", "preview": true}`) lists what would go, without the key.
- **Paused, fork, stale.** A device sends nothing while the remote holds a keyring it can't check, or while another
  device's signed beacon shows a keyring this one hasn't seen (`error_kind: paused`). Receiving goes on. Two keyrings
  at the same step, which only an old recovery key can make, are a `fork`: no device takes either. Once every removed
  device has lost access, **Make new keys** (`POST /api/sync/rotate`, with the newest recovery key) settles it. `stale`
  only notes that no other device has checked in for a week.
- **Turning sync off** on a device that added others is refused until they are removed.
- **New keys made on another device ask you first.** A device that takes a removal or new keys it didn't make itself
  asks whether it was you, listing from the signed keyring who was removed and who keeps syncing (`pending_rotation`).
  Until you answer there, it merges and sends nothing. Keys whose own description contradicts the signed list are
  refused as forged, without asking.
  No puts back what it had and refuses those keys. This is what protects you if a removed device ever saw a recovery
  key.
- **Where it keeps things.** Keys and settings are in `sync/` beside the instance's `config.json`
  (`~/.config/agent-hub/sync/`: the keys folder is 0700 and its files 0600). What sync accepted is in the state
  folder's `sync/`.
- **A second instance** syncs only stores named `hub-test-throwaway-*`. It looks for its own GitHub repo
  (`context-hub-sync-test`), and refuses to remove devices from, or forget, a remote it didn't set up.
- **Refusals.** Each is HTTP 400 or 409 with `{"error": <one sentence>, "reason": <a fixed word>}`, and
  `GET /api/sync` gives `error` and `error_kind`, so the page never matches words.

## Access

The terminal is full shell access. The server only listens on 127.0.0.1. `~/.config/agent-hub/config.json` (mode 600,
written by `install.sh`) says how it is reached, in one of two ways:

- **On this Mac only** (`"key"`, no `"login"`): open `<origin>/?key=<key>` once; the hub answers with a cookie that
  holds the key (HttpOnly, SameSite=Strict, this origin only) and from then on every request needs it, the app's Host,
  and for writes and terminals the app's exact Origin. Anyone who can read the config file, or open the key's address
  from this browser's history, can get in: treat the key like a password, and run `sh install.sh --new-key` to change it.
- **Behind Tailscale Serve** (`"login"`): Tailscale Serve is the only way in, from your other devices too. Every
  request needs the owner's `Tailscale-User-Login`, the app's Host, and for writes and terminals the app's exact
  Origin.

Either way, programs already running on this Mac as you can reach loopback and read the config, as they could use your
shell anyway. Other accounts on the same Mac can reach loopback too; the key (or the login) is what keeps them out.

**Listening on a Unix socket** (`"listen": "unix:<full path>"` in the config; `"tcp"` or no key is loopback TCP, as
always). In Tailscale-login mode anyone on this Mac who can reach loopback can send Tailscale's headers, and the login
and address are easy to guess. A Unix socket is born 0600 inside a folder that must be this account's alone (0700, not a
link), so only you and root can connect, and the server refuses to start on a folder that isn't. Point Tailscale
Serve at it with `tailscale serve --bg --https=<port> unix:<path>`, or use `install.sh --tailscale --unix-socket`.
**It needs the open-source `tailscaled`.** The Tailscale app's network extension, the one on this Mac (1.104.7), can't
reach a Unix socket: tested on 2026-11-26 on a spare port, every Unix target answered 502 (in `/tmp`, `/private/var/tmp`
and the home folder, even with the socket opened to everyone), while a TCP target on the same port worked and carried
`Tailscale-User-Login`. `install.sh` refuses `--unix-socket` while that extension runs.

**What the owner check protects against, and what it doesn't.** Every request needs three values: the owner's login
(or the key), the app's Host, and for writes the app's Origin. That keeps out other people on the tailnet and other
sites in your browser. It does not keep out a program running as you on this Mac: the three values sit in
`~/.config/agent-hub/config.json`, which any such program can read, so an agent session here could call the hub with
`curl` and do what the kit keeps agents from doing directly: save `ORG.md`, dismiss a proposal, take back or re-allow
an item, give up a dream. A header can't tell you from a program running as you, and the hub doesn't pretend to with a
secret the same program could read. What it does instead:

- Everything done through the hub that only you may do is written down (`person-actions.jsonl` in the hub's state
  folder) with the time and the store commit it left, and Dreams lists **Done in your name** from the store's own
  history, marking what came through the hub. A line you don't recognise is how you would notice.
- An `ORG.md` save is sealed by the kit (`memcheck.py --seal`: a log row and a commit under the store's lock). If the
  kit can't seal it, the file is put back and you are told. If principles are ever left unlocked, the kit's check
  says so on Dreams.
- One function, `the_person` in `hub_data.py`, is asked before each of these. Today it decides nothing more than the
  three values already did. A real proof that you are there (a password, Touch ID) goes in that one place.
- Paired devices (below) close the biggest part of this: with "Changes only from paired devices" on, a change needs a
  cookie that no program on this Mac can read from the config.
- The same holds for an orchestrator session's decisions (README, Orchestrator): a session allowed to run commands
  without asking is a program running as you. It can approve its own plan or answer its own question through the API
  (logged as done in your name), or write the signed files directly (put back, and shown as "Changed outside the hub:
  not your approval", while the hub runs; believed if written while it doesn't).

### Paired devices

A **paired device** is a browser that holds a secret only it and the hub know: the cookie `hub_device` (HttpOnly, so
no page script reads it; SameSite=Strict; Secure over https; a year, renewed at most once a day as it is used). The
hub keeps only a salted SHA-256 of it, with the device's name and when it was paired and last used, in
`<state>/access/devices.json` (0600, written whole). Settings › Access › Paired devices lists them; there you rename
one, remove one (with Undo for a few seconds), remove all others, and turn the switch **Changes only from paired
devices** on or off (`access_paired_only`).

- **The switch** is off until the first device is paired, and pairing the first one turns it on. Removing the last
  device turns it off (it asks first). While it is on, every write the page can make (POST, PUT, PATCH, DELETE) needs
  a paired device's cookie; without one the answer is 403 `{"error": "This browser isn't paired", "unpaired": true}`
  and the page says so beside what was pressed. Reading stays open: an unpaired browser sees everything.
- **Pairing at the Mac.** With no device paired, Pair this browser asks the Mac to show a 6-digit code in a dialog
  ("Context Hub pairing code", with **Not me** and **Done**); type it into that browser. The code works once, for two
  minutes, and only for the request that asked for it. It is never in an answer, a log, the state folder or a test's
  evidence; the dialog's words go to `osascript` on its standard input, not its arguments. One dialog at a time;
  three wrong codes cancel it and the next code can be asked for a minute later; five codes in ten minutes is the
  most. After three requests in a row that ended without a pairing (wrong codes, run out, cancelled, Not me), the
  next waits ten minutes, then twice as long each time up to a day, and each code takes one wrong try meanwhile; a
  pairing ends the wait. So guessing alone for a year has under one chance in a thousand (the check works it out:
  about 380 guesses at one in a million each). If no one is logged in at the Mac or its screen is locked, there is no dialog and nothing can be paired:
  **the first pairing needs the Mac's screen.**
- **Pairing away from the Mac.** On a paired device, Pair another device shows a code (it can't be selected or
  copied: programs on this Mac can read the clipboard); type it on the new device's Pair this browser.
- **A request nobody finished** (it ran out, was cancelled, refused with Not me, or took three wrong codes) leaves a
  line in `<state>/access/attempts.jsonl`, a row on Home and a line in the section. A pairing that succeeded leaves
  none, even after a wrong try.
- **What stays open without a cookie:** every GET; the pairing routes themselves (`POST /api/access/pair/start`,
  `/pair/finish`, `/pair/cancel`) and Undo of a removal (`POST /api/access/devices/<id>/undo`, which needs the token
  the removal answered with, kept in memory for 10 seconds); the hooks' question `GET /api/orch/<sid>/person`, proved
  by the session's own token; and five writes that only keep the page's own place, never change anything of yours:
  `POST /api/reads`, `/api/settings/seen`, `/api/settings/welcome`, `/api/settings/tour`, `/api/terminal/test`.
  Changing the switch, pairing another device, renaming and removing need a paired device once one exists.
- **The running hub is the authority.** It keeps the device list and the switch in memory; a `devices.json` or a
  switch value changed by something else while it runs is put back at its next look, with a line ("The paired
  devices were changed outside the hub", "The switch was changed outside the hub"). Across a restart, the hub
  believes `devices.json` only if it is the copy it wrote itself: beside each of its writes it keeps
  `devices.json.hub`, the same text with an HMAC made with the roles key (`<state>/roles-key`, which the
  orchestrator's guards and the Bash guard already protect). A file that doesn't match is set aside
  (`devices.json.damaged-<time>`) and the marked copy put back, with the same line. With no copy that verifies, or a
  file that can't be read, no device is believed: the protection is off, and Home and the section say so ("The
  paired devices couldn't be read, so the protection is off. Pair this browser again.") until a browser is paired.
  A device record of the wrong shape is dropped with a line; nothing in either file gives an error page.
- **Nothing outside the page pairs or unpairs.** No command, config line, environment variable or link can pair a
  device or turn the protection off. `HUB_PAIR_SHOW` (A second instance) only changes where a code is shown, only on a
  second instance, and launchd's hub doesn't have it. `<state>/access/` is a protected place for the Bash guard and
  every hub session's deny rules, like the orchestrator's records.

**What it closes, and what it doesn't.** It closes the gap the section above describes: a program running as you
that reads the config can no longer approve a plan, answer a question, change a setting or save `ORG.md` through the
hub's API, because it has the login and the Host but not a paired browser's cookie. What remains possible:

- a program that reads the browser's own cookie store, or drives a paired browser (through the screen, a screen
  reader's interface or the browser's debugging port), acts as that browser;
- a stolen, unlocked paired device is a paired device until you remove it on Settings › Access;
- the terminal: with the switch on an unpaired browser's terminal only watches (tmux's read-only client; what it
  types or sizes is dropped), but a program running as you can drive tmux directly anyway
  (`tmux -L agent-hub send-keys`), or write the files the hub reads (put back while it runs, as above);
- the files across a restart: a program running as you that can read the roles key can mark a `devices.json` of its
  own, and it can cause the restart itself (stop the hub; launchd starts it again), so the mark catches an ordinary
  edit and not that;
- any other server on the hub's host: cookies belong to a host, not a port, so a paired browser that opens a page on
  the same host at another port (a dev server opened directly, not through the hub's preview) sends it `hub_device`
  too. The preview listener strips it and never lets a dev server set it; a page opened directly gets it;
- the page itself: a program that can edit the files under `hub/ui/` runs its own script inside the paired browser
  the next time the page loads, and acts as that browser.

`tests/access_check.py` checks the server offline (its own hub in a temporary folder on port 8766 and its preview
listener on 8767, or `--port`; a stand-in dialog; a fake clock for the times): every family of write refused without a cookie and let through with one, the exempt routes, codes, limits,
Not me, Undo, a change outside the hub, a damaged or unmarked file at start, two cookies, concurrent finishes, the
growing wait and its year's bound, the terminal's socket, a dev server behind the preview listener. `tests/access_browser_check.py` is the same
in the page on a lab (`--seed none` or `--seed paired` leaves a gallery; `--clear`), with the shared checks of
`tests/browser_kit.py` at every width and in both themes.

### The iPhone app

The app (its own repo; the contract is `docs/design/ios/api.md`) talks to the hub through **`/api/app/v1/<rest>`**, an
alias of `/api/<rest>`: the same guards and the same handlers, on the canonical path. It works only behind Tailscale
Serve with the phone's Tailscale signed in as the owner: `identified()` runs first for the alias as for everything.
Then `hub_app.admit` refuses any `Origin` (the hub's own and `null` too), any `Sec-Fetch-*` and any `Cookie` with 403
`{"error": "Wrong origin.", "app": "origin"}`, which shuts out every page in every browser, the hub's own and a
sandboxed artifact included; and every route but `hello` and the pairing's start, finish, cancel, poll and a
removal's Undo needs `Authorization: Bearer <id>.<secret>` (none: 401 `unpaired`; anything that doesn't fit: 401
`removed`; past 20 of those in a minute, 429 for a minute while a valid bearer still gets in, and a removed phone's
bearer still gets 401 `removed`). On the alias these
stand in for the write's Origin check; on `/api` nothing changed.

- **The token** is a paired device of kind `app`, made by the same pairing as a browser (the Mac's dialog says to
  type the code into the Context Hub app on that iPhone). `POST /api/app/v1/access/pair/finish {…, "as": "app"}`
  answers with the credential once, as `token`, and sets no cookie; over `/api` the field means nothing and a browser
  gets its cookie. The hub keeps only the salted hash, as for a browser; the secret is never written anywhere.
  A browser's cookie is matched against browser devices only and a bearer against app devices only, so neither
  works as the other. Settings › Access lists the app as "iPhone app" under its name.
- **Its rights** are a paired browser's, so it passes "Changes only from paired devices", minus a few rules
  (`hub_app.refuses`, 403 with `desk: true`): no terminal, no shell, no WebSocket (404), no change to roles (they are read-only), no sync
  setup, join, recover or rotate, nothing that opens on the Mac. **Skip permissions** from the app needs
  `"confirm": "skip-permissions"` in the request, on the mode the start would resolve to (the given one, else the
  hub's default; a hub-wide session always skips permissions, so it needs it too): without it, 409 `{"confirm":
  "skip-permissions"}`. That rule sits where the mode is decided (`hub_app.confirm_skip`, called by
  `hub_data.start_sessions` and `resume_session` and by `hub_catcher.start`), so every route that starts or resumes a
  session with permissions skipped needs it: a dream's apply and waiting session, a pull request's new session, a
  resume or `lost/resume` of a session saved in Skip permissions, the Dream Catcher. The app can't make it the default (`PUT settings {"default_mode": "bypassPermissions"}` is
  409). A start, resume or mode change that passes writes "Skip permissions, from “<device>”" to the action log
  (`person-actions.jsonl`). Browsers need no confirm, as before.
- **A removal** (Paired devices, on any paired device) takes effect at the next request (401 `removed`); an open
  stream of that device gets `event: bye` `{"why": "removed"}` and is closed at once; a stream checks again right after
  it registers and every 10 seconds, however busy its feed.
  Undo within 10 seconds brings the same token back. `hub_access.on_removed` is where the push sender listens too.
- **An older hub** reading a `devices.json` with app devices keeps them as browser devices, so on that hub an app's
  secret would work as a cookie. The owner runs one hub; noted, not guarded.
- The preview listener drops a bearer in the token's shape, as it drops the hub's cookies.
- **What the app reads that the page doesn't need** (all additive; the page ignores it). The record: each item's `id`
  (`<line>.<block>` of the transcript entry it starts at, so it stays as the transcript grows), each step's `n` (its
  place in its run, from 1) and, for Edit, Write, MultiEdit and NotebookEdit, its `path`; each file and pasted picture
  in `media` has its `size` in bytes, and a pasted JPEG whose pixel size is past its first 64 KB is read whole for it.
  `GET /api/sessions/<id>/info` gives a video's `duration`, `width`, `height` (from its MP4/MOV boxes, else Spotlight's
  `mdls`) and `poster`, a recording's `duration`, a PDF's `pages` (its page tree, also inside compressed object
  streams). `/thumb` of a video is its poster frame: Quick Look's thumbnail (`/usr/bin/qlmanage -t`, which works from
  the hub's launchd job too) made a JPEG with `sips` and cached with the other thumbnails. qlmanage waits for ever on a
  file it can't read, so an MP4 or MOV goes to it only when its boxes show a video track, a WebM only when it starts
  as one, each with an 8-second deadline, and a video that gave no frame is not tried again for a day. Anything but a
  picture, a PDF or a video is still "That file isn't an image." `GET /api/projects/progress` adds `plan` (the
  create's lines, `create_plan`, in the page's words: `newproject_check` compares them with the page's list), `done`,
  and `last`: how the last create ended (made, or the refusal in the hub's words with what came with it, its plan and
  how far it got), kept ten minutes for a phone that lost the long `POST /api/projects` answer. Uploads are as the page
  makes them (the file, then its path in the message): no change.

**Notices and the Live Activity on the iPhone** (`hub_apns.py`, `hub_notify.py`; api.md §8). The hub sends them
itself, from this Mac straight to Apple, as `~/projects/dashboard/bin/push.py` does: an ES256 provider token signed by
`/usr/bin/openssl` with the APNs key, and `curl --http2` with the address, headers and body on stdin (so `ps` shows
none of them). The hub never opens the key and never writes `config.json`.

*Owner steps, once.* Keep the APNs key (the `.p8` file from the Apple Developer account) where it already lives, outside
any repo, store or the hub's folder, readable by you only (`chmod 600`). Then add this block to
`~/.config/agent-hub/config.json`, with the key's own 10-character id and its full path:

```json
"apns": {
  "team": "K473AV4NLD",
  "key_id": "<the key's 10-character id>",
  "key": "/full/path/to/AuthKey_<key id>.p8",
  "topic": "com.christianalmurr.contexthub"
}
```

(or `"sign": ["/full/path/to/a/command", …]` in place of `"key"`: a command that reads the token's signing input on
stdin and writes the DER signature on stdout, for a key kept in the Keychain). Run `python3 hub/server.py --check`: it
says what is wrong with the block (a field missing, the key not there, readable by others, inside a repo) and never
prints anything from the key. Restart the hub. Settings › Notifications & sound › On your iPhone then says "Ready",
and "Send a test notice" sends one passive notice to each phone that turned notices on.

- **Who gets them**: an iPhone paired as the app (Settings › Access › An iPhone) that registered its token
  (`POST push/register`). The registry is `<state>/push/devices.json` (0600 in a 0700 folder no session may write); the
  sender checks at send time that the device is still paired. A removal stops everything for it at once, ends its
  Live Activity and drops its registration once the 10-second undo has passed.
- **What becomes a notice** (§8.3): a session that needs you (held 2 s, so a flapping state sends nothing), an error, a
  finish (off by default), the Dream Catcher with something waiting, a pull request that waits for you; one alert per
  session per 20 s unless the kind changes, nothing from Settings' Quiet projects, everything quiet inside the phone's
  quiet hours; withdrawn when the session moves on or is marked read.
- **What Apple carries**: the project's name and the kind, never what Claude or you wrote. The phone fetches the words
  over Tailscale (`GET push/notice/<ref>`, its own device, for an hour). The Live Activity carries the session's name and
  what it waits on (D38) while "Show names and questions in the Live Activity" is on, its default.
- **Cost**: a phone that registered counts as a hidden page, so the state loop keeps its slow lane; with only the
  phone watching it looks again anyway and refreshes the projects every 5 minutes, and still reacts within a couple of
  seconds to a hook, a status file or a pane's output. `tests/notify_cost_check.py` measures it.
- **Record**: `<state>/push/sent.jsonl` (when, device, kind, session, status, Apple's reason, the token's first 8
  characters; never a title, a body, the token or a key path), trimmed past 2000 lines.
- **Stand-ins**: `HUB_PUSH_DRY=1` runs the whole path and writes `<state>/push/dry.jsonl`; `HUB_APNS_URL` sends to a
  loopback stand-in, on a second instance only. `tests/apns_check.py` and `tests/notify_check.py` run offline.
- **Pair an iPhone** (Settings › Access): a paired browser shows the code with a QR of
  `contexthub://pair?hub=<origin>&code=<code>&until=<time>` (`hub_qr.py`, a stdlib encoder) and the address in words;
  a browser that isn't paired shows the hub's address only (`GET /api/access/qr`), and the app asks the Mac for the
  code. A hub reached on this Mac only (a `"key"`, no `"login"`) offers no button: the app reaches only an
  `https://….ts.net` hub.
- **Settings › Features › iPhone app** (`feature_iphone`, off by default, as the app is private for now) shows the
  An iPhone row and the On your iPhone block; off, the web looks as before. It gates the web only: the app's routes,
  pairing and notices keep working either way.

`tests/app_check.py` replays a fixed list of browser requests against a lab on `main` 3d1da8c and one on this tree
(identical status and refusal bodies), then checks the alias through `tests/serve_standin.py` (a stand-in for
Tailscale Serve: it drops any `Tailscale-User-*` a client sends, sets the lab's login and Host, and passes the rest on
unbuffered). `tests/app_contract_check.py` calls every route of api.md §4 through the alias on made-up sessions and
checks the fields the app reads; `--write` saves the answers and the stream as the app's fixtures.

**Repos the hub never runs git or jj in.** `NO_VCS` in `hub_base.py` is the config's `"no_vcs"` list: repos that
aren't only yours, such as a partner's repo where the kit's files stay untracked on purpose, or a shared company
monorepo (each a path from the home folder, or a whole path). Every git call the hub makes goes through `run` in `hub_base.py` or `git` in `hub_diff.py`, and both refuse
one aimed at those folders or anything inside them, so nothing is committed there and no worktree is made there. Their
sessions show no Changes, the project page shows no git log for them, "Commit the kit" is never offered, and a
session of its own (which needs a worktree) is refused with a sentence. Writing a file there, such as Steering, is
still the hub's to do. `tests/guards_check.py` checks this offline.

**Steering in a store with several repos.** The Steering block lives in `.claude/commands/dream.md` of every repo of a
store and must be the same in each. A save writes all of them or none: every file is read first (it must be there,
its block must be the one you opened, and the blocks must agree), the new files are written beside the old ones,
then swapped in, and if a swap fails the ones already swapped go back. Blocks that differ between repos are refused
rather than overwritten.

## What stays manual

- Answering Claude's first-run questions in a new folder (trust, MCP servers). The session shows as needing you.
- Writing `ORG.md` and Steering.
- Ticking a proposal's changes.
- Applying approved `ORG.md` and Steering changes: lifting the lock and running the kit's `dream_apply.py --yours`.
- Running `retire-auto-memory.sh` once a dream has carried Claude's own notes over.
- Merging a worktree's branch. The hub shows when it is merged and then cleans it up; it never merges.

## Deploying a new version

- Restart the server: `launchctl kickstart -k gui/$(id -u)/ai.agent-hub`.
- Open tabs are told. Each poll carries the build the server runs; a page from an earlier build shows "Context Hub was
  updated" with **Reload**. Until it is reloaded it may show what the new server no longer accepts, and get a refusal.
- Proposals from before the kit kept a record are not in the kit's record. They are the last rows of Dreams' **Earlier dreams**, to read; nothing in them can be ticked or applied.
- Deploy the kit first, or together: without the kit's `dream_proposal.py` and `own_notes.py` the hub says so in
  place of the proposals and leaves the "Claude's own notes" row out.

## Tests

`tests/sync_check.py` is offline: no server, no Claude session, no network (`/usr/bin/python3 tests/sync_check.py`; it
sets the six variables of a throwaway second instance itself unless all six are set). It simulates devices, each with
its own config, state and store folders in one temporary folder, meeting in a shared folder remote and in a local bare
repo that stands in for GitHub. It covers setup, pairing with its confirm, both directions, concurrent appends, and
tampered, replayed, rolled-back and missing bundles and heads. It also covers removal and rotation, recovery, the
second-instance rule, and every attack in `docs/sync-security.md` (links on the remote, a removed device forging a
rotation, junk keyrings, bundles with links or executables).

`tests/dialog_check.py` is offline too: it reads the screens in `tests/screens/`, captured from real Claude Code panes,
and checks every kind of choice above. `tests/answer_batch_check.py` is offline: a stand-in for Claude Code's question
of several takes the keys the hub presses, and it checks every answer of a batch sent at once (`answers`), Submit, and
each refusal that leaves the terminal untouched. `tests/held_check.py` is offline: prompts held back behind words unsent in Claude's input ("Send or clear your message to answer"), read and answered after Ctrl+U, `release`, a stray digit taken out again, a Deny and four prompts back to back. `tests/tall_ask_check.py` is offline: a prompt taller than the screen keeps its sign as more or less of it shows, and its command comes whole from Claude's hook. `tests/interrupt_check.py` is offline: Stop and send (`interrupt`). `tests/detect_check.py` is offline: from the same screens it checks how a state
is decided, that a finished reply quoting "trust this folder", "Enter to confirm" or "esc to interrupt" reads as done,
and how a finish is held. `tests/restart_check.py` (why, asks, `asks_as_needs`, `alive_at`, a restart and Resume all,
with real sessions) and `tests/detect_browser_check.py <folder>` (the same in the page, desk and phone) need the app. `tests/chat_check.py` is offline: questions in the record and options at the end of a reply. `tests/crew_check.py <folder>` covers What Claude runs beside itself over a made-up transcript with one of everything (`tests/crew_fixture.py`): the reader and its counts, then the strip, the sheet, Crew, Map, the timeline and going back to a prompt, in one pane, two, four and on a phone, light, reduced motion, and switched off (no Claude). `tests/chat_browser_check.py <folder>` drives the chat at a desk and on a phone over made-up sessions (a tmux pane showing a captured screen), with no Claude. `tests/questions_check.py` answers them for real from the page, at a desk and
on a phone, in headless Chrome. `tests/newproject_check.py [folder]` covers New project: names and ids, a folder already there, a
failed create taken back, Cancel and Esc, folders that don't load, the choice of folder and its search, what you may write, the list that becomes the progress, a save that fails, the first session offered, and the phone, through the API and in headless Chrome (no Claude session). `tests/codemap_check.py [--real]` covers the code map with a stand-in for Graphify: off, missing, a scan, a failed scan, a refresh, and that no file of the repo changes, `.git` included; `--real` scans once more with the Graphify installed in that instance. `tests/guards_check.py`, `tests/media_check.py` and `tests/catcher_check.py` are offline: no server, no Claude session (`/usr/bin/python3 tests/guards_check.py`, with the
six variables of a second instance set). `media_check.py` feeds made-up transcript lines for every way a picture, video,
recording or PDF reaches a chat to the chat builder, and checks what it may and may not show. The others need the app running, and start real, short Claude sessions (which
cost usage and also appear on the phone while they run).

`tests/advise_check.py` is offline (a stand-in `claude`): what New session's suggested setup reads, what it never reads, the call, its
failures, Stop and the switch. `tests/advise_browser_check.py [--seed [no-roles|orch-off]] [--lab <folder>]` runs the page in a lab with headless
Chrome; `--seed` leaves a gallery of every state and prints its addresses.

    /usr/bin/python3 tests/test_hub.py
    /usr/bin/python3 tests/browser_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/lifecycle_check.py
    /usr/bin/python3 tests/status_check.py
    /usr/bin/python3 tests/media_browser_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/questions_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/split_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/worktrees_check.py
    /usr/bin/python3 tests/worktrees_browser_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/settings_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/navigation_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/nav_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/side_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/inbox_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/ring_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/hubwide_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/theme_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/mobile_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/push_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/artifacts_check.py
    /usr/bin/python3 tests/artifacts_browser_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/preview_proxy_check.py
    /usr/bin/python3 tests/preview_browser_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/terminal_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/terminal_look_check.py <folder-for-screenshots>
    /usr/bin/python3 tests/chattabs_check.py <folder-for-screenshots>

They run only against a second instance: all six variables, with `HUB_JOBS` a throwaway folder and a port, state
folder and tmux socket that are not the installed hub's (`tests/instance.py` compares the folders as they really are,
and stops with a sentence otherwise). The socket must be the instance's alone too: a test stops at its start when another hub's
server holds the socket's lock, or the socket carries hub sessions this instance's state folder has no record of, and a
test whose session's tmux server vanishes says so in its failure line (`socket_trouble` in `tests/instance.py`). Start one as above and run them with the same variables:

    export HUB_PORT=8492 HUB_STATE=/tmp/hub2/state HUB_TMUX=agent-hub-2 HUB_CONFIG=/tmp/hub2/config.json HUB_KIT=$(cd ../agent-memory-kit && pwd) HUB_JOBS=/tmp/hub2/jobs
    /usr/bin/python3 tests/test_hub.py

Each makes a throwaway project, `hub-test-throwaway-<pid>` (a folder in your projects folder, a store in `~/agent-memory`),
works in it and removes it, along with what the kit and Claude Code kept for it, whether or not the server is still
answering. The store holds a note, `THROWAWAY-TEST-STORE.md`, saying what it is. These can't live anywhere else: the
kit makes every store in `~/agent-memory`, and the Claude sessions the tests start need the real home folder to be
signed in. So don't sync the kit into a store of that name while a test runs. `/usr/bin/python3 tests/sweep.py` removes
the ones whose test run is no longer going, and says which; each test script does the same when it starts, and ends by checking that
launchd's folder holds what it held before: no test makes a dream job there. Dream jobs are written by the tests into
the instance's own folder. The project's alert script is swapped for one that sends nothing, so a test dream never
reaches a phone.

Dreams, proposals and their states are made by the kit's own scripts in the throwaway project: its collector and
`dream_finish.py` (with the proposal's text supplied in place of the model's), `dream_apply.py`, its `--yours` pass in a
hub terminal, `dream_proposal.py applied`, the hub's own Dismiss, and `dream_due.py`. A prompt goes to a session as one
paste, the way the hub's own Close does, because typed keys that long arrive as a paste and Claude keeps only the tail. No test asks a real project or store for anything. Claude Code's
own entry for the throwaway folder in `~/.claude.json` is left, because that file isn't the hub's to edit.

`status_check.py` checks every field above against real sessions (a tool running, a turn finishing, an API failure, a
killed Claude), the review's path guards, Stop's reach, peek's answers and review comments; its first block reads screens
and patches without a session. `browser_check.py` opens the origin in the instance's config in headless Chrome and adds the owner's login header
itself, as Tailscale Serve does for a hub behind it. It needs Google Chrome in `/Applications`. `split_check.py` drags sessions into
splits with real pointer events (halves, a nested column, a swap, the split's edge, a fifth refused, Esc), sizes the
gutters by mouse and keys over a reload, opens an old `a,b,c,d` link, uses each pane's menu, checks a phone's switcher
and shut panel, and closes a real Haiku session with "Commit them first", checking the commit, the Committed line and the notice. `navigation_check.py` presses the prefix inside real terminals (n, l, j, k, directions,
swap, zoom, ⇧1 for a board) and checks no key reaches a shell, zooms over a reload, opens six panes on a wide screen,
saves, opens and deletes a board, searches Go to (and times it over 300 sessions), and uses a phone's search button and
alert bar Next; what each session is doing is laid over `/api/state` in the page, so it starts no Claude.

`push_check.py` checks the screen cache in process (a pane is captured again exactly when it printed, even within the
same second), the stream (owner only, the whole state then diffs that add up to `/api/state`, a start and a rename
within a second, pings), the page (it follows the stream, its poll slows, a dead stream comes back) and the terminal
(the DOM renderer without WebGL and the WebGL one with it, output written once a frame, a socket let go in a hidden tab
and back on return, the Copied note), with plain terminals only.

`preview_proxy_check.py` checks the preview listener over the wire against a small dev server it starts on loopback
(`tests/devserver.py`): the owner check, tickets, every port it refuses, pages with their helper, redirects, cookies,
8 MB both chunked and with a length, uploads, a stream, a WebSocket echo, that the hub's API and terminals refuse the
preview's origin, Health's row and command, and that with both switches off the listener stops and the hub's policy is
what it was. `preview_browser_check.py` drives the browser and the device preview in headless Chrome at a desk and on a
phone, with a plain terminal session that prints the dev server's address, a page inside the preview that tries to
reach the hub's API, and both switches turned off and on again live. Set `HUB_PREVIEW_PORT` with the other variables
when the instance's listener isn't on its port + 1.

The link-card guards are tested in `test_hub.py` without the internet: every kind of address the hub refuses, at the
first hop and after a redirect, against a small web server on loopback that the test lets through under one made-up
name only (an oversized page, a non-page, a slow page, a page that trickles, pictures that are too big, SVG or not what
they say).

## Known limits

- One Mac only, and macOS only (launchd, `sips`, `chflags`, `lsof` as macOS ships it).
- Terminal state on a phone browser is workable, but the Claude app through Remote Control is the better phone route.
- The hub makes its worktrees with plain `git worktree add`, which runs the kit's `post-checkout` hook. Claude Code's own
  worktrees (a helper with `isolation: "worktree"`, `claude --worktree`) now get the memory link too: the kit's settings
  name `memory` in `worktree.symlinkDirectories` and set `worktree.baseRef` to `"head"`. Every session the hub starts
  carries both settings itself, so a hub session's helpers get the link and start from its commit even in a project a
  sync hasn't reached, and even where the repo's own settings choose another `baseRef` (`--settings` wins over the
  project's file; the kit's `tests/test-worktrees.py` checks this against Claude Code). Sessions started outside the
  hub follow the repo's settings. A hook can't read `--settings`, so every session's shell is also told
  `HUB_WORKTREE_BASE=head`, and the kit's `worktree_context.py` hook then tells the session its helper starts from its
  commit. It also adds a note to the helper's own prompt naming the uncommitted files it won't have. In a jj repo with no
  `.git`, Claude Code makes no worktree at all, and a helper that asks for one doesn't start. In a repo where the kit
  isn't committed, a helper gets the memory and is sent to the main checkout's scripts to write. A `claude --worktree`
  session there gets only the link, with no guard hook: Claude Code refused shell and Write changes to memory there in
  the kit's tests, but nothing of the kit's does, so commit the kit first.
