# Context Hub for iPhone: the parity map

Every user-facing function of the hub, and what happens to it in the app. Read from the code of the
hub itself (`hub/ui/*.js`, `hub/*.py` in the public-sync checkout), 19 Dec 2026. The running hub
was not touched.

**Same** = the same function with the same words. **Adapted** = the same function in a phone shape.
**Desk-only** = not in the app, with the reason. Parity is the goal: 9 desk-only items, each
because the thing is a keyboard, a wide screen, or the Mac itself.

The app invents no function. Where the hub has none (no "Try again" after an error, no merge), the
app has none.

## 1. Home (the inbox)

| Hub | App | How |
|---|---|---|
| Headline "Nothing needs you" / "1 thing needs you" / "<n> things need you" + ". <n> finished, <n> working." | Same | The large title of the Home tab |
| Bands Needs you, Finished, Working, Idle | Same | Cards for Needs you; grouped lists for the rest |
| Cues Answer, Look, Decide, Review, Open | Same | A cue opens the session or the sheet. Answer on a question may be given from the card's sheet; a permission or a plan always opens the session (hub rule) |
| Answer sheet (peek, then answer; "Answer in your own words", "Sent. Waiting for Claude to go on.") | Same | A half sheet over Home |
| "Clear the error" | Same | On the card and in the session |
| Safety hold ("press Space first") | Adapted | No keyboard: the options arm about half a second after they appear, and nothing new ever lands under the thumb |
| Lost to a restart: "Resume all N" | Same | A card at the top of Home |
| "What happened" (commits, memory, dreams, closed sessions) | Same | A section at the end of Home |
| "Mark read" / "Mark unread" | Adapted | Swipe a row; also in the touch-and-hold menu |
| "Updated. See what's new" banner | Adapted | A row in Settings › About; no banner on Home |
| First-run tour (six steps) | Adapted | Three pairing screens; the rest is learnt in place |

## 2. Sessions

| Hub | App | How |
|---|---|---|
| Sessions page: Pinned, Needs you, Working, Finished, Also open; By status / By project; "Find a session" | Same | The Sessions tab; find is the Search tab |
| Status words and sub-states (Working: Thinking, Searching, Using a tool, Compacting, Retrying "try 2 of 5", Working in the background; Needs you; Finished; Ended; Closing; Not connected; "Claude isn't running"; "Stopped with an error"; Dreaming; Waiting; Idle; "Done, asks you") | Same | The pixel orb plus the word; never colour alone |
| Select mode (close or mark several) | Adapted | The list's Edit mode |
| Peek | Adapted | Touch and hold a row: a preview with the last message |
| Pin to the top, Rename, "Let Claude keep the title current", Go to project | Same | Session menu (⋯) and the touch-and-hold menu |
| Close session (with "Tidy up and write a handoff first", "Commit them first", "Remove the checkout (keeps the branch)") | Same | A sheet with the same choices |
| Delete session… | Same | Destructive, with a confirm |
| Ended session: Resume, the Handoff card | Same | In the chat |
| Tabs, splits, boards, pane layouts, jump numbers | **Desk-only** | A phone shows one session. The "Now bar" above the tab bar gives one-tap return to the session that needs you next |
| Raw terminal view | **Desk-only** | The owner asked for chat, not a terminal. Anything the terminal shows that matters arrives as a chat message, a step or a control |
| Scratch terminal | **Desk-only** | A shell needs a keyboard; a phone remote should not be a shell on the Mac |
| Connect phone (QR to open this session on a phone) | Adapted | Reversed: "Open on the Mac" copies the session's hub link |
| Crew view, Tiles (helpers, workflows, commands, monitors, timers; loop and goal lines; prompt timeline) | Adapted | "Beside Claude" list in the session's Details sheet; the prompt timeline as a list you can jump from |
| Crew Map | **Desk-only** | A node graph needs width; the list carries the same facts |

## 3. The chat

