# Context and memory: what the research says, and what to build next

15 December 2026. Sources are Anthropic's own, read in full unless noted. "Now" is this repo at `2eb228a`.

- **[A]** [The components of agent memory](https://www.anthropic.com/research/components-of-agent-memory), 6 Nov 2026
- **[B]** [The new rules of context engineering for Claude 5 generation models](https://claude.com/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models), 24 Jul 2026
- **[C]** Claude Code docs: [memory](https://code.claude.com/docs/en/memory), [skills](https://code.claude.com/docs/en/skills) (the last part not read), [plugin evals](https://code.claude.com/docs/en/plugin-evals)

## The four guesses

| Guess | Verdict | Why |
|---|---|---|
| No with/without-memory proof | **True** | Tests prove the rules hold. Nothing runs one task twice, with the store and without |
| No per-module knowledge pages | **Mostly false** | A topic file with a `paths:` line is shown when its code is touched (`topic_context.py`). What is missing is an outline of the code itself |
| `dream.md` is over-prescriptive | **Likely, unproven** | 82 lines but 3,268 words, loaded whole on each dream. Much of it is safety. Without a proof, a cut is a guess too |
| Successes are harder to record than failures | **True in part** | Agents and analysts are told to report them, but no shape or file is offered, and the bar is higher |

## Findings

**1. Measure memory by running the same task with and without it.** [A] does this, each question in a fresh session: Opus 5.5 went from 0.655 to 0.838 on a database task. It also removes instructions one rule at a time. [C] plugin evals run a with and a without arm and report the difference.
- Now: a dream counts errors that came back (`agent-memory-kit/scripts/dream_finish.py:14-16`) and status shows the last two (`scripts/status.py:328`). That is a trend, not a comparison.
- Gap: nobody can say whether a store helps, or whether a change to the kit made it worse. Plugin evals don't fit yet: the kit isn't a plugin, and an eval's temporary home leaves the store out.
- Effort: small for a runner and tasks, plus usage for each real run. Impact: high, since findings 2, 3 and 5 can't be judged without it.

**2. Record what worked.** [A]: the instruction "Record only failures" cut the gain from memory by 0.234 for Opus 5 and 0.150 for Opus 4.7. That recording successes adds a gain is our inference.
- Now: the protocol names "an approach that worked" (`CLAUDE.md.snippet:12`) and analysts report it (`.claude/agents/transcript-analyst.md:41`). But the shapes offered are trap, rule and decision (`CLAUDE.md.snippet:22`), as in the templates (`memory-template/project/*.md`). A dream keeps a success only after two sessions or your word (`.claude/commands/dream.md:55`), while one severe failure is enough (`dream.md:43`).
- Effort: small (one shape, one template line), then a sync into every repo. Impact: medium to high.

**3. Say what memory is for, not how to use it.** [A]: "it helps to tell Claude what memory is for, but not how to use it." [B]: over 80% of Claude Code's system prompt went "with no measurable loss". [C] skills: "State what to do rather than narrating how or why."
- Now: `dream.md` narrates steps, exceptions and counter-examples (`dream.md:22-72`). Weaker models need more steering [A], and unattended runs need the guards.
- Effort: medium. Impact: medium, in cost and quality. Do it one rule at a time, against finding 1.

**4. Give a map, and let the agent go deeper.** [A]: on about 350,000 files, search alone scored 53%, a wiki alone 48%, both 61%. There was no clear gain when one document held the answer. One wiki grew to 1.77 times its sources. Neither article covers maps of code, so applying this to code is inference.
- Now: pages for an area exist (`scripts/topic_context.py:36-37`, at most 2,000 characters a call). Structure of the code: nothing.
- Gap: covered by this branch's optional Graphify map, beside search and never instead of it. Effort: medium. Impact: medium, unproven.

**5. Check what is likely to have changed.** [A]: a wrong note "can be read, and trusted, by Claude in a later session", and checking every memory continuously "might not be practical".
- Now: a dream checks new lines against their sessions and lines that name missing files (`dream.md:35-41`). Nothing marks an old line whose file has changed since.
- Effort: medium. Impact: medium.

**6. Keep the always-loaded layer small.** [A]: it "has to stay relatively small". [C]: auto memory loads 200 lines or 25 KB; CLAUDE.md should stay under 200 lines.
- Now: at most 9,500 characters a start (`scripts/memory_context.py:31`), 4,500 of them the index (`scripts/build_index.py:31`). **No gap.**

**7. One place for each instruction.** [B] says not to repeat tool instructions.
- Now: the `memwrite.py` how-to is in each repo's CLAUDE.md (`CLAUDE.md.snippet`, 2,966 characters), and its refusals explain themselves.
- Effort: small. Impact: small. Wait for the one-kit plan.

## Ranking

| # | Gap | Effort | Impact | Now? |
|---|---|---|---|---|
| 1 | With/without-memory proof | small | high | **Yes: runner, 5 sample tasks, dry run only** |
| 2 | A shape and an equal bar for what worked | small | medium-high | Next, measured by 1 |
| 3 | Shorter `dream.md` | medium | medium | After 1 |
| 4 | Outline of the code | medium | medium | Yes, as the optional map in New project |
| 5 | Recheck lines whose code changed | medium | medium | Later |
| 6 | Protocol text said once | small | small | With one kit |

## What not to build

- **A wiki an LLM writes about the code.** It can outgrow its sources and goes stale [A]. A parsed map costs no tokens and is rebuilt from the code.
- **Embeddings or a vector store.** Nothing here shows search falling short, and it would add the first required dependency.
- **A graph view.** It is for people to look at; none of these sources ties one to better agent work.
- **More rules in the protocol or in `dream.md`** before finding 1 can show they help.
- **Automatic ORG.md or Steering text.** They load into every session, so one wrong line reaches all of them. They stay yours.
- **A live check of every memory line on each start.** [A] calls that impractical, and starts should stay fast.
