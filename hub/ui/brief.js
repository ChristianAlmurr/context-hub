"use strict";
// Brief (#/brief): say what you want, and get the best way to ask Claude for it, with the reasons beside it.
// #/brief writes one, #/brief/playbook lists every way of working with Claude this Mac has, #/brief/<id> is a kept one.
// The words come from Claude (hub_brief.py), so all of them are put in as text. What a technique is, and whether it can
// lead a message, comes from the playbook. Everything sits inside one function: app.js reaches it through window.hubBrief.
(() => {
  const PARTS = [["outcome", "Outcome"], ["done", "Done when"], ["limits", "Limits"], ["report", "Report"]];
  const KIND = { start: "Leads the prompt", line: "Adds a line", after: "Send when it's done", stuck: "Only if you need it", setting: "Set it yourself", mode: "Set it yourself", setup: "Set up once" };
  const EFFORT = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const LATER = ["after", "stuck"], ASIDE = ["setting", "mode", "setup"];
  const SENTENCE = { goal: "Or stop after 20 turns and tell me what is left." };
  const EXAMPLES = ["Something is broken and I don't know why", "Make the same change in many places", "Every Monday, tell me what changed", "I want to improve a page but I'm not sure how"];
  const tidy = (text) => String(text || "").trim();

  // The whole first message with the techniques at these places: a starter's command in front, then the lines, then the
  // rest of the brief. Later messages and settings are never part of it.
  const promptOf = (b, use) => {
    const picked = b.techniques.filter((_, i) => use.includes(i)), lead = picked.find((t) => t.kind === "start");
    const known = (b.blanks || []).map((ask, i) => [ask, tidy((b.known || [])[i])]).filter(([, said]) => said).map(([ask, said]) => `${ask} ${said}`);
    const done = [tidy(b.done), lead && SENTENCE[lead.id]].filter(Boolean).join(" ");
    return [[lead && `/${lead.command}`, lead && tidy(lead.text), tidy(b.outcome)].filter(Boolean).join(" "), ...picked.filter((t) => t.kind === "line").map((t) => tidy(t.text)), ...known,
      done && `Done when: ${done}`, tidy(b.limits) && `Limits: ${tidy(b.limits)}`, tidy(b.report) && `Report: ${tidy(b.report)}`].filter(Boolean).join("\n\n");
  };
  const usedIn = (b) => b.techniques.map((t, i) => t.on ? i : -1).filter((i) => i >= 0);
  const money = (n) => typeof n !== "number" ? "" : n < 0.005 ? "under 1¢" : n < 1 ? `${Math.round(n * 100)}¢` : `$${n.toFixed(2)}`;
  const docLink = (url) => /^https:\/\/(code\.claude\.com|claude\.dev)\//.test(url || "") ? h("a", { class: "in-link", href: url, target: "_blank", rel: "noopener noreferrer", textContent: "Read the documentation" }) : null;
  const tag = (row) => row.new ? h("i", { class: "br-new", textContent: "New" }) : row.used === 0 ? h("i", { class: "br-untried", textContent: "Not tried yet" }) : null;

  function page_() {
    const mine = page, here = () => page === mine;
    const root = h("div", { class: "page brief" }), tabs = h("div", { class: "br-tabs", role: "tablist", "aria-label": "Brief" });
    const main = h("div", { class: "br-main" }), write = h("section", { id: "br-write", role: "tabpanel", "aria-labelledby": "br-t-write" }), book = h("section", { id: "br-book", role: "tabpanel", "aria-labelledby": "br-t-book", hidden: true });
    const why = h("aside", { class: "br-why", "aria-label": "Why this way" }), whyIn = h("div", { "aria-live": "polite" });
    const shut = h("button", { type: "button", class: "icon br-shut", title: "Close", "aria-label": "Close", onclick: () => sheet(false) }, uiIcon("close"));
    why.append(shut, whyIn);
    main.append(write, book);
    root.append(tabs, h("div", { class: "br-cols" }, main, why));
    view.append(root);

    let data = null, job = null, timer = 0, tab = "", opened = "", lastFocus = null;
    const sheet = (on) => { if (on && phone.matches) lastFocus = document.activeElement; why.classList.toggle("open", !!on); if (!on && lastFocus && lastFocus.isConnected) { lastFocus.focus({ preventScroll: true }); lastFocus = null; } };
    const tell = (title, ...kids) => fill(whyIn, h("p", { class: "br-k", textContent: "Why this way" }), h("h2", { dir: "auto", textContent: title }), kids);
    const words = (text) => text ? h("p", { dir: "auto", textContent: text }) : null;
    const under = (title, text) => text ? [h("h3", { textContent: title }), words(text)] : null;
    const mark_ = (el) => { root.querySelectorAll(".br-sel").forEach((x) => x.classList.remove("br-sel")); if (el) el.classList.add("br-sel"); };
    const copyBtn = (text, label = "Copy", cls = "btn") => h("button", { type: "button", class: cls, textContent: label, onclick: () => copyText(text()) });

    // ── what you want ──
    const names = () => S.projects.map((p) => p.name);
    let name = saved.get("brief.project", ""), answered = null;
    if (!names().includes(name)) name = S.projects.length ? projectForNew() : "";
    const box = h("textarea", { id: "br-task", rows: 3, maxLength: 6000, spellcheck: true, "aria-label": "What do you want to do?", placeholder: "What do you want to do? Write it the way you'd say it.",
      oninput: () => { saved.set("brief.task", box.value || null); grow(box); drawAsk(); },
      onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing) { e.preventDefault(); begin(); } } });
    box.value = saved.get("brief.task", "") || "";
    const grow = (el) => { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight + 2, 320)}px`; };
    const bar = h("div", { class: "br-bar" }), eg = h("div", { class: "br-eg" }), out = h("div", { class: "br-out" });
    const writing = () => !!job && job.state === "writing";
    const drawAsk = () => {
      const p = project(name);
      fill(bar, h("button", { type: "button", class: "pill big", "data-key": "brief-project", title: "Project", "aria-haspopup": "menu", "aria-label": `Project: ${p ? p.display : "none"}`, onclick: (e) => popover(e.currentTarget, S.projects.map((q) => ({ name: q.display, on: q.name === name, run: () => { name = q.name; saved.set("brief.project", name); drawAsk(); loadBook(); } }))) }, p ? mark(p, 15) : null, h("span", { dir: "auto", textContent: p ? p.display : "Pick a project" }), svg(UI.updown)),
        h("span", { class: "br-note", textContent: "One request on your Claude plan, only when you press" }), h("span", { class: "grow" }),
        writing() ? h("button", { type: "button", class: "btn", "data-key": "brief-stop", textContent: "Stop", onclick: halt }) : h("button", { type: "button", class: "btn primary big", "data-key": "brief-write", disabled: !tidy(box.value) || !p, onclick: begin }, "Write my brief", phone.matches ? null : h("kbd", { textContent: "⌘↩" })));
      eg.hidden = !!tidy(box.value) || !!job;
    };
    fill(eg, h("span", { textContent: "For example:" }), EXAMPLES.map((text) => h("button", { type: "button", textContent: text, onclick: () => { box.value = text; box.dispatchEvent(new Event("input")); box.focus(); } })));
    write.append(h("div", { class: "br-ask" }, box, bar), eg, out);

    const say_ = (text) => fill(out, h("p", { class: "br-wait", role: "status" }, newOrb("working", 16), h("span", { textContent: text })));
    async function begin(more) {
      const task = tidy(box.value);
      if (writing() || !task || !project(name)) return;
      answered = more && more.answer ? more : null;
      try {
        const made = await api("/api/brief/write", { project: name, task, ...(answered || {}) });
        job = { id: made.id, state: "writing", since: Date.now(), project: name, task };
        saved.set("brief.now", made.id);
        if (here()) { sheet(false); drawAsk(); say_(`Reading ${project(name).display} and writing your brief…`); firstWhy(); poll(); }
      } catch (error) { explain(error); }
    }
    const poll = async () => {
      clearTimeout(timer);
      if (!here() || !writing()) return;
      const id = job.id;
      try {
        const got = await api(`/api/brief/job/${id}`);
        if (!here() || !job || job.id !== id) return;
        if (got.state !== "writing") { job = { ...got }; settle(); return; }
      } catch (error) { if (error.known) { job = null; saved.set("brief.now", null); fill(out); drawAsk(); return; } }  // the hub restarted: the words are still in the box
      timer = setTimeout(poll, 900);
    };
    async function halt() { const id = job && job.id; job = null; saved.set("brief.now", null); fill(out); drawAsk(); box.focus(); if (id) await guard(() => api("/api/brief/stop", { id }))(); }
    const settle = () => {
      drawAsk();
      if (job.state === "failed") { fill(out, h("div", { class: "callout", role: "alert" }, h("p", { textContent: job.error }), h("button", { type: "button", class: "btn", textContent: "Try again", onclick: () => begin(answered) }))); return; }
      if (job.state === "stopped" || !job.brief) { fill(out); return; }
      if (job.brief.question) { drawQuestion(job.brief.question); return; }
      saved.set("brief.now", job.id);
      job.brief.known = (job.brief.blanks || []).map(() => "");
      drawBrief();
      loadRecent();
    };

    // ── one question first ──
    const drawQuestion = (q) => {
      const own = h("input", { class: "br-in", "aria-label": "Your own answer", placeholder: "Or say it in your own words", onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && tidy(own.value)) { e.preventDefault(); begin({ question: q.ask, answer: tidy(own.value) }); } } });
      fill(out, h("section", { class: "br-q", "aria-labelledby": "br-q" }, h("h2", { id: "br-q", dir: "auto", tabindex: "-1", textContent: q.ask }),
        q.answers.map((a) => h("button", { type: "button", class: "br-a", dir: "auto", textContent: a, onclick: () => begin({ question: q.ask, answer: a }) })),
        h("div", { class: "br-own" }, own, h("button", { type: "button", class: "btn", textContent: "Answer", onclick: () => tidy(own.value) ? begin({ question: q.ask, answer: tidy(own.value) }) : own.focus() }))));
      tell("One question first", words(q.why), words("Brief asks only when your answer would change the whole request."));
      if (document.activeElement === document.body || root.contains(document.activeElement)) out.querySelector("h2").focus({ preventScroll: true });
    };

    // ── the brief ──
    const modeSay = (id) => (MODES.find((m) => m.id === id) || {}).say || "";
    const whyPart = (key, label) => { const l = (job.brief.lessons || {})[key] || {}; tell(l.title || label, words(l.why), l.weaker ? h("div", { class: "br-cmp weak" }, h("small", { textContent: "Weaker" }), h("span", { dir: "auto", textContent: l.weaker })) : null, l.weaker ? h("div", { class: "br-cmp" }, h("small", { textContent: "Stronger" }), h("span", { dir: "auto", textContent: job.brief[key] })) : null); };
    const whyTechnique = (t) => tell(t.name, words(t.what), under("Why here", t.why), under("Not when", t.never), t.use ? [h("h3", { textContent: "How to use it" }), h("p", {}, h("code", { textContent: t.use }))] : null, docLink(t.doc));
    const firstWhy = () => tell("It starts with the result", words("Claude does its best work when it knows where to end up, how to prove it got there, and when to stop and ask."), words("Pick any part of your brief to see the reason behind it."));
    const drawBrief = () => {
      const b = job.brief, full = h("pre", { class: "br-full", tabindex: "0", dir: "auto", "aria-label": "Your full prompt" }), later = h("div", {}), said = h("span", { class: "br-note", role: "status" });
      const tooLong = h("p", { class: "br-note", role: "status", hidden: true, textContent: "A goal can be 4,000 characters at most. Shorten a part, or untick a technique." });
      const deep = [], boxes = [];
      const redraw = () => {
        full.textContent = promptOf(b, usedIn(b));
        b.techniques.forEach((t, i) => { if (deep[i]) deep[i].textContent = LATER.includes(t.kind) || ASIDE.includes(t.kind) ? t.text : promptOf(b, [i]); });
        const next = b.techniques.filter((t) => t.on && LATER.includes(t.kind)), set = b.techniques.filter((t) => t.on && ASIDE.includes(t.kind));
        fill(later, next.length ? [h("h2", { textContent: "Then send these, one at a time" }), h("div", { class: "br-nexts" }, next.map((t) => h("div", { class: "br-next" }, h("span", { textContent: t.kind === "after" ? "When it's done" : "If you need it" }), h("code", { dir: "auto", textContent: t.text }), copyBtn(() => t.text))))] : null,
          set.length ? [h("h2", { textContent: "Set this yourself" }), h("ul", { class: "br-list" }, set.map((t) => h("li", { dir: "auto", textContent: t.text || t.use })))] : null);
        const goal = full.textContent.startsWith("/goal "), long = goal && full.textContent.length > 4000;
        tooLong.hidden = !long;
        startBtn.disabled = long;
      };
      const choice = (key, label, value, list, reason) => h("button", { type: "button", "data-key": `brief-${key}`, "aria-haspopup": "menu", "aria-label": `${label}: ${value}`, onclick: (e) => {
        const el = e.currentTarget; mark_(el); tell(value, words(reason), words("Pick it again to choose another."));
        popover(el, list.map((o) => ({ ...o, on: b[key] === o.id, run: () => { if (b[key] !== o.id) { b[key] = o.id; b[`${key}_why`] = "You chose this yourself."; drawBrief(); } } }))); } }, h("small", { textContent: label }), h("strong", { textContent: value }), svg(UI.updown));
      const part = ([key, label]) => {
        const field = h("textarea", { rows: 1, dir: "auto", "aria-label": label, value: b[key], oninput: () => { b[key] = field.value; grow(field); redraw(); }, onfocus: () => { mark_(row); whyPart(key, label); } });
        field.value = b[key];
        const row = h("div", { class: "br-part" }, h("button", { type: "button", title: `Why: ${label}`, onclick: () => { mark_(row); whyPart(key, label); sheet(true); } }, label), field);
        requestAnimationFrame(() => grow(field));
        return row;
      };
      const technique = (t, i) => {
        const body = h("div", { class: "br-deep", id: `br-d${i}`, hidden: true }, h("p", { class: "br-note", textContent: LATER.includes(t.kind) ? "A message of its own. It isn't part of the first prompt." : ASIDE.includes(t.kind) ? "You do this outside the prompt." : "The full prompt with only this technique:" }),
          deep[i] = h("pre", { dir: "auto", tabindex: "0", "aria-label": `${t.name}, full prompt` }), h("div", { class: "br-acts" }, copyBtn(() => deep[i].textContent, "Copy this one"), phone.matches ? h("button", { type: "button", class: "btn", textContent: "Why this one", onclick: () => { whyTechnique(t); sheet(true); } }) : null));
        boxes[i] = h("input", { type: "checkbox", checked: t.on, "aria-label": `Use ${t.name}`, onchange: (e) => {
          t.on = e.target.checked; said.textContent = "";
          if (t.on && t.kind === "start") b.techniques.forEach((o, j) => { if (j !== i && o.kind === "start" && o.on) { o.on = false; boxes[j].checked = false; said.textContent = `${o.name} is off: only one command can lead a prompt.`; } });
          mark_(row); whyTechnique(t); redraw(); } });
        const head = h("button", { type: "button", "aria-expanded": "false", "aria-controls": `br-d${i}`, onclick: () => { body.hidden = !body.hidden; head.setAttribute("aria-expanded", body.hidden ? "false" : "true"); mark_(row); whyTechnique(t); } },
          h("strong", { dir: "auto", textContent: t.name }), tag(t), h("em", { textContent: KIND[t.kind] }), h("span", { dir: "auto", textContent: t.why }));
        const row = h("div", { class: "br-tek", "data-id": t.id }, boxes[i], head, body);
        return row;
      };
      const startBtn = h("button", { type: "button", class: "btn primary big", "data-key": "brief-start", textContent: `Start in ${(project(job.project) || {}).display || job.project}`, onclick: () => launch() });
      const launch = once("Starting…", async () => {
        const done = await api("/api/sessions", { project: job.project, tasks: [promptOf(b, usedIn(b))], mode: b.mode, model: b.model, effort: b.effort, isolate: !!pref("default_worktree", false) });
        await tick();
        go(`#/s/${done.ids[0]}`);
      }, startBtn);
      const blank = (ask, i) => h("label", {}, h("span", { dir: "auto", textContent: ask }), h("input", { class: "br-in", dir: "auto", value: (b.known || [])[i] || "", oninput: (e) => { b.known[i] = e.target.value; redraw(); } }));
      const efforts = EFFORTS.map((id) => ({ id, name: EFFORT[id] }));
      fill(out,
        h("h2", { textContent: "Start it with" }),
        h("div", { class: "br-set" }, choice("model", "Model", modelName(b.model) || b.model, MODELS, b.model_why), choice("effort", "Effort", EFFORT[b.effort], efforts, b.effort_why), choice("mode", "Mode", modeName(b.mode), MODES.filter((m) => m.id !== "bypassPermissions"), [b.mode_why, modeSay(b.mode)].filter(Boolean).join(" "))),
        h("h2", { textContent: "Your brief" }), h("div", { class: "br-parts" }, PARTS.map(part)),
        (b.blanks || []).length ? [h("h2", { textContent: "Only you know this. Add it if you can." }), h("div", { class: "br-blanks" }, b.blanks.map(blank))] : null,
        b.techniques.length ? [h("h2", { textContent: "Techniques that fit" }), h("p", { class: "br-note", textContent: "Tick the ones you want. Open one to see its full prompt." }), h("div", { class: "br-teks" }, b.techniques.map(technique))] : null,
        (b.left_out || []).length ? [h("h2", { textContent: "Left out on purpose" }), h("ul", { class: "br-list" }, b.left_out.map((x) => h("li", { dir: "auto" }, h("b", { textContent: x.what }), x.why ? ` ${x.why}` : "")))] : null,
        h("h2", { textContent: "Your full prompt" }), full, tooLong,
        h("div", { class: "br-acts" }, startBtn, copyBtn(() => full.textContent, "Copy prompt"), said, h("span", { class: "grow" }), h("span", { class: "br-note", title: "What writing this brief used, at API prices. On a Claude plan it counts towards your limits instead.", textContent: [money(job.cost) && `This brief used ${money(job.cost)} of Claude`, job.seconds && `${Math.round(job.seconds)}s`].filter(Boolean).join(" · ") })),
        later);
      redraw();
      mark_(out.querySelector(".br-part")); whyPart("outcome", "Outcome");
    };

    // ── the last briefs ──
    const past = h("section", { class: "br-past", "aria-label": "Earlier briefs" });
    write.append(past);
    const drawRecent = () => {
      const rows = ((data && data.recent) || []).filter((r) => !job || r.id !== job.id).slice(0, 12);
      fill(past, rows.length ? [h("h2", { textContent: "Earlier briefs" }), rows.map((r) => { const p = project(r.project); return h("div", { class: "br-old" }, h("a", { href: `#/brief/${r.id}`, dir: "auto", textContent: r.task }), h("span", { class: "br-note" }, p ? p.display : r.project, " · ", ago(r.at)),
        h("button", { type: "button", class: "icon", title: "Delete this brief", "aria-label": `Delete the brief: ${r.task.slice(0, 60)}`, onclick: guard(async () => { await api("/api/brief/forget", { id: r.id }); await loadRecent(); }) }, uiIcon("close"))); })] : null);
    };
    const loadRecent = async () => { try { data = await api(`/api/brief?project=${P(name)}`); if (here()) { drawRecent(); if (tab === "playbook") drawBook(); } } catch { /* the page still writes briefs without its history */ } };
    const openKept = guard(async (id) => {
      const got = await api(`/api/brief/job/${id}`);
      if (!here()) return;
      job = got; name = names().includes(got.project) ? got.project : name; box.value = got.task; grow(box);
      if (got.state === "writing") { drawAsk(); say_("Writing your brief…"); poll(); } else settle();
      drawRecent();
    });

    // ── the playbook ──
    let filter = "", only = "all", loadedFor = "";
    const search = h("input", { class: "br-in", type: "search", placeholder: "What are you trying to do?", "aria-label": "Search the playbook", oninput: () => { filter = search.value; drawBook(); } });
    const show_ = h("div", { class: "seg", role: "group", "aria-label": "Show" }), list = h("div", { class: "br-book" }), foot = h("div", { class: "br-foot" });
    book.append(h("div", { class: "br-find" }, search, show_), list, foot);
    const loadBook = async () => {
      try { const got = await api(`/api/brief?project=${P(name)}`); if (here()) { data = got; loadedFor = name; drawBook(); drawRecent(); } }
      catch (error) { if (here() && !data) fill(list, retryLine(error.known ? error.message : NO_ANSWER, loadBook)); }
    };
    const whyEntry = (t) => tell(t.name, words(t.what), under("Good when", t.when), under("Not when", t.never), t.use ? [h("h3", { textContent: "How to use it" }), h("p", {}, h("code", { textContent: t.use }))] : null,
      t.gone ? words("The Claude Code on this Mac no longer lists it.") : null, docLink(t.doc));
    const drawBook = () => {
      if (!data) return;
      const { book: b } = data, all = [...b.techniques, ...b.more.map((m) => ({ ...m, group: m.new ? "New in Claude Code" : "Every other command" })), ...b.skills.map((s) => ({ ...s, group: s.where === "project" ? "This project's skills" : "Your own skills", use: `/${s.name}`, what: s.what || "One of your skills." }))];
      const news = all.filter((t) => t.new).length;
      fill(show_, [["all", "All"], ["untried", "Not tried yet"], ["new", news ? `New (${news})` : "New"]].map(([id, text]) => h("button", { type: "button", class: only === id ? "on" : "", "aria-pressed": only === id ? "true" : "false", textContent: text, onclick: () => { only = id; drawBook(); } })));
      const ask = filter.toLowerCase().split(/\s+/).filter(Boolean);
      const hits = all.filter((t) => (only === "all" || (only === "new" ? t.new : t.used === 0)) && ask.every((w) => [t.name, t.use, t.what, t.when, t.group].join(" ").toLowerCase().includes(w)));
      const order = [...new Set(hits.map((t) => t.group))].sort((x, y) => (y === "New in Claude Code") - (x === "New in Claude Code"));
      fill(list, hits.length ? order.map((g) => {
        const rows = hits.filter((t) => t.group === g).map((t) => { const el = h("button", { type: "button", class: "br-entry", "data-id": t.id, onclick: () => { mark_(el); whyEntry(t); sheet(true); } }, h("strong", { dir: "auto", textContent: t.name }), tag(t), h("span", { dir: "auto", textContent: t.what })); return el; });
        return g === "Every other command" && !ask.length && only === "all" ? h("details", { class: "br-rest" }, h("summary", { textContent: `${g} (${rows.length})` }), rows) : h("section", {}, h("h2", { textContent: g }), rows);
      }) : h("p", { class: "empty-line", textContent: only === "new" && !ask.length ? "Nothing new in the last 30 days. New commands show here by themselves." : "Nothing matches. Try a simpler word, such as “check” or “repeat”." }));
      const c = b.checked;
      fill(foot, h("span", { class: "br-note", textContent: [c.version ? `Matched to your Claude Code ${c.version}` : "Claude Code hasn't answered yet", c.docs ? `official list read ${ago(c.docs)}` : c.updates ? "official list not read yet" : "official list is off with update checks"].join(", ") + "." }),
        h("button", { type: "button", class: "btn", "data-key": "book-refresh", textContent: c.looking ? "Checking…" : "Check now", disabled: c.looking, onclick: guard(async () => { await api("/api/brief/refresh", {}); c.looking = true; drawBook(); watch(); }) }));
    };
    let looks = 0;
    const watch = () => { looks = 0; const again = async () => { if (!here() || looks++ > 40) return; await loadBook(); if (data && data.book.checked.looking) setTimeout(again, 1500); }; setTimeout(again, 1200); };

    // ── which tab, which brief ──
    const goTab = (id, focus) => { go(id === "playbook" ? "#/brief/playbook" : job && job.state === "done" && !job.brief.question ? `#/brief/${job.id}` : "#/brief"); if (focus) requestAnimationFrame(() => { const el = document.getElementById(id === "playbook" ? "br-t-book" : "br-t-write"); if (el) el.focus(); }); };
    const drawTabs_ = () => fill(tabs, [["write", "br-t-write", "br-write", "Write a brief"], ["playbook", "br-t-book", "br-book", "Playbook"]].map(([id, at, panel, text]) => h("button", { type: "button", role: "tab", id: at, "aria-controls": panel, "aria-selected": tab === id ? "true" : "false", tabIndex: tab === id ? 0 : -1, textContent: text, onclick: () => goTab(id),
      onkeydown: (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); goTab(id === "write" ? "playbook" : "write", true); } } })));
    const sync = () => {
      const at = route().tab || "", next = at === "playbook" ? "playbook" : "write";
      if (next !== tab) {
        tab = next; sheet(false); drawTabs_();
        write.hidden = tab !== "write"; book.hidden = tab !== "playbook";
        view.scrollTop = 0;
        if (tab === "playbook") { if (data) drawBook(); tell("Every way to work with Claude", words("Each entry says when it helps and when it doesn't. Pick one to read about it."), words("The list follows the Claude Code on this Mac, so new commands and your own skills appear by themselves.")); }
        else if (job && job.state === "done" && !job.brief.question) { mark_(out.querySelector(".br-part")); whyPart("outcome", "Outcome"); } else firstWhy();
      }
      if (/^[a-f0-9]{12}$/.test(at) && at !== opened && (!job || job.id !== at)) openKept(at);
      opened = at;
    };
    page.update = () => { sync(); if (loadedFor !== name) { loadedFor = name; loadBook(); } };
    page.leave = () => clearTimeout(timer);
    setTop([tail("Brief")]);
    bind(() => [["⌘↩", "write the brief"]]);
    drawAsk(); grow(box); sync();
    loadedFor = name;
    loadBook().then(() => { if (data && data.book.checked.looking) watch(); });
    const held = saved.get("brief.now", null);
    if (tab === "write" && !opened && /^[a-f0-9]{12}$/.test(held || "")) api(`/api/brief/job/${held}`).then((got) => { if (here() && !job && got.state !== "stopped") { job = { ...got }; if (got.state === "writing") { drawAsk(); say_("Writing your brief…"); poll(); } else settle(); } }, () => saved.set("brief.now", null));
    if (!phone.matches && tab === "write" && !box.value) box.focus({ preventScroll: true });
  }
  window.hubBrief = { page: page_, promptOf };
})();
