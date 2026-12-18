# Information architecture: the map before and after

## The decision

**No new place in the sidebar, and no new tab on a project.** The hub already has three kinds of place, and each new
thing belongs to one of them:

| Kind of place | Is | Gains |
|---|---|---|
| Where you ask | Brief | *How to start* (plain or with an orchestrator) and a third tab, **Templates** |
| Where work runs | A session, and Home above them all | The **plan**, the **team** in Crew, and the session's **pull requests**, which are the tail of its work |
| Where you set things up | Settings | **Roles**, and six switches in Features |

Home stays the one answer to "what needs me". A plan to approve, a role that waits, a failed check and a proposal all
arrive in the list that is already there and are answered in place, the way a question is today. Nothing new has to be
checked, so the whole gets easier: four new features, zero new places to look.

## Before

```
Sidebar (phone: bottom bar Home · Sessions · New · Projects · Brief)
├─ Go to                ⌘K  /
├─ Home                 #/                       g h
├─ Brief                #/brief                  Write a brief │ Playbook  #/brief/playbook │ a brief  #/brief/<id>
├─ Sessions             #/sessions               g a
├─ Dream Catcher        #/catcher
├─ Projects
│   └─ a project        #/p/<name>               Overview │ Memory /memory (g m) │ Dreams /dreams (g d) │ Code map /map │ Artifacts /artifacts
│       └─ a session    #/s/<id>                 Chat │ Terminal │ Crew (Tiles │ Map)
│                                                 right panel: Overview · Changes · Files · Browser · Artifacts (#/s/<id>/artifacts)
└─ Settings             #/settings/<section>     ⌘,  g ,
    You        Appearance · Notifications & sound · Keyboard
    Sessions   New sessions · Terminal · Sidebar & navigation · Dream Catcher · Features
    System     Sync · Health · Access · About
New session             #/new  #/p/<name>/new    g n
```

## After

Everything above stays, with its address and its key. `+` marks what is new.

```
Sidebar (unchanged rows; phone bottom bar unchanged)
├─ Go to                                         + lists Roles, each role, Templates, each template, Pull requests, each open one
├─ Home                 #/
│     Needs you         + a plan to approve · a role that waits · a pull request that needs you · a role or template proposal
│     Working           + an orchestrated session says its team in one line
│     Finished
│   + Pull requests     the open ones that are fine, oldest first; "All" → #/prs                     key 4
│     What happened     + a merge, a close, a role change
│     side: start box   + "With an orchestrator" in More options; one quiet line when a template fits
├─ Brief                #/brief
│     Write a brief     + on a written brief: one quiet line, or "How to start" when a team is suggested
│     Playbook          #/brief/playbook         (as it is)
│   + Templates         #/brief/templates        a template: #/brief/templates/<id>                  g t
├─ Sessions             #/sessions               + a row says its team line and its pull request's word
├─ Dream Catcher        #/catcher
├─ Projects
│   └─ a project        #/p/<name>
│         Overview      + "Pull requests" section, as on Home, for this project; "All" → #/prs/<name>
│         Dreams        + a proposal can be a change to a role (old and new words), decided as any other
│       └─ a session    #/s/<id>
│             Chat      + the plan and each gate are answered under the turn that asked
│             Crew      + the plan rail above Tiles and Map; the lead is "Orchestrator"; a helper with a role shows it and its step
│                         #/s/<id>/plan opens Crew with the plan open
│             right panel + "Pull request" tab, only when the session has one   #/s/<id>/pr
├─ + Pull requests      #/prs  (#/prs/<project>)   open, then history; add one by its link             g p
│   └─ + one            #/pr/<owner>/<repo>/<number>   status, what to do, comments, what happened
└─ Settings
    Sessions   New sessions · + Roles · Terminal · Sidebar & navigation · Dream Catcher · Features
               + Roles          #/settings/roles                                                      g r
               + a role         #/settings/roles/<id>     How it works │ Skills │ What it receives │ How it is doing │ History
                                #/settings/roles/<id>/<part>   part: skills · receives · doing · history
               Features         + six switches (below)
    System     Health           + one row: helpers in worktrees
```

A pull request's address names it the way GitHub does (`#/pr/saltmarsh/tidepool/128`); another host than github.com
goes in front (`#/pr/<host>/<owner>/<repo>/<number>`).

`#/prs` and `#/pr/<owner>/<repo>/<number>` are pages, not sidebar rows: they are reached from the sections on Home and a project, from a
session's panel, from Go to and with `g p`. A pull request is something a session made, as an artifact is, so it is found
where the work is. The sidebar marks it only when it needs you: the session's row turns rose and says so, and when the
session is gone, the project's row does.

## Names, in plain words

