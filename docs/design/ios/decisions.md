# Context Hub for iPhone: design decisions

Staff product designer, 19 Dec 2026. Each decision has its reason, so a later round can change it
knowingly. "Open" at the end lists what the owner should decide. Sources: `research.md`.

## Shape of the app

**D1. A remote, not a second hub.** The app holds no sessions, no memory and no settings of its
own beyond this iPhone's look and notices. Everything else is the hub's, read live. Why: the owner
asked for "the exact same functionalities", and two sources of truth would drift.

**D2. Native in shape, Context Hub in character.** iOS 27 navigation, type, sheets and glass; the
hub's colour tokens, words, status orbs and pixel project marks. Why: it should feel like an
iPhone app the day it opens and still be recognisably the same product as the page on the Mac.
The orbs are the one place we don't use SF Symbols, because rose square / jade pixels / blue
square is the hub's language for state.

**D3. Four tabs and Search: Home, Sessions, Projects, Memory, (Search).** Why: these are the four
things looked at daily. Brief, Playbook, Templates, Pull requests, Roles and Dream Catcher are
reached from the Search tab's grid, which is the hub's "Go to" in iOS form. A fifth tab for any of
them would be visited weekly at most. Apple: tab bars "support navigation, not actions", and the
search tab sits at the trailing end.

**D4. Settings is behind the connection pill, not a tab.** The pill ("Mac mini ●") is the most
honest place for it: it says which Mac, whether it answers, and opens everything about it. Why: a
Settings tab spends a fifth of the bar on something opened monthly.

**D5. One tinted control: + (New session).** Every other glass control is untinted. Why: Apple
asks for colour on one control, and starting a session is the app's one creating act. Needs-you
rose is never a glass tint; it lives in the content.

**D6. The Now bar.** The tab bar's accessory names the session to look at next, with its cue.
Why: a phone shows one thing at a time, so the desk's tabs and splits become "one tap back to
what waits". Hidden on Home, where it would repeat the first card.

## The chat

**D7. No glass in the chat's content.** Claude's text is plain on the page; your messages are solid
bubbles; steps, plans, commands and diffs are solid cards. Why: Apple: "Don't use Liquid Glass in
the content layer"; and long text behind or on glass is the classic way glass goes wrong.

**D8. One bottom control that changes form: composer ↔ working composer ↔ answer tray.** Why: the
thumb always goes to the same place, and the form of the control says what Claude needs. The
composer and the tray are one glass shape that morphs, which is the most meaningful use of glass
in the app: the control literally becomes the question.

