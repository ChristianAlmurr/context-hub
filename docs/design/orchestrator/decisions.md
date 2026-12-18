# Design decisions: orchestrator, roles, pull requests, learning, templates

A running log. Each line is a decision and its reason, so the design can be picked up after a gap without re-deriving
it. Newest stage at the bottom. Where a decision was the owner's or the lead's, it says so; the rest are the designer's
and can be reopened with a reason.

Read with: `ia.md` (where things live), `directions.md` (what was weighed), `spec.md` (how to build it),
`motion.md` (the five moments), `mockup/index.html` (the design itself).

## Given, not reopened (the lead's brief, 2026-12-17)

- The orchestrator is a normal session with a short role text. Roles run as Claude Code subagents and already show in
  Crew. The hub defines roles, shows the plan, holds the gates and remembers. It builds no agent runner.
- Nothing agents run by changes without the owner's yes. Roles, steps, skills, memory rules and templates are
  proposed, shown as a change (old and new words), and can be undone.
- Every feature has a switch in Settings › Features. Off means no trace. A plain session is as calm as today.
- True data only. Under ten runs: cases, no percentage.
- Four starter roles, marked as drafts: Designer, Coder, Researcher, Reviewer.
- The hub never commits, pushes or merges.

## Stage 1 (2026-12-17), before anything is built

### Where things live

1. **No new sidebar row and no new project tab.** Why: the sidebar is where you go, and none of the new things is a
   place you go to start work. A plan and a gate are questions, so they live where questions live (Home and the
   session). Roles are something you set, so they live in Settings. Templates are a way to ask, so they live in Brief.
   A sidebar row for "Orchestrators" or "Pull requests" would be a second Sessions list to keep in sync.
2. **Home stays the one place for what needs you.** A plan, a role's gate, a failing check, a role proposal and a
   template proposal are all answered in place there, in the same raised sheet a question uses today
   (`.hm-ask.rv-sheet`). Why: five new kinds of "needs you" in five places would make the hub longer. In one place
   they make Home more useful and nothing else noisier.
3. **Pull requests get pages (`#/prs`, `#/pr/<owner>/<repo>/<number>`) but no sidebar row.** Reached from Home's section, the session's
   panel, a project's page, Go to and `g p`. Why: a pull request outlives its session, so it needs an address; but
   most days none needs you, and a permanent row for a mostly empty list is noise. Owner question 2 asks this.
4. **Home gets one new section, "Pull requests", after Finished (key `4`).** Only the ones that don't need you; one
   that needs you is a card in Needs you, like everything else. Why: who it waits for is the only sort that matters.
5. **Settings › Roles sits in the Sessions group, after New sessions.** Why: a role is "what a helper starts with",
   the same kind of thing as "what a new session starts with".
6. **Templates is a third tab in Brief** (Write, Playbook, Templates). Why: picking a template is a way of writing a
   brief; it opens in Write with its blanks. A page elsewhere would split "how do I ask".
7. **"How to start" is a choice on a written brief, not a separate way in.** Two rows: With an orchestrator, One
   session. Brief suggests one and says why in the side sheet. Why: nobody should have to learn what an orchestrator
   is before they can start; they see the suggestion when it applies, with its reason, and can ignore it.

### Names

8. **"Waits for you", never "gate", in the interface.** The setting on a step reads "After this step: Carry on /
   Check the list / Wait for me". Why: "gate" is the builder's word. The person's experience is that something waits.
9. **"Team" is a word in a sentence; "Crew" stays the view's name.** Why: Crew already exists and shows every helper,
   role or not. Renaming it would break what people know.
10. **"Handed over", "Done means", "What it receives", "How it is doing", "What it learned", "Did it help?".** Plain
    words for handoff, acceptance criteria, prompt, evaluation, lessons, effect. Why: the contract asks for plain words
    that say what happens.