| The thing | What the page calls it | Never |
|---|---|---|
| A session that plans and launches roles | **Orchestrator** ("Start with an orchestrator"; the lead's tile in Crew is "Orchestrator") | Agent team, swarm, manager |
| A way of working an agent can be given | **Role** | Agent, persona, profile |
| Who does what, in which order | **Plan** | Workflow, pipeline, graph |
| The roles of one session, running | **Team** (a word in a sentence: "the team", "a team of 3"; never a page title) | Crew stays the name of the view |
| A step after which a role stops for the owner | "**Waits for you**" where it happens; "After this step: carry on / check the list / wait for me" where it is set | Gate, checkpoint, approval node |
| What one role gives the next | "**Handed over**" and the file's name | Handoff, artifact, output |
| What a role must show to finish | "**Done means**" | Acceptance criteria, definition of done |
| A tracked pull request | **Pull request** ("PR #128" only as a mono label beside its title) | Tracker, ticket |
| A change the hub suggests | **Proposal** ("Role proposal", "Template proposal", beside "Dream proposal") | Suggestion, insight, recommendation |
| What a role was taught | "**What it learned**"; its effect is "**Did it help?**" | Training, tuning, improvement score |
| A saved request with blanks | **Template** | Preset, recipe, blueprint |

## New routes and keys

| Route | Opens | Key |
|---|---|---|
| `#/settings/roles` | The roles | `g r` |
| `#/settings/roles/<id>` and `/<part>` | A role; `part` scrolls to and opens Skills, What it receives, How it is doing or History | on the page: `e` edit, `t` try it, `j` `k` steps, Space lifts and drops a step, `⌥↑` `⌥↓` move it |
| `#/prs`, `#/prs/<project>` | Every pull request, or one project's | `g p`; on Home `4` goes to the section |
| `#/pr/<owner>/<repo>/<number>` | One pull request | `f` fix checks, `c` address comments, `v` review, `o` open on GitHub, `x` tick a comment, `j` `k` |
| `#/s/<id>/plan` | The session's Crew with the plan open | in Crew: `p` |
| `#/s/<id>/pr` | The session with its Pull request panel open | |
| `#/brief/templates`, `/<id>` | Templates, or one | `g t`; on the page `↵` uses the one in hand, `f` finds patterns |

No existing key changes. On Home a plan, a gate and a proposal are questions like any other: Space goes into the one
you are on, `1`–`9` choose, Esc steps out. Role and template proposals take `y` and `n`, as in Dreams.

## The switches (Settings › Features)

| Switch | Name on the page | Default | Off means |
|---|---|---|---|
| `feature_orchestrator` | Orchestrator and roles · Trial | on | No "How to start" in Brief, no option in start boxes, no Roles in Settings, Crew as today. Sessions already running with one keep their plan and team until they close |
| `orch_small_plans` | Small plans start by themselves | off | Every plan waits for you |
| `feature_prs` | Pull requests | on | No sections, no panel tab, no page, no loop asking GitHub. Records already kept stay on disk and come back with the switch |
| `feature_learning` | Roles learn | on | Dreams are not given the evidence, no role proposals, no "How it is doing" on a role |
| `feature_templates` | Templates | on | No tab in Brief, no line under a start box, the finder never runs |
| `templates_weekly` | Look for patterns every week | off | It runs only on your press |

The four features ship on; the two behaviours under them ship off (the owner's decision, 17 Dec). The orchestrator
keeps its "Trial" tag. The lower switch of a pair shows only while its feature is on.

## On, and not used yet

On is the default, so this is what most people see first. A feature that is on and unused adds a way in and nothing
else: no count, no badge, no empty section, no notice, no tour, and no work in the background.

| Feature | The ways in it adds | What it must not add until it is used |
|---|---|---|
| Orchestrator and roles | Roles in Settings; "With an orchestrator" in More options and in the New session form; on a written brief one quiet line, "Starts as one session. Use an orchestrator instead" (the two-row choice only when Brief suggests a team, or on that press); Go to and `g r` | Anything on Home, in the sidebar, in a session, in Crew or Map |
| Pull requests | Go to and `g p`, which open a page that says none is followed | The Home section, a project's rows, a panel tab, any request to GitHub, a failing Health row for a missing `gh` |
| Roles learn | Nothing | Anything: there is no evidence until a role has run, and no proposal until a dream saw the same trouble twice |
| Templates | The third tab in Brief, without a count; "Keep as a template" on a brief; Go to and `g t` | A line under a start box, any reading of what was typed, any run of the finder |

Updating an install that had none of this adds the same ways in and says so only where the hub already tells what is
new (Settings › About). No "New" tag anywhere.

## A plain session

Looks as it does today. With every switch on, a session started without an orchestrator has: no plan, no rail in Crew,
the lead tile named as it is now, the sidebar's line as it is now, and no Pull request tab until it opens one. That
is the default now, not a special case: the switches ship on. Nobody has to know what a role is to use the hub: the
word "role" appears only in Settings › Roles and on sessions that have a team. A written brief says "Starts as one
session" in one quiet line, and shows the two-row "How to start" only when Brief suggests a team or the person asks.

The one thing a plain session gains by default: when it opens a pull request, the hub follows it (its word in the
sidebar line, a tab in the panel, a row on Home). That is the feature working, and Settings › Features turns it off.

An orchestrator that decides to work alone ("often that is nobody") is a plain session too: it says so in one line in
the conversation ("Working alone: this is one small change.") and nothing waits for you.

## Why each thing is where it is

- **Roles in Settings, not in the sidebar.** A role is set up rarely and used daily without opening it. Everywhere a
  role shows (a plan row, a tile in Crew, a proposal) its name links to its page, so it is one press away where it
  matters and out of sight otherwise.
- **Templates in Brief, not in Settings and not in the sidebar.** A template is a way to ask, and Brief is where asking
  lives. Playbook is techniques for anyone, Templates is your own repeated requests: the two tabs sit side by side so
  the difference is visible.
- **Pull requests under the work, with a page of their own.** They need a page because they outlive their session.
  They need no sidebar row because the ones that need you are already at the top of Home.
- **Learning on the role's page and in Dreams, nowhere new.** A proposal is decided where proposals are already
  decided. What a role learned and whether it helped is a fact about that role, so it is read on that role.
- **The plan in the conversation and on Home, then in Crew.** Before approval it is a question, so it is where
  questions are. After approval it is the shape of the run, so it is the rail above the team.