**D9. Options are Claude Code's own, in its order, with equal weight.** No blue Yes, no red No.
Why: the hub reads the options from the real session and their meaning changes by dialog ("Yes,
and don't ask again…" sits second). An app that colours one of them claims knowledge it lacks.

**D10. A permission or a plan is never answered from a list, a notice, a widget or the Live
Activity.** Those say "Look" or "Review" and open the session, where the command or the plan is on
screen. Only a plain question can be answered from Home's sheet or a notice. Why: the hub already
holds this rule on the desk (press Space first), and Apple's guidance for AI features says to get
permission before problematic actions. A Yes on the Lock Screen to a command you can't read is the
worst case for this product.

**D11. Options arm 450 ms after they appear, and never move once armed.** Why: this replaces the
desk's "press Space first". A tray that lands under a moving thumb must not take that tap.

**D12. Tool steps fold; the live run is open.** One row per run with the hub's trace bar. Why: on
a phone the steps are noise once done, and the one thing worth watching is the current step.

**D13. No "Try again" after an error; no merge button; no effort control on a running session.**
Why: the hub has none of these, and the app invents nothing.

**D14. Diff review is one column, comment by touch-and-hold.** Why: two columns don't fit; the
function (Viewed, line comments, Send n comments) is kept whole.

## Starting, orchestrating

**D15. (Round 1; replaced by D28.) Suggested setup is rows that open sheets.** Each part was a
row with its value, its "Why" and "Suggested" / "You chose"; the run and the request were two more
rows. The owner asked for the picture instead; the sheets and the fixed Start tray stay. Why: the desk shows
evidence, run and parts side by side; a phone shows the decision first and each reason one tap
away. Start stays in a fixed tray at the bottom.

**D16. Team is a view of the orchestrator session, not a place.** "Chat | Team" under the title.
A role gate opens inside the role's tile and is also a Needs you card. Why: the hub's own rule
that an orchestrator is a normal session.

## Outside the app

**D17. One Live Activity for the hub, not one per session.** It shows the most urgent session and
the counts. Why: five sessions would mean five activities fighting for the island, and iOS 27
shrinks each to a 28 pt circle when two or more share it. "What needs me, and how much is
running" is one answer.

**D18. Notices follow the hub's own defaults.** Needs you: on, time-sensitive. Finished: off,
passive when on. Error: on. Why: the hub ships "turn finishes" off; a phone that buzzes for every
finished turn gets its notices switched off whole. Time-sensitive is kept for Claude waiting on
you, which is the one thing that blocks work now.

**D19. Widgets show, never answer.** Why: D10.

## Glass, motion, access

**D20. Glass only on: tab bar, Now bar, bar buttons, composer, answer tray, sheets, bottom action
trays, the link banner.** Buttons inside them are solid. Why: Apple's "sparingly", "no glass on
glass". The list is short enough to check in review.

**D21. Motion explains a change of state; nothing moves for decoration.** The signature moments
are the composer becoming the tray, a choice flying into the chat, a run folding closed, and a row
travelling between bands. The loops are the two orbs only. Why: the owner asked for many
micro-interactions and a light, simple feel; both hold if every motion answers "what just changed".

**D22. Every motion has a Reduce Motion form and every glass surface an opaque one, written in the
spec, not left to the build.** Why: the hub's standing rule (no motion under reduced motion,
WCAG AA).

**D23. An ambient colour bloom behind root titles.** Rose when something needs you, jade when work
is running, none when quiet. Why: it gives the glass bars something soft to refract (glass over a
flat page looks like grey plastic) and tells the state before a word is read. It is content-layer
colour, not tinted glass.

## The link

**D24. Unreachable keeps the last known lists readable, marked with the time, and disables
changes.** A typed message is kept and never sent late by itself. Why: Apple: "show cached or
placeholder data and a nonintrusive label"; and a queued "Yes" that lands minutes later on a
different question is dangerous.

**D25. "Hub restarting" is its own calm state with no button.** Why: after pressing Update the
person knows why; a red error here would be wrong, and there is nothing to press.

**D26. A removed iPhone wipes its token and its cache at once.** Why: removal on the hub is a
security act; the phone must not keep showing session text.

**D27. Pairing asks for the address first, then the code, then notices.** The address can be
scanned as a QR from the hub's Access page. Why: the code screen is the hub's existing pairing,
unchanged in rules (6 digits, 120 s, 3 tries); the address is the only new thing the app needs.

## Round 2 (19 Dec): project, New project, memory, Dream Catcher, the prompt drawn, media

**D28. The setup, the brief and the Playbook are drawn with the hub's own alphabet.** Outlined
square = work, filled = result, arrow = next, the figure in rose = you: the hub's 55 drawings and
the roles' marks, unchanged. The run is a column of steps down a rail (the desk's row turned),
each step one button that opens why-here with its source and its choices; parts that are not
steps (model, effort, mode, skills) are chips under it. Why: the owner asked for "much more
visual … as the desk New session does"; one drawing language on desk and phone; six steps do not
fit across 402 pt but read well down it; a step is a 52 pt target. The drawings sit on the
content layer; glass stays on the Start tray and the sheet (D20).

**D29. A project page says what it is doing, then what you can do, then what is true about it.**
Top: mark, name, branch and commit state, the hub's status sentence, the two-week pulse, four
actions (one tinted). Then its sessions in the hub's bands. Then "About this project" as cards of
one sentence and one action. Health is those facts side by side: the hub has no per-project
health check and no project description, and the app invents neither. Why: true data only; the
owner asked for "richer, more designed", which is hierarchy and one picture (the pulse, the
lessons-by-kind bar), not more numbers.

