# Motion: the special moments, in detail

The contract (`docs/design/2026-12-revamp.md`, "Special moments") holds the rule, the list and the budget. This page
is the detail a builder needs: when each moment fires, what moves, for how long, and the class that does it.

See them at `mockup/index.html#/motion` (each has a Play button), and in the story at steps 4, 8, 14 and 16.

## The rule

**The budget.** A moment runs for at most 500 ms from its first frame to its last, every fade included. That holds
for any size of team or list: a stagger is capped, never multiplied. The page draws what changed first, as it does
for any poll; the moment starts with that draw and the 500 ms count from there.

A moment may run longer than the contract's 200 ms, up to that budget, when all of these are true:

1. **Something happened in the world**, once: a team started, work changed hands, the person let something through,
   a pull request ended, a role changed. Never because a page was opened, redrawn or polled.
2. **It plays once per event, on the device that is looking.** If the thing isn't on screen when it happens, nothing
   plays later. A page opened afterwards shows the end state.
3. **It never holds up a press.** The answer is sent and the state is changed first. The motion is the receipt. Every
   control works while it runs.
4. **It can be cut short.** Any redraw, route change or second press ends it at the end state. No motion waits for
   another to finish before the page is usable.
5. **`transform` and `opacity` only.** No layout property is animated. Colour changes are instant.
6. **The pixel language.** Things move in steps (`steps(n)`), in whole squares, the way the orbs and marks are drawn.
   Easing is `--out` for a rise or a fade, `steps()` for anything that travels or prints.
7. **Reduced motion** (`prefers-reduced-motion: reduce`): the end state at once, and the same words are announced.
8. **Each moment has words too.** A live region says what happened ("Plan approved. The Designer started."). The
   motion is never the only sign.

In CSS a moment that arrives (1, 3, 5, and the waking cell of 2) is a keyframe with only a `from`, so the resting
style is the end state and the global reduced-motion rule (`animation: none`) needs no special case. The two that take
something away (the travelling square of 2, the row of 4) end on a `to`: with reduced motion the square is never drawn
and the script takes the row out at once.

## The five

| # | Moment | When, exactly | What moves | Time | Runs for | Class |
|---|---|---|---|---|---|---|
| 1 | The team appears | The plan was approved while this page is open (the person approved here, or the page saw the plan go from waiting to approved) and Crew is on screen; or Crew is opened for the first time on this device while a role of that run still works or waits (remembered for good by session and approval time, not per tab). Never for a team whose roles have all ended or stopped: that is a page opened afterwards, and shows the end state | Each role's tile and its cell in the rail rise 8 px and fade in, in the plan's order, 60 ms apart; the stagger stops at the fourth, and later ones rise with it. Each role's mark prints itself one pixel at a time, 8 ms a pixel, starting 30 ms after its tile | 280 ms a tile | 460 ms (the last tile; a mark of 25 pixels ends at 410) | `.m-team` on `.crew-board` |
| 2 | Work passes on | A role's last step is recorded and the next role starts | One 6 px jade square travels along the rail's lower edge from the role that finished to the next, in 6 steps. As it lands, the next role's cell rises from 98% and 40% opacity | 300 ms, then 200 ms from 260 ms | 460 ms | `.or-cube.go`, `.m-took` |
| 3 | A gate opens | The person approves a plan or answers a role | The rose bar (24 by 6) parts from its middle: each half shrinks toward its own end to a third, and is periwinkle. The line "You approved…" rises 8 px beside it | 360 ms; the line 200 ms from 120 ms | 360 ms | `.or-gatebar.open.m-open`, `.m-answered` |
| 4 | A pull request merges | GitHub says merged and the row is on screen | The row's check squares draw together into one, in 4 steps. The row fades and lifts 6 px. Everything under it moves up by the row's height | 180 ms; 140 ms from 180 ms; 160 ms from 300 ms | 460 ms | `.m-merge`, `.m-leave`, `.m-up` |
| 5 | A lesson settles | The person says yes to a change to a role, on the role's page, or opens that page for the first time after saying yes elsewhere | The new line comes down 9 px into the role's line in 3 steps, lit with the add wash and a jade edge. The light fades | 280 ms, then a 200 ms fade | 480 ms | `.m-settle` |

On a phone the rail isn't shown (Crew's column is under 420 px), so number 2 has no square to send: the next role's
tile wakes instead (`.m-took` on the tile), and that is all.

**Number 4 is three beats on fixed delays.** The rows below start to close up at 300 ms whether or not the browser has
told the page that the row finished leaving: waiting for that event and the next frame put the end near 580 ms when
measured. The row itself is taken out of the page when the last beat has landed, which changes nothing on screen.

**Measured** in headless Chrome with `document.getAnimations()`, from the first animation's start to the last one's
end, on the Motion page and in the story: the team 400 ms with three tiles (460 with four or more, by the CSS), work
passing 460, the gate 360, the merge 460, the lesson 480. The mock-up draws a whole page before a moment starts,
which took 0 to 170 ms after the press in those runs and is not part of the moment.

## What must not happen

- No moment on Home's lists when a poll brings a new row. Rows appear in place.
- No moment when a role's step advances (the step square just changes). Six steps times four roles would be
  twenty-four animations in a run.
- No confetti, glow, bounce or spring. Nothing overshoots.
- No moment replays when you come back to the page, switch theme, resize, or open the phone.
- Nothing here loops. The working orb stays the only thing that does.

## Checking it

- `document.getAnimations()` while each moment plays: from the earliest start to the latest end is 500 ms or less,
  and nothing finite is left running after it.
- Each moment at 0.25× speed in DevTools: no layout shift, no element jumps at the end.
- With "Reduce motion" on in macOS: every page in its end state on first paint; the live region still speaks.
- Press Approve and immediately press `g h`: Home draws at once, nothing is left half-animated.
- Leave Crew open through a whole run: moments 1 and 2 play once each per event and never again.
