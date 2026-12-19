"use strict";
// New session with a suggested setup (#/p/<project>/new; docs/design/new-session/spec.md, decisions.md). You write what
// you want; the left column shows what the hub can read about the project (hub_advise.py, free and local, read when the
// page opens, on focus and every 60 s); Suggest a setup asks Claude once (the Brief's writer, extended) and the page
// shows the run as a picture, the parts with their reasons and sources, the request, and Start. Every word from the hub
// or from Claude is put in as text (hubKit.h refuses markup); the only markup is the Brief's own drawings and role
// marks, through window.hubBrief. While Settings › Features › Suggested setup is off, app.js draws today's page and
// nothing here asks the hub anything. app.js reaches this through window.hubNewSession (the list is at the end).
(() => {
  const K = window.hubKit, hb = () => window.hubBrief, own = K.own;
  const net = K.client("advice");
  const formFor = new Set();  // projects whose page shows today's full form ("Set it up myself"), until "Back to the setup"
  const MOST = 6000;
  const OWN = ["notes", "memory", "tests", "folders", "git"];  // what the project itself holds; sessions, pull requests and your roles are the hub's
  const PR_ICON = '<circle cx="4.5" cy="3.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><circle cx="11.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 11V6.5a2 2 0 0 0-2-2H7.5M9 3l-1.5 1.5L9 6"/>';
  const DOC_ICON = '<path d="M4 1.5h5l3 3v10H4z"/><path d="M9 1.5v3h3M6 8.5h4M6 11h3"/>';
  // The eight rows of "What the hub read": icon, caption (spec 1.2).
  const SRC = {
    notes: [DOC_ICON, "The project’s own README and CLAUDE.md"],
    memory: [() => UI.memory, "What agents learned here, from its memory store"],
    tests: [() => UI.check, "Commands named in package.json, pyproject.toml or the Makefile. Nothing is run"],
    folders: [() => UI.folder, "Names of the top folders. No file is opened"],
    git: [() => UI.branch, "The branch and what is uncommitted"],
    sessions: [() => UI.sessions, "Sessions this hub runs in PROJECT"],
    prs: [PR_ICON, "Pull requests this hub tracks"],
    team: [() => UI.crew, "From Settings › Roles and your Claude Code skills"],
  };
  const LABEL = { notes: "Notes", memory: "Memory", tests: "Tests", folders: "Folders", git: "Git", sessions: "Sessions", prs: "Pull requests", team: "Your roles and skills" };
  const EFFORT = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const EFFORT_SAY = { low: "it is quick and light: for small, clear changes.", medium: "it is the normal setting.", high: "it thinks further: for a hidden cause, or a wrong guess that costs a lot.", xhigh: "it thinks much further, and costs more.", max: "it goes as far as it can: almost never needed." };
  const MODE_STEP = { manual: "Asks before each change", acceptEdits: "Edits without asking", auto: "Doesn’t ask" };
  const ASK = {
    one: { name: "One request", a: "one request", title: "Claude does it", line: "Answers once, then stops", draw: "once", say: "it answers once, then stops." },
    goal: { name: "A goal", a: "a goal", title: "Claude works until it is done", draw: "until" },
    loop: { name: "A loop", a: "a loop", title: "Claude repeats it", draw: "repeat" },
    workflow: { name: "A workflow", a: "a workflow", title: "Claude splits it up", line: "Helpers at once, then one result", draw: "stages" },
  };
  const COMPETING = () => (hb() && hb().COMPETES) || ["subagents", "teams", "workflow", "batch", "code-review", "fresh-eyes"];
  const money = (n) => typeof n !== "number" ? "" : n < 0.005 ? "under 1¢" : n < 1 ? `${Math.round(n * 100)}¢` : `$${n.toFixed(2)}`;
  const tidy = (t) => String(t || "").trim();
  const firstOf = (t) => { const s = tidy(t).split(/(?<=[.!?])\s+/)[0] || ""; return s.replace(/[.:]$/, ""); };
  const lower = (t) => t ? t[0].toLowerCase() + t.slice(1) : "";
  const icon16 = (paths) => { const el = svg(typeof paths === "function" ? paths() : paths); el.setAttribute("class", "ns-ic"); return el; };
  const plain = (s) => (s || "").replace(/[“”"]/g, "");
  // What Claude wrote between backticks is shown in mono, without the backticks (spec 2.1).
  const codeBits = (t) => { const s = String(t || ""), out = []; let last = 0; s.replace(/`([^`]+)`/g, (m, inner, at) => { if (at > last) out.push(s.slice(last, at)); out.push(h("code", { class: "ns-code", textContent: inner })); last = at + m.length; return m; }); if (last < s.length) out.push(s.slice(last)); return out; };
  const unticked = (t) => String(t || "").replace(/`/g, "");
  // Every apostrophe the hub or Claude writes on this page is the typographer’s.
  const curly = (t) => typeof t === "string" ? t.replace(/(\w)'(\w)/g, "$1’$2") : t;
  const curlySources = (got) => { (got && got.sources || []).forEach((r) => { r.fact = curly(r.fact); r.label = curly(r.label); }); return got; };
  const curlyJob = (j) => {
    if (!j) return j;
    j.error = curly(j.error); curlySources(j);
    const a = j.advice;
    if (a) {
      Object.keys(a).forEach((k) => { if (k === "why" || k.endsWith("_why")) a[k] = curly(a[k]); });
      if (Array.isArray(a.took)) a.took.forEach((t) => { t.line = curly(t.line); });
      else if (a.took && typeof a.took === "object") Object.keys(a.took).forEach((k) => { a.took[k] = curly(a.took[k]); });
      if (a.question) { a.question.ask = curly(a.question.ask); a.question.why = curly(a.question.why); a.question.answers = (a.question.answers || []).map(curly); }
      Object.values(a.lines || {}).forEach((l) => { if (l) { l.what = curly(l.what); l.never = curly(l.never); } });
    }
    return j;
  };
  // "You chose …: it …": every such line starts with it (spec 1.6).
  const itLine = (t) => { const s = tidy(t); if (!s) return ""; if (/^claude\b/i.test(s)) return `it${s.slice(6)}`; return /^it\b/i.test(s) ? lower(s) : `it ${lower(s)}`; };
  const wantsMotion = () => !(typeof stillMotion === "function" ? stillMotion() : matchMedia("(prefers-reduced-motion: reduce)").matches);

  // ── For app.js ──
  // wants(name): null until /api/settings answered, then whether the suggested setup is drawn for this project.
  const wants = (name) => { const p = project(name); if (!p || p.hub) return false; const on = K.featureOn("advice"); return on === null ? null : on && !formFor.has(name); };
  // While the settings haven't answered: the page's head and a quiet line, no field and no request; drawn again once.
  const waiting = (name) => {
    const p = project(name);
    setTop([crumbTo(p), tail("New session")], [], true);
    view.append(h("div", { class: "page ns-wait-page", "aria-busy": "true" }, h("span", { class: "sr-only", role: "status", textContent: "Loading New session" })));
    page.update = () => { if (K.featureOn("advice") !== null) { page.key = ""; render(); } };
  };
  // Today's full form shows "Back to the setup" above it while the switch is on.
  const backLink = (name) => K.featureOn("advice") === true && formFor.has(name) ? h("p", { class: "ns-back" }, h("button", { type: "button", class: "rv-link", "data-key": "ns-back", textContent: "Back to the setup", onclick: () => { formFor.delete(name); page.key = ""; render(); } })) : null;
  const toForm = (name) => { formFor.add(name); page.key = ""; render(); };

  // ── The page ──
  function page_(name, splitWith) {
    const mine = page, here = () => page === mine;
    const p = project(name), pName = () => (project(name) || p).display;
    const kept = saved.get(`ns.edit:${name}`, null);
    let job = null, sources = null, sourcesError = "", est = null, stage = "", timer = 0, every = 0, selected = "", openMore = "", team = null, teamFor = "";
    let w = null;            // the working setup: the brief Claude wrote, with the person's changes (kept in this browser)
    let first = null;        // the setup as Claude suggested it
    let editing = false, keptWords = false, dismissed = "", showAll = false, evOpen = false, wide = true, blankSaid = "";

    // ── the words ──
    const wordsKey = `ns.words:${name}`;
    const box = h("textarea", { id: "ns-task", class: "ns-box", rows: 3, maxLength: MOST, spellcheck: true, "aria-labelledby": "ns-h1", placeholder: "The way you’d say it to a colleague",
      oninput: () => { keepWords(); grow(); drawCount(); drawButtons(); drawBegin(); drawStale(); } });
    const fromDraft = (saved.get(`draft:${name}`, null) || [])[0];
    box.value = saved.get(wordsKey, null) ?? fromDraft ?? "";
    if (typeof carried !== "undefined" && carried && carried.texts && carried.texts[0]) { box.value = carried.texts[0]; carried = null; }  // Home's or Go to's words
    const keepWords = () => { saved.set(wordsKey, box.value || null); };
    keepWords();
    const grow = () => { if (!box.isConnected) return; box.style.height = "auto"; const line = parseFloat(getComputedStyle(box).lineHeight) || 22; box.style.height = `${Math.min(box.scrollHeight + 2, line * 12 + 30)}px`; };
    const words = () => tidy(box.value);

    // ── the skeleton: drawn once; each part draws itself ──
    const root = h("div", { class: "ns", "data-key": "ns-page" });
    const evBox = h("aside", { class: "ns-read", "aria-labelledby": "ns-read-h" }), evLine = h("div", { class: "ns-evline" });
    const main = h("div", { class: "ns-main" });
    const askBlock = h("section", { class: "ns-ask", "aria-labelledby": "ns-h1" });
    const count = h("p", { class: "ns-count", "aria-live": "polite" }), costLine = h("p", { class: "ns-cost" }), buttons = h("div", { class: "ns-buttons" }), quiet = h("p", { class: "ns-quiet" }), begin = h("section", { class: "ns-begin", "aria-labelledby": "ns-begin-h" });
    const wrote = h("div", { class: "ns-wrote" }), waitBox = h("div", { class: "ns-waitbox" }), fail = h("div", { class: "ns-failbox" }), staleBox = h("div", { class: "ns-stalebox" });
    const setupBox = h("div", { class: "ns-setup" }), foot = h("div", { class: "ns-foot", hidden: true });
    const h1 = h("h1", { class: "rv-line", id: "ns-h1", dir: "auto", textContent: `What do you want to do in ${pName()}?` });
    askBlock.append(h1, h("p", { class: "br-lead", dir: "auto", textContent: `Say it in your own words. Claude suggests how to run it, from what the hub can read about ${pName()}. You can change every part.` }),
      h("div", { class: "ns-field" }, box, count), costLine, buttons, quiet);
    main.append(evLine, askBlock, begin, wrote, waitBox, fail, staleBox, setupBox, foot);
    root.append(evBox, main);
    view.append(root);

    // ── the head ──
    const chooser = S.projects.length > 1 ? h("button", { class: "pill big", title: "Project", "aria-haspopup": "menu", onclick: (e) => popover(e.currentTarget, S.projects.map((x) => ({ name: x.display, on: x.name === name, run: () => { if (x.name !== name) go(`#/p/${P(x.name)}/new${splitWith ? `/${splitWith}` : ""}`); } }))) },
      mark(p, 15), h("span", { class: "t", dir: "auto", textContent: p.display }), svg(UI.updown)) : crumbTo(p);
    setTop([chooser, tail(splitWith ? "New session beside this one" : "New session")], [], true);

    // ── what the hub read ──
    const tookOf = (id) => w && first && first.took ? own(first.took, id) : "";
    const nowOf = (row) => { if (!job || !job.sources || stage !== "setup") return ""; const then = job.sources.find((r) => r.id === row.id); return then && then.fact && row.fact && then.fact !== row.fact ? row.fact : ""; };
    const rowsNow = () => (sources && sources.sources) || [];
    const evSig = () => [sourcesError, rowsNow().map((r) => [r.id, r.state, r.fact, r.cut, nowOf(r), tookOf(r.id)]), currentSource(), wide, evOpen, !!sources];
    const drawEvidence = () => K.redrawIfChanged(`ns-ev:${name}`, evSig(), () => {
      const rows = sources ? rowsNow() : Object.keys(SRC).filter((id) => id !== "prs" || feature("prs")).map((id) => ({ id, label: id === "team" && !feature("orchestrator") ? "Your skills" : LABEL[id], state: "reading", fact: "Reading…" }));
      const on = currentSource();
      const list = sourcesError ? h("div", { class: "fail-line", role: "alert" }, h("span", { dir: "auto", textContent: `The hub didn’t answer, so there is nothing to show about ${pName()}.` }), h("button", { type: "button", class: "btn", "data-key": "ns-ev-retry", textContent: "Try again", onclick: () => readSources(true) }))
        : h("ul", { class: "ns-src", "aria-busy": sources ? null : "true" }, rows.map((r) => {
          const [ic, cap] = own(SRC, r.id) || [DOC_ICON, ""], now = nowOf(r), took = tookOf(r.id);
          return h("li", { class: `ns-row ${r.state}`, "data-src": r.id, "aria-current": on === r.id ? "true" : null },
            icon16(ic), h("div", {},
              h("b", { textContent: r.label }),
              h("span", { class: `ns-fact${r.id === "tests" && r.state === "found" ? " mono" : ""}`, dir: "auto" }, r.state === "unreadable" || r.warn ? svg(WARN_ICON) : null, now ? `Now: ${now}` : r.fact || ""),
              h("span", { class: "ns-cap", textContent: cap.replace("PROJECT", pName()) + (r.cut ? " · long, so Claude gets the first part" : "") }),
              took ? h("span", { class: "ns-took", dir: "auto", textContent: took }) : null));
        }));
      const missing = rows.filter((r) => r.state === "missing" || r.state === "unreadable").length;
      fill(evBox, h("h2", { id: "ns-read-h", textContent: "What the hub read" }), h("p", { class: "ns-note", textContent: "Read on this Mac, just now. It goes to Claude only when you press Suggest a setup." }), list,
        h("p", { class: "ns-note ns-sent", textContent: "All of this, and what you wrote, goes to Claude in that one call, under your own sign-in. Nothing else leaves this Mac." }));
      evBox.hidden = !wide && !evOpen;
      fill(evLine, wide ? null : h("button", { type: "button", class: "ns-evbtn", "data-key": "ns-evline", "aria-expanded": evOpen ? "true" : "false", "aria-controls": "ns-read", onclick: () => { evOpen = !evOpen; place(); drawEvidence(); } },
        svg(UI.chev), h("span", { dir: "auto", textContent: sourcesError ? `${pName()}: the hub didn’t answer` : !sources ? `${pName()}: reading what the hub can read…` : `${pName()}: ${rows.length} things the hub can read${missing ? ` · ${missing} missing` : ""}` })));
    }, evBox);
    evBox.id = "ns-read";
    const WARN_ICON = '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>';
    // Reads overlap (focus, the minute, Try again): only the newest one's answer is used.
    let reads = 0;
    const readSources = async (now) => {
      if (!here()) return;
      const n = ++reads;
      let got = null, failed = "";
      try { got = await net.get(`/api/advise/sources?project=${P(name)}`); }
      catch (error) { if (error.off) return; failed = curly(error.known ? error.message : NO_ANSWER); }
      if (!here() || n !== reads) return;
      if (got) { sources = curlySources(got); sourcesError = ""; } else if (!sources) sourcesError = failed;
      whenFree(() => { drawEvidence(); drawButtons(); drawStale(); });
      if (now && sourcesError) say("The hub still didn’t answer.");
    };
    // Nothing under a held press is redrawn: the press lands on the button it started on (app.js held()).
    const whenFree = (draw) => { if (typeof held === "function" && held()) { clearTimeout(whenFree.t); whenFree.t = setTimeout(() => whenFree(draw), 120); return; } if (here()) draw(); };

    // ── the box, the cost, the buttons ──
    const drawCount = () => { const n = box.value.length; count.classList.toggle("full", n >= MOST); count.textContent = n >= MOST ? `${MOST.toLocaleString("en")} characters is the most a setup can read.` : n > MOST - 500 ? `${n.toLocaleString("en")} of ${MOST.toLocaleString("en")}` : ""; };
    const costWords = (again) => {
      const e = (est && est.cost) || {}, lo = money(e.low), hi = money(e.high), s = e.seconds >= 1 ? `${Math.round(e.seconds)} s` : "";
      const base = again ? "Answering asks Claude once more." : e.n >= 3 && lo ? `One call on your Claude plan. Your last ${["", "", "", "three", "four", "five"][Math.min(5, e.n)]} cost ${lo === hi ? lo : `${lo} to ${hi}`}${s ? ` and took about ${s}` : ""}.` : `One call on your Claude plan, stopped at $${(e.most || 1).toFixed(2)} or ${Math.round((e.patience || 180) / 60) === 3 ? "three" : Math.round((e.patience || 180) / 60)} minutes.`;
      return `${base} Nothing starts until you press Start.`;
    };
    const defaults = () => { const s = startPrefs(name); return [modelName(s.model), s.effort ? EFFORT[s.effort] : "Claude’s default effort", modeName(s.mode)].filter(Boolean).join(" · "); };
    const needWords = (e) => { if (words()) return false; e.preventDefault(); box.focus(); say("Write what you want first."); toast("Write what you want first."); return true; };
    const drawButtons = () => {
      const empty = !words(), cantSuggest = !!sourcesError, cost = costWords(false), over = stage === "setup" && editing;
      if (costLine.textContent !== cost) costLine.textContent = cost;
      costLine.hidden = over; quiet.hidden = over;
      if (!differs(buttons, empty, cantSuggest, defaults(), !!window.hubTemplates, over)) return;
      if (over) {
        fill(buttons, h("button", { type: "button", class: "btn big", "data-key": "ns-close", textContent: "Close", onclick: () => { editing = false; drawStage(true); const b = wrote.querySelector("[data-key=ns-change]"); if (b) b.focus(); } }));
        fill(quiet);
        return;
      }
      fill(buttons,
        h("button", { type: "button", class: "btn big", "data-key": "ns-plain", title: defaults(), "aria-disabled": empty ? "true" : null, onclick: (e) => { if (!needWords(e)) startPlain(e); } }, "Start without it"),
        h("button", { type: "button", class: "btn primary big", "data-key": "ns-suggest", "aria-disabled": empty || cantSuggest ? "true" : null, title: cantSuggest ? "The hub didn’t answer, so nothing can be read for Claude." : null,
          onclick: (e) => { if (needWords(e)) return; if (cantSuggest) { say("The hub didn’t answer, so nothing can be read for Claude."); return; } suggest(e); } }, "Suggest a setup"));
      fill(quiet, window.hubTemplates ? window.hubTemplates.newSessionLink() : null, h("button", { type: "button", class: "rv-link", "data-key": "ns-myself", textContent: "Set it up myself", onclick: () => { saved.set(`draft:${name}`, words() ? [box.value] : null); toForm(name); } }));
    };
    const drawBegin = () => {
      const show = !words() && stage === "ask" && hb() && hb().BEGIN;
      if (!differs(begin, !!show)) return;
      begin.hidden = !show;
      fill(begin, show ? [h("h2", { id: "ns-begin-h", textContent: "Not sure how to begin?" }), h("div", { class: "rv-sheet" }, hb().BEGIN.map(([title, help, text, draw]) => h("button", { type: "button", class: "rv-row ns-beginrow", onclick: () => {
        box.value = text; box.dispatchEvent(new Event("input")); const at = text.indexOf("…"); box.focus({ preventScroll: true }); if (at >= 0) box.setSelectionRange(at, at + 1);
      } }, hb().drawing(draw), h("span", { class: "br-two" }, h("strong", { textContent: title }), h("span", { textContent: help })))))] : null);
    };

    // ── starting ──
    const opened = async (ids) => {
      await tick();
      let layout = splitWith ? readLayout(splitWith) : null;
      if (layout) leavesOf(layout).filter((id) => id !== "new" && !session(id)).forEach((id) => { layout = layoutWithout(layout, id); });
      ids.forEach((id) => { if (layout && leavesOf(layout).includes("new")) layout = mapLeaves(layout, (leaf) => leaf === "new" ? id : leaf); else if (!layout || leavesOf(layout).length < MAX_PANES) layout = layoutAdd(layout, id); });
      if (layout) goLayout(layoutWithout(layout, "new")); else go(`#/s/${ids[0]}`);
    };
    // Start, or Start over: nothing of this setup comes back here (the brief stays in Brief's list).
    const forget = () => {
      const id = job && job.id && !writing() ? job.id : "";
      saved.set(`ns.edit:${name}`, null); saved.set(wordsKey, null); saved.set(`draft:${name}`, null);
      if (id) net.post("/api/advise/close", { id }).catch(() => {});
    };
    const startPlain = once("Starting…", async () => {
      const s = startPrefs(name);
      const done = await api("/api/sessions", { project: name, tasks: [box.value.trim()], mode: s.mode, model: s.model, effort: s.effort, isolate: !!pref("default_worktree", false), code: !!s.code });
      forget(); await opened(done.ids);
    });

    // ── asking Claude ──
    const writing = () => !!job && (job.state === "reading" || job.state === "writing");
    const suggest = once("Asking…", async (more) => {
      if (writing()) return;
      const got = await net.post("/api/advise/start", { project: name, task: words(), ...(more && more.answer ? { question: more.question, answer: more.answer } : {}) });
      job = { id: got.id, state: "reading", at: Date.now() / 1000, task: words(), project: name };
      editing = false; keptWords = false; dismissed = ""; w = null; first = null; openMore = ""; selected = "";
      drawStage(); poll();
    });
    const poll = async () => {
      clearTimeout(timer);
      if (!here() || !writing()) return;
      const id = job.id;
      try {
        const got = await net.get(`/api/advise/job/${id}`);
        if (!here() || !job || job.id !== id) return;
        job = curlyJob(got);
        if (!writing()) { landed(); return; }
        drawWait();
      } catch (error) { if (error.off) return; if (error.status === 404) { job = null; drawStage(); return; } }
      timer = setTimeout(poll, 900);
    };
    const stop = async () => {
      const id = job && job.id; job = null; drawStage(); box.focus(); say("Stopped. Nothing was started."); toast("Stopped. Nothing was started.");
      if (id) await net.post("/api/advise/cancel", { id }).catch(() => {});
    };
    const landed = () => {
      if (job.state === "done" && job.advice && !job.advice.question) { setupFrom(job.advice, null); loadEst(); drawStage(); say("The setup is ready"); afterReady(); }
      else { drawStage(); if (job.state === "failed") requestAnimationFrame(() => { const b = fail.querySelector("[data-key=ns-retry]"); if (b) b.focus(); }); }
    };
    const afterReady = () => setTimeout(() => {
      const head = setupBox.querySelector("#ns-setup-h"); if (head) head.focus({ preventScroll: true });
      if (!wide) setupBox.scrollIntoView({ block: "start", behavior: wantsMotion() ? "smooth" : "auto" });
    }, 0);

    // ── the working setup ──
    const suggestedAsk = (a) => { const other = (a.techniques || []).find((t) => t.kind === "start" && t.on && !own(ASK, t.id)); return other ? other.id : a.ask || "one"; };
    const setupFrom = (advice, edits) => {
      first = JSON.parse(JSON.stringify(advice));
      first.askNow = suggestedAsk(first); first.way = first.start === "orchestrator" ? "orch" : "plain";
      const b = edits || JSON.parse(JSON.stringify(advice));
      if (!edits) { b.askNow = first.askNow; b.way = first.way; b.wished = [...(first.roles || [])]; b.known = (b.blanks || []).map(() => ""); }
      w = b;
    };
    const keep = () => { clearTimeout(keep.t); const was = { id: job && job.id, b: w }; keep.t = setTimeout(() => saved.set(`ns.edit:${name}`, was), 200); };
    const orchOn = () => !!first && "start" in first && feature("orchestrator");
    const orchNow = () => orchOn() && w.way === "orch";
    const otherStarter = () => (first.techniques || []).find((t) => t.kind === "start" && !own(ASK, t.id));
    const askTech = (id) => w.techniques.find((t) => t.id === id);
    const setAsk = (id) => {
      w.askNow = id;
      w.techniques.forEach((t) => { if (own(ASK, t.id) || (t.kind === "start")) t.on = false; });
      if (id === "one") return;
      let t = askTech(id);
      if (!t) { const o = own(first.ask_options || {}, id); if (!o) return; t = JSON.parse(JSON.stringify(o)); w.techniques.push(t); }
      t.on = true;
    };
    const used = () => hb().usedIn(w, orchNow() ? COMPETING() : []);
    const prompt = () => hb().promptOf(w, used());
    const skillsOn = () => w.techniques.filter((t) => t.id.startsWith("skill:") && t.on);
    const later = () => w.techniques.filter((t) => t.on && t.kind === "after" && !(orchNow() && COMPETING().includes(t.id)));
    const roleName = (id) => { const r = team && team.roles ? team.roles.find((x) => x.id === id) : null; return r ? r.name || id : id.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase()); };
    const wished = () => { const known = team && team.roles ? new Set(team.roles.map((r) => r.id)) : null; return (w.wished || []).filter((id) => !known || known.has(id)); };
    const noRoles = () => !!team && !!team.roles && !team.roles.length;
    const teamDrawn = {};  // the roles last drawn into the parts
    const loadTeam = async () => {
      if (!orchOn() || teamFor === job.id) return;
      teamFor = job.id;
      try { const got = await api(`/api/orch/check?project=${P(name)}&mode=${P(w.mode || "")}`); team = { roles: got.roles || [], missing: got.missing || [] }; }
      catch (error) { team = { roles: [], missing: [], error: error.known ? error.message : NO_ANSWER }; }
      if (here() && stage === "setup" && differs(teamDrawn, team)) whenFree(() => { if (stage === "setup") { drawParts(); drawRun(); } });
    };

    // The value of each part, and the suggested one.
    const VALUE = {
      start: (b) => b.way, ask: (b) => b.askNow, roles: (b) => [...(b.wished || [])].sort().join(","), skills: (b) => b.techniques.filter((t) => t.id.startsWith("skill:") && t.on).map((t) => t.id).sort().join(","),
      where: (b) => !!b.worktree, model: (b) => b.model, effort: (b) => b.effort, mode: (b) => b.mode,
    };
    const firstValue = (key) => key === "roles" ? [...(first.roles || [])].sort().join(",") : key === "skills" ? (first.skills || []).slice().sort().join(",") : VALUE[key](first);
    const changed = (key) => String(VALUE[key](w)) !== String(firstValue(key));
    const partKeys = () => [orchOn() ? "start" : null, "ask", orchNow() ? "roles" : null, (first.skills_all || []).length ? "skills" : null, first.can_tree ? "where" : null, "model", "effort", "mode"].filter(Boolean);
    const sourceOf = (key) => own(first, `${{ start: "start", ask: "ask", roles: "roles", skills: "skills", where: "worktree", model: "model", effort: "effort", mode: "mode" }[key]}_source`) || "";
    const whyOf = (key) => tidy(key === "start" ? first.why : own(first, `${{ start: "start", ask: "ask", roles: "roles", skills: "skills", where: "worktree", model: "model", effort: "effort", mode: "mode" }[key]}_why`));
    const currentSource = () => selected && first ? sourceOf(selected) : "";
    const PART_NAME = { start: "How it starts", ask: "How to ask", roles: "Roles", skills: "Skills", where: "Where", model: "Model", effort: "Effort", mode: "Mode" };

    // ── the picture of the run ──
    const runBox = h("ol", { class: "ns-run", "aria-labelledby": "ns-run-h" }), runSay = h("p", { class: "ns-note ns-runsay", "aria-live": "polite" });
    const stepsOf = () => {
      const out = [], orch = orchNow(), ask = w.askNow, roleIds = wished();
      // In the sentence under the picture a finish line in words is quoted; a command stays mono, unquoted.
      const untilSaid = () => { const d = firstOf(w.done); return !d ? "it is done" : d.includes("`") ? d : `“${d}”`; };
      const until = ask === "goal" ? `Until: ${firstOf(w.done) || "it is done"}` : "", every = ask === "loop" ? (tidy((askTech("loop") || {}).text) ? `Every ${intervalWords((askTech("loop") || {}).text)}, until you stop it` : "On a timer, until you stop it") : "";
      if (w.worktree && first.can_tree) out.push({ id: "tree", kind: "The hub", title: "A copy of the project", line: "Its own worktree, on a new branch", draw: "lanes", part: "where", say: "the hub makes a copy of the project" });
      if (orch) {
        out.push({ id: "plan", kind: "Orchestrator", title: "It reads the code and plans", line: "Which roles, in which order", mark: ["orchestrator"], part: "start", say: "the orchestrator reads the code and plans" });
        out.push({ id: "gate", kind: "You", you: true, title: "You approve the plan", line: "Nothing changes until you say yes", draw: "gate", part: "start", say: "you approve the plan" });
        const names = roleIds.map(roleName), title = !names.length ? "No roles chosen yet" : names.length <= 3 ? names.join(", ") : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
        out.push({ id: "team", kind: "The team", title, none: !names.length, line: names.length ? "As the plan says. It may stop for you" : "Choose at least one role, or start with one session", line3: names.length ? until || every : "",
          mark: roleIds.length ? roleIds.slice(0, 3) : ["orchestrator"], row: roleIds.length > 0, part: names.length && (until || every) ? "ask" : "roles",
          say: !names.length ? "no roles are chosen yet" : until ? `the team works until ${untilSaid()}` : "the team works as the plan says" });
      } else {
        if (w.mode === "plan") out.push({ id: "gate", kind: "You", you: true, title: "You approve the plan", line: "Nothing changes until you say yes", draw: "gate", part: "mode", say: "you approve a plan" });
        const a = own(ASK, ask), other = !a ? askTech(ask) || otherStarter() : null;
        const line = ask === "goal" ? until : ask === "loop" ? every : a ? a.line : firstOf((other || {}).what);
        out.push({ id: "work", kind: "Claude", title: a ? a.title : (other || {}).name || "Claude does it", line, line3: w.mode !== "plan" ? own(MODE_STEP, w.mode) || "" : "", draw: a ? a.draw : (other || {}).draw || "once", part: "ask",
          say: ask === "goal" ? `Claude works until ${untilSaid()}` : ask === "loop" ? (tidy((askTech("loop") || {}).text) ? `Claude repeats it every ${intervalWords((askTech("loop") || {}).text)}` : "Claude repeats it on a timer") : ask === "workflow" ? "Claude splits it up" : a ? "Claude does it" : `Claude uses ${(other || {}).name || "it"}` });
      }
      out.push({ id: "report", kind: "Claude", title: "Claude reports", line: firstOf(w.report) || "What it did, and what it couldn’t check", draw: "line", part: "request", say: "Claude reports" });
      const next = later();
      next.slice(0, 3).forEach((t) => out.push({ id: `after:${t.id}`, kind: "Afterwards", title: t.command ? `/${t.command}` : t.name, line: "You send it when the work is done", draw: t.draw || "chain", part: "request", dashed: true, say: `afterwards you may send ${t.command ? `/${t.command}` : t.name}` }));
      if (next.length > 3) out.push({ id: "after:more", kind: "Afterwards", title: `and ${next.length - 3} more`, line: "Each a message of its own", draw: "", part: "request", dashed: true, say: `and ${next.length - 3} more` });
      return out;
    };
    const intervalWords = (text) => {
      const m = tidy(text).match(/^(\d+)\s*([smhd])\b/i);
      if (!m) return tidy(text);
      const n = +m[1], unit = { s: "second", m: "minute", h: "hour", d: "day" }[m[2].toLowerCase()];
      return `${n} ${unit}${n === 1 ? "" : "s"}`;
    };
    const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"];
    const stepNode = (s) => {
      const btn = h("button", { type: "button", class: "ns-stepbtn", "data-key": `ns-step-${s.id}`, onclick: () => focusPart(s.part) });
      const li = h("li", { class: "ns-step", "data-step": s.id }, btn);
      li.paint = (x_) => {
        const x = { ...x_, title: curly(x_.title), line: curly(x_.line), line3: curly(x_.line3) };
        li.className = `ns-step${x.you ? " you" : ""}${x.none ? " none" : ""}${x.dashed ? " after" : ""}${x.part === selected ? " sel" : ""}${x.part !== "request" && first && partKeys().includes(x.part) && changed(x.part) ? " chg" : ""}`;
        const sig = JSON.stringify([x.kind, x.title, x.line, x.line3, x.draw, x.mark, x.row]);
        if (li.sig === sig) return;
        li.sig = sig;
        // Roles: one row of 20 px marks (at most three) in the slot a drawing takes; the orchestrator alone: its 32 px mark.
        const pic = x.mark ? h("span", { class: `ns-marks${x.row ? " row" : ""}`, "aria-hidden": "true" }, x.mark.map((id) => hb().roleMark(id, x.row ? 20 : 32))) : x.draw ? hb().drawing(x.draw) : h("span", { class: "ns-nodraw" });
        fill(btn, h("span", { class: "ns-kind", textContent: x.kind }), pic, h("b", { dir: "auto", title: unticked(x.title), textContent: unticked(x.title) }), h("span", { class: "ns-line", dir: "auto", title: unticked(x.line) || null }, ...codeBits(x.line)), x.line3 ? h("span", { class: "ns-line3", dir: "auto", title: unticked(x.line3) }, ...codeBits(x.line3)) : null);
      };
      return li;
    };
    const drawRun = () => {
      if (!runBox.isConnected || !w) return;
      const steps = stepsOf(), have = new Map([...runBox.children].filter((li) => !li.classList.contains("ns-out")).map((li) => [li.dataset.step, li])), motion = wantsMotion() && runBox.dataset.drawn === "1";
      have.forEach((li, id) => { if (!steps.some((s) => s.id === id)) { if (motion) { li.classList.add("ns-out"); setTimeout(() => li.remove(), 170); } else li.remove(); } });
      let before = null;
      steps.forEach((s) => {
        let li = have.get(s.id);
        if (!li) { li = stepNode(s); if (motion) { li.classList.add("ns-in"); requestAnimationFrame(() => requestAnimationFrame(() => li.classList.remove("ns-in"))); } }
        li.paint(s);
        const at = before ? before.nextSibling : runBox.firstChild;
        if (li !== at) runBox.insertBefore(li, at);
        before = li;
      });
      runBox.dataset.drawn = "1";
      runBox.setAttribute("aria-label", `The run, ${steps.length} ${steps.length === 1 ? "step" : "steps"}`);
      const said = steps.map((s) => s.say).filter(Boolean);
      const sentence = curly(`${NUM[said.length] || said.length} ${said.length === 1 ? "step" : "steps"}: ${said.length > 1 ? `${said.slice(0, -1).join(", ")}, ${said[said.length - 1]}` : said[0] || ""}.`);
      if (runSay.dataset.said !== sentence) { runSay.dataset.said = sentence; fill(runSay, ...codeBits(sentence)); }
    };

    // ── the parts ──
    const partsBox = h("div", { class: "ns-parts" });
    const focusPart = (key) => {
      if (key === "request") { const d = setupBox.querySelector(".ns-req"); if (d) { d.open = true; const f = d.querySelector("textarea"); if (f) f.focus({ preventScroll: false }); } select("request"); return; }
      const row = partsBox.querySelector(`[data-part="${key}"]`); if (!row) return;
      const on = row.querySelector("[aria-pressed=true]") || row.querySelector("button, input");
      if (on) on.focus(); select(key);
    };
    const select = (key) => {
      if (selected === key) return;
      selected = key;
      partsBox.querySelectorAll(".ns-part").forEach((r) => r.classList.toggle("sel", r.dataset.part === key));
      drawRun(); drawEvidence();
    };
    const tagSuggested = () => h("span", { class: "tag", textContent: "Suggested" });
    const seg = (key, options, value, pick, disabled = {}) => h("div", { class: "ns-seg", role: "group", "aria-label": PART_NAME[key] }, options.map(([id, text]) => {
      const off = own(disabled, id);
      return h("button", { type: "button", class: "ns-opt", "data-key": `ns-${key}-${id}`, "aria-pressed": String(value) === String(id) ? "true" : "false", "aria-disabled": off ? "true" : null, title: off || null,
        onclick: () => { if (off) { say(off); return; } if (String(value) === String(id)) return; pick(id); after(key); } }, h("span", { textContent: text }), String(firstValue(key)) === String(id) && key !== "roles" && key !== "skills" ? tagSuggested() : null);
    }));
    const after = (key) => {
      keep(); drawParts(); drawRun(); drawRequest(); drawFoot();
      const row = partsBox.querySelector(`[data-part="${key}"]`), on = row && (row.querySelector("[aria-pressed=true]") || row.querySelector("button"));
      if (on) on.focus({ preventScroll: true });
      selected = key; partsBox.querySelectorAll(".ns-part").forEach((r) => r.classList.toggle("sel", r.dataset.part === key)); drawEvidence();
    };
    const nameOf = (key, v) => ({
      start: () => v === "orch" ? "with an orchestrator" : "one session",
      ask: () => own(ASK, v) ? own(ASK, v).a : ((askTech(v) || otherStarter() || {}).name || v),
      where: () => v ? "its own worktree" : "the project folder", model: () => modelName(v) || v, effort: () => own(EFFORT, v) || v || "", mode: () => modeName(v) || v,
    }[key] || (() => ""))();
    const lineOf = (key, v) => {
      const L = first.lines || {};
      if (key === "start") return v === "orch" ? "it plans a small team and shows you the plan before anyone starts." : "it works alone, as today.";
      if (key === "ask") return v === "one" ? ASK.one.say : itLine(curly(((own(L, v) || askTech(v) || otherStarter() || {}).what) || ""));
      if (key === "where") return v ? itLine(curly((own(L, "worktree") || {}).what) || "it gets its own copy of the code, so two sessions can’t collide.") : "it works in the project’s own folder, beside any other session there.";
      if (key === "model") { const say_ = (MODELS.find((m) => m.id === v) || {}).say; return say_ ? `it is ${lower(tidy(say_).replace(/\.$/, ""))}.` : ""; }
      if (key === "effort") return own(EFFORT_SAY, v) || "";
      if (key === "mode") return itLine(((MODES.find((m) => m.id === v) || {}).say) || "");
      return "";
    };
    const reason = (key) => {
      const why = whyOf(key), src = sourceOf(key), from = src ? h("span", { class: "tag quiet", textContent: src === "your_words" ? "from what you wrote" : `from ${own(LABEL, src) || src}` }) : null;
      if (key === "roles" || key === "skills" || !changed(key)) return h("p", { class: "ns-why", dir: "auto" }, why ? [h("span", {}, h("b", { textContent: "Why: " }), why)] : h("span", { class: "ns-faint", textContent: "Claude gave no reason for this part." }), from);
      const was = firstValue(key), now = VALUE[key](w), ln = lineOf(key, now);
      return h("div", { class: "ns-why" }, h("p", { dir: "auto" }, h("span", {}, `Claude suggested ${nameOf(key, was)}${why ? `: ${why}` : "."}`), from), ln ? h("p", { class: "ns-chose", dir: "auto", textContent: `You chose ${nameOf(key, now)}: ${ln}` }) : null);
    };
    const MORE = {
      start: (v) => v === "orch" ? { mark: "orchestrator", what: "It reads the code first, then plans the smallest team that fits, and shows you the plan.", never: "One small change, or work whose parts can’t be judged apart.", doc: "" } : { draw: "once", what: "One Claude, as today. You follow one conversation.", never: "Work with parts that can each be built and checked alone.", doc: "" },
      ask: (v) => { const L = own(first.lines || {}, v) || askTech(v) || otherStarter() || {}; return v === "one" ? { draw: "once", what: "One request: Claude answers it, then stops.", never: "The work needs many turns to reach a finish line something can check." } : { draw: L.draw || (own(ASK, v) || {}).draw, what: L.what, never: L.never, tech: v }; },
      where: (v) => { const L = own(first.lines || {}, "worktree") || {}; return { draw: "lanes", what: v ? L.what : "It works in the project’s own folder.", never: v ? L.never : "Another session works in the same folder.", tech: "worktree" }; },
      model: () => { const L = own(first.lines || {}, "model") || {}; return { draw: L.draw || "swap", what: L.what, never: L.never, tech: "model" }; },
      effort: () => { const L = own(first.lines || {}, "effort") || {}; return { draw: L.draw || "levels", what: L.what, never: L.never, tech: "effort" }; },
      mode: (v) => { const L = own(first.lines || {}, "plan") || {}; return v === "plan" ? { draw: "gate", what: L.what, never: L.never, tech: "plan" } : { draw: "gate", what: ((MODES.find((m) => m.id === v) || {}).say) || "", never: L.when ? "" : "The direction should be agreed first: then Plan." }; },
      roles: () => ({ mark: "orchestrator", what: "Roles the orchestrator may use. It decides who does what after it has read the code.", never: "" }),
      skills: () => { const L = own(first.lines || {}, "skill") || {}; return { draw: "pack", what: "Your own skills: each adds a line asking Claude to use it.", never: L.never || "" }; },
    };
    const moreOf = (key) => {
      if (openMore !== key) return null;
      const m = MORE[key](VALUE[key](w));
      return h("div", { class: "ns-more", id: `ns-more-${key}` }, m.mark ? h("span", { class: "ns-bigmark" }, hb().roleMark(m.mark, 48)) : m.draw ? hb().drawing(m.draw) : null,
        h("div", {}, m.what ? h("p", { dir: "auto", textContent: m.what }) : null, m.never ? h("p", { dir: "auto" }, h("span", { class: "ns-faint", textContent: "Not when " }), lower(m.never)) : null,
          h("p", {}, h("a", { class: "rv-link", "data-key": `ns-playbook-${key}`, href: m.tech ? `#/brief/playbook/${encodeURIComponent(m.tech)}` : "#/brief/playbook", textContent: "How this works, in the Playbook" }))));
    };
    const moreBtn = (key) => h("button", { type: "button", class: "rv-link ns-morebtn", "data-key": `ns-more-${key}`, "aria-expanded": openMore === key ? "true" : "false", "aria-controls": `ns-more-${key}`,
      onclick: () => { openMore = openMore === key ? "" : key; drawParts(); const b = partsBox.querySelector(`[data-key="ns-more-${key}"]`); if (b) b.focus({ preventScroll: true }); } }, "More");
    const chip = (id, text, on, run, extra) => h("button", { type: "button", class: "ns-chip", "data-key": `ns-chip-${id}`, "aria-pressed": on ? "true" : "false", title: text, onclick: run }, extra || null, h("span", { class: "ns-chipname", dir: "auto", textContent: text }));
    const partRow = (key, ...body) => h("div", { class: `ns-part${selected === key ? " sel" : ""}${openMore === key ? " more-open" : ""}`, "data-part": key, onfocusin: () => select(key), onpointerdown: () => select(key) },
      h("h3", { textContent: PART_NAME[key] }), h("div", { class: "ns-partbody" }, body, h("div", { class: "ns-whyrow" }, reason(key), moreBtn(key)), moreOf(key)));
    const drawParts = () => {
      if (!w) return;
      const rows = partKeys().map((key) => {
        if (key === "start") {
          const off = noRoles() ? { orch: "You have no roles yet. Make one in Settings › Roles." } : {};
          return partRow(key, seg(key, [["plain", "One session"], ["orch", "With an orchestrator"]], w.way, (v) => { w.way = v; if (v === "orch" && w.askNow === "workflow") setAsk("one"); if (v === "orch") loadTeam(); }, off), noRoles() ? h("p", { class: "ns-note", textContent: off.orch }) : null);
        }
        if (key === "ask") {
          const opts = [["one", ASK.one.name], ["goal", ASK.goal.name], ["loop", ASK.loop.name], ["workflow", ASK.workflow.name]], other = otherStarter();
          if (other) opts.push([other.id, other.name]);
          const off = orchNow() ? { workflow: "A workflow is off: an orchestrator does this job itself." } : {};
          const field = w.askNow === "goal" ? h("div", { class: "ns-askfield" }, h("label", { for: "ns-until" }, "Until: "), untilField(), h("label", { class: "check ns-stop" }, h("input", { type: "checkbox", "data-key": "ns-stop20", checked: !w.noStop, onchange: (e) => { w.noStop = !e.target.checked; keep(); drawRequest(); } }), h("span", { textContent: "or stop after 20 turns" })))
            : w.askNow === "loop" ? h("div", { class: "ns-askfield" }, h("label", { for: "ns-every" }, "Every"), everyField(), tidy((askTech("loop") || {}).text) ? h("span", { class: "ns-faint", textContent: `(${intervalWords((askTech("loop") || {}).text)})` }) : null) : null;
          return partRow(key, seg(key, opts, w.askNow, setAsk, off), field, orchNow() ? h("p", { class: "ns-note", textContent: "A workflow is off: an orchestrator does this job itself." }) : null);
        }
        if (key === "roles") {
          const roles = team && team.roles ? team.roles : null, sugg = new Set(first.roles || []), on = new Set(w.wished || []);
          const chips = !roles ? h("p", { class: "ns-note", textContent: team && team.error ? `The roles couldn’t be read: ${team.error}` : "Reading the roles…" })
            : h("div", { class: "ns-chips" }, roles.map((r) => chip(r.id, r.name || r.id, on.has(r.id), () => { w.wished = on.has(r.id) ? w.wished.filter((x) => x !== r.id) : [...w.wished, r.id]; after("roles"); }, hb().roleMark(r.mark || r.id, 14))),
              roles.filter((r) => sugg.has(r.id)).length ? null : null);
          return partRow(key, chips, h("p", { class: "ns-note", textContent: !wished().length && roles ? "Choose at least one role, or start with one session." : "The orchestrator may use these. It decides who does what after it has read the code." }),
            roles && sugg.size ? h("p", { class: "ns-faint ns-sugg", dir: "auto", textContent: `Suggested: ${[...sugg].map(roleName).join(", ")}` }) : null);
        }
        if (key === "skills") {
          const listed = w.techniques.filter((t) => t.id.startsWith("skill:")), sugg = new Set(first.skills || []);
          const rest = (first.skills_all || []).filter((s) => !listed.some((t) => t.id === s.id));
          return partRow(key, h("div", { class: "ns-chips" }, listed.map((t) => chip(t.id, t.name, t.on, () => { t.on = !t.on; after("skills"); }, null)),
            rest.length ? h("button", { type: "button", class: "ns-chip ns-add", "data-key": "ns-add-skill", "aria-haspopup": "menu", onclick: (e) => popover(e.currentTarget, rest.slice(0, 60).map((s) => ({ name: s.name, say: s.what, run: () => {
              w.techniques.push({ id: s.id, name: s.name, use: `/${s.name}`, command: s.name, kind: "line", text: `Use the /${s.name} skill for this.`, why: "", on: true, what: s.what, never: "", doc: "", used: s.used, draw: "pack" }); after("skills"); } }))) }, svg(UI.plus), "Add a skill") : null),
            listed.some((t) => !t.used) ? h("p", { class: "ns-faint", textContent: `New here: ${listed.filter((t) => !t.used).map((t) => t.name).join(", ")}` }) : null,
            !listed.length ? h("p", { class: "ns-note", textContent: "Claude suggested none of your skills for this." }) : sugg.size ? null : null);
        }
        if (key === "where") return partRow(key, seg(key, [[false, "The project folder"], [true, "Its own worktree"]], !!w.worktree, (v) => { w.worktree = v === true || v === "true"; }));
        if (key === "model") return partRow(key, seg(key, MODELS.map((m) => [m.id, m.name]), w.model, (v) => { w.model = v; }));
        if (key === "effort") return partRow(key, seg(key, EFFORTS.map((e) => [e, EFFORT[e]]), w.effort, (v) => { w.effort = v; }));
        return partRow(key, seg(key, MODES.filter((m) => m.id !== "bypassPermissions").map((m) => [m.id, m.name]), w.mode, (v) => { w.mode = v; w.techniques.forEach((t) => { if (t.id === "plan") t.on = v === "plan"; }); }));
      });
      const n = partKeys().filter(changed).length;
      fill(partsBox, rows);
      fill(partsHead, h("h2", { id: "ns-parts-h", tabindex: "-1", textContent: "Your setup" }), n ? h("span", { class: "ns-note ns-changed" }, `${n} changed · `, h("button", { type: "button", class: "rv-link", "data-key": "ns-reset", textContent: "Back to the suggestion", onclick: () => { setupFrom(job.advice, null); keep(); drawSetup(); const head = partsHead.querySelector("#ns-parts-h"); if (head) head.focus({ preventScroll: true }); say("Back to the suggestion"); } })) : null);
    };
    const partsHead = h("div", { class: "ns-head" });
    // The goal's finish line is the request's Done when; a loop's interval is what follows /loop.
    const untilField = () => { const f = h("input", { id: "ns-until", class: "ns-in", dir: "auto", "data-key": "ns-until", value: unticked(w.done), placeholder: "What proves it is done", oninput: () => { w.done = f.value; keep(); drawRun(); syncRequest("done"); drawFoot(); } }); return f; };
    const everyField = () => { const t = askTech("loop") || {}; const f = h("input", { id: "ns-every", class: "ns-in short", "data-key": "ns-every", value: t.text || "", placeholder: "10 minutes", oninput: () => { t.text = f.value; keep(); drawRun(); drawRequest(true); } }); return f; };

    // ── the request ──
    const reqBox = h("div", {});
    const PARTS_REQ = [["outcome", "Outcome"], ["done", "Done when"], ["limits", "Limits"], ["report", "Report"]];
    const area = (key, label, value, put, attrs = {}) => {
      const f = h("textarea", { rows: 1, dir: "auto", "data-key": `ns-req-${key}`, "aria-label": label, value, oninput: () => { put(f.value); fit(f); keep(); drawRun(); drawFoot(); drawSummary(); if (key === "done") { const u = document.getElementById("ns-until"); if (u && u !== document.activeElement) u.value = f.value; } }, ...attrs });
      requestAnimationFrame(() => fit(f));
      return f;
    };
    const fit = (f) => { if (!f.isConnected) return; f.style.height = "auto"; f.style.height = `${f.scrollHeight + 2}px`; };
    const syncRequest = (key) => { const f = reqBox.querySelector(`[data-key="ns-req-${key}"]`); if (f && f !== document.activeElement) { f.value = w[key] || ""; fit(f); } drawSummary(); };
    let summary = null;
    const drawSummary = () => { if (summary) summary.textContent = curly(`Outcome: ${tidy(w.outcome).split("\n")[0]}`); };
    const drawRequest = (soft) => {
      if (!w) return;
      if (soft && reqBox.contains(document.activeElement)) { const lead = reqBox.querySelector(".ns-lead"); if (lead) lead.textContent = leadText(); return; }
      const open = reqBox.querySelector("details") ? reqBox.querySelector("details").open : (w.blanks || []).length > 0;
      summary = h("span", { class: "ns-sumline", dir: "auto" });
      const passages = w.techniques.filter((t, i) => used().includes(i) && t.kind === "line");
      fill(reqBox, h("details", { class: "ns-req", open, "data-key": "ns-req", ontoggle: (e) => { if (e.target.open) select("request"); } },
        h("summary", {}, svg(UI.chev), h("span", { class: "ns-reqname", textContent: "The request Claude will get" }), summary),
        h("div", { class: "ns-reqbody" },
          leadText() ? h("p", { class: "ns-lead mono", dir: "auto", textContent: leadText() }) : null,
          PARTS_REQ.slice(0, 1).map(([k, l]) => h("label", { class: "ns-reqrow" }, h("span", { textContent: l }), area(k, l, w[k] || "", (v) => { w[k] = v; }))),
          (w.blanks || []).map((q, i) => h("label", { class: "ns-reqrow ask" }, h("span", { textContent: "Only you know this" }), h("span", { class: "ns-q", dir: "auto", textContent: q }),
            area(`blank${i}`, q, (w.known || [])[i] || "", (v) => { w.known = w.known || []; w.known[i] = v; blankSaid = ""; drawBlank(); }, { placeholder: "Type the answer" }))),
          passages.map((t) => h("div", { class: "ns-reqrow way" }, h("span", { dir: "auto", textContent: t.name }), area(`way-${t.id}`, t.name, t.text || "", (v) => { t.text = v; }),
            h("button", { type: "button", class: "rv-link", "data-key": `ns-out-${t.id}`, "aria-label": `Take it out: ${t.name}`, textContent: "Take it out", onclick: () => { if (t.id === "workflow") setAsk("one"); else t.on = false; keep(); drawParts(); drawRun(); drawRequest(); drawFoot(); } }))),
          PARTS_REQ.slice(1).map(([k, l]) => h("label", { class: "ns-reqrow" }, h("span", { textContent: l }), area(k, l, w[k] || "", (v) => { w[k] = v; if (k === "done") { const u = document.getElementById("ns-until"); if (u && u !== document.activeElement) u.value = v; } }))),
          h("p", { class: "ns-faint" }, "It is the same brief the Brief page writes; it is kept there. ", job ? h("a", { class: "rv-link", href: `#/brief/${job.id}`, textContent: "Open it in Brief" }) : null))));
      drawSummary();
    };
    const leadText = () => { const lead = w.techniques.find((t, i) => used().includes(i) && t.kind === "start"); return lead ? `/${lead.command}${tidy(lead.text) ? ` ${tidy(lead.text)}` : ""}` : ""; };
    const blankLine = h("p", { class: "ns-blank", role: "alert" });
    const drawBlank = () => { blankLine.textContent = blankSaid; blankLine.hidden = !blankSaid; };

    // ── the foot: what will start, and Start ──
    const summaryWords = () => [orchNow() ? "With an orchestrator" : "One session", w.askNow !== "one" ? nameOf("ask", w.askNow) : null, modelName(w.model), EFFORT[w.effort] || w.effort, modeName(w.mode), first.can_tree ? (w.worktree ? "its own worktree" : "the project folder") : null].filter(Boolean).join(" · ");
    const drawFoot = () => {
      if (!w || stage !== "setup") { foot.hidden = true; return; }
      foot.hidden = false;
      const label = orchNow() ? "Start with an orchestrator" : "Start";
      if (!differs(foot, summaryWords(), label, phone.matches)) return;
      fill(foot, h("p", { class: "ns-summary", dir: "auto", textContent: summaryWords() }), h("button", { type: "button", class: "btn primary big", "data-key": "ns-start", onclick: (e) => startSetup(e) }, label, phone.matches ? null : h("kbd", { textContent: "⌘↩" })));
    };
    const startSetup = once("Starting…", async () => {
      const empty = (w.blanks || []).findIndex((q, i) => !tidy((w.known || [])[i]));
      if (empty >= 0) {
        const d = reqBox.querySelector("details"); if (d) d.open = true;
        blankSaid = `Answer “${w.blanks[empty]}” first: it is the one thing only you know.`; drawBlank();
        const f = reqBox.querySelector(`[data-key="ns-req-blank${empty}"]`); if (f) f.focus();
        return;
      }
      const text = prompt();
      if (text.startsWith("/goal ") && text.length > 4000) { blankSaid = "A goal can be 4,000 characters at most. Shorten a passage, or take one out."; drawBlank(); return; }
      if (orchNow() && !wished().length) {
        const chip_ = partsBox.querySelector("[data-part=roles] .ns-chip");
        if (chip_) { chip_.focus(); select("roles"); } else focusPart("roles");
        say("Choose at least one role, or start with one session."); return;
      }
      const orch = orchNow();
      const done = await api("/api/sessions", { project: name, tasks: [text], mode: w.mode, model: w.model, effort: w.effort, isolate: !!(w.worktree && first.can_tree), ...(orch ? { orchestrator: true, roles: wished(), brief: job.id } : {}) });
      api("/api/brief/link", { id: job.id, session: done.ids[0], orchestrator: orch, roles: orch ? wished() : [] }).catch(() => {});
      forget(); await opened(done.ids);
    });

    // ── stale ──
    const changedRows = () => !sources || !job || !job.sources ? [] : rowsNow().filter((r) => { const then = job.sources.find((x) => x.id === r.id); return then && then.fact && r.fact && then.fact !== r.fact; });
    const staleWhat = () => {
      if (stage !== "setup" || !w) return null;
      if (editing && words() && words() !== tidy(job.task) && !keptWords) return { key: "words", text: "This setup is for what you wrote before.", keep: "Keep it" };
      const named = partKeys().filter((k) => changedRows().some((r) => r.id === sourceOf(k)));
      const rows = changedRows().filter((r) => named.some((k) => sourceOf(k) === r.id));
      if (rows.length) { const key = `project:${rows.map((r) => r.fact).join("|")}`; if (dismissed !== key) return { key, text: `${pName()} changed since this was read: ${rows.map((r) => `${r.label} now reads “${r.fact}”`).join("; ")}. The advice on ${named.map((k) => PART_NAME[k]).join(", ")} may be out of date.`, keep: "Dismiss" }; }
      const mins = Math.round((Date.now() / 1000 - (job.at || 0)) / 60);
      if (mins > 30 && dismissed !== "old") return { key: "old", text: `Read ${mins} minutes ago.`, keep: "Dismiss" };
      return null;
    };
    const drawStale = () => {
      const s = staleWhat();
      setupBox.classList.toggle("ns-dim", !!s && s.key === "words");
      if (!differs(staleBox, s && s.key, s && s.text, est && est.cost)) return;
      fill(staleBox, s ? h("div", { class: "ns-stale", role: "status" }, h("p", { dir: "auto", textContent: s.text }),
        h("div", { class: "ns-row2" }, h("button", { type: "button", class: "btn", "data-key": "ns-again", textContent: "Suggest again", onclick: () => { if (!words()) box.value = job.task; suggest(); } }),
          h("button", { type: "button", class: "rv-link", "data-key": "ns-keep", textContent: s.keep, onclick: () => { if (s.key === "words") keptWords = true; else dismissed = s.key; drawStale(); } })),
        h("p", { class: "ns-faint", textContent: costWords(false) })) : null);
    };

    // ── the stages ──
    const quoteLine = () => {
      const task = job ? job.task : words();
      const over = stage === "setup" && editing;  // the box is open above: this line only says what the setup is for
      requestAnimationFrame(checkCut);
      return h("div", { class: `ns-wroteline${showAll ? " all" : ""}` }, h("p", { class: "ns-said", dir: "auto" }, h("span", { class: "ns-faint", textContent: over ? "This setup is for: " : "You wrote: " }), `“${task}”`),
        h("div", { class: "ns-row2" }, h("button", { type: "button", class: "rv-link", "data-key": "ns-showall", hidden: !showAll, textContent: showAll ? "Show less" : "Show all", onclick: () => { showAll = !showAll; drawStage(true); } }),
          over ? null : h("button", { type: "button", class: "rv-link", "data-key": "ns-change", textContent: "Change it", onclick: () => { if (writing()) { stop(); return; } editing = !editing; if (!words()) box.value = job.task; drawStage(true); if (editing) box.focus(); } }),
          stage === "setup" ? h("button", { type: "button", class: "rv-link", "data-key": "ns-over", textContent: "Start over", onclick: () => { forget(); job = null; w = null; first = null; box.value = ""; keepWords(); editing = false; drawStage(); box.focus(); } }) : null));
    };
    // Show all is there whenever the quote is cut, at any width.
    const checkCut = () => { const said = wrote.querySelector(".ns-said"), b = wrote.querySelector("[data-key=ns-showall]"); if (!said || !b || showAll) return; const cut = said.scrollHeight > said.clientHeight + 1; if (b.hidden === cut) b.hidden = !cut; };
    const drawWait = () => {
      if (stage !== "wait") return;
      const s = Math.max(0, Math.round(Date.now() / 1000 - (job.at || Date.now() / 1000)));
      const clock = waitBox.querySelector(".ns-secs");
      if (clock) { clock.textContent = `${s} s`; const still = waitBox.querySelector(".ns-still"); if (still) still.hidden = s < 30; return; }
      fill(waitBox, h("div", { class: "ns-wait", role: "status" }, newOrb("working", 16), h("span", { dir: "auto", textContent: `Claude is reading what the hub gathered about ${pName()}` }), h("span", { class: "ns-secs mono", "aria-hidden": "true", textContent: `${s} s` }),
        h("span", { class: "ns-still", hidden: s < 30, textContent: "Still working. It is stopped at three minutes." }), h("button", { type: "button", class: "btn", "data-key": "ns-stop", textContent: "Stop", onclick: stop })));
    };
    const tickWait = () => { clearInterval(every); every = setInterval(() => { if (!here() || stage !== "wait") { clearInterval(every); return; } drawWait(); }, 1000); };
    const drawFail = () => {
      const f = job && (job.state === "failed" || (job.state === "cancelled" && job.why === "restart")) ? job : null;
      if (!f) { fill(fail); return; }
      const said = f.state === "cancelled" ? `${f.error} Nothing was started.` : f.fail === "failed" ? `Claude didn’t answer: ${f.error} Nothing was started.` : `${f.error} Nothing was started.`;
      fill(fail, h("div", { class: "fail-line ns-fail", role: "alert" }, h("span", { dir: "auto", textContent: said }),
        h("div", { class: "ns-row2" }, h("button", { type: "button", class: "btn", "data-key": "ns-retry", textContent: "Try again", onclick: () => { box.value = box.value || f.task; suggest(); } }))));
    };
    const drawQuestion = () => {
      const q = job.advice.question, answer = (text) => suggest({ question: q.ask, answer: text });
      const own_ = h("input", { class: "ns-in", "data-key": "ns-own-answer", "aria-label": "Your own answer", placeholder: "Or say it yourself", onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && tidy(own_.value)) { e.preventDefault(); answer(tidy(own_.value)); } } });
      fill(setupBox, h("section", { class: "ns-question", "aria-labelledby": "ns-q" }, h("h2", { class: "qa-q", id: "ns-q", dir: "auto", textContent: q.ask }), q.why ? h("p", { class: "ns-note", dir: "auto", textContent: q.why }) : null,
        h("div", { class: "ns-answers" }, q.answers.map((a, i) => h("button", { type: "button", class: "btn", "data-key": `ns-answer-${i}`, dir: "auto", textContent: a, onclick: () => answer(a) }))),
        h("div", { class: "ns-own" }, own_, h("button", { type: "button", class: "btn", textContent: "Answer", onclick: () => tidy(own_.value) ? answer(tidy(own_.value)) : own_.focus() })),
        h("p", { class: "ns-note", textContent: costWords(true) }),
        h("button", { type: "button", class: "rv-link", "data-key": "ns-skip-q", textContent: "Skip the question", onclick: () => answer("I don’t mind. Pick what fits best, and say in the brief what you picked.") })));
      requestAnimationFrame(() => { const b = setupBox.querySelector("[data-key=ns-answer-0]"); if (b) b.focus({ preventScroll: true }); });
    };
    const drawSetup = () => {
      if (!w) return;
      runBox.dataset.drawn = "";
      fill(runBox);
      const missingAll = (job.sources || []).filter((r) => OWN.includes(r.id)).every((r) => r.state !== "found");  // nothing of the project's own
      fill(setupBox, h("h2", { class: "sr-only", id: "ns-setup-h", tabindex: "-1", textContent: "The setup" }),
        missingAll ? h("p", { class: "ns-note ns-little", dir: "auto", textContent: `The hub found little to read in ${pName()}, so this rests mostly on what you wrote.` }) : null,
        h("section", { class: "ns-runsec", "aria-labelledby": "ns-run-h" }, h("div", { class: "ns-head" }, h("h2", { id: "ns-run-h", textContent: "The run" }), h("span", { class: "ns-note", textContent: "What happens after you press Start." })), runBox, runSay),
        h("section", { class: "ns-partsec", "aria-labelledby": "ns-parts-h" }, partsHead, partsBox,
          h("p", { class: "ns-quiet" }, h("button", { type: "button", class: "rv-link", "data-key": "ns-every-option", textContent: "Show every option", onclick: () => everyOption() }))),
        reqBox, blankLine,
        h("p", { class: "ns-faint ns-spent", textContent: spent() }));
      drawBlank();
      drawParts(); drawRun(); drawRequest(); drawFoot(); drawStale();
      if (orchOn()) loadTeam();
    };
    const spent = () => {
      const took = typeof job.seconds === "number" ? (job.seconds < 1 ? "took under a second" : `took ${Math.round(job.seconds)} s`) : "";
      const cost = money(job.cost) ? `This advice cost ${money(job.cost)} of your plan` : "";
      return cost ? `${cost}${took ? ` and ${took}` : ""}.` : took ? `It ${took}.` : "";
    };
    const everyOption = () => {
      carried = { texts: null, from: name, isolate: !!w.worktree, touched: true, prefs: { mode: w.mode, model: w.model, effort: w.effort } };
      saved.set(`draft:${name}`, [prompt()]);
      toForm(name);
    };
    const drawStage = (force) => {
      const next = writing() ? "wait" : job && job.state === "done" && job.advice && job.advice.question ? "question" : job && job.state === "done" && w ? "setup" : "ask";
      const key = `${next}:${job ? job.id : ""}:${editing}:${showAll}:${job ? job.state : ""}`;
      if (!force && key === drawStage.key) { drawFail(); return; }
      drawStage.key = key;
      stage = next;
      root.dataset.stage = next;
      const asking = next === "ask" || (next === "setup" && editing);
      askBlock.hidden = !asking;
      fill(wrote, next === "ask" ? null : quoteLine());
      fill(waitBox); fill(staleBox); drawn.delete(staleBox);  // emptied here, so drawStale draws it again
      if (next === "wait") { drawWait(); tickWait(); }
      drawFail();
      if (next === "question") drawQuestion();
      else if (next === "setup") drawSetup();
      else { fill(setupBox); w = next === "ask" ? null : w; }
      if (next !== "setup") foot.hidden = true;
      drawButtons(); drawBegin(); drawEvidence();
      if (asking) requestAnimationFrame(grow);
    };

    // ── the cost and the last setup ──
    const loadEst = async () => { try { est = await net.get(`/api/advise?project=${P(name)}`); } catch { /* the line says the cap instead */ } if (here()) { drawButtons(); drawStale(); } return est; };

    // ── layout: two columns from 1100 px of content ──
    const place = () => {
      const was = wide;
      wide = view.clientWidth - 64 >= 1100;  // the page's own width, not this column's (which follows from it)
      root.classList.toggle("wide", wide);
      // Wide, the evidence is a column of its own; narrower, it opens in place under its one line.
      if (wide && evBox.parentNode !== root) root.insertBefore(evBox, main);
      if (!wide && evBox.parentNode !== main) main.insertBefore(evBox, evLine.nextSibling);
      evBox.hidden = !wide && !evOpen;
      if (was !== wide) drawEvidence();
      checkCut();
    };
    const seen = new ResizeObserver(() => { if (here()) place(); });
    seen.observe(view);

    // ── keys ──
    root.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || !(e.metaKey || e.ctrlKey) || e.isComposing || e.defaultPrevented) return;
      e.preventDefault();
      if (stage === "setup") startSetup(); else if (stage === "ask") { if (!needWords(e)) startPlain(); }
    });
    bind([["⌘↩", "start"], ["i", "the box"]], { i: () => box.focus() });
    // Esc in a part whose More is open closes the panel, focus on its More; app.js's own Esc (which goes up) steps aside
    // for .ns-part.more-open.
    const onEsc = (e) => {
      if (e.key !== "Escape" || e.isComposing || !here() || !openMore || document.querySelector("dialog[open], .popup") || !(e.target.closest && e.target.closest(".ns-part.more-open"))) return;
      const key = openMore, b = partsBox.querySelector(`[data-key="ns-more-${key}"]`);
      if (!b) return;
      e.preventDefault(); e.stopImmediatePropagation();
      openMore = ""; drawParts();
      const nb = partsBox.querySelector(`[data-key="ns-more-${key}"]`); if (nb) nb.focus({ preventScroll: true });
    };
    window.addEventListener("keydown", onEsc, true);

    // ── polls: the sources on focus and every 60 s, never under the person's typing ──
    const onFocus = () => { if (here()) readSources(); };
    window.addEventListener("focus", onFocus);
    const minute = setInterval(() => { if (here()) { readSources(); drawStale(); } }, 60000);
    page.update = () => {
      if (K.featureOn("advice") !== true || formFor.has(name)) { page.key = ""; render(); return; }
      if (stage === "setup" && w && orchOn() !== !!(root.dataset.orch === "1")) { root.dataset.orch = orchOn() ? "1" : ""; drawSetup(); }
    };
    page.leave = () => { clearTimeout(timer); clearInterval(every); clearInterval(minute); seen.disconnect(); window.removeEventListener("focus", onFocus); window.removeEventListener("keydown", onEsc, true); };

    // ── first draw ──
    place();
    drawCount();
    drawStage(true);
    readSources();
    // Coming back: this project's newest setup, until Start or Start over (the hub keeps it; your changes are kept in
    // this browser). One you stopped yourself doesn't come back.
    loadEst().then(() => {
      if (!here() || job) return;
      const take = est && curlyJob(est.last);
      if (!take || (take.state === "cancelled" && take.why !== "restart")) return;
      if (!words() && take.task) { box.value = take.task; keepWords(); drawCount(); }
      else if (take.state === "done" && words() !== tidy(take.task)) editing = true;  // you wrote more since: the box stays open, the setup says it is for the words before
      job = take;
      if (take.state === "reading" || take.state === "writing") { drawStage(); poll(); return; }
      if (take.state === "done" && take.advice && !take.advice.question) setupFrom(take.advice, kept && kept.id === take.id && kept.b && Array.isArray(kept.b.techniques) ? kept.b : null);
      drawStage();
    });
    root.dataset.orch = feature("orchestrator") ? "1" : "";
    if (stage === "ask" && !phone.matches) box.focus({ preventScroll: true });
    requestAnimationFrame(grow);
  }

  window.hubNewSession = { wants, waiting, page: page_, backLink, toForm };
})();