**D30. New project is the hub's one page as three steps and a plan that ticks itself off.** Where
the code is → name and what matters → "Create will" → the same list running → the project's
Overview with "Start the first session". No clone, no GitHub, no typed path: the hub has none.
A stop shows which lines were put back; a partial success keeps the project and offers Retry on
the one line. Why: one page of nine fields does not fit a phone; the plan list is the hub's best
idea (you read what will happen on your Mac before it does) and becomes the progress view with no
second design.

**D31. Memory is lessons first, files second, history on the file.** Lessons by kind with the
room meter; a lesson opens to "How we know" and "Where"; Files keeps the hub's four groups;
History is a timeline under each file because the hub has no other history. Only your principles
(ORG.md, Steering) are edited; agents' notes and inbox notes are read-only and decided in the
Dream Catcher or a dream. Lessons are searched on the phone, files on the Mac. No sync line on
the tab (the hub shows sync in Settings). Why: parity, and "polished" here means the reader can
always answer "why does Claude believe this, and since when".

**D32. The Dream Catcher is a page of verdicts, each with its reason and its check.** Reached
from the Memory tab's card and from Go to. The button the Catcher recommends is the filled one;
with "Leave for you" none is. "Accept all recommended (N)" is one press, as on the hub. Turning
on "Act on its verdicts" asks first, with "Only recommend" as the filled choice. Never answered
from a notice or a widget. Why: a verdict is a decision made in your name; D9 already says such
decisions are taken with the evidence in view.

**D33. The app shows only media the hub's record lists and the hub serves; it never fetches a URL
itself.** Pictures, video, audio, PDFs come from the hub's file, blob and thumb routes; link cards
from the hub's preview route with the hub's guards. Thumbnails in the list, full size on open.
Nothing plays by itself; video starts muted. SVG and HTML are never rendered inline. Why:
transcript content is untrusted (a URL in it can be a tracker or point inside the tailnet); one
guard on the Mac is better than a second, weaker one on the phone; the phone is often on mobile
data.

**D34. Every picture, link, video and file says where it came from in one grey line.** "Claude
took them while it worked", "Read from …", "Written by Claude", "On your Mac only. No preview is
fetched for it." Why: a screenshot Claude took, a file it read and a picture you pasted mean
different things, and the record knows which is which.

**D35. The picture viewer is the one screen that is always dark and edge to edge.** Glass only on
Close, Share and the caption bar. Why: a picture is judged against black; the light theme's page
colour would tint it.

**D36. The run draws itself once, top to bottom, and again only when a part changes.** Closing a
why-sheet without choosing does not replay it; any touch finishes it. Under Reduce Motion it is
simply there. Why: D21: the drawing-on says "this is what will happen, in this order", and a
redraw says "you changed it".

## Round 3 (19 Dec): the owner's answers, as engineering planned them (`api.md`, `plan.md`)

**D37. Skip permissions is on the phone (changed: Open 9 asked; the owner chose "allowed").** It is
offered where the web hub offers it: a session's Mode sheet, and New session's Mode when the person sets
the session up themselves. It is never suggested (the Suggested setup can't produce it; the hub's advice
schema already allows only Plan, Ask first, Accept edits, Auto) and never the default: the phone never
pre-selects it, and its Settings › New sessions › Mode doesn't list it (a default set on the Mac reads
"Skip permissions · set on the Mac" and the phone still starts with Auto). Choosing it always asks first:
an alert "Skip permissions?" / "Claude will run every command without asking, on your Mac." / "Cancel"
(the default) and "Skip permissions" (destructive, rose), its buttons arming after 450 ms (D11). The hub
checks the same thing for the app: without the confirm in the request it refuses the change, and it
refuses Skip permissions as the default from the app; the Mac's action log names the iPhone that chose
it. Why: the owner wants parity with the web here; the confirm and the server check keep D10's promise
that nothing risky happens by a slip of the thumb. Designer: the Mode sheet of §4.4 stays as drawn; New
session's Mode chip lists it only in "set it up myself"; Settings › New sessions drops it from the
default's list.