| Hub | App | How |
|---|---|---|
| Messages you / Claude, from the session's record | Same | Claude's text sits on the page; yours in a solid bubble |
| Folded tool steps "<n> steps, <m> failed", trace bar by kind | Same | A fold row with the trace ticks; the live fold opens by itself while Claude works |
| Thinking text is not shown | Same | |
| Live dialogs: single choice, multi choice, own words, permission ("What Claude asks to do" + the command + "Or tell Claude what to do instead"), plan ("Claude's plan"), menu | Adapted | One pattern, "the answer tray": glass, in place of the composer, the options exactly as Claude Code gives them |
| "The question changed before your answer arrived, so nothing was sent. Read it again." | Same | The tray shakes once and reloads |
| Send box: "Message Claude", "Queue a message", "Choose above first", "Not taking messages" | Same | The composer |
| Send becomes "Stop Claude" while it works | Same | The same button changes symbol |
| "Share a photo or file" | Adapted | The + button: Photos, Camera, Files |
| Mode (Plan, Ask first, Accept edits, Auto, Skip permissions) with the hub's help lines | Same | A chip in the composer opens a sheet |
| Model (Opus 5.5, Fable 5.2, Sonnet 5.5, Haiku 5.5) | Same | A chip in the composer |
| Effort (new sessions only) | Same | Only in New session, as on the hub |
| Right panel: Changes "+a −r · n files", Context "n% of limit", Ports, Subagents, Shared | Adapted | The session's Details sheet, one section each |
| Changes review: diff, Viewed, line comments, "Send n comments" | Adapted | One column, full-screen sheet; touch and hold a line to comment |
| Artifacts (pages, documents, pictures a session made) | Adapted | Listed in Details; opens in an in-app Safari view |
| Pictures, video, audio, PDFs in a message (the record's `media`: pasted images, screenshots from tool results, files Claude wrote or read) | Adapted | Thumbnails, an inline player, file cards, a full-screen viewer with zoom (spec §4.15). Bytes only from the hub's `/thumb`, `/blob`, `/file` routes |
| Link cards (the hub fetches title, site, picture: `/api/preview/link`) | Same | A card per link, fetched by the hub with its guards; opens in the Safari view. The hub's "ask before opening a link" switch is honoured |
| Upload: 40 MB, "Share images, audio, video, PDFs or text files." | Same | Photo Library, Take Photo, Choose File; HEIC to JPEG and the 2.5 MB shrink as the hub's page does |
| Worktree chip | Same | In the title line; Details shows branch and path |
| Error lines ("The API stopped this turn: …", "Claude stopped while it was working, and its process is gone.") | Same | The failed card, with "Clear the error" only |

## 4. Starting a session

| Hub | App | How |
|---|---|---|
| "What do you want to do in <project>?", "Suggest a setup" / "Start without it" | Same | New session, from the + on every root screen |
| The eight things the hub reads | Same | A row that opens the list |
| Cost line, "Nothing starts until you press Start." | Same | Above the buttons |
| Waiting, Stop, one question | Same | In place |
| The parts (How it starts, How to ask, Roles, Skills, Where, Model, Effort, Mode), each with "Why:" and its source | Adapted | One row per part; tapping a row opens its choices in a sheet |
| "The run, N steps"; the request (Outcome, Done when, Limits, Report) | Adapted | Two rows that open full-height sheets |
| "Your setup · N changed · Back to the suggestion", "Change it", "Start over", "Set it up myself" | Same | In the bottom tray and the menu |
| "Start" / "Start with an orchestrator" and the blocks | Same | The one prominent button |
| Launch presets | Same | In "Set it up myself" |
| New project (one page: New folder or Existing folders from the hub's list, Name with its live line, Steering and principles, Graphify, the "Create will" plan that ticks off, its errors and roll-back) | Adapted | The same fields as three steps and the plan (spec §4.11). The hub has no clone, no GitHub and no typed path, so neither has the app. It ends on the project's Overview with "Start the first session", as on the hub |

## 5. Orchestrator, roles, gates

| Hub | App | How |
|---|---|---|
| The orchestrator is a normal session | Same | It is a session; a Chat / Team switch sits under its title |
| Plan card ("The orchestrator's plan", rows, "Nothing starts until you approve.", "Approve and start", "Work alone instead", "Tell the orchestrator what to change") | Same | Card in the chat; the answer tray holds the three choices |
| Role gates ("<Role> waits for your answer", "Step n of N", options, "Or in your own words", "Send your answer to the <role>") | Same | In the role's tile, and as a Needs you card on Home |
| Team tiles and states (To come, Working, Step n of N, Waits for you, Done, Not finished, Stopped) | Same | Team view: one tile per role, in order |
| "Stop this role", "Stop everything", "Carry on with the <role>" | Same | Tile menu; Stop everything in the session menu, with a confirm |
| Roles list, a role's page, drafts ("Use them"), history, per-project versions, "Try <role>" | Adapted | Read everything, switch on and off, accept a draft, try a role. Writing a role's long text is left to the desk for now (open question 6) |

## 6. Pull requests

| Hub | App | How |
|---|---|---|
| List with "Waits for you: a check failed / changes were asked for / it has a conflict / N comments are open / it is approved", "Waits for checks" | Same | Pull requests, from the Search tab's grid and from a project |
| A pull request: Checks, Comments, "What happened", "About this pull request", "Open on GitHub" | Same | One scrolling page |
| "Fix checks", "Resolve conflicts", "Address N comments", "Review" / "Start a Reviewer", each showing "The message that will be sent" | Same | The action opens a sheet with the message, editable; "Nothing goes to an agent until you send it." |
| The hub never merges: "It is approved. Merging it is yours, on GitHub." | Same | No merge button. "Open on GitHub" hands over to the GitHub app |
| "Stop tracking" / "Follow it again" | Same | Menu |

## 7. Brief, Playbook, Templates, Learning

| Hub | App | How |
|---|---|---|
| Brief ("Improve it first", "Write my brief", Outcome / Done when / Limits / Report, techniques, "Start in <project>", earlier briefs) | Same | From the Search tab's grid; dictation works in every field |
| Playbook (search, cards) | Same | A searchable list |
| Templates (list, "Use it", "Find patterns", proposals "Yes, keep it" / "Edit first") | Same | "Edit first" opens a text sheet |
| Learning (role change proposals "Yes, change it in <project>" / "everywhere", "How it is doing") | Same | A card per proposal |

## 8. Projects, memory, dreams

| Hub | App | How |
|---|---|---|
| Projects list | Same | The Projects tab |
| A project's Overview: status sentence, composer, Needs you / Working / Finished / Also open, Pull requests, What happened | Adapted | The project page's top (spec §4.8): the composer becomes "New session" and "Brief" |
| "About this project": Finish setting up, Code ("Sort it out" / "Summarise it"), Memory, Dreams (Automatic dreams), Agents, Worktrees, Code map, Tools used | Same | Cards further down the project page |
| A project's agents ("Build one", "Start with this agent") | Same | A card on the project page; not drawn this round |
| Health for one project | Not on the hub | The hub's Health is hub-wide (Settings). The app shows the project's true facts side by side and invents no score |
| Remove a project | Not on the hub | No such action in the hub's UI; none in the app |
| Project tabs Overview, Memory, Dreams, Code map, Artifacts | Adapted | A segmented control; Code map as a list |
| Code map graph | **Desk-only** | A force graph does not read at 402 pt; the list has the same files and links |
| "Open in Finder" | **Desk-only** | The Finder is on the Mac |
| Hide, reorder, colour a project | Same | Edit mode in the Projects tab |
| Memory: Lessons by kind (Your rules, Decisions, Traps, What works, How it fits together, Other notes), the room meter, a lesson's facts ("How we know", "Where") | Same | Sections with "Show all N"; a lesson opens as a sheet |
| Memory: Files (Principles, Project, Agents' notes, Index); only ORG.md and Steering are edited, with the hub's save and conflict handling | Same | The same groups; the editor is a full-height sheet |
| Memory: a file's "History" (newest 30: when, who, why, old → new) | Same | A timeline under the file |
| Memory: search (lessons in the page; "Search every file" on the hub) | Same | |
| Inbox notes and agents' scratch notes (read-only; settled in a dream or the Dream Catcher) | Same | |
| "Memory has changed since you opened this." | Same | A glass bar above the tab bar |
| Dreams: review one at a time ("Remember it" / "Change it" / "Remove it" / "No"), "Apply N changes", "Dream now", dream questions ("Approve fix" / "Done" / "Reject") | Same | One change per screen, swipe between them, Apply at the end |
| Dense "See all" table of a dream | Adapted | A plain list |
| Dream Catcher ("N wait for you", "Catch dreams now", "Act on its verdicts" with its confirm, verdicts with reason and check, the buttons per kind, "Accept all recommended (N)", "Watch it", "Last runs") | Same | Its own page (spec §4.13), from the Memory tab's card and from Go to |
| Worktrees (list, Remove, Delete branch, "Clean up merged (n)") | Same | In a project |

## 9. Settings

| Hub | App | How |
|---|---|---|
| Appearance (theme) | Adapted | Match system, Light, Dark; this iPhone only |
| Notifications & sound | Adapted | Becomes "Notices and Live Activity": the same triggers, delivered by iOS |
| Keyboard; Terminal (font, look) | **Desk-only** | No keyboard shortcuts and no terminal in the app |
| New sessions (defaults, presets) | Same | |
| Roles | Adapted | See section 5 |
| Sidebar & navigation | **Desk-only** | The app has no sidebar; project order and hiding are in Projects |
| Dream Catcher | Same | |
| Features (every switch) | Same | All switches listed. Those for desk-only things (Session tabs, Pane layouts, Page keys, Jump numbers, Scratch terminal, Double-click copies…) show "On your Mac" under the label and still work |
| Alerts from terminal output (patterns) | Adapted | On and off, and the list; writing a regular expression is left to the desk |
| Sync (encrypted memory sync: status, devices) | Adapted | Status and devices; setup, join and recovery start on the Mac because they show a recovery key there |
| Health (problems and fixes) | Adapted | Every problem and its explanation; a fix that is a Mac terminal command (`gh auth login`, `brew install`) offers Copy, not Run |
| Access: "Changes only from paired devices", paired devices (Rename, Remove with Undo, "Remove all others"), "Pair another device" | Same | This iPhone is tagged "This iPhone" |
| About: version, updates ("3 new changes…", "Update now", "Check for updates", by hand, restart) | Same | Update from the phone; the app shows "Your hub is restarting" and comes back by itself |

## 10. Things only a phone has (new, none changes what the hub does)

| App | Why |
|---|---|
| Pairing with a code, the token in the Keychain | The hub's own device pairing, typed on a phone |
| Push notices: needs you, finished, failed | The hub has no push today (its `hub_push.py` is a live feed to an open page). Needs a new hub part: see `spec.md` §9 |
| A Live Activity and the Dynamic Island | "What needs me" at a glance while sessions run |
| Two Home Screen widgets, one Lock Screen widget | The same headline as Home |
| Mac unreachable, hub restarting, this iPhone removed | States a browser tab on the same network rarely sees |
| Haptics | See `spec.md` §8 |

## 11. Desk-only, in one list

1. Raw terminal view (chat was asked for).
2. Scratch terminal (a shell on the Mac from a phone is a risk, and needs a keyboard).
3. Tabs, splits, boards, pane layouts, jump numbers (one session fits a phone).
4. Keyboard settings and shortcuts, page keys (no keyboard).
5. Terminal look settings (no terminal).
6. Sidebar & navigation settings (no sidebar).
7. Built-in browser and device preview (they show pages served on the Mac's localhost inside a frame; on a phone a preview of three devices is unreadable. A session's ports are still listed in Details; whether one opens on the phone depends on the Mac serving it to the tailnet).
8. Crew Map and the Code map graph (node graphs; both have lists that carry the same facts).
9. "Open in Finder", and fixes that are Mac terminal commands (they act on the Mac's own desktop).