11. **Proposal** is the one word for a suggested change, with its kind in front: Role proposal, Template proposal (and
    Dreams' existing memory proposals). Why: one answer pattern (yes, no, undo) for all three.

### The plan

12. **Chosen: a short document answered in place** (direction A). One numbered row per role: a sentence, what it may
    touch, what done means, where it waits. Rejected a graph canvas and a prose message; see `directions.md`.
13. **A plan with a team always asks, unless "Small plans start by themselves" is on.** (The lead's rule; that
    switch ships off.) **An orchestrator that works alone shows one line in the conversation and asks nothing.** Why:
    asking permission to do the ordinary thing is the noise the brief warns against.
14. **The same plan body in three places:** Home's sheet, under the turn in the conversation, and a sheet over Crew
    (`#/s/<id>/plan`). In the conversation it leaves out the "tell the orchestrator" field, because the message box
    below it does that job. Why: one thing to learn, one thing to build.
15. **A row edits in place and the edit has Move up, Move down and Remove as buttons.** Drag, Space-lift-arrows and
    ⌥↑ ⌥↓ are faster ways to the same thing. Why: WCAG 2.5.7 asks for a way that isn't dragging, and on a phone a drag
    inside a scrolling sheet fights the scroll.
16. **Parallel roles share a number and a bracket on the left edge.** Why: order is the plan's main fact; a second
    axis for "at the same time" would need a diagram.
17. **File overlap between roles is a warning on the row**, in words, with what to do. It doesn't block. Why: the
    lead's doc says the page marks overlap; a block would be wrong when the roles run one after another.
18. **Approved, the plan folds to one line** ("You approved the plan at 14:02") and becomes the rail above Crew's
    tiles. Why: after the yes, the plan's job is to show where the run is.

### The gate marker

19. **One small mark means "it stops here until you answer": a rose bar, 24 by 6.** It cuts the line on a role's page,
    sits beside "Nothing starts until you approve" on a plan, and beside "The Designer stops here until you answer" on
    a role's question. Answered, its halves part and turn periwinkle. Why: a first try with a full-width rose rule in
    the sheet read as an error. A small mark with a sentence reads as a fact, and the same mark in three places teaches
    itself.

### Crew and Map

20. **Crew is extended, not replaced.** A rail of the plan's roles above the tiles; a role's tile gains its mark, its
    step line and "Step 2 of 6"; sections are Waits for you or Working now, To come, Done. Why: decided by the lead;
    and the tile grid already answers "who is doing what".
21. **The step line** (`.or-steps`): one 6 px square per step, a 2 px bar where the role waits. Hollow is to come,
    jade is in hand, periwinkle is done, rose waits for you. The same line is in the roles list, a tile, the rail and
    the plan. On Home's row the team shrinks once more to one square per role. Why: one drawing of "how far along",
    at three sizes.
22. **A role's mark is a hand-drawn 5×5 glyph in ink, with no colour of its own.** Why: colour is a project's
    (contract), and the four state colours are taken. Shape is free.
23. **Map for a team is a list in the plan's order joined by what was handed over**, not a free graph. Why: with
    three to six roles the order is the story; the files handed over are what a person wants to check.
24. **The sidebar gains nothing new.** The session's second line says what the team is doing ("Designer waits for
    you"); the existing Crew fold lists the roles with their step ("2/6", "waits", "done").

### Roles

25. **Chosen: the line, read downward** (direction A). Rejected stations across with a drawer, and a form.
26. **A summary sentence leads the page**: "Six steps. It waits for you once, after 'Offer directions'. Three steps
    bring their own skill." Why: the five-second read. It is generated from the role, so it is always true.
27. **Sections under the line, not tabs**: Skills, What it receives, How it is doing, History. Links at the top jump
    to them; each has its own address (`#/settings/roles/<id>/skills`). Why: tabs hide that a skill belongs to a step.
    One scroll keeps the line in reach.
28. **Text is edited where it is read.** Press a name or a sentence and type. No edit mode. Why: a mode doubles the
    page; the owner is a designer and will change words often.
29. **Edits gather; nothing is in use until "Use them".** A bar at the foot counts them ("3 changes, not in use yet"),
    takes a few words on what changed, and makes one version. Why: a version per keystroke would bury History, and a
    half-edited role must never reach a running team. This also keeps "nothing changes without your yes" true for the
    owner's own edits.
30. **Going back to a version makes a new version.** No confirm. Why: nothing is lost, so there is nothing to
    confirm; and History stays a straight line.
31. **Sessions already running keep the version they started with.** Said on the page and in every "it changed"
    message. (The lead's design stores the copy a session started with.)
32. **"After this step" lives in the step's own edit**, opened by the step's handle, with Add a step below and Remove
    step. Why: showing a control on every step would make a calm line into six dropdowns.
33. **Skills: Always, May use, At a step, as one three-way choice per skill.** The cost of Always is said in words and
    in words counted from the skill's file ("about 1,900 words, in every session that uses this role, whether it needs
    them or not"). A line closes the section with what the Always skills add to every start ("about 1,900 words"). Words
    are the skill's `SKILL.md` split on whitespace. Why: the hub can count words in a file; it can't know tokens or
    money, so it shows neither. (Confirmed by the lead.)
34. **A missing skill is said three times, calmly**: a tag in the list, a warning at the top of the role, and the
    skill's row. Each says what would happen ("the role would start without it and say nothing") and offers the two
    fixes. Why: silent failure is the worst kind here.
35. **"What it receives" shows the real text in the real order**, in six parts that open, each with its word count.
    Why: it answers "what does it actually get" without a debugging tool.
36. **"Try it" runs the role on one small task in a scratch folder** and doesn't count in "How it is doing". It uses
    the unsaved changes if there are any. Why: you should be able to test a change before it is in use.
37. **"Room" is "N of LIMIT characters", a small meter and a sentence.** It counts the role's own compiled text
    (instructions, steps and proof, without skills) against the role's `limit`. Skills are never added to it: they
    are words, said in their own section. When full, a proposal must also take something out, and shows both
    changes. Why not a percentage: it hides the limit. (The lead's definition.)
38. **Agents that are only files** (`.claude/agents`) are listed under the roles, plainly, with "Make it a role". Why:
    they exist and an orchestrator can use them; hiding them would be untrue.

### Pull requests

39. **Chosen: one line each by who it waits for, and a page that leads with a sentence** (direction A). Rejected a
    mirror of GitHub and a board.
40. **Fix checks is two presses on purpose.** The first opens the message in place: who gets it, the words (editable),
    and what is attached. The second sends. Why: the owner must see what an agent is told before it is told; and the
    log is someone else's text.
41. **The log is shown and sent as outside text.** A caption under it and a line by the message say so. A comment from
    someone without write access is unticked and tagged. Why: text from GitHub must never read as an instruction.
42. **The page's side column says who made it** (role and version, session, brief). Why: that is what makes "wake the
    same Coder" make sense, and what learning reads later.
43. **Closed without merging asks why, once, with four chips and a skip.** Why: one tap of evidence is worth more than
    none; a required field would be resented.
44. **Merged: the sheet offers to remove the checkout** and says the branch stays on GitHub. Nothing is removed
    without the press.
45. **"GitHub last answered 14:02" is always shown; offline shows the last known state and says so.** Nothing is
    guessed.

### Learning

46. **A role proposal is a Dreams change card** (`.dr-diff`, old and new words), with the evidence under it as plain
    sentences and links, and three answers: Yes, No, Only in this project. Why: the pattern exists; a role is
    one more thing a dream may propose to change.
47. **"Did it help?" is counted in runs, shown as squares, and worded as cases**: "It hasn't come back in 8 runs",
    then "8 runs is few. It reads as cases, not as a rate." Under ten, never a percentage. It always sits next to
    "Go back to version 3".
48. **"How it is doing" lists each run with how it ended** (accepted the first time, sent back, changed by you).
    Why: the owner's rule; and each line is a thing the hub saw.

### Templates

49. **A template is a request with blanks.** The blanks are what differed between the times you asked. In Brief they
    are fields inside the sentence.
50. **The proposal shows your own words, three times, with dates**, then what it would read. Why: it proves the
    pattern and shows nothing was invented.
51. **The finder reads nothing until you tick projects, and none is ticked.** Its panel sits beside the list with the
    button "Find patterns" (the lead's name). Weekly is a switch, off.
52. **The offer on Home is one quiet line under the box** ("This looks like New settings page. Use the template"). It
    appears as you type, never moves the box, and never starts anything.

### Motion

53. **Five moments, each once, each tied to something that happened**, in the pixel language (steps, squares), each
    over within 500 ms. The rule, the list and the budget are in the contract (`docs/design/2026-12-revamp.md`,
    "Special moments"); `motion.md` is the detail. Why these five: they are the five times the state of the world changes in a way worth feeling: a team
    starts, work changes hands, you let something through, a pull request ends, a role learns.
54. **None plays on a redraw or a poll, and none delays a press.** The answer is sent first; the motion is the
    receipt.

### The mock-up

55. **Two stylesheets**: `hub.css` is the hub as it is (values copied from `hub/ui/app.css`), `orch.css` is what is
    new. Why: a builder can see at a glance what to lift and what already exists.
56. **Fonts are copied into `mockup/fonts/`** (OFL, with the licence). Why: no outside request, and the folder works
    when served alone.
57. **The mock-up's own controls are dashed** (the strip at the top). Why: nobody should build them.
58. **Every name, project and number is made up.** tidepool, atlas-notes, ferry-times, quartz-ledger.
59. **Existing rounded bits are drawn square** in the mock-up (`.crew-strip`, `.proj-pill`, `.crew-from`). In
    `app.css` they still have radii from before the revamp. Phase 0 leaves them; phase 1 makes them square in the
    change that extends Crew, as an explicit step in `spec.md` 1.3. (The lead's call.)

### Switches

60. **Six switches. The four features ship on, the two behaviours ship off.** On: Orchestrator and roles (still
    tagged Trial), Pull requests, Roles learn, Templates. Off: Small plans start by themselves, Look for patterns
    every week. Off still means no trace and no background work. (The owner's decision, 17 Dec; it replaces my
    default of everything off.)

### Changed after looking at the screenshots (2026-12-17)

Each of these was wrong in a PNG and is fixed in the mock-up and the spec.

61. **Placeholders are short enough for 320 px**: "Or say what to change", "Or in your own words". Why: the longer
    ones were cut mid-word in the phone's field, and a cut instruction is no instruction.
62. **A note in the conversation is running text with its mark inline**, not a flex row. Why: at a 300 px pane each
    file name became its own column and the sentence fell apart.
63. **Under 460 px of pane the session's head drops words, not controls** ("1 working" keeps its mark and count, the
    project keeps its mark). Why: at 900 px with the side panel open, "Crew" was pushed off the edge.
64. **A role still to come shows its step count in the tile's foot** ("5 steps"), not "After the Designer" a second
    time. Why: the same words twice in one tile.
65. **The mark for changed text is a bar beside the whole paragraph.** Why: drawn on the inline text it showed as a
    speck on the first line and overlapped the first letter.
66. **On a phone the role's jump links are a two-column grid**, a role's tags wrap under its name, and a pull
    request row closes its gap. Why: a lone "History 3" on a third row, "Researc…" cut by its own tags, and a row
    that read as two.
67. **The Health row's cross sits beside the title**, not centred on the whole row. Why: centred, it pointed at the
    fix, not at what is wrong.
68. **The "very many roles" state sorts its tiles like any other** (working, then to come). Why: three waiting tiles
    sat under "Working now".
69. **No "gate" in any visible text**, including the mock-up's own captions and one evidence line ("You changed its
    direction when it waited for you"). The motion page keeps the word as a design term only.

70. **A sheet opens with focus in its field at a desk, on its close button on a phone**, and the picker's search
    row shows focus itself (a 2 px line under it). Why: the field had no visible focus, and on a phone a focused field
    raises the keyboard over the list before it has been seen.
71. **The quiet template offer is running text**, with a full touch target for its link on a phone. Why: as a flex
    row it read "New settings page  .  Use the template".
72. **A long path or command breaks after a slash, never inside a word** (a `<wbr>` after each "/"; no
    `overflow-wrap: anywhere`). Why: at 320 px the checkout's path pushed the merged pull request's sheet off the
    screen, and wrapping anywhere then cut it mid-word ("no|tifications-page").

### After the lead's answers, 17 Dec

73. **Every moment runs for at most 500 ms, first frame to last, fades included, at any size of team or list** (the owner's limit, "up to about
    500 ms"). What changed to get there: the team's stagger stops at the fourth tile and marks print at 10 ms a
    pixel (was 18); work passes in 300 ms and six steps (was 420 and seven) with the wake at 260; the merge is
    180 + 140 + 160 on fixed delays (was 300 + 180 + 200, each waiting for the last); the lesson settles in 280 ms
    and its light fades in 200 (was 480, then a 500 ms fade that ended at 980). Timed in headless Chrome, first
    start to last end: 360 to 480 ms, on the Motion page and in the story.
74. **Beats run on fixed delays, never on another animation's end, and one place sets each delay.** Why: waiting
    for `animationend` and the next frame put the merge at 577 ms when measured, though its CSS added up to 480; and
    a delay left by hand in the markup made it 580 in the story while the Motion page showed 460.
75. **The Health row is named "Helpers in worktrees" and never changes its name; the text says how things are, in one
    or two short sentences.** It reads files only. Its fix is a command the person runs, on the existing Fix line.
    There is no Repair button: the hub never changes a project's settings by itself. (The lead's facts; replaces the
    placeholder that had a Repair button.)
76. **With another Claude Code version installed, the fine row stops claiming what it hasn't seen**: "The settings
    are in place. Proven with Claude Code X; this Mac now has Y." Why: "they reach memory" is only known for X.
77. **A pull request's address is `#/pr/<owner>/<repo>/<number>`**, with a host in front when it isn't github.com;
    the page shows "#128", never the address. (The lead's format.)

78. **On and unused, a feature adds a way in and nothing else**: no count, badge, empty section, notice or tour, and
    no background work. The table is in `ia.md`, "On, and not used yet"; `spec.md` 1.6 lists the checks. Why: with the
    switches on by default, "a plain session as calm as today" has to hold with everything on, not by leaving it off.
79. **On a written brief, "How to start" is one quiet line when Brief suggests one session** ("Starts as one session.
    Use an orchestrator instead"); the two-row choice shows only when Brief suggests a team, or on that press. Why:
    with the switch on, two radio rows on every brief pushed orchestrators at requests that don't need one. (Before,
    both rows always showed.)
80. **Home's start box shows nothing about orchestrators.** The choice is inside More options only. Why: the mock-up
    had a line under the box saying so; on by default it would sit on Home for everyone, for ever.
81. **A missing or signed-out GitHub command line is a note in Health until a pull request is followed**, then a
    cross with its fix. It is never a card on Home. Why: Pull requests is on by default, and most days nobody follows
    one; a failing row for a tool that isn't needed yet is a false alarm.
82. **The Templates tab's empty state tells you to press Find patterns.** Why: it said "the finder proposes" as if it
    ran by itself, and with "Look for patterns every week" off it never does.
83. **Nothing announces the features on an update**: no tour, no "New" tag, no first-run card. Settings › About
    already says what is new.

84. **What it receives has five parts, as the hub's API gives them**: the role, skills read at its start, principles
    and memory, Claude Code's own system prompt (named, not shown), the task. Why: my six cut one text into four and
    left out Claude Code's own prompt, so "nothing else is added" was untrue. Numbers stay only if they are the real
    order. (Phase 1 review of the built page.)
85. **On a phone a role's way back is the hub's crumb ("Roles / Designer")**, not a back arrow of the page's own.
    Why: one way back across the product; the crumb was already there and tested.
86. **A project's own version is shown and cleared on the role's page, never made there.** It comes from a proposal
    answered "Only in tidepool" (phase 3). Why: an "editing for tidepool" mode doubles every state of the page, and
    nobody has needed it yet.
87. **A project's skill is grouped "In tidepool" and says "Only tidepool has it. In another project the role starts
    without it."** Why: Settings has no "this project", and a role that is the same everywhere can name a skill that
    is not.
88. **The list never says "0 runs"**, and "The four here are drafts" shows only while that is true. Why: true data,
    and a line that says nothing on every row is noise.
89. **"What it cares about" shows five lines until asked for more.** Why: the starters' text pushed step 1 under the
    fold at 1440 by 900 (seen on the built page), and the steps are what the page is for.
90. **Phase 1 leaves out Try it and "How it is doing"** (no endpoint, no run data yet); their jump link and key stay
    out with them. Off, `#/settings/roles` falls back to Appearance, the hub's way with a tab it doesn't know.

91. **"Roles you'd like" is a short list, not a page of its own inside Brief**: one line a role, six at most before
    "N more roles", flush with the two ways. Why: built with a row of two or three lines each, fourteen roles made
    the box 1,188 px high at a desk and 2,122 px on a phone (measured on the built page), on a page whose job is the
    brief.
92. **Missing skills in Brief: one warning, however many roles.** One role gets its sentence; several get one line
    that names them. They cover every role that is on, ticked or not. Why: the orchestrator may pick any of them, and
    four stacked warnings shouted over the brief.
93. **Opened from the quiet line, the side sheet gives no reason for a team** ("It plans first, and shows you the
    plan"). Why: Brief gave none; "Parts that can each be judged alone" on a typo fix is invented.
94. **In one-session mode the foot button keeps "Start in tidepool"**, the radios' class is `.br-go`, ⌘↩ works
    only while the switch is on, and a quiet line says what project memory was read. (The builder's choices,
    accepted.)
95. **"Left out with an orchestrator" doesn't promise a Reviewer**: "It plans its own helpers and its own review."
    Why: the orchestrator often works alone, and then no Reviewer checks anything.

96. **Try it in phase 1 is a normal session that runs as the role**, started from a small sheet (project, task,
    the skills that project lacks, a note when changes wait). No scratch folder, no trail in the sheet, no stop
    button there: nothing backs them, and the owner asked only that it "starts it on a small job". The sheet says
    it works in the project's own folder. (Replaces my larger Try it.)
97. **Try it offers the worktree New session offers**, by the same rule. Why: it is the one true way the hub has to
    keep a try out of the project's folder.

### After the first look at the built orchestrator pages, 17 Dec

98. **In a plan, the order on screen is the order that runs.** A move changes when the role runs: between two rows
    of one step it joins the step, anywhere else it is a step of its own; numbers always rise. Why: on the built
    page a moved row kept its step (the list read 1, 2, 1, 3) while the page announced "Researcher is now step 4 of
    4", which was untrue. The edit gets "At the same time as the row above".
99. **The team appears only when it appears.** Moment 1 plays when the plan is approved with the page open, or on
    the first look at a run that is still live, remembered per device for good. Never for a finished or stopped
    team. Why: built from my looser line ("opened for the first time in that run") it played on every first open in
    a tab, also for a team that finished an hour before, which the contract forbids ("a page opened afterwards shows
    the end state"). Marks print at 8 ms a pixel from 30 ms: at 10 and 50 the last pixel landed at 490 by the
    numbers, and 383 to 517 ms when timed.
100. **Roles that didn't finish come after "Working now", before "To come"** (the builder's order, kept). Why:
     trouble belongs above what hasn't started.
101. **A closed session's stopped team is said in its conversation**, with Resume the session. Why: a closed session
     has no Crew, and the conversation is what opens.
102. **Several needs from one session are one card on Home**, the most blocking first (plan, then questions, oldest
     first), with "1 of 2" in its head and the next one arriving in place. Why: two cards for one session read as
     two sessions, and answering the second before the first can be moot.
103. **Left out of phase 1, by choice:** the per-role fold in the sidebar, the squares on Home's rows, per-role usage
     (no true number exists) and waking one role by itself (no way to do it). A role that didn't finish gets "Ask
     the orchestrator to carry on" instead, which opens the conversation with the words typed and not sent. Why:
     a failed state with no next step is a dead end; the rest are conveniences the session's line already covers.
104. **Once you have answered, nothing says "Waits for you"**, in Crew either: "You answered: … · Carries on" until
     the role's next step. Why: on the built page the conversation said "You answered the Designer" while Crew still
     showed the question with an Answer button that opened nothing.
105. **On a phone:** Crew and Map open from the session's menu (no Tiles/Map switch), a plan row's handle is a `⋯`
     that opens the edit in view, the action row is stuck to the bottom and unsticks while a row is edited, and a
     role's name in the plan isn't a link.
106. **A number drawn on a control is a key that works there**, or it isn't drawn. Why: the sheet over Crew showed
     1 2 3 and a role's question showed 1 to 4, and none of them did anything.
107. **An answered line stays while the page is open** and is a note afterwards; focus moves to it. Why: it is
     where the gate is seen to open, and on the built page Approve swapped the whole plan for a note in under
     400 ms with nothing moving and focus dropped to the page.

108. **"Run as" lists Claude, then roles, then agent files, and stays out of the toolbar until it is used.** A role
     runs with its text added; an agent file runs with `--agent`, and the menu says in one faint line that it runs
     in place of Claude Code's own instructions. The offer "Make it a role" is one soft line under the box, only
     while a file is chosen, and leads to the button Settings › Roles already has. With roles and no agent files
     the pill is in More options only. Choosing "With an orchestrator" sets Run as aside by itself. Why: the
     switches ship on with four drafts, so a pill in everyone's toolbar would make each new session ask a question
     nobody has; a menu's rows are choices, so the warning and the offer live where the start is decided; and a
     block that says "set Run as back to Claude first" gives the person the machine's work. (The lead's decision on
     what each starts; by the designer on where it shows.)

### After the second look at the orchestrator pages and Run as, 17 Dec

109. **"Changed outside the hub" is said where the decision lives**: a note in the conversation per change, one
     warning line above the plan in Crew however many, with the list behind "What changed". Never on Home or in
     the session's line. Why: it is the one thing that says an approval wasn't the person's; the built page showed
     nothing, though every seeded session carried it. It asks nothing of the person, so it must not count as a need.
110. **Switched off, a session that was waiting says so in its own conversation**, and nowhere else. Why: "off
     means no trace" would otherwise leave a session stalled with no word; one line in the one place the person
     looks at that session is the truth about their own work, not a trace of the feature.
111. **A role left out of a team is said under "Why this team"**, in the server's words.
112. **A role's number keys work while focus is inside its card or question** (replaces "the hub's own rule" in
     106). Why: built that way and it holds; from the pane's own focus the numbers do nothing, as on Home.
113. **Run as: no "already made from this file" variant** (the hub doesn't record it), and the preview prints the
     role's file as `…/<session id>/role.md` (written at the start).

114. **The 500 ms limit is checked on the page's animation timeline; a wall-clock check may allow 600.** The
     timings stay (they add to 460). Why: on a loaded machine headless Chrome draws 7 to 16 frames a second and a
     wall clock overshoots by a frame or two without anything being longer; timed by the designer on the three
     paths of "the team appears": 378, 415 and 390 ms, first start to last end.
     The wall-clock look allows two more frames, to 900 ms at most, when Chrome drew the moment at under 40
     frames a second (added by the lead on 18 Dec after it failed about one run in three on a busy Mac; the
     timeline rule of 500 is unchanged).

### After the final confirm pass of phase 1, 18 Dec

115. **One of many is a ring with a dot only where a pick-one list sits as rows beside a pick-many list; the
     Brief's "How to start" keeps it** (14 px at a desk, 18 on a phone). The hub's rule: a pick-one marks the chosen
     option itself (a tile, a segment, a numbered answer); a square box means on or off, or many of. Why not a
     square here: the hub's ticked box is a square filled with a square, so a square "radio" would be the same
     glyph as the roles' boxes right under it. Seen on the running page in both themes at 1440 and 390. It is the
     only round control; it stays the exception, not a new habit.
116. **Edits to a waiting plan are kept in the tab and go with Approve; no draft is saved on the server**
     (replaces "saved when the row closes" in 1.2). The page says "Not saved yet: it goes with Approve." Why: the
     plan is the orchestrator's proposal and your edit is part of your answer, sent once; a saved draft would be a
     second copy for the orchestrator's next version to argue with. Accepted loss: another tab or device shows the
     plan as proposed. Checked: typed through three polls, left the page and came back, the words stayed.
117. **A conditional wait reads "May wait for you after “…”, if …"**, in the rose of a sure wait.
118. **A session that needs you has one button in its head, in every view**: "Open the plan" or "Answer the
     Designer". Phone: later. Under 360 px of pane the hub's own rule puts Chat, Terminal and Crew in the ⋯ menu.
119. **With the switch off the Roles address shows what any unknown Settings address shows (Appearance).** Agreed
     with the lead's wording of "Off means no trace": a page saying "Roles is off" would be a trace.

### After the first pass on phase 2 (the pull request tracker), 18 Dec

120. **When the line says "It waits for you", the sheet offers the thing to do, also after a request was sent.**
     The Sent line stays above the buttons as what was done ("Sent 06:25. A new session started… Open session").
     The buttons are away only while the request is in hand: waiting to send, or its session at work. Why: seen on
     the running page, #128 after a real send read "A check failed. It waits for you." over a sheet with no button,
     while the session panel still offered Fix checks. A page that says it waits for you and gives you nothing to
     press is a dead end; two places that disagree is worse.
121. **A state GitHub has not confirmed never reads as the present.** Not checked yet, no access and not found each
     get their own line, sheet and row word (2.2, 2.4); what was last known is said as last known, with its time.
     Why: a link added by hand read "It waits for a reviewer" before GitHub had answered once, and a pull request
     GitHub no longer knows sat in History as "Waits for a reviewer". True data only.
122. **A closed row says "Closed without merging", or "Closed: done another way" once you said why.** Never the
     state twice ("Closed: closed without merging", seen on every closed row).
123. **On a phone the top bar's "Open on GitHub" is a plain icon button**, like Search beside it: 44 px, no box.
     Why: the boxed icon next to an unboxed one reads as a different kind of control. The words stay as its name.
124. **The spec's phase 2 now says what was built**, after the lead's decision 12 with the owner: on Home a pull
     request that waits for you is a row that opens its page (no sheet answered in place), no "nothing moved for a
     week" line, no merge moment, no letter keys on the page, no `#/s/<id>/pr` address. My call on the three
     things the builder left out: none blocks this phase. The panel's address can wait (the tab is one press
     away); removing a merged checkout stays a link to the project until worktree removal has its own confirm;
     Home's key hint should name `4` when the section is there (the key already works), as polish.
125. **The message field shows the whole message, and the caret starts at its end.** It grows to its text up to
     half the screen's height. Why: the promise is "you read the message before it goes"; at 390 the sixth line
     was cut in half, and typing landed in front of the first word.

### After the second pass on phase 2, 18 Dec

126. **Several things waiting at once: one sheet leads and the rest are "Also:" lines under it** (the builder's
     fallback, accepted as the pattern). Why: four sheets would make four primary buttons; one headline with quiet
     lines keeps one thing to do first and hides nothing. One change to it: the comments line shows the comments
     ("Show them") and never opens a message. Seen on #149: "Address comments" opened "Address the 11 comments I
     ticked" with eleven comments attached that the page had never shown and nobody had ticked. That breaks "you
     read it before it goes", and would carry a comment from someone without write access the day one is among them.
127. **In the send flow focus never falls to the top of the page.** Seen: after Send (click and ⌘↵), on opening a
     step that can't send, and on Esc from a step opened by an "Also" line, focus was on `body`. Where it goes is in
     2.4.
128. **A request whose end the hub didn't see reads "may not have reached", not "didn't reach".** Seen on #146 and
     #148: the line said "Your request didn't reach the session." over a notice saying the hub can't say whether
     it did. Nothing is guessed, in either direction.

### After the one pass on phase 3 (learning), 18 Dec

Numbered from 150: 126 to 128 are on the phase 2 branch and 140 to 145 on the phase 4 branch.

150. **Undo right after a Yes puts everything back as it was before the press.** The proposal waits again (the
     role's page, Home, the counts, the Dreams card), and nothing is listed under "What it learned". Why: seen on
     the running page, after Yes and Undo the proposal was gone for good though nobody had decided it, the Dreams
     card still said "You said yes in the hub.", and the lesson read "Too early to say" above "You took it back".
     An undo that leaves three untrue lines is not an undo. A template's Undo already works this way.
     "Go back to version n", pressed later on a lesson, is a different act: the lesson stays, with "You took it
     back on 18 Dec." and what was counted until then.
151. **A run's row is named by its session's title; "A run" is the fallback when the hub no longer has the
     session, and is not a fault.** Checked by feeding titles to the running page: the rows read as the spec's.
     The lab's seed should hold titles, so the check sees the real row.
152. **After "Go back to version n" focus is on the lesson's "You took it back" line; a switch keeps focus when
     pressed.** Seen: both dropped focus to the top of the page. Same rule as decision 127.
153. **The count beside Home includes role proposals from the first draw, on every page.** Seen: opened on a
     Settings page the sidebar said 3 for about ten seconds, then 7.
154. **A Yes for one project says so without a version number**: "In tidepool the Designer has the change now. New
     sessions there use it; running ones keep theirs." Why: "(its own version 1)" sat under a head that says
     "Version 1" and reads as if nothing changed; the band under the head already shows what differs in tidepool.
155. **The default Yes is this project; "Everywhere" is the quiet third**, also when the dream saw it in two
     projects (the lead's decision 12 with the owner). The spec's "Seen twice, in two projects" wording waits for
     the phase that lets a lesson go everywhere by itself. The line reads "Seen in 2 of 3 sessions".

### After the one pass on phase 4 (templates), 18 Dec

Numbered from 140: 126 to 128 were written on the phase 2 branch after this one was cut, and the gap keeps the
numbers apart when the branches meet.

140. **A picked template is not sent with an empty blank.** Write my brief (and ⌘↵) with a blank left empty sends
     nothing: focus goes to the first empty blank and one line says which. Why: seen on the running page, the
     request went to Claude as "Keep the {tone} of the other pages." A raw placeholder in the person's own request
     is a mistake nobody chose. To leave a blank out on purpose there is "Edit as text".
141. **The band's second action is "Edit as text", not "Clear".** It turns the sentence into Brief's plain field
     with what was filled in kept; that is what "write over it" promised, and "Clear" reads as throwing it away.
142. **A blank's field grows with what is typed**, from 14ch to the width of the sentence. Why: "what it sets" is a
     phrase by nature, and at a fixed 120 px most of it was hidden in the request the person is asked to read
     before starting.
143. **Esc in a field of these pages does what the field's Cancel does, and focus stays put.** In the filter it
     empties the filter and shows every row again (focus stays in the field); in "Edit first" it cancels the edit
     (focus back on Edit first). Seen: Esc emptied the filter's field and left one row showing; Esc left the
     proposal's form open with focus on `body`.
144. **Brief's tabs keep the current one in view, and the first reads "Write" under 360 px.** Seen at 320: on the
     Templates page its own tab was cut to "Tem".
145. **New session's "From a template" sits with the other quiet links under the box** ("Add another agent · Add
     one in another project · From a template"), not under the Start bar. Why: it is a way to fill the box, and
     under the primary button it read as a stray footer link.

### Paired devices (phase 5), the spec, 18 Dec

Numbered from 160: 150 to 155 belong to phase 3.

160. **Paired devices is one section on Settings › Access, and pairing is a block that opens in place, never a
     dialog of the hub's own.** Why: "return to where he was" then costs nothing, the plan's sheet never gets a
     second dialog on top, and one block is built and checked once for every place a change can be refused.
161. **The code goes in one field, not six boxes.** Why: paste, the keyboard's own code suggestion, Backspace and a
     screen reader all work in one field without code of ours; six boxes break each of them unless every case is
     rebuilt by hand. It shows as "418 207" and sends itself at the sixth digit.
162. **The switch reads "Changes only from paired devices", not "Decisions…".** Why: it stops every change (a
     message to a session, a setting, a start, a close), and a name that says "decisions" would make the first
     refused message read as a fault.
163. **Nothing is sent again after pairing; he presses the answer himself.** Why: the point of the feature is that a
     change is a press in a paired browser. A press made before pairing and replayed after it is a change nobody
     made in a paired browser, and the plan may have changed in between.
164. **With a device already paired, "Pair this browser" asks the Mac for nothing until he says he is at it.** With
     none paired it asks at once. Why: from a phone away from the Mac the dialog would open unseen and be logged as
     an attempt nobody finished; with none paired the Mac is the only source, so the extra press would be noise.
165. **A code's life is a clock time ("It works until 14:04"), never a countdown.** Why: a ticking number is motion
     that says nothing new, and a live region would read it out every second.
166. **A code shown in a paired page has no Copy and can't be selected.** Why: programs on the Mac can read the
     clipboard, which is the reader this feature exists to keep out. The page says so in one line.
167. **The Mac's dialog quotes the browser's name, says where the code may be typed and where never, and has "Not
     me".** Why: the name is what the browser said about itself and a program can say anything, so the dialog leans
     on "if you didn't just ask" instead; "never into a session, a terminal or a chat" is the one way a program
     could get the code, by asking him for it.
168. **Remove has Undo everywhere, this browser included; a confirm comes first only when the removal turns the
     protection off (the last device) or takes several at once.** Focus starts on keeping. Why: one rule for the
     person, and a question only where the result is more than the row he pressed.
169. **Every request that doesn't end in a pairing leaves the quiet line; one that ends in a pairing leaves none,
     however many wrong tries.** The words don't accuse, and "That was me" takes it away. Why: a cancelled request
     is as much a signal as one that ran out, and a wrong digit followed by the right code can only be the person
     at the Mac's screen.
170. **Not paired, with the protection on, is said before the press where he goes to act** (an answer, the message
     box, a Settings page, Home's first line) **and after the press everywhere else.** The answer keys answer
     nothing there. Why: finding out after typing a message or pressing Approve is the worst moment to learn it,
     and marking every control in the hub would shout.
171. **An unpaired browser sees the device list without Rename or Remove.** Why: the row above says why and offers
     the one thing it can do; a list of controls that all refuse is noise on the page that matters most.
172. **Away from the Mac with no paired device, the page says he can't pair now, and offers no way round.** No
     command, config line or link turns the protection off or pairs a device. Why: whatever he could run, a program
     running as him could run.
173. **Settings › Access's lead becomes "Who can reach this hub, where, and which browsers may change things."**
     Why: "only shown here" stopped being true of the page; it stays true of the five facts and their note.

### After the one pass on phase 5 (paired devices), 18 Dec

174. **The message box, a memory change on Dreams and lifting a stop say "not paired" after the press, not
     before; the line then sits at the control.** This changes 170 for those three. Why: the builder left them
     as they are and the cost is small, since what was typed is kept and one press sends it after pairing. What
     doesn't hold is where the line went: seen on the running page, a refused message put the line and its
     button at the top of the page, 900 px from the box, and moved everything down.
175. **Home's row for a pairing nobody finished has no "That was me"; opening the section clears it.** Why: no
     row on Home carries a button, and the section's line has it. While the row shows, Home counts it.
176. **A sixth state, as built: five codes in ten minutes and no more until a named minute.** Why: it is the
     builder's limit and its words are plain; the spec now has it.
177. **In the plan's sheet the "not paired" line belongs to the sticky foot.** Why: seen at 390 and 320, the sheet
     opened with two dimmed answers in view and the reason below the fold.

### Lead's decisions, phase 5 (paired devices), 18 Dec

- **The five bookkeeping POSTs stay exempt from "changes only from paired devices".** Why: the reviewer checked
  each one (reads, settings/seen, settings/welcome, settings/tour, terminal/test) and none takes anything harmful.
  (By the lead, after the review of phase 5.)

### Open, with the default taken

- Does the merge (moment 4) read at 460 ms? Three beats, timed but never watched at speed; if not, drop a beat or allow it 600 ms. Default: 460 ms.
- Should a plan with no team ever ask? Default: no (decision 13).
- Should Pull requests have a sidebar row? Default: no (decision 3).
- Should "Only in tidepool" be offered on every role proposal? Default: yes, as the quiet third answer.
