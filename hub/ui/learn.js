"use strict";
// Learning (Settings › Features › Learning): a dream's proposal to change a role, answered at the top of the role's
// page (y yes, n no, with Undo after a yes); one Home row "Role proposal" that opens that page; "1 proposal" on the
// roles list and a count on Roles in the Settings nav; the part #/settings/roles/<id>/doing ("How it is doing", "What
// it learned", "Did it help?"); a role item on the Dreams page as one card that links to the role's page; and, on the
// Dreams page, the switch that keeps a project out of learning. Everything reads /api/learn (hub_learn.py), whose old
// and new words are the hub's own, made from the role as it is now. While the switch is off, or before the settings
// have answered, nothing here asks for anything (hubKit.client). roles.js and app.js reach this file through
// window.hubLearn (the list is at the end); each hook is one line. Counts are cases, never a percentage.
(() => {
  const K = window.hubKit;
  const hk = K.h;  // only ever sets text
  const plural = K.plural;
  const api = K.client("learning");
  const on = () => K.featureOn("learning") === true && (typeof feature !== "function" || feature("orchestrator"));
  const L = { list: null, listAt: 0, listBusy: false, role: K.bag(), said: K.bag(), els: K.bag(), seenRole: "", scrolled: "", timer: 0, older: K.bag(), shownAt: K.bag(), released: true };
  // A key held down answers once, and after an answer the next proposal waits for the key to come up (see keys below).
  document.addEventListener("keyup", () => { L.released = true; }, true);

  // ── Words ──
  const day = (at) => (typeof dayOf === "function" ? dayOf(at) : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" }));
  const projectOf = (name) => (typeof project === "function" && project(name)) || { name: String(name || ""), display: String(name || "") };
  const shown = (name) => projectOf(name).display || name;
  const the = (p) => `the ${p.name || p.role}`;
  const seenWords = (seen) => { const m = /^(\d+)\s*\/\s*(\d+)\s+sessions?$/.exec(String(seen || "").trim()); return m ? `Seen in ${m[1]} of ${m[2]} sessions` : seen ? `Seen: ${seen}` : "Seen"; };
  const n_ = (v) => Number(v || 0).toLocaleString("en-GB");
  const END = { accepted: "Accepted the first time", "sent-back": "Sent back", changed: "You changed its direction", "not-finished": "Didn't finish" };
  const keyOf = (p) => `${p.project}:${p.id}`;
  // Answered here, on this page, and not taken back (an Undo reopens the item: it waits again).
  const answeredHere = (p) => { const s = K.own(L.said, keyOf(p)); return !!s && s.kind !== "undone"; };
  const waitingOf = (rows) => (rows || []).filter((p) => !p.said && !answeredHere(p));

  // ── The server ──
  const redrawAround = () => {
    if (K.holding()) { setTimeout(redrawAround, 400); return; }
    if (typeof page !== "undefined" && page && page.update) page.update();
    if (typeof patchSide === "function") patchSide();  // the count beside Home, in the sidebar and on a phone
    if (window.hubRoles && hubRoles.redraw) hubRoles.redraw();
  };
  const freshList = (force) => {
    if (!api.on() || L.listBusy || (!force && Date.now() - L.listAt < 20000)) return;
    L.listBusy = true;
    const before = JSON.stringify(L.list);
    api.get("/api/learn").then((d) => { L.list = d; }, () => {}).finally(() => {
      L.listBusy = false; L.listAt = Date.now();
      if (JSON.stringify(L.list) !== before) redrawAround();
    });
  };
  const freshRole = (id, force) => {
    if (!api.on()) return;
    const f = K.own(L.role, id) || (L.role[id] = { data: null, err: "", at: 0, busy: false });
    if (f.busy || (!force && Date.now() - f.at < 15000)) return;
    f.busy = true;
    api.get(`/api/learn/role/${encodeURIComponent(id)}`).then((d) => { f.data = d; f.err = ""; }, (e) => { f.err = e.off ? "" : e.message; }).finally(() => {
      f.busy = false; f.at = Date.now();
      drawRole(id);
    });
  };
  const allProposals = () => (L.list && L.list.proposals) || [];
  const waiting = () => (on() ? (freshList(), waitingOf(allProposals()).length) : 0);
  const waitingFor = (id) => waitingOf(allProposals().filter((p) => p.role === id)).length;

  // ── Home and a project: one row per proposal that waits, which opens the role's page ──
  const needRows = (name) => {
    if (!on()) return [];
    freshList();
    return waitingOf(allProposals()).filter((p) => !name || p.project === name).map((p) => ({
      nav: `learn:${keyOf(p)}`, kind: "learn", go: true, href: `#/settings/roles/${encodeURIComponent(p.role)}`, state: "needs", title: String(p.title || `A change to ${the(p)}`), what: "Role proposal",
      say: `Role proposal · ${p.name}`, lineP: name ? null : projectOf(p.project), at: p.written }));
  };
  const needs = (name) => (on() ? (freshList(), waitingOf(allProposals()).filter((p) => !name || p.project === name).length) : 0);  // asked from the first draw, so the count is right on every page
  // The roles list: "1 proposal" on a role a proposal waits for.
  const tagFor = (id) => { if (!on()) return null; freshList(); const n = waitingFor(id); return n ? hk("span", { class: "tag warn", textContent: plural(n, "proposal") }) : null; };

  // ── The sheet at the top of a role's page ──
  const elsOf = (id) => K.own(L.els, id) || (L.els[id] = {
    sheet: hk("div", { class: "lp-box", "data-key": "lp-box" }),
    doing: hk("section", { class: "rv-sec lp-doing", id: "ro-doing", "aria-labelledby": "lp-doing-h", "data-key": "lp-doing" }),
    err: K.bag(),
  });
  const visit = (id) => {
    if (L.seenRole === id) return;
    // Undo is there until the next visit to the page; after that, History.
    Object.keys(L.said).forEach((k) => { if (L.said[k].role === L.seenRole) delete L.said[k]; });
    L.seenRole = id; L.scrolled = "";
  };
  const sheet = (id) => {
    if (!on() || !id || id === "new") return null;
    visit(id);
    const els = elsOf(id);
    freshRole(id);
    if (!L.timer) L.timer = setInterval(() => { const now = K.own(L.els, L.seenRole); if (!now || !now.sheet.isConnected) { clearInterval(L.timer); L.timer = 0; return; } if (document.visibilityState === "visible") freshRole(L.seenRole, true); }, 20000);
    drawRole(id);
    return els.sheet;
  };
  const roleData = (id) => { const f = K.own(L.role, id); return f && f.data; };
  const drawRole = (id) => {
    const els = K.own(L.els, id);
    if (!els) return;
    const d = roleData(id);
    const said = Object.keys(L.said).map((k) => L.said[k]).filter((s) => s.role === id);
    const shownP = d ? (d.proposals || []).filter((p) => !p.said && !answeredHere(p)) : [];
    K.redrawIfChanged(`lp-sheet:${id}`, [on(), shownP, said, K.own(els.err, "x") || "", window.hubAccess ? hubAccess.locked() : false], () => drawSheet(id, els, shownP, said), els.sheet);
    K.redrawIfChanged(`lp-doing:${id}`, [on(), d && d.doing, d && d.lessons, K.own(L.older, id) || false, K.own(els.err, "back") || "", (K.own(L.role, id) || {}).err || ""], () => drawDoing(id, els, d), els.doing);
    if (d && typeof drawStatus === "function" && document.contains(els.sheet)) drawStatus();  // y and n join the key hints once a proposal is known
    if (d && location.hash.endsWith("/doing") && L.scrolled !== id && els.doing.isConnected) { L.scrolled = id; requestAnimationFrame(() => els.doing.scrollIntoView({ block: "start" })); }
  };
  const glyph = (name) => (typeof svg === "function" && typeof UI !== "undefined" && UI[name] ? svg(UI[name]) : null);
  const tick = () => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 16 16"); s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.6"); s.setAttribute("aria-hidden", "true"); const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", "m3.5 8.5 3 3 6-7"); s.append(p); return s; };
  const drawSheet = (id, els, list, said) => {
    const out = said.map((s) => saidLine(id, s));
    const p = list[0];
    if (p) { out.push(proposalSheet(id, p, list.length - 1, K.own(els.err, "x"))); if (!K.own(L.shownAt, p.id)) L.shownAt[p.id] = Date.now(); }
    els.sheet.replaceChildren(...out.filter(Boolean));
  };
  const saidLine = (id, s) => hk("p", { class: "or-said lp-said", role: "status", tabIndex: -1, "data-key": `lp-said-${s.key}` }, s.kind === "yes" ? tick() : null,
    hk("span", {}, s.text, " ", s.kind === "yes" && !s.undone && s.lesson ? hk("button", { type: "button", class: "rv-link", "data-key": "lp-undo", textContent: "Undo", onclick: (e) => undo(id, s, e.currentTarget) }) : null,
      s.kind === "yes" && !s.undone ? [" · ", hk("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(id)}/doing`, "data-key": "lp-to-doing", textContent: "How it is doing" })] : null));
  const diffRow = (sign, label, words) => hk("div", { class: `dr-row ${sign === "+" ? "add" : "del"}` }, hk("span", { class: "dr-sign", "aria-label": label, textContent: sign }),
    hk("span", { class: "dr-words", dir: "auto" }, ...(Array.isArray(words) ? words : [String(words || "")])));
  // Old and new, with the words that change marked as the Dreams page marks them (app.js wordRuns).
  const marked = (old, now) => {
    if (typeof wordRuns !== "function" || !old || !now) return [old, now];
    const both = wordRuns(old, now);  // null when the two share little: then they are shown whole, nothing marked
    if (!both) return [old, now];
    const [was, will] = both, runs = (rs, tag) => rs.map(([text, changed]) => (changed && text.trim() ? hk(tag, { class: "dr-word", textContent: text }) : text));
    return [runs(was, "del"), runs(will, "ins")];
  };
  const proposalSheet = (id, p, more, err) => {
    const here = shown(p.project), every = !!(p.can && p.can.everywhere), size = p.size || null;
    const ev = (p.evidence || []).filter((e) => e && e.text);
    const sizeWords = size ? ` The role is at ${n_(size.used)} of ${n_(size.limit)} characters${size.after !== size.used ? `; with the change, ${n_(size.after)}` : ""}.` : "";
    const scopeWords = `Sessions already running keep the version they started with.`;
    return hk("section", { class: `rv-sheet lp-sheet${p.stale ? " stale" : ""}`, "aria-labelledby": `lp-t-${p.id}`, "data-key": `lp-sheet-${p.id}` },
      hk("p", { class: "or-kicker" }, typeof orbOf === "function" ? orbOf(`learn:${p.id}`, "asks") : null, hk("span", {}, hk("b", { textContent: "Proposal" }), " from the dream in ", hk("span", { class: "lp-where", textContent: here })), more > 0 ? hk("span", { class: "lp-more", textContent: `${more} more after this one` }) : null),
      hk("h3", { class: "dr-title", id: `lp-t-${p.id}`, dir: "auto", textContent: p.title || `A change to ${the(p)}` }),
      p.why ? hk("p", { class: "dr-lead", dir: "auto", textContent: p.why }) : null,
      p.weaker && !p.stale ? hk("div", { class: "or-warn lp-weaker", role: "note", "data-key": "lp-weaker" }, glyph("warn"), hk("span", { textContent: `This takes away a check: ${p.weaker}.` })) : null,
      p.old || p.new ? hk("div", { class: "dr-diff", role: "group", "aria-label": "The change" }, ...((m) => [diffRow("−", "Now", m[0]), diffRow("+", "Proposed", m[1])])(marked(p.old, p.new))) : null,
      (p.also || []).length ? [hk("p", { class: "lp-also", textContent: "The role is full, so to make room the dream also proposes:" }),
        hk("div", { class: "dr-diff", role: "group", "aria-label": "What it also changes" }, p.also.flatMap((a) => { const m = marked(a.old, a.new); return [diffRow("−", "Now", m[0]), diffRow("+", "Proposed", m[1])]; }))] : null,
      p.changed_since && !p.stale ? hk("p", { class: "or-note lp-since", textContent: `${cap(the(p))} has changed since this was proposed. The old words above are as they are now.` }) : null,
      p.stale ? hk("div", { class: "or-warn", role: "note", "data-key": "lp-stale" }, glyph("warn"), hk("span", { textContent: p.stale_why || "This no longer fits the role, so it can't be said yes to." })) : null,
      hk("div", { class: "dr-why" },
        hk("p", {}, hk("b", { textContent: seenWords(p.seen) }), p.stale ? "" : `so it would change ${the(p)} in ${here} only.`),
        ev.length ? hk("ul", { class: "lp-ev" }, ev.map((e) => hk("li", {}, hk("span", { dir: "auto", textContent: e.text.replace(/\.?$/, e.at ? `, ${day(e.at)}.` : ".") }), e.link ? [" ", hk("a", { class: "rv-link", href: e.link, textContent: "Open session" })] : null))) : null,
        hk("p", { class: "dr-from", textContent: `From the dream in ${here}${p.written ? `, ${day(p.written)}` : ""}.${sizeWords} ${scopeWords}` }),
        !p.stale && !every && p.can && p.can.why_not ? hk("p", { class: "dr-from", textContent: p.can.why_not }) : null),
      err ? hk("div", { class: "or-warn", role: "alert", "data-key": "lp-err" }, glyph("warn"), hk("span", { textContent: err })) : null,
      window.hubAccess ? hubAccess.need("answer", K.own(L.els, id)) : null,  // not paired: said before the press (ui/access.js)
      hk("div", { class: "lp-acts" },
        // A change that takes a check away leads with No: Yes is still there, never the one that stands out.
        hk("button", { type: "button", class: p.weaker ? "btn" : "btn primary", "data-key": "lp-yes", disabled: !!p.stale, "aria-disabled": (window.hubAccess && hubAccess.locked()) ? "true" : undefined, title: p.stale ? "It no longer fits the role" : undefined, onclick: (e) => yes(id, p, "project", e.currentTarget) }, `Yes, change it in ${here}`, hk("kbd", { textContent: "y" })),
        hk("button", { type: "button", class: p.weaker ? "btn primary" : "btn", "data-key": "lp-no", "aria-disabled": (window.hubAccess && hubAccess.locked()) ? "true" : undefined, onclick: (e) => no(id, p, e.currentTarget) }, "No", hk("kbd", { textContent: "n" })),
        every && !p.stale ? hk("button", { type: "button", class: "btn quiet", "data-key": "lp-every", "aria-label": "Yes, change it everywhere", onclick: (e) => yes(id, p, "everywhere", e.currentTarget) }, "Everywhere") : null));
  };
  const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  const busyButton = (btn, words) => { if (!btn) return () => {}; const was = btn.textContent, kids = [...btn.childNodes]; btn.disabled = true; btn.setAttribute("aria-busy", "true"); btn.textContent = words; return () => { if (!btn.isConnected) return; btn.disabled = false; btn.removeAttribute("aria-busy"); btn.replaceChildren(...kids); if (!kids.length) btn.textContent = was; }; };
  const focusSaid = (id, key) => requestAnimationFrame(() => { const els = K.own(L.els, id), el = els && els.sheet.querySelector(`[data-key="lp-said-${CSS.escape(key)}"]`); if (el) el.focus({ preventScroll: false }); });
  // The role is read again after an answer, and its page redrawn: that moves the sheet out and back, which drops the focus.
  // It goes back to what was said, unless you have moved it on since.
  const afterAnswer = (id, key, focus) => {
    freshRole(id, true); freshList(true);
    if (!(window.hubRoles && hubRoles.reload)) return;
    Promise.resolve(hubRoles.reload(id)).then(() => { const at = document.activeElement; if (!at || at === document.body) { if (focus) focus(); else if (key) focusSaid(id, key); } }, () => {});
  };
  // After a take-back the proposal is open again: the focus goes to its Yes once the role has been read again.
  const focusYes = (id, tries = 20) => {
    const els = K.own(L.els, id), b = els && els.sheet.querySelector('[data-key="lp-yes"]');
    if (b) { b.focus({ preventScroll: false }); return; }
    if (tries > 0) setTimeout(() => focusYes(id, tries - 1), 150);
  };
  const yes = async (id, p, scope, btn) => {
    if (window.hubAccess && hubAccess.keyBlocked(btn && btn.closest(".lp-sheet, section, div"))) return;
    const els = elsOf(id), done = busyButton(btn, "Changing…");
    try {
      const a = await api.post(`/api/learn/${encodeURIComponent(p.project)}/${encodeURIComponent(p.id)}/yes`, { scope, stamp: p.stamp });
      delete els.err.x;
      L.said[keyOf(p)] = { key: p.id, role: id, kind: "yes", text: a.said, lesson: a.lesson && a.lesson.id, pkey: keyOf(p) };
      L.released = false;
      if (typeof say === "function") say(a.said);
      drawRole(id); focusSaid(id, p.id); afterAnswer(id, p.id);
    } catch (e) {
      done();
      els.err.x = e.message;
      if (e.data && e.data.reason === "stale") freshRole(id, true);
      drawRole(id);
    }
  };
  const no = async (id, p, btn) => {
    if (window.hubAccess && hubAccess.keyBlocked(btn && btn.closest(".lp-sheet, section, div"))) return;
    const els = elsOf(id), done = busyButton(btn, "…");
    try {
      const a = await api.post(`/api/learn/${encodeURIComponent(p.project)}/${encodeURIComponent(p.id)}/no`, {});
      delete els.err.x;
      L.said[keyOf(p)] = { key: p.id, role: id, kind: "no", text: a.said };
      L.released = false;
      drawRole(id); focusSaid(id, p.id); afterAnswer(id, p.id);
    } catch (e) { done(); els.err.x = e.message; drawRole(id); }
  };
  const undo = async (id, s, btn) => {
    const done = busyButton(btn, "Undoing…");
    try {
      const a = await api.post(`/api/learn/lessons/${encodeURIComponent(s.lesson)}/undo`, {});
      // Reopened: everything as before the press, the proposal back with the focus on its Yes, and one line that says so.
      Object.assign(s, { text: a.said, undone: true, kind: a.reopened ? "undone" : "yes-undone" });
      if (a.reopened) delete L.shownAt[s.key];
      if (typeof say === "function") say(a.said);
      drawRole(id);
      if (a.reopened) afterAnswer(id, s.key, () => focusYes(id)); else { focusSaid(id, s.key); afterAnswer(id, s.key); }
    } catch (e) { done(); Object.assign(s, { text: `${s.text} Undo didn't work: ${e.message}` }); drawRole(id); }
  };
  // y and n on a role's page, while a proposal waits there.
  const first = (id) => { const d = roleData(id); return d ? (d.proposals || []).find((p) => !p.said && !answeredHere(p)) : null; };
  const keys = (id) => {
    if (!on() || !id || id === "new") return null;
    // A key answers only what you can see: the sheet's Yes inside the window and no field in use. Otherwise y or n brings
    // the sheet into view and puts the focus on Yes, and answers nothing. A held key answers nothing; after an answer, the
    // next proposal must have been on screen for a second, and the key released, before a key answers it.
    const press = (key) => () => {
      const ev = window.event, p = first(id), els = K.own(L.els, id);
      if ((ev && ev.repeat) || !p || !els) return;
      const at = document.activeElement;
      if (at && at.matches && at.matches("input, textarea, select, [contenteditable]:not([contenteditable='false'])")) return;
      const yesB = els.sheet.querySelector('[data-key="lp-yes"]');
      if (!yesB) return;
      const r = yesB.getBoundingClientRect(), seen = r.width > 0 && r.top >= 0 && r.bottom <= window.innerHeight;
      if (!seen) { yesB.scrollIntoView({ block: "center" }); yesB.focus({ preventScroll: true }); L.shownAt[p.id] = Date.now(); return; }
      if (!L.released || Date.now() - (K.own(L.shownAt, p.id) || Date.now()) < 1000) return;
      const b = els.sheet.querySelector(`[data-key="${key}"]:not([disabled])`);
      if (b) { b.focus({ preventScroll: true }); b.click(); }
    };
    return { hints: first(id) ? [["y", "yes"], ["n", "no"]] : [], map: { y: press("lp-yes"), n: press("lp-no") } };
  };

  // ── #/settings/roles/<id>/doing ──
  const jumpLink = (id) => (on() && id && id !== "new" ? hk("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(id)}/doing`, "data-key": "jump-doing", textContent: "How it is doing" }) : null);
  const doing = (id) => { if (!on() || !id || id === "new") return null; sheet(id); return elsOf(id).doing; };
  const square = (kind, label) => hk("span", { class: `lp-sq ${kind}`, "aria-hidden": label ? undefined : "true", title: label || undefined });
  const caseRow = (c) => hk("li", { class: "lp-case" }, square(c.end),
    hk("span", { class: "lp-case-t" }, c.title ? hk("b", { dir: "auto", textContent: c.title }) : hk("b", { textContent: c.at ? `A run on ${day(c.at)}` : "A run" }), ` in ${shown(c.project)}. ${K.own(END, c.end) || ""}.`),
    c.title ? hk("span", { class: "lp-case-d", textContent: c.at ? day(c.at) : "" }) : null);
  const drawDoing = (id, els, d) => {
    const err = (K.own(L.role, id) || {}).err;
    const head = hk("header", {}, hk("h2", { id: "lp-doing-h", textContent: "How it is doing" }));
    if (!d) { els.doing.replaceChildren(head, err ? hk("p", { class: "or-note", role: "alert", textContent: `It couldn't be counted: ${err}` }) : hk("p", { class: "or-note", "aria-busy": "true", textContent: "Counting…" })); return; }
    const runs = d.doing || { runs: 0, cases: [], words: "It hasn't run yet." }, open = !!K.own(L.older, id);
    const cases = open ? runs.cases : runs.cases.slice(0, 10);
    const lessons = d.lessons || [];
    els.doing.replaceChildren(...[head,
      hk("p", { class: "lp-sum", textContent: runs.words }),
      cases.length ? hk("ul", { class: "lp-cases", "aria-label": "Each run, newest first" }, cases.map(caseRow)) : null,
      runs.cases.length > 10 && !open ? hk("button", { type: "button", class: "rv-link lp-older", "data-key": "lp-older", textContent: `Older (${runs.cases.length - 10})`, onclick: () => { L.older[id] = true; drawRole(id); } }) : null,
      hk("h3", { class: "set-sub", textContent: "What it learned" }),
      lessons.length ? hk("div", { class: "lp-lessons" }, lessons.map((l) => lessonRow(id, l, els))) :
        hk("p", { class: "or-note lp-none", textContent: "Nothing yet. When a dream sees the same trouble more than once it proposes a change here, as old and new words, and you decide." })].filter(Boolean));  // replaceChildren would write a null as text
  };
  const lessonRow = (id, l, els) => {
    const s = l.since || { runs: 0, came_back: 0, cases: [] }, back = s.came_back > 0, scoped = l.scope === "project";
    const where = scoped ? `in ${shown(l.project)} only` : "everywhere";
    const fromWords = `A dream proposed it in ${shown((l.from || {}).project)}. You said yes on ${l.from && l.from.at ? day(l.from.at) : "a day the hub didn't keep"}, ${where}${scoped ? "" : `. Version ${l.version}`}.`;
    const last = s.cases.slice(-20);
    const note = l.undone ? `You took it back on ${day(l.undone)}.` : !s.runs ? (scoped ? `No run in ${shown(l.project)} has used it yet.` : `No run has used version ${l.version} yet.`)
      : back ? "The change didn't stop it. The next dream looks at this again." : s.runs < 10 ? `${plural(s.runs, "run")} is few. It reads as cases, not as a rate.` : "";
    const err = K.own(els.err, `back:${l.id}`);
    // Taken back: only that, no "Did it help?" (nothing it did is counted any more).
    if (l.undone) return hk("div", { class: "lp-lesson undone", "data-key": `lp-lesson-${l.id}` },
      hk("p", { class: "lp-what", dir: "auto", textContent: l.what || "A change" }),
      hk("p", { class: "lp-took", tabIndex: -1, "data-key": `lp-took-${l.id}`, textContent: `You took it back on ${day(l.undone)}.` }));
    return hk("div", { class: "lp-lesson", "data-key": `lp-lesson-${l.id}` },
      hk("p", { class: "lp-what", dir: "auto", textContent: l.what || "A change" }),
      hk("p", { class: "lp-from", textContent: fromWords }),
      hk("h4", { class: "set-sub", textContent: "Did it help?" }),
      hk("div", { class: "lp-help" },
        hk("b", { class: back ? "trouble" : "", textContent: l.words || "Too early to say" }),
        last.length ? hk("span", { class: "lp-runs", role: "img", "aria-label": `${plural(s.runs, "run")} since, ${back ? `${s.came_back} came back` : "none came back"}` }, last.map((c) => square(c.came_back ? "back" : "accepted"))) : null,
        note || (!l.undone && s.runs) ? hk("p", { class: "lp-note" }, note, !l.undone && s.runs ? [note ? " " : "", hk("button", { type: "button", class: "rv-link", "data-key": `lp-back-${l.id}`, textContent: scoped ? `Go back to ${shown(l.project)}'s version before` : `Go back to version ${l.before}`, onclick: (e) => goBack(id, l, e.currentTarget) })] : null) : null,
        err ? hk("p", { class: "or-note bad", role: "alert", textContent: err }) : null));
  };
  const goBack = async (id, l, btn) => {
    const els = elsOf(id), done = busyButton(btn, "Going back…");
    // The focus goes to the line that says it was taken back (or, when the proposal opened again, to its Yes).
    const land = (tries = 20) => { const el = els.doing.querySelector(`[data-key="lp-took-${CSS.escape(l.id)}"]`); if (el) el.focus({ preventScroll: false }); else if (tries) setTimeout(() => land(tries - 1), 150); };
    try { const a = await api.post(`/api/learn/lessons/${encodeURIComponent(l.id)}/undo`, {}); delete els.err[`back:${l.id}`]; if (typeof say === "function") say(a.said); afterAnswer(id, "", a.reopened ? () => focusYes(id) : land); if (!a.reopened) land(); }
    catch (e) { done(); els.err[`back:${l.id}`] = e.message; L.role[id].at = 0; freshRole(id, true); }
  };

  // ── The Dreams page: a role item as one card that links to the role's page; and keeping a project out ──
  const dreamCards = (name) => {
    if (!on()) return null;
    freshList();
    const rows = allProposals().filter((p) => p.project === name);
    if (!rows.length) return null;
    return hk("section", { class: "lp-dreams", "aria-label": "Changes to roles" }, rows.map((p) => {
      const mine = K.own(L.said, keyOf(p)), said = p.said || (mine && (mine.kind === "yes" || mine.kind === "no") ? mine.kind : "");
      return hk("div", { class: "rv-sheet lp-card", "data-key": `lp-card-${p.id}` },
        hk("p", { class: "or-kicker" }, hk("b", { textContent: "Role proposal" }), ` · ${p.name}`),
        hk("p", { class: "lp-card-t", dir: "auto", textContent: p.title }),
        hk("p", { class: "lp-card-m" }, said ? `You said ${said} in the hub.` : "A change to a role is answered on the role's page. ",
          said ? null : hk("a", { class: "btn", href: `#/settings/roles/${encodeURIComponent(p.role)}`, "data-key": `lp-open-${p.id}`, textContent: `Open ${the(p)}` })));
    }));
  };
  const skipped = () => ((typeof settingsData !== "undefined" && settingsData && settingsData.values && settingsData.values.learning_skip) || []);
  const skipToggle = (name) => {
    if (!on() || typeof saveSettings !== "function") return null;
    const out = skipped().includes(name);
    const flip = async (e) => {
      const btn = e.currentTarget; btn.disabled = true;
      const next = out ? skipped().filter((x) => x !== name) : [...skipped(), name];
      try { await saveSettings({ learning_skip: next }); } catch (error) { if (typeof say === "function") say(error.message); }
      btn.disabled = false;
      freshList(true);
      redrawAround();
      // The page draws the switch again: the focus stays on it, both ways.
      requestAnimationFrame(() => { const again = document.querySelector('[data-key="learn-skip"]'); if (again && document.activeElement !== again) again.focus({ preventScroll: true }); });
    };
    // The whole line is the control (44 px on a phone); the switch inside it is only its picture.
    return hk("div", { class: "lp-skip" },
      hk("button", { type: "button", class: "lp-skip-btn", "data-key": "learn-skip", "aria-pressed": out ? "false" : "true", onclick: flip },
        hk("span", { class: `switch ${out ? "" : "on"}`, "aria-hidden": "true" }),
        hk("span", { textContent: out ? "Roles don't learn from this project" : "Roles learn from this project" })));
  };
  const skipSig = (name) => (on() ? [skipped().includes(name), allProposals().filter((p) => p.project === name).map((p) => [p.id, p.said])] : null);

  // refresh(id): what a poll does on a role's page (the browser suite presses a button through one).
  window.hubLearn = { on, waiting, waitingFor, needRows, needs, tagFor, sheet, doing, jumpLink, keys, dreamCards, skipToggle, skipSig, refresh: (id) => freshRole(id, true) };
})();
