# Context Hub for iPhone: the design spec

Staff product designer, 19 Dec 2026. Mock-ups: canvas page **iPhone app**
(https://claude.ai/artifact/Gqtsvi2BoUvgprsWL3xq8w), 63 screens, each in light and dark, plus two
working prototypes (round 2, 19 Dec: the project page, New project, Memory, the Dream Catcher, the
prompt and New session as pictures, media in the chat: §4.5, §4.8, §4.11 to §4.15). Reasons: `decisions.md` (D1…). Rules from Apple: `research.md`. What maps to
what: `inventory.md`. Research and mock-ups only; nothing here is built.

## 1. What the app is

A remote control for the Context Hub on your Mac. Sessions are real Claude Code sessions on the
Mac and keep running whether the phone is there or not. The phone shows each session as a chat,
tells you when one needs you, and lets you answer, approve, steer and start.

Three promises the design keeps:

1. **True data only.** Every word of state comes from the hub. The app invents no function, no
   option label and no status.
2. **Nothing risky happens by a slip of the thumb.** A permission or a plan is answered inside the
   session, with the command or the plan in view, from options that hold still.
3. **Native in shape, Context Hub in character.** iOS 27 structure, type and glass; the hub's
   colours, words, pixel marks and status orbs.

## 2. Look

- **Type**: SF Pro, the system text styles (sizes in `research.md` §3), Dynamic Type through AX5.
  SF Mono for commands, paths, branches and diffs. SF Pro Rounded for the big numerals (pairing
  code, widget count).
- **Colour**: the hub's tokens, unchanged. Dark ground #0b1020, panel #11182b, ink #eef2ff, soft
  #b4beda. Light ground #efeeea, panel #faf9f7, raised #fffefd, ink #131928, soft #474e5f. Accent
  #2f62f5 (dark) / #254fc5 (light).
- **State colours, as on the hub**: rose = needs you (#ff5c8a / #be2a5b), jade = working
  (#2dd4a0 / #117657), blue = finished (#8fb0ff / #4657b6). Rose with white text uses the darker
  fill #c22d5f in dark so it passes 4.5:1. State is never colour alone: always the orb's shape
  and a word.
- **Status orb** (the hub's pixel mark, not an SF Symbol): 3×3 jade pixels that flicker = working;
  a rose square with a slow ring = needs you; a blue square = finished; a rose cross = stopped
  with an error; a hollow square = idle.
- **Project marks**: each project's 5×5 pixel glyph in its colour, as in the hub's sidebar.
- **Icons**: SF Symbols 8, regular weight in lists, the filled variant for the selected tab.
- **Shapes**: cards 26 pt radius (22 for compact groups); rows at least 44 pt, 56–62 pt with a
  second line; sheets and trays concentric with the display corner.
- **Ambient glow**: one soft colour bloom behind the large title of a root screen, in the colour of
  the most urgent state (rose when something needs you, jade when everything is just working, none
  when all is calm). It is on the content layer, behind text, and drops out under Reduce
  Transparency and Increase Contrast.

## 3. Structure

```
Tab bar (floating glass)      Home · Sessions · Projects · Memory        ( Search )
Top left of Home              "Mac mini ●"  → Settings
Top right of root screens     +  → New session   (the one tinted control)
Above the tab bar             the Now bar: the session to look at next
```

| Tab | Root screen | Pushes to |
|---|---|---|
| **Home** (badge = things that need you) | The inbox: headline, Needs you cards, Working, Finished, What happened | A session; a pull request; a dream |
| **Sessions** | Every session, By status / By project | A session |
| **Projects** | Projects with their pulse | A project: Overview, Memory, Dreams, Code map, Artifacts, Worktrees, Pull requests |
| **Memory** | Search, Dream Catcher card, projects' lessons, What happened | A project's lessons and files, a file's history; the Dream Catcher; a dream |
| **Search** (the system search tab, `Tab(role: .search)`: the system draws it as the trailing circle or inside the bar; the app never builds its own) | "Go to": a grid (Brief, Playbook, Templates, Pull requests, Roles, Dream Catcher), recent places, the search field at the bottom | Anything |

- **Settings** is a sheet from the connection pill, not a tab (D4).
- **The Now bar** (`tabViewBottomAccessory`): one line naming the session that needs you next,
  with its cue (Answer, Look, Review). With nothing waiting it shows the session you last had open
  if it is still working; otherwise it is absent. Hidden on Home's root, where the same thing is
  the first card. It minimises with the tab bar on scroll.
- **A session** hides the tab bar: it is a full-height chat with its own bottom control.

## 4. Screens, states and exact words

Words in quotes are final copy. Where the hub already has the words, they are the hub's.

### 4.1 Pairing (three screens, once)

1. **Your hub's address.** "Context Hub" / "Your sessions run on your Mac. This iPhone is the
   remote." Field "Your hub's address" (monospace; a QR button scans it from the hub's Access
   page). Footnote "It is the address you open the hub at in a browser. Both devices need Tailscale
   on." Button "Connect".
   - Can't reach it: under the field, "Nothing answered at that address. Check that Tailscale is on
     here and on the Mac." with "Open Tailscale".
   - It answers but is not a hub: "That address answers, but it isn't a Context Hub."
2. **The code.** "Type the code on your Mac's screen" / "The Mac is showing 6 digits. Type them
   here and nowhere else." Six boxes, 3 + 3 like the Mac shows ("123 456"); the system keyboard
   offers the code if it arrives by message (`oneTimeCode`). "It works until 14:07." (the hub's
   120 seconds, shown as a clock time, as the hub does). Note: "Not at the Mac? On a device that
   is already paired, open Settings › Access and press Pair another device. Type its 6 digits here."
   - Wrong: boxes shake once, clear. "That isn't the code. 2 tries left."
   - Third wrong: "Three wrong codes, so that code is cancelled. Wait a minute, then ask for a new
     one." with "New code" enabled after 60 s.
   - Ran out: "That code ran out at 14:07. Nothing was paired." / "New code".
   - Refused at the Mac: "The request was refused at the Mac. Nothing was paired."
   - Mac locked: "The Mac couldn't show the code: its screen is locked. Unlock it, or use a paired
     device."
3. **Notices.** A jade pill "Paired as “My iPhone”". "Get a notice when a session needs you" /
   "Claude stops and waits when it has a question, a plan or a command to approve. This iPhone can
   tell you, and say when a session finishes or fails." Three example notices. "Turn on" (then the
   system prompt) / "Not now". Either way the app opens on Home.

### 4.2 Home

- Connection pill top left: "Mac mini ●" (jade dot). Top right: +.
- Large title, the hub's headline: "2 things need you" + "2 finished, 3 are working." (the
  hub's sentence, word for word). Calm: "Nothing needs you" + "3 are working." or "Everything is
  quiet."
- **Needs you**: one card per waiting session, oldest first: project mark · project · session
  name · how long. A rose label for the kind ("Claude asks", "Claude asks to run a command",
  "Claude's plan is ready", "Stopped with an error", "<Role> waits for your answer"), the
  question or the command, and one cue button: **Answer** (a question: opens the answer sheet
  over Home), **Look** (a permission, an error: opens the session), **Review** (a plan: opens
  the session), **Decide** (a dream question).
- **Working**: rows with the orb, name, project · what it is doing now ("Editing
  import/markdown.js", "Coder is on step 2 of 4"), elapsed time.
- **Finished** (unread first, blue square): "Done: <what Claude said>". Swipe: Mark read.
- **What happened**: commits, memory changes, dreams, closed sessions.
- Lost to a restart: card "3 sessions stopped when the Mac restarted" / "Resume all 3".
- Empty (no sessions at all): "No sessions yet" / "Start one and it shows up here." / "New session".
- Pull to refresh exists, though the list is live.

### 4.3 Sessions

Large title "Sessions". Segments "By status" | "By project". Bands with counts: Pinned, Needs you
(rose), Working (jade), Finished (blue), Also open. Row: orb, name, project · line, time or cue.
Swipe leading: Pin. Swipe trailing: Mark read, Close. Touch and hold: a preview and the session
menu. Top left: filter (which projects, show closed).

### 4.4 A session (the chat)

**Title bar**: Back; the name with a second line "project · state word" (the orb beside the word);
the session menu (⋯). On scroll the bar shrinks to the name.

**Content layer** (no glass, D7):
- Your messages: a solid bubble in the accent wash, right side.
- Claude's messages: plain text on the page, full width, no bubble. Code in a monospace block.
- Tool steps: one fold row per run: a trace bar (one tick per step, coloured by kind: read, edit,
  run, agent, error) + "7 steps" or "7 steps, 1 failed". Tap opens the list. The fold of the run
  in progress is open by itself and shows the last steps and the current one with a caret.
- Finished: "Finished · 12m 40s" and a card: Changes "+132 −37 · 4 files" and, if there is one,
  "Pull request #12 · Waits for checks". Each row opens its sheet or page.
- Stopped with an error: a card "Stopped with an error" + the hub's line ("The API stopped this
  turn: Overloaded. It tried 5 times.") + "Clear the error". No "Try again": the hub has none.
- Ended: the Handoff card and "Resume".

**Bottom control, one of three** (glass, D8):

| State | Control |
|---|---|
| Idle, finished | **Composer**: field "Message Claude"; + (attach); Mode chip; Model chip; Send |
| Working | A small pill "Working · 1m 04s" above the composer; field "Queue a message"; Send is **Stop** ("Stop Claude") |
| Needs you | **The answer tray** replaces the composer |
| Not taking messages | Composer dimmed: "Not taking messages"; if ended, "Resume" in its place |

**The answer tray** (D9, D10, D11). One pattern for every live dialog:
- A label line with the kind: "Choose one, or answer in your own words" / "Claude's plan" /
  "A permission prompt" / "Choose any, then Next".
- The options **exactly as Claude Code shows them, in its order, numbered, equal weight**. No
  option is blue, none is red: the app does not know which one is safe.
- A field at the bottom: "Type your own answer" (question), "Tell Claude what to change" (plan),
  "Or tell Claude what to do instead" (permission).
- The thing being decided stays in the chat above, in view: the question as a title, the plan as
  a card under the rose kind label "Claude's plan is ready" (the card keeps the plan's own
  heading and gets no second one; the tray's label line says "Claude's plan"), the command in a
  monospace card under "What Claude asks to do".
- The options arm 450 ms after the tray lands (they brighten from 30% to full). A tap before
  that does nothing.
- After a choice: the tray leaves, your choice lands in the chat as your own bubble, the composer
  returns in its working state.
- "The question changed before your answer arrived, so nothing was sent. Read it again.": the
  tray reloads with the new options; warning haptic.

**Sheets from the chat**:
- **Mode**: the five modes with the hub's lines: Plan "Reads and proposes. Changes nothing until
  you approve." · Ask first "Checks with you before edits and commands." · Accept edits "Edits
  files freely and asks before commands." · Auto "Works on its own. Risky actions are checked
  first." · Skip permissions "Never asks. Every edit and command just runs." (rose text, and a
  confirm: "Claude will run every command without asking, on your Mac." / "Skip permissions" /
  "Cancel"). If the hub refuses a change (to Plan while running), its sentence shows in the sheet.
- **Model**: Opus 5.5, Fable 5.2, Sonnet 5.5, Haiku 5.5.
- **Changes** (full height): "+132 −37 · 4 files"; files with their counts and a Viewed tick; the
  diff in one column; touch and hold a line → "What should change here?"; "Send 1 comment". Empty:
  "Nothing uncommitted in this session's folder." Footnote: "The hub compares with the last commit
  and changes nothing here."
- **Details**: Context "42% of 1M", Changes, Ports, Subagents, Beside Claude, Shared files,
  Artifacts, Worktree (branch, path).
- **Session menu**: Details · Rename · Let Claude keep the title current · Pin to the top · Go to
  tidepool · Open on the Mac · Close session · Delete session…

### 4.5 New session: the setup as a picture (D28; replaces the rows of D15)

The desk draws the run from the Brief's alphabet: an outlined square is work, a filled square a
result, an arrow is next, the figure is you (rose). The phone uses the same drawings (the hub's
own 55, from `hub/ui/brief.js`, and the roles' 5×5 marks) and the same steps and words (the desk's
`stepsOf()`), turned from a row into a column.

1. **Ask** (`NewSession`): project chip · "What do you want to do in tidepool?" · "Say it in your
   own words. Claude suggests how to run it, and draws you the run." · the text box (counter "137
   of 6,000") · "Not sure how to begin?": the Brief's five starters as cards that scroll sideways,
   each with its drawing ("Something is broken", "The same change in many places", "Something that
   comes back every week", "Something could be better", "An idea that isn't clear yet"); a tap
   puts its line in the box · "One call on your Claude plan. Your last five cost 3¢ to 9¢. Nothing
   starts until you press Start." · "Suggest a setup" (prominent) · "Start without it".
2. **Reading** (`SetupWait`): "Working out a setup · 0:06" with the working orb · "Claude is
   reading what the hub gathered about tidepool" · a strip of four step tiles, the first drawn,
   the rest at 28% ("The run is drawn here as Claude decides each step.") · the eight things the
   hub read, each with its fact once read (Project notes "CLAUDE.md, 41 lines", Memory, Sessions,
   Git, Tests, Your roles and skills, Templates, The Playbook) · "All of this, and what you wrote,
   goes to Claude in that one call, under your own sign-in. Nothing else leaves this Mac." ·
   "Stop". After 30 seconds, in soft text: "Still working. It is stopped at three minutes." One question from
   Claude arrives as an answer tray with "Skip the question". The list shows what the hub reports:
   if it reports all eight at once they appear together and only the clock runs (§9).
3. **The run** (`Setup`): "The setup is ready" · a one-sentence title ("An orchestrator with three
   roles, working until the tests pass") · the picture: one step per row down a rail, arrowheads
   between rows. A step is a tile with its drawing, a kind label, what happens, and a second line:
   - "The hub · A copy of the project · Its own worktree, on a new branch" (drawing `lanes`)
   - "Orchestrator · It reads the code and plans · Which roles, in which order" (the role's mark)
   - "You · You approve the plan · Nothing changes until you say yes" (`gate`, in rose)
   - "The team · Designer, Coder, Reviewer · As the plan says. It may stop for you · Until: npm
     test passes" (the three role marks)
   - "Claude · Claude reports · What it did, and what it couldn't check" (`line`)
   - dashed: "Afterwards · /code-review · You send it when the work is done" (`review`)

   One session instead of a team: "Claude · Claude does it · Answers once, then stops" (`once`),
   "Claude works until it is done" (`until`), "Claude repeats it" (`repeat`), "Claude splits it
   up · Helpers at once, then one result" (`stages`); third line by mode: "Asks before each
   change", "Edits without asking", "Doesn't ask". No roles: "No roles chosen yet" / "Choose at
   least one role, or start with one session".
   Under the picture, chips for the parts that are not steps: Model, Effort, Mode, Skills. Bottom
   tray: "Suggested · tap a step to see why" and "The request" (the text Claude will get), then
   the one button "Start with an orchestrator" or "Start".
4. **Why this step** (`SetupWhy`): a sheet at the medium detent; the tapped step stays in view
   above it with an accent ring. In it: the step's drawing, large; "Orchestrator · How it starts";
   the value as the title; "Why here" with Claude's reason; its source on one line ("From
   Sessions: “Notifications page”, “Fix the date picker”"); the choices for that part as radio
   rows marked "Suggested" or "You chose"; "How this works, in the Playbook". True states of the
   reason: "Claude gave no reason for this part." · "Only you know this" · "You chose One session:
   …".
5. **Changing a part** (`SetupChanged`): choosing closes the sheet and the picture is drawn again:
   steps that go fade out, steps that stay slide to their new place, new steps draw themselves on
   (motion #27 to #30). The changed step carries a 6 pt accent square and "You chose"; the title
   sentence and the button change with it; the tray reads "Your setup · 1 changed" and "Back to
   the suggestion".
6. **Start**: the sheet closes into the new session's chat.

### 4.6 Orchestrator

An orchestrator is a session. Under its title: "Chat" | "Team".
- **The plan** arrives in Chat as a card "The orchestrator's plan" (per role: what it does, "May
  touch", "Done means", "Where it stops") and "Nothing starts until you approve." Tray: "Approve
  and start" · "Work alone instead" · field "Tell the orchestrator what to change".
- **Team**: a line "3 roles, one after another. You approved the plan at 09:12." Then a tile for
  the Orchestrator and one per role, in order, each with its orb, state word and line: "To come",
  "Working · Step 2 of 5", "Waits for your answer", "Done", "Not finished", "Stopped".
- **A role gate** opens inside the role's tile (rose wash): the question, the options as radio
  rows, "Or in your own words", "Send your answer to the Coder". It is also a Needs you card.
- Tile menu: "Stop this role", "Carry on with the Coder". Session menu: "Stop everything" (confirm).

### 4.7 Pull requests

List rows: number, title, project, the wait line ("Waits for you: a check failed", "Waits for
checks", "Waits for the reviewer"). A pull request page: the wait line in its colour, title, "Made
by the session “…” · branch"; Checks (failed ones first, with the failing lines); Comments (tick
the ones to address); What happened; About. Bottom tray: the actions that apply ("Fix checks",
"Resolve conflicts", "Address 1 comment", "Start a Reviewer"); each opens "The message that will be
sent", editable, with "Nothing goes to an agent until you send it." Approved: "It is approved.
Merging it is yours, on GitHub." + "Open on GitHub". No merge button, ever.

### 4.8 Projects, and a project (D29)

- **Projects**: a row per project: mark, name, a pulse of its sessions (orbs), "2 need you" or
  "3 working" or last active. Edit: reorder and hide, kept on this iPhone (the hub keeps no order); the mark keeps the hub's colour. "+" in the list's title bar opens New
  project (§4.11).
- **A project, top** (`Project`): the mark at 60 pt, the name, one line of what it is on disk
  ("main · 3 files aren't committed" | "Everything is committed" | "No commits yet"; two repos:
  both names). The hub's own status sentence, the urgent part in rose: "1 session needs you, 1
  working. 3 memory changes to review." (also "N finished, for you to read", "N open, nothing
  running", "No session open, the last one closed 2 days ago", "A dream is running.", "N dream
  questions to answer."). The hub's two-week pulse as 14 bars: "78 changes in two weeks".
  Four actions in a row: **New session** (tinted, the only one), **Brief**, **Dream now**, and the
  hub's code action **Sort it out** (or "Summarise it" when everything is committed): it writes a
  request into New session and sends nothing. Tabs: Overview 1 · Memory 12 · Dreams 3 · Code map ·
  Artifacts. Overview lists the hub's bands: Needs you, Working, Finished, Also open. Empty:
  "Nothing has run here yet." / "Nothing is running." Error: "This project's details didn't load.
  Retrying in 20 seconds."
- **Further down** (`ProjectMore`): "Pull requests 1" with "All in tidepool"; then "About this
  project" as cards, each one true sentence and one action:
  - Finish setting up · "2 left": "Tell dreaming what matters" (Write), "Commit the kit in
    tidepool" (Commit; toast "Committed"), and the hub's other items when they apply ("Write your
    principles", "Note 3 traps you already know", "Trust tidepool: start a session and accept",
    "Move Claude's own notes into memory").
  - Code · "On main. 3 files aren't committed." · Sort it out
  - Memory · "12 lessons. Every session here starts with them." · Read it (the bar by kind on the
    board is not built: the sentence carries it)
  - Dreams · "Enough has happened for a new dream. The last dream ran 2 days ago." · Dream now ·
    switch "Automatic dreams, checked daily at 03:00" (off: "Off. Turned on, Claude rereads the
    sessions when the project is idle and suggests what to remember.")
  - Tools used · "2 errors per 100 calls at the last dream, vs 5 at the one before."
  - Agents ("None yet. An agent is Claude with one job and its own instructions." · "Build one" ·
    "Start with this agent": the hub's buttons, not drawn this round), Worktrees ("Clean up merged
    (2)"), Code map ("Off. With it, sessions can look up who calls what." · Set up).
- **Health**: the hub has no health check for one project, and the app invents none. What reads as
  a project's health is these facts side by side: setup left, uncommitted files, lessons, the last
  dream, tool errors. The hub-wide Health list stays in Settings.
- **What the project is**: the hub stores no description and shows no path. The page says what it
  is by its mark, name, repos and branch. (Open question 11.)
- **Menu (⋯)**: New session · Project settings… (Name, image, Graphify) · Mute notices and
  sounds · Colour… · Move up / Move down · Hide. No delete: the hub has none.

### 4.9 Settings (a sheet)

- Top card: "Mac mini" · "Connected · mac-mini.tail4d2a.ts.net". When there is one: "New version
  available · 3 changes" with "Later" and "Update".
- **This iPhone**: Notices and Live Activity · Appearance · Haptics and sound.
- **Sessions**: New sessions · Roles · Dream Catcher · Features.
- **System**: Sync · Health · Access · About.
- **About**: "Follows main." + commit and date · "3 new changes, newest 2026-12-19." + the list ·
  "Update now" · "Check for updates" · "Checked once a day. Nothing installs until you press
  Update. The hub restarts when it's done; sessions keep running, and this app reconnects by
  itself." By hand: "Update by hand" + the command with Copy. After: "Updated" + "What's new in the
  hub".
- **Access**: switch "Changes only from paired devices" + "On. A browser that isn't paired can
  read everything and change nothing." · Paired devices ("My iPhone · Paired today · Last used
  just now" tagged "This iPhone"; others with Rename and Remove, 10 s Undo) · "Pair another
  device" (this iPhone shows a code for the other device) · "Remove all others" · "How this iPhone
  reaches the hub": Way in "Tailscale", Address.
- **Notices and Live Activity**: Needs you (on) · A session finishes (off, as on the hub) · A
  session stops with an error (on) · Dream Catcher finishes (on) · Pull requests (on) · Live
  Activity while sessions work (on) · "Quiet between" hours.

### 4.10 The link to the Mac

| State | What shows |
|---|---|
| Connected | Pill "Mac mini" + jade dot |
| Connecting (under 2 s: nothing; after) | Pill "Connecting…" with a working orb |
| **Mac unreachable** | Pill "Not reachable" + rose dot. A glass banner under it: "Can't reach your Mac" / "Sessions keep running there. This is how things stood at 14:02; nothing here can be changed until it answers." / the likely cause when the app knows it ("Tailscale is off on this iPhone" · "Open Tailscale") / "Try again". The last known lists stay readable under a light veil; cue buttons and + are disabled; a typed message stays in the composer and is never sent late by itself |
| **Hub restarting** (after Update, or seen from `/api/update`) | Pill "Restarting…" + amber dot. Banner: "Your hub is restarting" / "It is finishing an update. Sessions keep running, and this page comes back by itself." / orb + "Trying again every few seconds". No button |
| **This iPhone was removed** | Full screen: "This iPhone was removed from your hub" / "Someone removed “My iPhone” in Settings › Access on a paired device. It can't read or change anything until you pair it again. Your sessions are untouched." / "Pair again" / "Use another hub". The token is deleted from the Keychain and the cached lists are wiped |
| Not paired for changes (the hub's switch is on and this token is read-only) | A line on any control that changes something: "This iPhone can read but not change. Pair it in Settings › Access." |

### 4.11 New project (D30)

The hub's New project is one page; on the phone it is the same fields in three steps and a plan
that ticks itself off. Nothing is added or left out: there is no clone, no GitHub and no typed
path on the hub, so there is none here. The end is the project's Overview, not a session.

1. **Where the code is** (`NewProject1`): two cards with the Brief's drawings: "New folder ·
   Starts empty, as a git repository" (default) and "Existing folders · One or more, used where
   they are". Existing: "Pick one or more" with "1 picked", a checklist of the folders in
   ~/projects that no project has (" not a git repository yet" under a plain folder), "Search
   folders" above it when there are more than 8 ("3 of 14 match", "No folder matches “q”"), and
   "These are the folders in ~/projects that no project has." States: "Loading folders…" · "No
   folders in ~/projects to pick." · "Your folders didn't load. You can still create the project
   with a new folder." + Retry. Button: Next.
2. **Name it** (`NewProject2`): "Name" (placeholder "My project", 40 characters) with the hub's
   live line under it: "Its id: kelp-api." · "Makes the folder ~/projects/kelp-api." · "Use at
   least one letter or number." · "There's already a project called tidepool." (rose, field
   outlined, Next dimmed: `NewProject2Err`) · "X already has the id kelp-api." ·
   "~/projects/kelp-api is already there. Create asks before using it." Then "Tell Claude what
   matters" · "Optional. You can write it later on the Memory page.": "What matters in this
   project (Steering)" (hint "What sessions and dreams should look for here, and what to ignore.")
   and "My principles" ("Saved in ORG.md, which every session in this project reads."). Then the
   switch "Map this codebase with Graphify" · "Runs on this Mac, without AI." · "Graphify is
   installed." | "Graphify is being installed." | "Downloads 48 MB once." (first use asks
   "Install Graphify?" · "Install when I press Create" / "Not now").
3. **Create will** (`NewProject3`): the hub's plan, line for line: "Use kelp-api, where it is" (or
   "Make the folder ~/projects/kelp-api, a new git repository") · "Make its memory,
   ~/agent-memory/kelp-api, and start a dream by itself when one is due, which uses your Claude
   plan" · "Add the memory kit to the folder: scripts/, .claude/, a link named memory, and a git
   hook that gives new worktrees that link" · "Add a section to CLAUDE.md and entries to
   .claude/settings.json. What is there stays, and you commit it" · "Save what matters as
   Steering" · "Start mapping the code, in the background". Lead: "Read what happens on your Mac.
   Nothing is made until you press Create." Button: Create.
4. **Creating…** (`NewProject4`): the same list; each line shows a tick when done, the working orb
   while it runs, a dot before. "Your Mac is doing this now. You can leave: it finishes without
   the phone." No Back, no Cancel: the hub has no cancel for a create.
5. **Made** (`NewProjectDone`): the project's Overview with "Start the first session" · "Claude
   can read the code first and tell you how it's laid out, how to run it and how to test it. It
   changes nothing." · "Write that request" (fills New session, in Plan mode; you still press
   Start) · "Finish setting up 3" · "Nothing has run here yet."

Errors, with the hub's words:
- Before Create: "Give the project a name." · "Pick a folder, or choose New folder." · "Keep the
  name to 40 characters." · "X would have the id kelp-api, and Y has it already. Pick another
  name." · "kelp isn't a folder in ~/projects." · "… is already there and isn't a folder. Pick
  another name." · "… already belongs to Y. Pick another name."
- A folder that exists: sheet "Use ~/projects/kelp-api?" · "It's already there, so the project can
  use it as it is." | "It's already there, but isn't a git repository. The project makes it one
  and leaves your files as they are." · "Use it" / "Cancel".
- Folders didn't load and none picked: "Make a new folder?" · "Your folders didn't load, so none
  could be picked. Create makes a new, empty folder for this project. To use a folder you have,
  cancel and press Retry." · "Make a new folder" / "Cancel".
- **Stopped, and put back** (`NewProjectFailed`): a rose "Stopped" label, "The project wasn't
  made" · "Everything is back as it was." (or "Not every file could be put back: look at git
  status in the folder."). The failed line has a cross and the hub's reason under it ("… has a
  /dream command of its own (.claude/commands/dream.md), and the kit would write over it. Rename
  that file, then press Create again. Nothing was changed."); lines that had run show an undo
  mark. "Create again" · "What the kit said".
- **Made, one line not saved** (`NewProjectPartial`): "kelp-api is made. Not all of it was saved";
  the failed line with its reason ("The hub didn't answer. Check the connection and try again.")
  and "Retry" (or "Replace it"); "Open the project" ("Open without saving it?" · "Open anyway" /
  "Stay").
- Leaving with text typed: "Leave without saving?" · "What you wrote for this project hasn't been
  saved."
- Lost link while creating: the link banner (§4.10); the list keeps its last state and resumes
  from `GET /api/projects/progress` when the Mac answers.

### 4.12 Memory (D31)

- **Memory tab** (`Memory`): search field "Search what Claude remembers" · the Dream Catcher card
  ("Dream Catcher · 5 wait for you" / its last-run line) · Projects, each with "12 lessons" and
  its dream line ("3 changes to decide" rose, "Nothing to decide", "Rereading 6 sessions" jade) ·
  "What happened" (the hub's lines: "A trap in tidepool, learned by Coder: …", "A dream changed 4
  lines of memory in harbor-api.", "You edited Steering in tidepool."). No sync line here: the hub
  shows sync in Settings › Sync, and so does the app.
- **A project's memory** (`MemoryLessons`): segments Lessons | Files. A card: "Every session
  starts with your rules and a list of lesson titles. About a third of the room is used." with
  the meter ("That is more than fits, so some is left out." in amber: rose stays for what needs you). Chips: Everything 12, Your
  rules 2, Decisions 4, Traps 3, What works 2, How it fits together 1, Other notes. Sections in
  that order, 5 rows then "Show all N"; "Edit rules" beside Your rules. A row: a bar in the
  kind's colour, the lesson (two lines), a second line (a trap's "→ fix", else the why), the date
  (rules: "Steering"), a flag when pinned. Pinned first, then newest. Empty: "Tell Claude what
  this project is" · Write your rules; "Say what is worth remembering" · Write Steering; "No
  lessons yet".
- **A lesson** (`MemoryLesson`): sheet: kind and date, the lesson as the title, then the hub's
  facts: "What to do" (a trap) or "Why", "More", "How we know" ("Checked: …", "Decided …", "By
  …", or "The line doesn't say"), "Pinned" ("It leads the list of titles every session starts
  with"), "Where" (file · line · heading). Buttons: "Open the file" · "History".
- **Search** (`MemorySearch`): Lessons are filtered on the phone as you type, matches marked: "3
  lessons say “save”". Under them "Search every file for “save”" runs the hub's file search (two
  letters or more, at most 80 hits, each `path:line` with its text). Empty: "Nothing under Traps
  says “q”" / "No matches for “q”" + "Clear search".
- **Files** (`MemoryFiles`): the hub's groups: Principles (ORG.md, Steering: "Yours to edit";
  Pinned "2 of at most 8"), Project, Agents' notes (each agent's scratch, "Read-only"; inbox notes
  "An inbox note · read-only here"), Index (INDEX.md, CHANGELOG.md).
- **A file and its history** (`MemoryFile`): the file with line numbers, the line you came from
  washed. "History": the hub's newest 30 changes as a timeline: who (an agent, "A dream, with
  your yes", "you"), when ("19 Dec 10:22"), why, then the old line in a rose wash and the new in a
  jade wash ("removed: …" when a line went). ORG.md and Steering add "Edit" (a full-height editor:
  Cancel / Save, toast "Saved"; conflict: "This file changed while you were editing. Your text is
  still here." · "Overwrite with mine" / "Reload and lose mine"; "Discard your edits to
  Steering?"). Any other file: "Only your principles are edited here. Agents write the rest."
- **Inbox**: inbox notes are read here and decided elsewhere, as on the hub: in the Dream Catcher
  ("Read it" · "Leave it to the next dream" · "Reject") or in a dream ("Settle an inbox note").
- **It changed while you read** (`MemoryChanged`): a glass bar above the tab bar: "Memory has
  changed since you opened this." · "Show the changes". Nothing reorders under your finger.

### 4.13 Dreams and the Dream Catcher (D32)

**The Dream Catcher** is a Claude session that works through everything dreams left waiting on
you, across projects. It runs only when you start it. It reads four kinds of thing: a dream's
changes you haven't ticked, dream questions, inbox notes, and what you approved earlier that
isn't done. For each it gives a verdict (approve, reject, mark done, or leave for you) with a
reason and what it checked. Anything holding a secret, a login or a payment it may only leave.

- **Main** (`Catcher`, `CatcherMore`): the title is the count: "5 wait for you" | "Nothing waits
  for you" | "Catching dreams". A card with the status ("It hasn't run yet." · "Last run today
  09:30. It only recommended: 3 to approve, 1 to reject." · "Last run …: 3 approved, 1 rejected,
  1 done, 1 wait on you." · "Last run …: nothing waited on you." · "The last run, …, stopped
  before it finished, so nothing was done. Run it again.") and the switch "Act on its verdicts"
  ("Only recommends" | "Acts on its verdicts"). Top right: "Catch dreams now" (toast "The Dream
  Catcher is running" | "Nothing waited, so no session was started").
  "Waiting on you" + "Accept all recommended (4)" (then "4 recommended verdicts were carried
  out."). Grouped by project ("tidepool 3 · Open Dreams"). An item: its kind ("A dream's change",
  "Dream question · for an agent", "Dream question · for you", "Inbox proposal · from Coder",
  "Approved earlier, not done yet"; " · not checked yet" before a run), the text, the verdict in
  its colour with the reason and the check ("Recommends: approve. You answered it the same way
  twice. Checked: both sessions, 10:14 and 14 Dec." · "Recommends: reject." · "Recommends: mark
  done." · "Leave for you"), and the hub's buttons for that kind: Approve / Reject · Approve fix /
  Reject · Done / Reject · Read it / Leave it to the next dream / Reject. The recommended button
  is the filled one; with "Leave for you" none is filled. After you act the row reads "Approved."
  | "Rejected." | "Done." and leaves. Foot: "Left alone this time: …" · "Decided elsewhere
  since." Blocks further down: "Its last report", "N decided in its last run", "Last runs"
  ("Acted" | "Recommended").
- **Letting it act** (`CatcherAct`): turning the switch on asks, as a sheet: "Let the Dream
  Catcher act for you?" · "Off, it only recommends. On, it finishes the queue in your name:" ·
  ticks and applies dreams' changes and writes memory · makes fixes, each on its own branch ·
  changes ORG.md and Steering when a change says so · empties the inbox and starts the fixer ·
  "Only recommend" (filled, the safe one) / "Let it act".
- **Catching** (`CatcherRunning`): "Catching dreams" · "Catching dreams, started 2 minutes ago" ·
  "Watch it" (opens its session: it is a normal chat) · "What it reads" (the four kinds with
  counts) · "It runs only when you start it." · "Last runs". Then "Carrying out its verdicts…"
  when it acts.
- **Empty**: "It decided everything in its last run." | "No project has a dream question or
  proposal waiting."
- Never from a notice or a widget: a verdict is approved in the app, with its reason in view (D9).

**A dream** (`Dream`, `DreamApply`): one change per screen, "2 of 3" and a three-part progress
bar; "See all 3" / "One at a time" top right. The card: a drawing for the kind, the hub's kind
line ("Add a trap", "Change a decision", "Remove a line", "Retire …", "Pin a line", "Unpin …",
"Merge 3 lines into one", "Split a file into 2", "Carry over one of Claude's own notes"), a
title, the diff with the hub's labels "Goes" (rose wash) / "Comes" (jade wash) / "Moves to
history", "Why …", "Seen in 2 of 4 sessions, cost about 9 turns. From “Notifications page”, today
10:14." Buttons: "No" and the hub's yes word for the kind ("Remember it", "Change it", "Remove
it", "Retire it", "Merge them", "Split it", "Pin it", "Unpin it", "Carry it over", "Set it").
Last screen: "2 changes to apply" · Yes 2 / No 1 ("You said yes" / "You said no"; "Not answered"
with "Answer the 1 left") · "Apply 2 changes" ("Apply 2 changes?" · "Keep reviewing"): it starts
a session on the Mac that writes them and opens it. Results per line: "Applied", "Already there",
"Refused", "Yours to apply", "Waiting for a session". "Dismiss" ("Dismiss this proposal?"). "The
next dream waits until you decide these changes." Dreams tab states: "Rereading 6 sessions" · "A
dream holds this project" + "Give it up" · "The last dream didn't finish" · "No dreams yet" /
"A dream turns sessions into lessons" · "Dream now" ("Dream now?" · "Reviews recent sessions and
proposes memory changes.").

### 4.14 Brief and the Playbook, drawn (D28)

- **Write a brief** (`Brief`): segments "Write a brief" | "Playbook" · "What do you want to do?" ·
  "Say it in your own words. You get the best way to ask Claude for it, and the reasons why." ·
  the box (placeholder "The way you'd say it to a colleague") · the five starters as rows, each
  with its drawing and its help line · "Write my brief" · "Earlier briefs".
- **Your brief** (`BriefResult`): "Claude is writing your brief" while it works. Then the brief as
  a document in parts, each tappable for "Why here" ("Goal leads the prompt" marks the part a
  technique added) · "Make it stronger": the techniques that fit, each with its drawing, its kind
  ("Leads the prompt", "Adds a passage", "Sent afterwards", "Only if you need it", "You set it",
  "Sets the mode", "You set it up once"), one line of why, and a switch: turning one on redraws
  the document with that part added (motion #31). Tray: "Copy prompt" · "Start in tidepool" (or
  "Start with an orchestrator").
- **Playbook** (`Playbook`): "Worth trying next" · "You haven't typed these on this Mac yet"
  (else "Good ones to start with"): two large tiles with drawings. Then the hub's eight groups
  ("Get it right first time", "Keep it going", "Do more at once", "Check the work", "Stay in
  control", "Make it stick", "Connect other things", "Look after the session"), a row per
  technique: drawing, name, when to use it; "New" on ones new in Claude Code. Search field at the
  bottom: "What's the problem?".
- **A technique** (`Technique`): the drawing at full width, drawing itself on when the page opens;
  name and what to type ("/goal") · what it is · "Good when" · "Not when" · "How to say it" (a
  copyable example) · "Use it in a brief" (the hub's words: back to Write a brief with the technique picked) · the docs link.
- The drawings are the hub's, unchanged: stroke 1.5 pt in the accent ink, results filled, the
  figure and "no" in rose, optional parts dashed. They sit on the content layer, never on glass.

### 4.15 Pictures, links, video and files in the chat (D33)

**Where each comes from.** The hub already puts them in the session record: every `you`, `claude`
and `tools` item of `GET /api/sessions/<id>/record` may carry `media` (at most 24): `{kind:
image|video|audio|pdf, path, name, w?, h?}`, `{kind: image, blob, name, w?, h?}`, `{kind: link,
url}`.

| What you see | Its source in the record | The bytes come from |
|---|---|---|
| A picture you sent | the pasted image in your message (`blob`, "Pasted image") or the uploaded file's path | `/thumb?ref=` or `?path=` at 320/640/960 px; full size `/blob?ref=` or `/file?path=` |
| A screenshot Claude took or read | an image in a tool result (`blob`, "Screenshot" or the file's name); a Read of a PNG (`path`) | the same |
| A picture, video, audio or PDF Claude wrote | Write / NotebookEdit of that type, SendUserFile, files a command changed (`path`) | `/thumb?path=` (first page for a PDF), `/file?path=` with Range |
| A link | a URL in the text (`link`) | `GET /api/preview/link?url=` on the hub: title, description, site, image id, icon; the image from `/api/preview/image?id=` |
| A code or text file Claude edited | not in `media`; it is in the step's text and in Changes / Artifacts | Changes sheet; `/preview?path=` |

**How they look** (`ChatMedia`, `ChatMedia2`, `Viewer`):
- **Pictures**: thumbnails on the content layer, 16 pt corners, a hairline. One: up to 280 pt
  wide at its own ratio (the record's `w`, `h` reserve the space, so nothing jumps). Two: side by
  side. Three or more: a row that scrolls sideways, "+4" on the last. Yours sit right, above your
  bubble; Claude's sit left, full width. A caption line under Claude's says where they are from:
  "2 screenshots · Claude took them while it worked" · "Read from tests/shots/after.png" ·
  "Written by Claude". Tap: the viewer.
- **The viewer**: full screen, black, the picture zooms out of its thumbnail (system zoom
  transition). Pinch 1× to 5×, double tap 1× ↔ 2.5×, drag down to close, swipe between the
  pictures of that session. Glass only for Close, Share and the caption bar: name, "1170 × 2532 ·
  384 KB · Claude took it at 10:12", "Show in chat". Share is the system sheet (Save to Photos,
  Copy).
- **Links**: a card: the preview image on top (cropped to 1.9:1), title (two lines), description
  (two lines), the site's icon, name and host, and a compass mark. Tap opens the page in the
  in-app Safari view; touch and hold: Open in Safari, Copy link, Share. While loading: the host
  and URL only, no skeleton. No card: a one-line link row with the reason when it is worth
  saying: "On your Mac only. No preview is fetched for it." (localhost and private addresses) or
  none (the site gave nothing). A message with more than three links shows three cards and "2
  more links".
- **Video**: inline, 16:9 or its own ratio, a play circle on glass over the poster, then the
  system's controls (play, scrub, time, mute, full screen; Picture in Picture and AirPlay come
  with them). Caption: "save-on-change.mp4 · 0:42 · 4.1 MB · written by Claude. Sound is off
  until you turn it on."
- **Audio**: a one-line player (play, scrub, time) in a card.
- **Files**: a card: a thumbnail of the first page (PDF) or the type's icon, the name, "PDF · 3
  pages · 212 KB · written by Claude", a chevron. Tap: Quick Look, with Share. A code file reads
  "Edited · +96 −0 · opens in Changes" and opens the Changes sheet at that file.
- **Sending**: "+" in the composer: Photo Library, Take Photo, Choose File. The hub's limits and
  words: 40 MB ("That file is over 40 MB."), "Share images, audio, video, PDFs or text files."
  The app converts HEIC to JPEG and shrinks pictures over 2.5 MB to 2400 px, as the hub's page
  does. The picture shows in your bubble at once with a ring while it uploads.

**Safety rules**
1. The app loads bytes only from the paired hub, over the tailnet, with its token. It never
   fetches a URL from a transcript itself: no remote image, no favicon, no tracking pixel.
2. Link cards are fetched by the hub, with the hub's guards: public addresses only (private,
   loopback, tailnet and metadata addresses refused, the address pinned), ports 80, 8080, 443,
   8443, 2 s, 512 KB, 4 redirects, type checked on the first bytes, no SVG; cached a week,
   refusals 10 minutes. A card is asked for only when it scrolls into view. Settings › Privacy
   gets one switch, "Show link previews", on by default; off, links are rows.
3. Files come only through the hub's file routes, which check the session's owner and the allowed
   roots (the project's repos, the session folder, its uploads, ~/Downloads, ~/Desktop) and
   refuse secrets (.env, keys, .ssh, .aws, Keychains). A refusal shows as a file row: "The hub
   doesn't serve this file."
4. Sizes: thumbnails only in the list (320 px for 1×, 640 or 960 on 2× and 3×). Full size is
   fetched on open. A response is at most 64 MB (video streams with Range); over that, or over
   200 MB raw, the card reads "Too large to show here · Open on the Mac". On mobile data
   (Low Data Mode, or Settings › "Load media on mobile data" off) a video loads only its poster
   until you press play.
5. Nothing plays by itself. Video starts on your tap, muted; sound comes on with the speaker
   button or the side buttons, and the choice lasts for that video only. No auto-play in lists,
   no looping.
6. SVG is never rendered as a picture (the hub refuses it from transcripts); it is a file card.
   HTML that Claude wrote opens in the sandboxed Artifacts view, never inline in the chat.
7. Links open in the Safari view, which has no access to the app's token. The hub's "ask before
   opening a link" switch is honoured: on, a tap first shows the full URL and "Open".
8. Pictures are cached on the phone only as long as the session's record is, and are wiped with
   it when the iPhone is removed (D26).

## 5. Outside the app

### 5.1 Notices (APNs)

| When | Level | Title · body | Actions |
|---|---|---|---|
| Claude asks a question | Time-sensitive | "tidepool · Notifications page" · the question | "Answer" (opens the answer sheet), up to two of Claude's own options as buttons when the hub marks the dialog a plain choice |
| Claude asks to run a command or edit | Time-sensitive | "harbor-api · Rate limit tests" · "Asks to run: npm test -- rate-limit" | "Look" only (opens the session). Never Yes from a notice (D10) |
| A plan is ready | Time-sensitive | "… · Claude's plan is ready" | "Review" only |
| A role gate | Time-sensitive | "… · Coder waits for your answer" | "Answer" |
| Stopped with an error | Active | "… · Stopped with an error" · the hub's line | "Look" |
| A session finishes (off by default, as on the hub) | Passive | "… · Finished in harbor-api" · Claude's last line | "Reply", "Mark read" |
| Dream Catcher finished | Passive | "Dream Catcher · 3 wait for you" | "Review" |
| A pull request waits for you | Active | "#12 · Waits for you: a check failed" | "Look" |

Notices for one session share a thread. A notice is withdrawn when the thing is answered
elsewhere (on the Mac, or by another device).

### 5.2 Live Activity and Dynamic Island

One activity for the hub as a whole (D17), running while any session works or waits.
- **Compact**: leading = the orb of the most urgent state; trailing = the count that needs you
  in rose ("2"), or the count working in jade when none do.
- **Minimal**: the orb alone.
- **Expanded / Lock Screen**: app mark · "tidepool · Notifications page" · "waiting 2 min" / a
  rose "Claude asks" + the question (two lines) / "3 working · 2 need you" / one button: "Answer"
  (or "Look", "Review"). When nothing needs you: the session working longest, its current step,
  and the counts; no button.
- Updates only on a change of state or of the focused session, never on every step.
- Ends 4 hours after the last session stops; a finished state stays 15 minutes.

### 5.3 Widgets

- **Medium, "Needs you"**: "2 things need you" · "3 working" · the two oldest waiting sessions.
  Calm: "Nothing needs you" · the sessions working. A row opens its session.
- **Small, "Sessions"**: the orb, a big count and its word ("3 working"), "Nothing needs you" or
  "2 need you" in rose.
- **Lock Screen, circular**: the orb and the count that needs you.
- No widget buttons that answer: a widget cannot show a command.

## 6. Liquid Glass: where it goes and where it must not

| Glass (the control layer) | Variant | Reduce Transparency |
|---|---|---|
| Tab bar and the Search circle | Regular; one `GlassEffectContainer` so they blend when close | Opaque panel colour, 1 pt hairline |
| The Now bar | Regular (the system's accessory) | Opaque |
| Bar buttons: Back, Close, ⋯, the connection pill | Regular, each a capsule or circle | Opaque |
| + (New session) | Regular, **tinted accent**: the only tinted glass in the app | Solid accent |
| The composer | Regular, one rounded rectangle; chips and buttons inside are solid | Opaque panel |
| "Working · 1m 04s" pill | Regular | Opaque |
| The answer tray | Regular, thicker; option buttons inside are solid fills | Opaque panel |
| Sheets (Mode, Model, Details, Answer, Settings) | The system sheet material: glass at the medium detent, turning opaque at full height | Opaque |
| Bottom action trays (Setup, Pull request) | Regular | Opaque |
| The unreachable / restarting banner | Regular | Opaque |
| Notices, Live Activity, widgets | The system's own material | The system's |

**Never glass**: chat messages, the plan card, the command card, diffs, tool-step folds, list
cards, status bands, the pairing screens' fields, text fields inside sheets, the role tiles, and
any button that sits on glass. Never glass over long text without the scroll edge effect between
them. Never two glass layers on top of each other. Never the clear variant. Never tint to mark
state: state colour lives in the orb and the word, on the content layer.

**Scroll edges**: the system's soft edge effect under the top bar and above the bottom control on
every scrolling screen; the chat uses the stronger "uniform bar" form at the top so text never
shows sharp through the title.

**Increase Contrast**: every glass surface gets the system border; the ambient glow is removed;
soft text steps up to ink.

## 7. Motion

All springs are SwiftUI `spring(duration:bounce:)`. Everything is interruptible. "RM" = the form
under Reduce Motion (no movement, a 150–200 ms cross-fade unless noted). Haptics are in §8.

| # | Moment | Trigger | Motion | Duration · curve | RM |
|---|---|---|---|---|---|
| 1 | Orb, working | State is working | 3×3 pixels flicker at random, 2–3 lit | 1.4 s loop, steps | Still, 5 pixels lit |
| 2 | Orb, needs you | State is needs you | A ring grows from the square and fades | 1.8 s loop, ease-out | Still, with a fixed ring |
| 3 | State change of an orb | Hub event | Magic-replace style: old pixels fall away, new draw in | 0.35 s · spring(0.35, 0.2) | Cross-fade |
| 4 | Row moves between bands | Hub event | The row lifts, travels, settles; neighbours close the gap | spring(0.5, 0.15) | Bands cross-fade |
| 5 | Headline count | Count changes | Numeric text roll ("2 things" → "1 thing") | 0.3 s · default | Instant |
| 6 | Ambient glow | Most urgent state changes | Colour and opacity ease | 0.8 s · ease-in-out | Instant |
| 7 | Tab change | Tap | The system's glass selection slides between tabs | System | System |
| 8 | Now bar appears / changes | Something starts to wait | Rises from the tab bar and morphs out of it (`glassEffectID`) | spring(0.45, 0.2) | Fade |
| 9 | Open a session | Tap a row | Zoom transition from the row (`matchedTransitionSource`); the tab bar sinks away | System zoom | Cross-fade (`crossFade`) |
| 10 | Claude's text arrives | New message | Lines fade up 8 pt, in order | 0.25 s each, 40 ms apart, max 6 | Appears |
| 11 | A step lands in the live fold | New step | The current line slides up into the list; the new one fades in with the caret | spring(0.3, 0) | Replaces in place |
| 12 | A run finishes | Working → finished | The live fold closes to one row; its trace bar draws left to right; the tick draws on | 0.4 s · spring(0.4, 0.1); tick 0.3 s Draw On | Fade |
| 13 | **The answer tray arrives** | Claude asks | The composer morphs into the tray (one glass shape growing upward, `glassEffectID`); the chat scrolls so the question sits just above it; options stagger in 30 ms apart, then arm | spring(0.5, 0.18); arm at 450 ms | The tray cross-fades in; options arm at 450 ms all the same |
| 14 | Choose an option | Tap | The option presses in (scale 0.97), the tray folds back to the composer, the choice flies up into the chat as your bubble | Press 0.12 s; fold spring(0.45, 0.1) | Tray fades, bubble appears |
| 15 | Send | Tap Send | The text lifts from the field into a bubble; the arrow becomes the Stop square (symbol Magic Replace) | spring(0.4, 0.15) | Bubble appears; symbol swaps |
| 16 | Stop | Tap Stop | The square pulses once; the pill reads "Stopping…" until the hub confirms | 0.2 s | Text only |
| 17 | Sheets | Tap a chip or a row | The system sheet, from the chip it came from where the system allows | System | `crossFade` |
| 18 | Pairing digits | Type | Each digit pops in (scale 0.6 → 1) | spring(0.25, 0.3) | Appears |
| 19 | Wrong code | Hub says wrong | The six boxes shake on x, 3 times, 6 pt; then clear | 0.4 s | Boxes flash a rose border once |
| 20 | Paired | Hub says paired | The boxes merge into the jade "Paired" pill; its tick draws on | spring(0.5, 0.2) | Cross-fade |
| 21 | Mac unreachable | 2 failed tries | The pill changes word and dot; the banner drops from under it; the list dims 34% | spring(0.45, 0.1) | Fade |
| 22 | Back online | Hub answers | The banner lifts away; rows that changed flash their wash once | 0.3 s + 0.6 s wash | Fade |
| 23 | Dream decision | Tap "Remember it" / "No" | The card slides off (right for yes, left for no); the next rises; progress fills | spring(0.4, 0.1) | Cross-fade |
| 24 | Pull to refresh | Pull | The hub mark's pixels fill as you pull | Tracks the finger | System spinner |
| 25 | Team tile changes state | Hub event | As #3, and the tile's wash eases in | 0.35 s | Cross-fade |
| 26 | Press, anywhere | Touch down | Scale 0.97, opacity 0.85 | 0.12 s ease-out | Opacity only |
| 27 | **The run is drawn** | The suggestion arrives | Top to bottom, one step at a time: the tile rises 8 pt and fades in, its drawing draws itself on (strokes first, then the filled result), the rail grows down to the next arrowhead | Per step 0.34 s rise + 0.7 s Draw On, steps 260 ms apart (6 steps ≈ 2.2 s); any touch finishes it | All steps appear at once, drawn |
| 28 | A step is tapped | Tap | The tile gets its accent ring; the sheet rises to the medium detent; the picture scrolls so the step sits above the sheet; the drawing in the sheet draws on | Sheet: system; ring 0.15 s | Sheet cross-fades |
| 29 | **A part is changed** | Choose in the sheet | The sheet leaves; steps that go fade and collapse, steps that stay slide to their place, new steps draw on as #27; the title sentence cross-fades; the accent square pops on the changed step | Collapse 0.17 s; move spring(0.4, 0.1); draw as #27 | The new picture replaces the old |
| 30 | Reading the project | Waiting | Sources tick off (tick Draw On); the first ghost tile draws; the others stay at 28% until the run arrives | Tick 0.3 s | Ticks appear |
| 31 | A technique is switched on in a brief | Switch | The new passage opens in the document (height) and washes accent once; its drawing draws on in the row | spring(0.4, 0.1); wash 0.6 s | Appears |
| 32 | A technique page opens | Push | Its drawing draws on once, at full width | 0.7 s | Drawn |
| 33 | A picture opens | Tap a thumbnail | Zoom transition from the thumbnail to full screen; chrome fades in after it lands; drag down follows the finger and shrinks back | System zoom; chrome 0.2 s | Cross-fade |
| 34 | A link card fills in | The hub answers | Title and picture fade in inside the space already reserved; no height jump after the first layout | 0.25 s ease-out | Appears |
| 35 | A picture uploads | Send | Your thumbnail shows at once with a ring that fills; the ring goes when the hub has it; on failure the thumbnail dims with "Not sent · Try again" | Tracks the upload | The same without the fill: "Sending…" |
| 36 | New project: a line finishes | Hub progress | The orb becomes a tick (Draw On); the next line's dot becomes the orb | 0.3 s | Swaps |
| 37 | New project: stopped | Hub error | The failed line's cross draws on; lines that ran change tick → undo mark one by one, bottom to top | 0.25 s each, 80 ms apart | Swaps at once |
| 38 | A Catcher verdict is carried out | Tap Approve / Reject | The row's buttons become "Approved." in place, the row closes after 0.8 s, the count in the title rolls down | spring(0.4, 0.1); numeric roll | The row is replaced by the next |

Never animated: the text of a command or a plan while it waits for you; the position of an armed
option; a blur radius (Apple: no animated blur under Reduce Motion, and we use none at all).

## 8. Haptics

| Moment | Haptic |
|---|---|
| A session starts to need you (app open) | Notification · warning |
| The answer tray's options arm | Impact · light (it says "now you can choose") |
| Choose an option, Send, Start | Impact · medium |
| Stop Claude | Impact · rigid |
| A run finishes (app open, that session in view) | Notification · success |
| Stopped with an error; wrong code; "the question changed" | Notification · error |
| Paired | Notification · success |
| Mode, model, segment, a dream's next change | Selection |
| Pull to refresh reaches its threshold | Impact · light |
| The run has finished drawing | Impact · light |
| A part is changed and the picture redraws | Selection |
| A project is made | Notification · success |
| New project stopped and was put back | Notification · error |
| A Catcher verdict is carried out | Impact · medium |
| The viewer reaches 1× or its largest zoom | Impact · soft |

"Haptics and sound" in Settings turns all of them off. No sound by default.

## 9. What the hub must grow (for engineering; not designed further here)

1. **A token for the app.** Pairing today ends in a browser cookie. The app needs the same
   pairing to return a token it keeps in the Keychain, and the hub's Origin check needs a rule
   for a client that is not a page. This includes the link-preview route, which today insists on
   a same-origin header.
2. **Push.** The hub has no push service. APNs needs a part on the Mac that holds the app's push
   key and sends on the hub's own events (needs you, finished, error, Dream Catcher, pull
   requests), plus Live Activity updates and push-to-start.
3. **Dialog kinds in the notice payload**, so a notice can tell a plain choice (answerable) from
   a permission or a plan (open only).
4. **Media (round 2).** Most of it exists: the record's `media`, `/thumb`, `/blob`, `/file`,
   `/info`, `/raw`, and `/api/preview/link`. Missing for §4.15:
   - a poster frame and the duration for a video (`/thumb` has none for video; `/info` gives no
     duration), and pixel size for a `blob` image when the record has none;
   - an id on each record item, so a file in Artifacts or Changes can point back to its message
     ("Show in chat") and Edit / MultiEdit files can be tied to the step that made them;
   - an upload that is attached to the message (today the page appends the path to the text); or
     keep it and the app does the same;
   - byte size in `media` entries, so "Too large to show here" needs no extra call.
5. **New project (round 2).** Nothing is required: `GET /api/folders`, `POST /api/projects`, `GET
   /api/projects/progress`, the two file saves, `commit-kit` and `map` cover §4.11. Worth adding:
   the step list of a create in the progress answer (today the page knows the plan itself), so
   the phone and the desk cannot drift.
6. **New session (round 2).** Nothing is required. Worth adding: gather progress per source, so
   the reading list ticks from what the hub reports and not all at once.
7. **Memory, dreams, Dream Catcher (round 2).** Nothing is required: `/api/p/<name>/memory`,
   `/lessons`, `/file` (with `history`), `/search`, `/pins`, `/dreams`, `/dream`, and
   `/api/catcher` with `run`, `auto`, `accept`, `decide` cover §4.12 and §4.13.
8. **A project's page (round 2).** Nothing is required. A one-line description of a project does
   not exist on the hub (open question 11).

## 10. Accessibility

- Dynamic Type to AX5: rows wrap to two and three lines; the composer's chips move under the
  field; the tab bar keeps the system's large-content viewer; the tray's options grow and the
  chat keeps at least a third of the screen (the tray scrolls inside itself beyond that).
- VoiceOver: an orb reads as its word ("Working", "Needs you"); a Needs you card is one element
  with its cue as the action; a trace bar reads "7 steps, 1 failed"; the tray announces "Claude
  asks. 2 options." and waits for the arming before the first option is focusable.
- Contrast: every text pair is 4.5:1 or better in both themes, measured on the opaque fallback.
- Targets: 44×44 pt everywhere, also for 36 pt circles (the hit region is larger than the circle).
- Reduce Motion and Reduce Transparency: §6 and §7. Increase Contrast: §6.
- No information by colour alone, by motion alone or by haptic alone.
- Drawings: a step's drawing is decoration (hidden from VoiceOver); the step reads as one button,
  "Orchestrator: It reads the code and plans. Why here". The run is an ordered list, "The run, 6
  steps". The changed step adds "You chose".
- Media: a thumbnail reads "Screenshot: after. Open full screen"; a link card reads its title and
  site as one link; a video's group label carries its name, length and "sound off". The viewer's
  zoom also works with the double-tap and with VoiceOver's zoom rotor. Captions and transcripts
  are whatever the file carries; the app adds none.

## 11. The canvas

Page "iPhone app", 13 rows, each screen light then dark:
1. Prototypes, press Play. **Chat**: working → a question → your answer → working → a permission
   prompt → working → finished with two screenshots; tap one and it opens full screen (round 2).
   **New session** (round 2): ask → Suggest a setup → Claude reads, the sources tick → the run
   draws itself step by step → tap any step for why-here and its source → on "It reads the code
   and plans" choose "One session" and the picture is drawn again → "Back to the suggestion" →
   Start opens the chat prototype.
2. Pairing, and the link to the Mac (address, code, notices, unreachable, restarting, removed).
3. Home (needs you, calm), Sessions, Projects, the Search tab.
4. A project, and making one (round 2): the project's top and further down; New project 1 to 3,
   a taken name, creating, stopped and put back, made with one line not saved, made.
5. A session: working, a question, a plan, a permission prompt, finished, stopped with an error,
   the Changes sheet, the Mode sheet.
6. Pictures, links, video and files in the chat (round 2): two chats, the full-screen viewer.
7. The prompt, drawn (round 2): Write a brief, Your brief, Playbook, a technique.
8. Starting a session, as a picture (round 2): ask, reading, the run, why this step, a part
   changed.
9. Orchestrator team with a role gate, a pull request.
10. Memory (round 2): the tab, lessons by kind, one lesson, search, files, a file and its
    history, changed while you read.
11. Dreams and the Dream Catcher (round 2): what waits with its verdicts, an inbox note and a
    question only for you, letting it act, catching, a dream one change at a time, apply.
12. Settings, About and updates, Access and paired devices.
13. Outside the app: Lock Screen with a notice and the Live Activity, Dynamic Island compact and
    expanded, widgets.

The boards draw the Dynamic Island but no status bar and no keyboard (the canvas rule). The
project names and data are made up (tidepool, harbor-api, atlas-notes, kelp-api). Screenshots,
the link's picture and the video's frame are drawn in CSS: the boards load nothing but the font.
Not checked: the prototypes were read as code and their stages viewed as stills; nobody has
pressed Play in the canvas yet.