**D38. The Live Activity shows the session's name and its question; notices still don't (changed: §5.2
as drawn holds; Open 2 answered for notices).** The owner accepts that the Live Activity's text passes
through Apple: a Live Activity can't fetch from the Mac, so its words have to travel in its push. It shows
the waiting session's name and the question (or "Asks to run: <command>", "Claude's plan is ready", the
current step while working), under its own switch in Notices and Live Activity, "Show names and questions
in the Live Activity", on by default. Notices keep the owner's default: "<project> needs you" only, with
"Show what Claude asks in notices" off; turned on, the phone fetches that text from the Mac over Tailscale,
never through Apple. Why: the owner's choice; the activity is glanced at while work runs and is useless
without the question, while a notice's text can be fetched privately. Designer: §5.2 stays as drawn;
Settings › Notices and Live Activity gains the second switch.

**D39. The web's own Skip permissions default stays as it is.** The phone's rules (D37) are for the phone;
the web hub may still have Skip permissions as its default mode. (by the owner)

**D40. The app lives in its own private repo, `~/projects/context-hub-ios`.** The hub repo keeps the
contract (`api.md`) and the checks that write the app's fixtures into that repo. (by the owner)

## Desk-only (9), each with its reason

Raw terminal; scratch terminal; tabs, splits, boards and pane layouts; keyboard settings and
shortcuts; terminal look settings; sidebar settings; built-in browser and device preview; Crew
Map and the Code map graph; "Open in Finder" and fixes that are Mac terminal commands. Reasons in
`inventory.md` §11. Everything else is the same or adapted.

## Open, for the owner

1. **Push needs a new hub part and an Apple developer key on the Mac.** The hub has no push
   today. Is a small sender on the Mac acceptable, or should a relay you run elsewhere hold the
   key? This decides what a notice's text may contain once it leaves the tailnet.
2. **Decided (D38): notices "needs you" only by default; the Live Activity shows names and questions.** Was: **How much text may a notice carry?** The question and the command are session content going
   through Apple's servers. Options: full text (designed), or "tidepool needs you" only, with the
   text fetched on the phone over Tailscale.
3. **Answer a plain question straight from a notice button?** Designed as yes for questions only.
   Stricter: every notice just opens the app.
4. **"A session finishes" notices: off by default, as on the hub?** On a phone you may want them
   on.
5. **One Live Activity for the hub (designed), or one per session you choose to follow?**
6. **Role texts: read-only on the phone (designed), or editable?** Long-form editing on a phone
   is possible but rarely wanted.
7. **Decided by the owner (recorded in `api.md` §2.5): one QR, address and code together.** A
   paired browser's Access page shows "Pair an iPhone": the six digits and a QR of
   `contexthub://pair?hub=…&code=…&until=…`; an unpaired browser shows the address only and the
   Mac shows the code. The code in the picture keeps the typed code's rules (120 s, once, 3 tries)
   and the picture goes when the code is used, cancelled or runs out. Was: typed or scanned
   address, code typed apart; the worry was a live pairing code in a picture.
8. **More than one hub** (a second Mac)? The pill could become a switcher. Not designed.
9. **Skip permissions from the phone**: decided by the owner, allowed with a confirm: see D37.
10. **iPad and iPhone Duo layouts** are not drawn this round.
11. **What a project is, in words.** The hub stores no description. Leave the page as designed
    (mark, name, repos, branch), or show the first line of Steering under the name?
12. **Link previews on by default (designed), or off until you switch them on?** A preview means
    your Mac asks the linked site for its page, so the site sees a request from your Mac's
    address.
13. **Media on mobile data.** Designed: thumbnails always, a video's bytes only when you press
    play. Stricter: thumbnails on Wi-Fi only.
14. **"Act on its verdicts" from the phone**: allowed with the confirm (designed), or switched
    only on the Mac?
15. **"Show in chat" from the viewer** needs record items to carry an id (spec §9.4). Without it
    the button is left out.
