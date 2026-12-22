"use strict";
// What Claude runs beside itself, seen three ways, on one timeline of your prompts (hub_agents.crew, /api/sessions/<id>/crew).
// The strip: one pill in a pane's head, from what every session's row already carries (s.agents). It opens the sheet.
// Crew: a view of the pane where every helper is a live tile. Map: the same session as who started whom.
// Every point on the timeline is a prompt you sent; a click goes back to it in the conversation (app.js does the going).
// Everything sits inside one function: app.js reaches it through window.hubCrew (the list is at the end).
(() => {
  UI.grid = '<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>';
  UI.flow = '<rect x="1.5" y="6" width="4" height="4" rx="1"/><rect x="10.5" y="2" width="4" height="4" rx="1"/><rect x="10.5" y="10" width="4" height="4" rx="1"/><path d="M5.5 8h2.5M8 4v8M8 4h2.5M8 12h2.5"/>';
  UI.loop = '<path d="M13 8a5 5 0 1 1-1.5-3.6"/><path d="M13 2.5v2.4h-2.4"/>';
  UI.goal = '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2.5"/>';

  const STATE = { running: "Working", done: "Finished", failed: "Failed", stopped: "Stopped" };
  const DOT = { running: "working", done: "finished", failed: "error", stopped: "ended" };  // a failure is an error (its X), not "needs you"
  const KIND = { agent: "Helper", workflow: "Workflow", command: "Command", monitor: "Monitor", timer: "Timer" };
  const PROMPT = { prompt: "You asked", command: "Command", answer: "You answered", interrupt: "You stopped Claude", shell: "Shell line", peer: "Another session wrote", auto: "Claude woke itself", compact: "Summarised" };
  const SIZES = [["xl", 1100], ["l", 720], ["m", 420], ["s", 0]];  // a crew layer's width, as its grid and map read it
  const now = () => Date.now() / 1000;
  // A helper's mark: the status ring when it is on (Settings › Features), else the hub's small state dot. A tile's words
  // name the state already, so the ring's own name stays out of the way of a screen reader there.
  const ringy = () => typeof ringOn === "function" && ringOn();
  const stateMark = (state, title, orb = false) => ringy() ? ringMark(state, { orb, label: title || false }) : dot(state, title);
  // A workflow's progress: the ring's arc, its agents done of all of them.
  const flowMark = (x) => {
    const agents = x.agents || [], done = agents.filter((a) => a.status === "done").length;
    if (!ringy()) return uiIcon("flow");
    return ringMark(x.status === "running" ? "working" : DOT[x.status] || "finished", { orb: false, progress: x.status === "running" && agents.length ? done / agents.length : null, label: agents.length ? `${done} of ${agents.length} agents finished` : STATE[x.status] });
  };
  // One rule for "working", in the strip, the sheet and Crew alike: a timer waiting for its hour is on repeat, not working
  const isWorking = (x) => x.status === "running" && x.kind !== "timer";
  const onRepeat = (x) => x.status === "running" && x.kind === "timer";
  // One line of a helper's words: its markdown marks (bold, code, headings) taken out, as a tile shows words, not markup
  const short = (text, n) => { const t = String(text || "").replace(/(\*\*|__|`+)/g, "").replace(/^#+\s*/gm, "").replace(/\s+/g, " ").trim(); return t.length > n ? `${t.slice(0, n - 1)}…` : t; };
  const firstLine = (text) => short(String(text || "").replace(/^[#>*\s-]+/gm, "").split("\n").find((l) => l.trim()) || "", 140);
  const span = (secs) => {
    const s = Math.max(0, Math.round(secs));
    if (s < 60) return `${s}s`;
    if (s < 3600) return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
    return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  };
  const until = (at) => { const s = Math.max(0, Math.round(at - now())); return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`; };
  const clock = (at) => at ? new Date(at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
  const helperNow = (x) => x.kind === "agent" ? (x.status === "running" ? x.now || x.said || "Starting" : firstLine(x.result) || x.said || STATE[x.status])
    : x.kind === "workflow" ? flowLine(x)
    : x.kind === "timer" ? (x.status === "running" && x.next ? `Next at ${clock(x.next)}` : x.runs ? short(x.runs, 120) : STATE[x.status])
    : x.summary ? short(x.summary, 140) : x.status === "running" ? "Working" : STATE[x.status];  // how long sits beside it, ticking
  const flowLine = (x) => {
    const agents = x.agents || [];
    const done = agents.filter((a) => a.status === "done").length, working = agents.filter((a) => a.status === "running").length;
    const phase = [...agents].reverse().find((a) => a.status === "running");
    if (x.status === "running") return agents.length ? `${phase && phase.phase ? `${phase.phase}: ` : ""}${working} working, ${done} finished` : "Starting";
    return x.summary ? short(x.summary, 140) : `${countOf(agents.length, "agent")} · ${STATE[x.status]}`;
  };

  // Refill a box that updates on a timer without losing the keys' place: the focused control is found again by its
  // data-id, data-n or data-key, so a keyboard or screen reader user stays where they were.
  const keyOf = (el) => el && el.dataset && (el.dataset.id ? `id:${el.dataset.id}` : el.dataset.n ? `n:${el.dataset.n}` : el.dataset.key ? `key:${el.dataset.key}` : "");
  const refill = (box, ...kids) => {
    const had = box.contains(document.activeElement) ? keyOf(document.activeElement) : "";
    fill(box, ...kids);
    if (!had) return;
    const [kind, value] = [had.slice(0, had.indexOf(":")), had.slice(had.indexOf(":") + 1)];
    const again = box.querySelector(`[data-${kind}="${CSS.escape(value)}"]:not([hidden])`);
    if (again) { if (kind === "n") again.tabIndex = 0; again.focus({ preventScroll: true }); }
  };

  // ── One feed per session: asked every 2.5 s while something on screen shows it, and kept for the next to open ──
  const feeds = new Map();
  const feed = (sid) => {
    let f = feeds.get(sid);
    if (!f) {
      f = { data: null, error: false, fns: new Set(), timer: 0, busy: false };
      f.load = () => {
        if (f.busy || document.hidden) return;
        f.busy = true;
        api(`/api/sessions/${encodeURIComponent(sid)}/crew`).then((data) => {
          // A helper that finished or failed since the last look is said once, politely (#say), never the countdowns
          if (f.data) {
            const was = new Map((f.data.helpers || []).map((x) => [x.id, x.status]));
            const ended = (data.helpers || []).filter((x) => was.get(x.id) === "running" && x.status !== "running");
            if (ended.length) say(ended.slice(0, 3).map((x) => `${x.title}: ${STATE[x.status].toLowerCase()}`).join(". "));
          }
          f.changed = JSON.stringify(data) !== f.raw; f.raw = JSON.stringify(data);
          f.data = data; f.error = false;
        }).catch(() => { f.error = true; })
          .finally(() => { f.busy = false; f.fns.forEach((fn) => fn(f.data, f.error)); });
      };
      feeds.set(sid, f);
    }
    return f;
  };
  const watch = (sid, fn) => {
    const f = feed(sid);
    f.fns.add(fn);
    if (f.data) fn(f.data, false);
    f.load();
    if (!f.timer) f.timer = setInterval(() => f.fns.size ? f.load() : (clearInterval(f.timer), f.timer = 0), 2500);
    return () => f.fns.delete(fn);
  };

  // Countdowns (a loop's next wake-up, how long a helper has worked) tick once a second, without redrawing anything.
  const tick = () => {
    document.querySelectorAll("[data-crew-until]").forEach((el) => { el.textContent = until(Number(el.dataset.crewUntil)); });
    document.querySelectorAll("[data-crew-since]").forEach((el) => { el.textContent = span(now() - Number(el.dataset.crewSince)); });
    document.querySelectorAll("[data-crew-ring]").forEach((el) => {
      const [from, to] = el.dataset.crewRing.split(":").map(Number), share = to > from ? Math.min(1, Math.max(0, (to - now()) / (to - from))) : 0;
      el.style.setProperty(el.classList.contains("ring") ? "--p" : "--left", share.toFixed(3));
    });
  };
  setInterval(() => { if (!document.hidden) tick(); }, 1000);
  const ring = (from, to, label) => {
    const left = to > from ? Math.min(1, Math.max(0, (to - now()) / (to - from))) : 0;
    if (ringy()) { const el = ringMark("loop", { orb: false, progress: left, label }); el.dataset.crewRing = `${from}:${to}`; return el; }  // the status ring's drawing, its arc the time left
    return h("span", { class: "crew-ring", role: "img", "aria-label": label, "data-crew-ring": `${from}:${to}`, style: `--left:${left.toFixed(3)}` });
  };

  // ── The strip: one pill in a pane's head. Hidden while Claude works alone, so a quiet session stays quiet ──
  const summary = (s) => {
    const a = s.agents || {};
    const busy = a.busy || {};
    const helpers = (a.running || 0) + Object.entries(busy).reduce((n, [kind, v]) => n + (kind === "timer" ? 0 : v), 0);  // a timer waits for its hour: on repeat, not working
    const failed = (a.list || []).filter((x) => x.state === "failed").length + (a.failed || 0);
    const loop = a.loop && a.loop.next ? a.loop : null;
    const goal = a.goal || null;
    const flow = a.flow && a.flow.state === "running" ? a.flow : null;
    return { helpers, total: a.total || 0, failed, loop, goal, flow, list: a.list || [], any: helpers || loop || goal || flow || failed };
  };
  const strip = (s, { open } = {}) => {
    // An orchestrator's team: the roles that work and those that wait for you, from its row (s.orch.roles), not every
    // helper Claude runs. Quiet when no role works or waits, as a quiet session is.
    const roles = window.hubOrch && window.hubOrch.has(s) && Array.isArray(s.orch.roles) && s.orch.roles.length ? s.orch.roles : null;
    if (roles) {
      const working = roles.filter((r) => r.state === "working").length, waits = roles.filter((r) => r.state === "waits").length;
      if (!working && !waits) return null;
      const said = [working ? `${working} working` : "", waits ? `${waits} ${waits === 1 ? "waits" : "wait"} for you` : ""].filter(Boolean);
      return h("button", { type: "button", class: `crew-strip or-strip ${waits ? "trouble" : ""}`, "aria-haspopup": "dialog", "aria-label": `The team: ${said.join(", ")}`, title: "The orchestrator's team",
        onclick: (e) => open && open(e.currentTarget) },
        working ? h("span", { class: "crew-count" }, uiIcon("crew"), h("b", { textContent: working }), h("span", { class: "crew-word", textContent: " working" })) : null,
        waits ? h("span", { class: "crew-chip fail" }, dot("needs"), h("b", { textContent: waits }), h("span", { class: "crew-word", textContent: waits === 1 ? " waits" : " wait" })) : null);
    }
    const m = summary(s);
    if (!m.any || s.kind !== "claude") return null;
    const words = [m.helpers ? `${countOf(m.helpers, "helper")} working` : "", m.failed ? `${m.failed} failed` : "", m.flow ? `workflow ${m.flow.title}` : "", m.loop ? "a loop waiting to wake" : "", m.goal ? `goal checked ${countOf(m.goal.checks, "time")}` : ""].filter(Boolean);
    // A helper's failure is the lead's business: the strip counts it with its mark, but never turns rose (rose is "you
    // must act", and only the session itself says that). The sheet's pills say which one.
    const pill = h("button", { type: "button", class: "crew-strip", "aria-haspopup": "dialog", "aria-label": `What Claude runs beside itself: ${words.join(", ")}`, title: "What Claude runs beside itself",
      onclick: (e) => open && open(e.currentTarget) },
      m.helpers ? h("span", { class: "crew-count" }, uiIcon("crew"), h("b", { textContent: m.helpers }), h("span", { class: "crew-word", textContent: " working" })) : null,
      m.failed ? h("span", { class: "crew-chip fail" }, uiIcon("close"), h("b", { textContent: m.failed }), h("span", { class: "crew-word", textContent: " failed" })) : null,
      m.loop ? h("span", { class: "crew-chip loop" }, ring(m.loop.from || m.loop.next - 600, m.loop.next, "Loop"), h("span", { "data-crew-until": m.loop.next, textContent: until(m.loop.next) })) : null,
      m.goal ? h("span", { class: "crew-chip goal" }, uiIcon("goal"), h("b", { textContent: m.goal.checks || "" }), h("span", { class: "crew-word", textContent: m.goal.checks === 1 ? " check" : m.goal.checks ? " checks" : "goal" })) : null);
    return pill;
  };

  // ── The sheet: who is working, what repeats, the goal, your latest prompts, and the two views ──
  let openSheet = null;
  // Closing gives the keys back to the strip: the same pill, or the one its head drew since (a head redraws as states change)
  const closeSheet = (focus = true) => {
    if (!openSheet) return;
    const { el, anchor, home, stop } = openSheet; openSheet = null; stop(); el.remove();
    if (!focus) return;
    const to = anchor && anchor.isConnected ? anchor : home && home.isConnected && home.querySelector(".crew-strip");
    if (to) to.focus();
  };
  const sheet = (anchor, sid, { onJump, onView } = {}) => {
    if (openSheet && openSheet.sid === sid) { closeSheet(); return; }
    closeSheet(false);
    const body = h("div", { class: "crew-sheet-body" }, h("div", { class: "empty-line", role: "status", textContent: "Loading…" }));
    const head = h("div", { class: "crew-sheet-head" }, h("h2", { id: `crew-sheet-${sid}`, textContent: "Beside Claude" }), h("button", { type: "button", class: "icon", "data-key": "close", "aria-label": "Close", title: "Close (esc)", onclick: () => closeSheet() }, uiIcon("close")));
    const el = h("div", { class: "crew-sheet", role: "dialog", "aria-labelledby": `crew-sheet-${sid}`, tabindex: "-1" }, head, body);
    let sig = "";
    document.body.append(el);
    const place = () => {
      if (phone.matches) { el.classList.add("bottom"); return; }
      const r = anchor.getBoundingClientRect(), w = Math.min(420, innerWidth - 16);
      el.style.width = `${w}px`;
      el.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.right - w))}px`;
      el.style.top = `${Math.min(r.bottom + 6, innerHeight - 160)}px`;
      el.style.maxHeight = `${innerHeight - Math.min(r.bottom + 6, innerHeight - 160) - 12}px`;
    };
    place();
    const draw = (data, error) => {
      if (!el.isConnected) return;
      if (!data) { if (error) fill(body, retryLine("Couldn't load what Claude runs.", () => feed(sid).load())); return; }
      const key = JSON.stringify([ringy(), data.helpers, data.prompts && data.prompts.slice(-5), data.loop && [data.loop.next, data.loop.count], data.goal]);
      if (key === sig) return;  // the same as last time: leave it, and the focus in it, alone
      sig = key;
      const helpers = data.helpers || [];
      const working = helpers.filter(isWorking);
      const timers = helpers.filter(onRepeat);
      // One pill per helper at work, and per one that failed in the last hour, failed first: the only rose in the sheet.
      // On a phone they stay rows, which carry what each is doing. A pill opens its helper's detail in Crew.
      const failed = helpers.filter((x) => x.status === "failed" && (x.end || x.at) > now() - 3600).reverse();
      const pilled = [...failed, ...working];
      const done = helpers.filter((x) => x.status !== "running" && !pilled.includes(x)).slice(-8).reverse();
      const prompts = (data.prompts || []).filter((p) => p.kind !== "compact").slice(-5).reverse();
      const row = (x) => h("button", { type: "button", class: `crew-line s-${x.status}`, "data-id": x.id, title: `${x.title}: ${helperNow(x)}`, onclick: () => { closeSheet(false); onView && onView("crew", x.id); } },
        onRepeat(x) ? uiIcon("loop") : stateMark(DOT[x.status]), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: x.title }), h("small", { dir: "auto", textContent: `${KIND[x.kind] || x.kind} · ${helperNow(x)}` })),
        isWorking(x) ? h("span", { class: "crew-time", "data-crew-since": x.at, textContent: span(now() - x.at) }) : null);
      const pill = (x) => h("button", { type: "button", class: `crew-pill s-${x.status}`, "data-id": x.id, title: `${x.title || KIND[x.kind]}: ${STATE[x.status]}. ${helperNow(x)}`,
        "aria-label": `${KIND[x.kind] || x.kind} ${x.title}: ${STATE[x.status]}. ${helperNow(x)}. Open in Crew`, onclick: () => { closeSheet(false); onView && onView("crew", x.id); } },
        stateMark(DOT[x.status]), h("span", { class: "crew-pill-name", dir: "auto", textContent: x.title || KIND[x.kind] }),
        isWorking(x) ? h("span", { class: "crew-time", "data-crew-since": x.at, textContent: span(now() - x.at) }) : h("span", { class: "crew-pill-state", textContent: STATE[x.status] }));
      refill(body,
        pilled.length ? h("section", { class: "crew-pills-sec" }, h("h3", { class: working.length ? "go" : "", textContent: [working.length ? `Working now · ${working.length}` : "Helpers", failed.length ? `${failed.length} failed` : ""].filter(Boolean).join(" · ") }),  // as many as there are pills
          phone.matches ? pilled.map(row) : h("div", { class: "crew-pills", role: "group", "aria-label": "Helpers" }, pilled.map(pill))) : null,
        data.loop || data.goal || timers.length ? h("section", {}, h("h3", { textContent: "On repeat" }),
          data.loop ? h("div", { class: "crew-line static" }, uiIcon("loop"), h("span", { class: "crew-line-main" }, h("b", { textContent: data.loop.prompt ? `Loop: ${short(data.loop.prompt, 60)}` : "Loop" }),
            h("small", { textContent: data.loop.next ? "Next wake-up in " : `${countOf(data.loop.count, "wake-up")}, none waiting` }, data.loop.next ? h("span", { "data-crew-until": data.loop.next, textContent: until(data.loop.next) }) : null))) : null,
          timers.map(row),
          data.goal ? h("div", { class: "crew-line static" }, uiIcon("goal"), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: `Goal: ${short(data.goal.text, 80)}` }),
            h("small", { dir: "auto", textContent: data.goal.checks ? `Checked ${countOf(data.goal.checks, "time")}. Last: ${short(data.goal.last, 120)}` : "Not checked yet" }))) : null) : null,
        prompts.length ? h("section", {}, h("h3", { textContent: "Your latest prompts" }), prompts.map((p) => h("button", { type: "button", class: "crew-line prompt", "data-n": p.n, title: short(p.text || PROMPT[p.kind], 300), onclick: () => { closeSheet(false); onJump && onJump(p); } },
          h("span", { class: `crew-pt k-${p.kind}`, "aria-hidden": "true" }), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 90) }),
            h("small", { textContent: [PROMPT[p.kind], clock(p.at), p.helpers ? countOf(p.helpers, "helper") : ""].filter(Boolean).join(" · ") }))))) : null,
        done.length ? h("section", {}, h("h3", { textContent: "Finished" }), done.map(row)) : null,
        !working.length && !done.length && !timers.length && !data.loop && !data.goal ? h("div", { class: "empty-line", textContent: "Claude is working alone." }) : null,
        onView ? h("div", { class: "crew-sheet-acts" },
          h("button", { type: "button", class: "btn", "data-key": "crew", onclick: () => { closeSheet(false); onView("crew"); } }, uiIcon("grid"), h("span", { textContent: "Crew" })),
          h("button", { type: "button", class: "btn", "data-key": "map", onclick: () => { closeSheet(false); onView("map"); } }, uiIcon("flow"), h("span", { textContent: "Map" }))) : null);
      place();
    };
    const stop = watch(sid, draw);
    openSheet = { el, anchor, home: anchor.closest(".pane-top, .pane, #top"), sid, stop };
    const away = (e) => { if (!openSheet || openSheet.el !== el) { document.removeEventListener("pointerdown", away, true); return; } if (!el.contains(e.target) && !anchor.contains(e.target)) closeSheet(false); };
    setTimeout(() => document.addEventListener("pointerdown", away, true), 0);
    el.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeSheet(); } });
    // Tab out of it and it closes, as a menu does (a redraw blurs with no next target: that one is ignored)
    el.addEventListener("focusout", (e) => { if (e.relatedTarget && !el.contains(e.relatedTarget) && !anchor.contains(e.relatedTarget)) closeSheet(false); });
    requestAnimationFrame(() => el.focus({ preventScroll: true }));
  };

  // ── The timeline of your prompts: one point each; a click goes back to it ──
  // One card for the whole line, outside the scrolling track (a scroller clips anything that hangs below it), placed
  // under the point that has the pointer or the focus. `was` is the old track's place, kept when the line is redrawn.
  const timeline = (data, { onJump, size, was }) => {
    const prompts = data.prompts || [];
    if (!prompts.length) return h("div", { class: "crew-rail empty" }, h("span", { textContent: "Your prompts show here as you send them." }));
    const shown = size === "s" ? prompts.slice(-40) : prompts.slice(-160);
    const tip = h("div", { class: "crew-tip", "aria-hidden": "true", hidden: true });
    const rail = h("div", { class: "crew-rail" });
    const showTip = (b, p) => {
      fill(tip, h("small", { textContent: [`#${p.n}`, PROMPT[p.kind], clock(p.at)].filter(Boolean).join(" · ") }), h("span", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 220) }),
        p.steps || p.helpers ? h("small", { textContent: [p.steps ? countOf(p.steps, "step") : "", p.helpers ? `started ${countOf(p.helpers, "helper")}` : ""].filter(Boolean).join(" · ") }) : null,
        made(p) ? h("small", { class: "crew-tip-made" }, `${countOf(p.changed.files, "file")} · `, someCounts(p.changed)) : null,
        b.classList.contains("tipping") ? h("small", { class: "crew-tip-go", textContent: "Tap again to go back to it" }) : null);
      tip.hidden = false;
      const r = b.getBoundingClientRect(), box = rail.getBoundingClientRect(), w = tip.offsetWidth;
      tip.style.left = `${Math.max(4, Math.min(box.width - w - 4, r.left - box.left + r.width / 2 - w / 2))}px`;
    };
    const hideTip = () => { tip.hidden = true; };
    // What the prompt changed (feature_prompt_changes): one quiet line in its card, said in its name too; the prompt's own
    // place in the chat opens the diff
    const made = (p) => p.changed && p.changed.files && feature("prompt_changes");
    const points = shown.map((p) => h("button", { type: "button", class: `crew-point k-${p.kind} ${p.helpers ? "has" : ""}`, tabindex: "-1", "data-n": p.n,
      "aria-label": `${PROMPT[p.kind] || "Prompt"} ${p.n}: ${short(p.text, 120)}${p.helpers ? `. Started ${countOf(p.helpers, "helper")}` : ""}${made(p) ? `. Changed ${countOf(p.changed.files, "file")}` : ""}. Go back to it`,
      onpointerenter: (e) => { if (e.pointerType !== "touch") showTip(e.currentTarget, p); }, onpointerleave: (e) => { if (e.pointerType !== "touch") hideTip(); },
      onfocus: (e) => showTip(e.currentTarget, p), onblur: hideTip,
      // On touch there is no hover: the first tap shows the prompt's card, a second tap on it goes back to it
      onpointerdown: (e) => { if (e.pointerType === "touch") e.currentTarget.dataset.touch = "1"; },
      onclick: (e) => {
        const b = e.currentTarget;
        if (b.dataset.touch && !b.classList.contains("tipping")) { delete b.dataset.touch; points.forEach((t) => t.classList.remove("tipping")); b.classList.add("tipping"); showTip(b, p); return; }
        delete b.dataset.touch; hideTip(); onJump && onJump(p);
      } },
      h("span", { class: "crew-pt", "aria-hidden": "true" }), p.helpers ? h("span", { class: "crew-pt-n", "aria-hidden": "true", textContent: `+${p.helpers}` }) : null));
    const roving = (was && was.n && points.find((b) => b.dataset.n === String(was.n))) || points[points.length - 1];
    if (roving) roving.tabIndex = 0;
    // Arrow keys move along the points, Home and End jump to the ends: one stop in the tab order for the whole line.
    const keys = (e) => {
      const at = points.indexOf(document.activeElement);
      if (at < 0) return;
      const to = e.key === "ArrowLeft" ? at - 1 : e.key === "ArrowRight" ? at + 1 : e.key === "Home" ? 0 : e.key === "End" ? points.length - 1 : null;
      if (to === null) return;
      e.preventDefault();
      const next = points[Math.max(0, Math.min(points.length - 1, to))];
      points.forEach((b) => { b.tabIndex = -1; });
      next.tabIndex = 0; next.focus(); next.scrollIntoView({ block: "nearest", inline: "nearest" });
    };
    const line = h("div", { class: "crew-points", role: "toolbar", "aria-label": `Your prompts: ${prompts.length}. Pick one to go back to it`, onkeydown: keys }, points);
    const track = h("div", { class: "crew-rail-track", onscroll: hideTip }, line);
    rail.append(h("span", { class: "crew-rail-label", textContent: prompts.length > shown.length ? `Timeline · last ${shown.length} of ${prompts.length}` : `Timeline · ${prompts.length}` }), track, tip);
    // The first time, and while it was at its end, it shows the newest prompts; scrolled back, it stays where it was
    requestAnimationFrame(() => { track.scrollLeft = was && !was.end ? was.left : track.scrollWidth; });
    return rail;
  };
  const railPlace = (top) => {
    const track = top.querySelector(".crew-rail-track"), roving = top.querySelector('.crew-point[tabindex="0"]');
    return track ? { left: track.scrollLeft, end: track.scrollLeft + track.clientWidth >= track.scrollWidth - 4, n: roving && roving.dataset.n } : null;
  };

  // ── Tiles: Claude itself, the loop, the goal, each helper ──
  const promptChip = (n, onJump, data) => {
    const p = n && (data.prompts || []).find((x) => x.n === n);
    return p ? h("button", { type: "button", class: "crew-from", "aria-label": `Go back to prompt ${n}, which started it`, title: `Started by prompt ${n}: ${short(p.text, 120)}`, onclick: (e) => { e.stopPropagation(); onJump(p); } }, `#${n}`) : null;
  };
  const leadTile = (data, s) => {
    const lead = data.lead || {};
    const working = s && s.state === "working";
    return h("article", { class: `crew-tile lead ${working ? "s-running" : ""}`, "aria-label": "Claude" },
      h("header", {}, stateMark(working ? "working" : s && s.state === "needs" ? "needs" : "finished", undefined, true), h("b", { textContent: "Claude" }),
        h("span", { class: "crew-meta" }, [lead.ran || modelName(lead.model) || lead.model, lead.at ? span(now() - lead.at) : ""].filter(Boolean).join(" · "))),
      h("p", { class: "crew-big", dir: "auto", textContent: working ? lead.now || "Thinking" : lead.said ? short(lead.said, 160) : "Waiting for you" }),
      traceBar(lead.trace),
      h("footer", {}, h("span", { textContent: `${lead.tools || 0} tool calls` }), h("span", { textContent: countOf((data.helpers || []).length, "helper") })));
  };
  const loopTile = (loop) => h("article", { class: "crew-tile loop", "aria-label": "Loop" },
    h("header", {}, uiIcon("loop"), h("b", { textContent: "Loop" }), h("span", { class: "crew-meta", textContent: countOf(loop.count, "wake-up") })),
    loop.next ? h("div", { class: "crew-dial" }, ring((loop.wakes && loop.wakes.length ? loop.wakes[loop.wakes.length - 1].at : 0) || loop.next - 600, loop.next, "Time to the next wake-up"), h("span", {}, h("b", { class: "mono", "data-crew-until": loop.next, textContent: until(loop.next) }), h("small", { textContent: "to the next wake-up" })))
      : h("p", { class: "crew-now", textContent: "No wake-up waiting" }),
    loop.reason ? h("p", { class: "crew-quote", dir: "auto", textContent: `“${short(loop.reason, 140)}”` }) : null,
    h("div", { class: "crew-ticks", "aria-hidden": "true" }, (loop.wakes || []).slice(-16).map(() => h("i"))));
  const goalTile = (goal) => h("article", { class: "crew-tile goal", "aria-label": "Goal" },
    h("header", {}, uiIcon("goal"), h("b", { textContent: "Goal" }), h("span", { class: "crew-meta", textContent: goal.checks ? countOf(goal.checks, "check") : "Not checked yet" })),
    h("p", { class: "crew-now strong", dir: "auto", textContent: short(goal.text, 160) }),
    h("div", { class: "crew-checks", "aria-hidden": "true" }, Array.from({ length: Math.min(goal.checks, 12) }, () => h("i"))),
    goal.last ? h("p", { class: "crew-quote", dir: "auto", textContent: `Last check: ${short(goal.last, 160)}` }) : null);
  // A tile is an article; its title is the one button, stretched over the tile (.crew-open::after), so a click anywhere
  // opens the detail and the prompt chip stays a control of its own beside it.
  const opener = (id, label, words, ctx) => h("button", { type: "button", class: "crew-open", "data-id": id, "aria-expanded": ctx.picked === id ? "true" : "false", "aria-controls": `crew-detail-${ctx.sid}`, "aria-label": label, onclick: () => ctx.pick(id) },
    h("b", { dir: "auto", textContent: words }));
  // A waiting timer is on repeat: the loop's icon and words, not a working tile
  const stateOf = (x) => onRepeat(x) ? "On repeat" : STATE[x.status];
  const tile = (x, ctx) => h("article", { class: `crew-tile s-${onRepeat(x) ? "repeat" : x.status} ${ctx.picked === x.id ? "picked" : ""}` },
    h("header", {}, onRepeat(x) ? uiIcon("loop") : stateMark(DOT[x.status]), opener(x.id, `${KIND[x.kind] || x.kind} ${x.title}: ${stateOf(x)}. ${helperNow(x)}. Show more`, x.title || KIND[x.kind], ctx), h("span", { class: "crew-kind", textContent: x.type && x.kind === "agent" && x.type !== "general-purpose" ? x.type : KIND[x.kind] })),
    h("p", { class: "crew-now", dir: "auto", textContent: helperNow(x) }),
    x.trace && x.trace.length ? traceBar(x.trace) : x.kind === "command" || x.kind === "monitor" ? h("span", { class: `crew-bar ${x.status}`, "aria-hidden": "true" }) : null,
    h("footer", {}, promptChip(x.prompt, ctx.onJump, ctx.data),
      isWorking(x) ? h("span", { "data-crew-since": x.at, textContent: span(now() - x.at) }) : x.end && x.at ? h("span", { textContent: span(x.end - x.at) }) : null,
      x.tools ? h("span", { textContent: `${x.tools} tools` }) : null, x.ran || x.model ? h("span", { textContent: x.ran || modelName(x.model) || x.model }) : null));
  const flowGroup = (x, ctx) => {
    const agents = x.agents || [];
    const phases = x.phases && x.phases.length ? x.phases : [...new Set(agents.map((a) => a.phase || "Agents"))];
    const byPhase = phases.map((name) => ({ name, list: agents.filter((a) => (a.phase || "Agents") === name) }));
    const loose = agents.filter((a) => a.phase && !phases.includes(a.phase));
    if (loose.length) byPhase.push({ name: "Other", list: loose });
    const agentTile = (a) => h("article", { class: `crew-tile small s-${a.status} ${ctx.picked === `${x.id}:${a.id}` ? "picked" : ""}` },
      h("header", {}, stateMark(DOT[a.status]), opener(`${x.id}:${a.id}`, `${a.label}, in ${a.phase || x.title}: ${STATE[a.status]}. Show more`, a.label || "Agent", ctx)),
      h("p", { class: "crew-now", dir: "auto", textContent: a.status === "running" ? a.now || "Starting" : firstLine(a.result) || STATE[a.status] }),
      a.trace && a.trace.length ? traceBar(a.trace) : null);
    return h("section", { class: `crew-flow s-${x.status}`, "aria-label": `Workflow ${x.title}` },
      h("header", {}, flowMark(x), h("b", { dir: "auto", textContent: x.title }), h("span", { class: "crew-meta", textContent: flowLine(x) }),
        promptChip(x.prompt, ctx.onJump, ctx.data), x.status === "running" ? h("span", { class: "crew-meta mono", "data-crew-since": x.at, textContent: span(now() - x.at) }) : null),
      byPhase.length ? h("ol", { class: "crew-phase-bar", "aria-label": "Phases" }, byPhase.map((p) => {
        const done = p.list.filter((a) => a.status === "done").length, run = p.list.some((a) => a.status === "running");
        return h("li", { class: run ? "run" : p.list.length && done === p.list.length ? "done" : "wait" }, h("span", { dir: "auto", textContent: p.name }), h("small", { textContent: p.list.length ? `${done}/${p.list.length}` : "waiting" }));
      })) : null,
      agents.length ? h("div", { class: "crew-phases-grid" }, byPhase.filter((p) => p.list.length).map((p) => h("div", { class: "crew-phase" }, h("h4", { dir: "auto", textContent: p.name }), h("div", { class: "crew-grid tight" }, p.list.map(agentTile)))))
        : h("p", { class: "crew-now", textContent: x.summary || "Its agents show here as they start." }));
  };

  // What a picked tile says in full, as the phone's story sheet does (spec 2026-12-22 §1.3–1.4): a facts line (its time,
  // how long, its tool calls, the model it ran on), then what it was asked, what it did, the files it changed, what it
  // reported and, while it works, what it does now. A section with nothing to say is left out, never "None".
  const TALLY = [["read", "read"], ["edit", "edit"], ["run", "command"], ["search", "search", "searches"], ["other", "other step"]];
  const tallyLine = (counts) => TALLY.filter(([k]) => counts && counts[k]).map(([k, one, many]) => countOf(counts[k], one, many)).join(" · ");
  const lastParts = (path) => String(path || "").split("/").filter(Boolean).slice(-2).join("/");
  const minutes = (secs) => secs < 60 ? `${Math.max(1, Math.round(secs))}s` : secs < 3600 ? `${Math.round(secs / 60)} min` : `${Math.floor(secs / 3600)} h ${String(Math.round((secs % 3600) / 60)).padStart(2, "0")} min`;
  const factsLine = (y, working) => {
    const ran = y.ran ? `Ran on ${y.ran}` : "";
    if (working && y.at) return h("p", { class: "crew-facts" }, `Since ${clock(y.at)} · `, h("span", { "data-crew-since": y.at, textContent: span(now() - y.at) }), [y.tools ? countOf(y.tools, "tool call") : "", ran].filter(Boolean).map((t) => ` · ${t}`).join(""));
    const when = y.at && y.end > y.at ? `${clock(y.at)} – ${clock(y.end)} · ${minutes(y.end - y.at)}` : y.at ? clock(y.at) : "";
    const words = [when, y.tools ? countOf(y.tools, "tool call") : "", ran].filter(Boolean).join(" · ");
    return words ? h("p", { class: "crew-facts", textContent: words }) : null;
  };
  const block = (title, ...body) => h("section", { class: "crew-block" }, h("h4", { textContent: title }), ...body);
  const detail = (id, data, ctx) => {
    if (!id) return null;
    const [top, inner] = id.split(":");
    const x = (data.helpers || []).find((y) => y.id === top || y.id === id);
    if (!x) return null;
    const a = inner && x.agents ? x.agents.find((y) => y.id === inner) : null;
    const y = a || x;
    const title = a ? a.label : x.title;
    const status = y.status;
    const working = status === "running" && (a || x.kind !== "timer");
    const failed = status === "failed";
    const report = a ? a.result : x.kind === "agent" ? x.result : x.kind === "workflow" ? x.summary : "";
    const kindWord = a ? `Agent of ${x.title}${a.phase ? `, ${a.phase}` : ""}` : x.kind === "agent" && x.type && !["general-purpose", "agent"].includes(x.type) ? x.type : KIND[x.kind] || x.kind;
    const files = !a && Array.isArray(x.files) ? x.files : [];
    const agents = !a && x.kind === "workflow" ? x.agents || [] : [];
    return h("aside", { class: "crew-detail", id: `crew-detail-${ctx.sid}`, "aria-labelledby": `crew-detail-${ctx.sid}-h` },
      h("header", {}, !a && onRepeat(x) ? uiIcon("loop") : stateMark(DOT[status]), h("h2", { id: `crew-detail-${ctx.sid}-h`, dir: "auto", textContent: title }), h("button", { type: "button", class: "icon", "data-key": "detail-close", "aria-label": "Close", title: "Close (esc)", onclick: () => ctx.pick(null) }, uiIcon("close"))),
      h("p", { class: "crew-meta" }, h("span", { class: `crew-pill s-${onRepeat(y) ? "repeat" : status}`, textContent: !a && onRepeat(x) ? "On repeat" : STATE[status] }), h("span", { textContent: kindWord })),
      factsLine(y, working),
      !a && x.asked ? block("Asked to", h("p", { dir: "auto", class: "crew-asked", textContent: x.asked })) : null,
      !a && x.command ? block(x.kind === "monitor" ? "Watches" : "Ran", h("pre", { class: "crew-command", textContent: x.command })) : null,
      tallyLine(y.counts) || (y.trace && y.trace.length) ? block("What it did", tallyLine(y.counts) ? h("p", { textContent: tallyLine(y.counts) }) : null, y.trace && y.trace.length ? traceBar(y.trace) : null) : null,
      files.length ? block("Files it changed", h("ul", { class: "crew-files" }, files.map((f) => h("li", { title: f.path },
        h("span", { class: "mono", dir: "ltr", textContent: lastParts(f.path) }), h("span", { class: "crew-plus", textContent: `+${f.added || 0}` }), h("span", { class: "crew-minus", textContent: `−${f.removed || 0}` }))),
        x.files_more ? h("li", { class: "crew-more-files", textContent: `and ${x.files_more} more` }) : null)) : null,
      agents.length ? block("Agents", h("ul", { class: "crew-agents" }, agents.map((g) => h("li", {}, stateMark(DOT[g.status]), h("button", { type: "button", class: "linkish", "data-id": `${x.id}:${g.id}`, onclick: () => ctx.pick(`${x.id}:${g.id}`), textContent: g.label || "Agent" }), h("span", { class: "crew-meta", textContent: [g.phase, STATE[g.status], g.ran].filter(Boolean).join(" · ") }))))) : null,
      working && (y.now || y.said) ? block("Now", h("p", { class: y.now ? "mono" : "", dir: "auto", textContent: y.now || y.said })) : null,
      report ? block(working ? "Last said" : "What it reported", markdown(String(report).slice(0, 4000), { sid: ctx.sid })) : null,
      !a && !report && x.summary ? block(failed ? "Stopped with an error" : "Result", h("p", { dir: "auto", class: failed ? "crew-failed" : "", textContent: x.summary })) : null,
      !a && x.kind === "timer" && x.runs ? block("Runs", h("p", { dir: "auto", textContent: x.runs })) : null,
      !a && x.kind === "timer" && x.next && status === "running" ? block("Runs at", h("p", { textContent: clock(x.next) })) : null,
      !a && x.prompt ? h("p", { class: "crew-started" }, h("span", { class: "crew-meta", textContent: "Started by" }), promptChip(x.prompt, ctx.onJump, data)) : null);
  };

  const crewBody = (data, ctx) => {
    const helpers = data.helpers || [];
    const flows = helpers.filter((x) => x.kind === "workflow");
    const shownFlows = [...flows.filter((x) => x.status === "running"), ...flows.filter((x) => x.status !== "running").slice(-1)];
    const running = shownFlows.filter((x) => x.status === "running"), lastFlow = shownFlows.filter((x) => x.status !== "running");
    const working = helpers.filter((x) => x.kind !== "workflow" && isWorking(x));
    const timers = helpers.filter(onRepeat);
    const finished = helpers.filter((x) => x.kind !== "workflow" && x.status !== "running").reverse();
    const folded = ctx.size === "s" ? 3 : 8;
    const count = running.length + working.length;  // the strip's and the sheet's number: a workflow counts once
    const top = h("div", { class: "crew-grid top" }, leadTile(data, ctx.session()), data.loop ? loopTile(data.loop) : null, data.goal ? goalTile(data.goal) : null, timers.map((x) => tile(x, ctx)));
    return h("div", { class: "crew-board" }, top,
      count ? h("section", { class: "crew-sec" }, h("h3", { class: "go", textContent: `Working now · ${count}` }), running.map((x) => flowGroup(x, ctx)),
        working.length ? h("div", { class: "crew-grid" }, working.map((x) => tile(x, ctx))) : null) : null,
      lastFlow.map((x) => flowGroup(x, ctx)),
      finished.length ? h("section", { class: "crew-sec" }, h("h3", { textContent: `Finished · ${finished.length}` }),
        h("div", { class: "crew-grid" }, (ctx.allDone ? finished : finished.slice(0, folded)).map((x) => tile(x, ctx))),
        finished.length > folded ? h("button", { type: "button", class: "linkish crew-more", onclick: () => ctx.toggleDone(), textContent: ctx.allDone ? "Show fewer" : `Show all ${finished.length}` }) : null) : null,
      !helpers.length && !data.loop && !data.goal ? h("div", { class: "empty-line crew-alone", textContent: "Claude is working alone. Helpers, workflows, loops and background commands show here when it starts them." }) : null);
  };

  // ── The map: your prompts down the left, what each set going to its right, a workflow's phases left to right ──
  const mapBody = (data, ctx) => {
    const helpers = data.helpers || [];
    const prompts = data.prompts || [];
    const byPrompt = new Map();
    helpers.forEach((x) => { const list = byPrompt.get(x.prompt) || []; list.push(x); byPrompt.set(x.prompt, list); });
    const rows = prompts.filter((p) => byPrompt.has(p.n)).slice(ctx.size === "s" ? -8 : -24);
    const orphans = byPrompt.get(0) || [];
    const node = (x) => h("button", { type: "button", class: `map-node s-${onRepeat(x) ? "repeat" : x.status} k-${x.kind} ${ctx.picked === x.id ? "picked" : ""}`, "data-id": x.id, onclick: () => ctx.pick(x.id),
      "aria-label": `${KIND[x.kind]} ${x.title}: ${stateOf(x)}. Show more` },
      h("span", { class: "map-node-top" }, onRepeat(x) ? uiIcon("loop") : stateMark(DOT[x.status]), h("b", { dir: "auto", textContent: x.title || KIND[x.kind] })), h("small", { dir: "auto", textContent: helperNow(x) }));
    const flowNode = (x) => {
      const agents = x.agents || [];
      const phases = x.phases && x.phases.length ? x.phases : [...new Set(agents.map((a) => a.phase || "Agents"))];
      return h("div", { class: `map-flow s-${x.status}` },
        h("button", { type: "button", class: `map-flow-head ${ctx.picked === x.id ? "picked" : ""}`, "data-id": x.id, "aria-label": `Workflow ${x.title}: ${flowLine(x)}. Show more`, onclick: () => ctx.pick(x.id) }, stateMark(DOT[x.status]), h("b", { dir: "auto", textContent: x.title }), h("small", { textContent: flowLine(x) })),
        h("div", { class: "map-phases" }, phases.map((name, i) => h("div", { class: "map-phase" }, h("h4", { dir: "auto", textContent: name }),
          agents.filter((a) => (a.phase || "Agents") === name).slice(0, 12).map((a) => h("button", { type: "button", class: `map-node small s-${a.status} ${ctx.picked === `${x.id}:${a.id}` ? "picked" : ""}`, "data-id": `${x.id}:${a.id}`, onclick: () => ctx.pick(`${x.id}:${a.id}`), "aria-label": `${a.label}: ${STATE[a.status]}` },
            h("span", { class: "map-node-top" }, stateMark(DOT[a.status]), h("b", { dir: "auto", textContent: a.label })))),
          i < phases.length - 1 ? h("span", { class: "map-phase-arrow", "aria-hidden": "true" }) : null))));
    };
    const lead = data.lead || {};
    const s = ctx.session();
    return h("div", { class: "crew-map" },
      h("div", { class: "map-lead-col" },
        data.loop ? h("div", { class: "map-side loop" }, uiIcon("loop"), h("span", {}, h("b", { textContent: "Loop" }), h("small", {}, data.loop.next ? h("span", { "data-crew-until": data.loop.next, textContent: until(data.loop.next) }) : "idle", ` · ${countOf(data.loop.count, "wake-up")}`))) : null,
        h("div", { class: `map-lead ${s && s.state === "working" ? "s-running" : ""}` }, stateMark(s && s.state === "working" ? "working" : "finished"), h("span", {}, h("b", { textContent: "Claude" }), h("small", { dir: "auto", textContent: short(s && s.state === "working" ? lead.now || "Thinking" : lead.said || "Waiting for you", 70) }))),
        data.goal ? h("div", { class: "map-side goal" }, uiIcon("goal"), h("span", {}, h("b", { textContent: "Goal" }), h("small", { textContent: data.goal.checks ? countOf(data.goal.checks, "check") : "not checked" }))) : null),
      h("ol", { class: "map-rows" },
        orphans.length ? h("li", { class: "map-row" }, h("div", { class: "map-prompt none" }, h("small", { textContent: "Before your first prompt" })), h("div", { class: "map-kids" }, orphans.map((x) => x.kind === "workflow" ? flowNode(x) : node(x)))) : null,
        rows.map((p) => h("li", { class: "map-row" },
          h("button", { type: "button", class: `map-prompt k-${p.kind}`, "data-n": p.n, onclick: () => ctx.onJump(p), title: "Go back to this prompt" }, h("small", { textContent: `#${p.n} · ${clock(p.at)}` }), h("span", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 90) })),
          h("div", { class: "map-kids" }, byPrompt.get(p.n).map((x) => x.kind === "workflow" ? flowNode(x) : node(x)))))),
      !rows.length && !orphans.length ? h("div", { class: "empty-line crew-alone", textContent: "Nothing to map yet: Claude hasn't started a helper in this session." }) : null);
  };

  // ── A pane's crew layer: tiles or the map over the pane's body, sized by the room its tiles have ──
  const view = (sid, mode, opts) => {
    // An orchestrator's approved team has its own Crew (ui/orch.js); every other session, and the feature off, this one.
    // An orchestrator whose plan still waits gets this one until the plan is approved, then the team's, in place.
    const kit = { watch, timeline, railPlace, refill };
    const team = window.hubOrch && window.hubOrch.crew(sid, mode, opts, kit);
    if (team) return team;
    const plain = plainView(sid, mode, opts);
    return window.hubOrch && window.hubOrch.later ? window.hubOrch.later(sid, plain, (m) => window.hubOrch.crew(sid, m || mode, opts, kit)) : plain;
  };
  const plainView = (sid, mode, { onJump, onMode, session: sessionOf }) => {
    const el = h("div", { class: "crew-layer", role: "tabpanel", id: `crew-${sid}`, "aria-labelledby": `view-${sid}-crew`, tabindex: "-1" });
    const top = h("div", { class: "crew-top" });
    const main = h("div", { class: "crew-main" });
    const side = h("div", { class: "crew-side" });
    // Tiles | Map: two ways to see one crew, inside the one Crew tab (the header keeps Chat | Terminal | Crew)
    const seg = h("div", { class: "seg crew-modes", role: "radiogroup", "aria-label": "Show the crew as" });
    const drawSeg = () => fill(seg, [["crew", "Tiles", "grid"], ["map", "Map", "flow"]].map(([m, word, icon]) => h("button", { type: "button", role: "radio", class: ctx.mode === m ? "on" : "", "aria-checked": ctx.mode === m ? "true" : "false",
      tabindex: ctx.mode === m ? "0" : "-1", "data-key": `mode-${m}`, onclick: () => setMode(m, true),
      onkeydown: (e) => { if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); setMode(ctx.mode === "map" ? "crew" : "map", true); seg.querySelector(".on").focus(); } } },
      uiIcon(icon), h("span", { class: "crew-mode-word", textContent: word }))));
    const rail = h("div", { class: "crew-rail-box" });
    top.append(rail, seg);
    el.append(top, h("div", { class: "crew-split" }, main, side));
    const ctx = { sid, mode, picked: null, allDone: false, size: "", data: null, onJump: (p) => onJump(p), session: () => sessionOf(sid) };
    // Picking redraws the tiles, so the keys go to the tile picked (or, closing, the one that was), or to the detail's
    // Close when the detail covers the tiles (a small layer)
    const refocus = (id) => requestAnimationFrame(() => {
      const t = id && main.querySelector(`[data-id="${CSS.escape(id)}"]`);
      if (t && t.offsetParent) t.focus({ preventScroll: true });
      else { const close = side.querySelector('[data-key="detail-close"]'); if (close && close.offsetParent) close.focus({ preventScroll: true }); else el.focus({ preventScroll: true }); }
    });
    ctx.pick = (id) => { const was = ctx.picked; ctx.picked = ctx.picked === id ? null : id; draw(true); refocus(ctx.picked || was); };
    ctx.toggleDone = () => { ctx.allDone = !ctx.allDone; draw(true); };
    let sig = "";
    const draw = (force) => {
      const data = ctx.data;
      if (!data) return;
      el.dataset.mode = ctx.mode;
      const s = ctx.session();
      const key = JSON.stringify([ringy(), ctx.mode, ctx.size, ctx.picked, ctx.allDone, s && s.state, data.prompts, data.helpers, data.loop && [data.loop.count, data.loop.next], data.goal, data.lead && [data.lead.now, data.lead.said]]);
      if (!force && key === sig) return;
      sig = key;
      const keep = main.scrollTop, keepX = main.scrollLeft, place = railPlace(rail);
      refill(rail, timeline(data, { onJump: ctx.onJump, size: ctx.size, was: place }));
      refill(main, ctx.mode === "map" ? mapBody(data, ctx) : crewBody(data, ctx));
      const more = detail(ctx.picked, data, ctx);
      refill(side, more);
      el.classList.toggle("with-detail", !!more);
      main.scrollTop = keep; main.scrollLeft = keepX;
      if (ctx.mode === "map") requestAnimationFrame(() => wires(main));
    };
    const setMode = (m, told) => {
      if (m !== ctx.mode) { ctx.mode = m; ctx.picked = null; }
      drawSeg(); draw(true);
      if (told && onMode) onMode(m);
    };
    drawSeg();
    // The size is the tiles' own room (the layer less an open detail beside them), so a detail never crams them
    const resize = new ResizeObserver(() => {
      const w = main.offsetParent ? main.clientWidth : el.clientWidth;
      const size = (SIZES.find(([, min]) => w >= min) || SIZES[SIZES.length - 1])[0];
      if (size !== ctx.size) { ctx.size = size; el.dataset.size = size; draw(true); } else if (ctx.mode === "map") wires(main);
    });
    resize.observe(el);
    resize.observe(main);
    let stop = null;
    const loading = setTimeout(() => { if (!ctx.data) fill(main, h("div", { class: "empty-line", role: "status", textContent: "Loading…" })); }, 200);
    const start = () => { if (!stop) stop = watch(sid, (data, error) => { if (data) { clearTimeout(loading); ctx.data = data; draw(); } else if (error && !ctx.data) fill(main, retryLine("Couldn't load what Claude runs.", () => feed(sid).load())); }); };
    start();
    el.crewClose = () => ctx.pick(null);  // Escape, from the page's keys (app.js), wherever the focus is
    return {
      el,
      get picked() { return ctx.picked; },
      setMode: (m) => setMode(m, false),
      pick: (id) => { ctx.picked = id; draw(true); requestAnimationFrame(() => { const t = el.querySelector(`[data-id="${CSS.escape(id)}"]`); if (t) { t.scrollIntoView({ block: "nearest" }); if (t.offsetParent) t.focus({ preventScroll: true }); } }); },
      pause: () => { if (stop) { stop(); stop = null; } },
      resume: () => start(),
      destroy: () => { if (stop) stop(); resize.disconnect(); el.remove(); },
    };
  };

  // The map's lines: from each prompt to what it started, from a workflow's head to its first phase. Drawn after layout,
  // as an image behind the boxes (aria-hidden): the boxes and their order carry the meaning for a screen reader.
  const wires = (main) => {
    const map = main.querySelector(".crew-map");
    if (!map) return;
    const old = map.querySelector(".map-wires");
    if (old) old.remove();
    if (getComputedStyle(map).getPropertyValue("--wired").trim() !== "1") return;
    const box = map.getBoundingClientRect();
    const NS = "http://www.w3.org/2000/svg";
    const svgEl = document.createElementNS(NS, "svg");
    svgEl.setAttribute("class", "map-wires");
    svgEl.setAttribute("aria-hidden", "true");
    svgEl.setAttribute("width", map.scrollWidth);
    svgEl.setAttribute("height", map.scrollHeight);
    const line = (a, b, cls) => {
      const r1 = a.getBoundingClientRect(), r2 = b.getBoundingClientRect();
      const x1 = r1.right - box.left, y1 = r1.top + r1.height / 2 - box.top, x2 = r2.left - box.left, y2 = r2.top + Math.min(r2.height / 2, 22) - box.top;
      const mid = x1 + Math.max(12, (x2 - x1) / 2);
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", `M${x1} ${y1} H${mid} V${y2} H${x2}`);
      path.setAttribute("class", cls || "");
      svgEl.append(path);
    };
    map.querySelectorAll(".map-row").forEach((row) => {
      const from = row.querySelector(".map-prompt");
      row.querySelectorAll(":scope > .map-kids > *").forEach((kid) => line(from, kid.matches(".map-flow") ? kid.querySelector(".map-flow-head") : kid, kid.className.match(/s-running/) ? "go" : ""));
    });
    map.prepend(svgEl);
  };

  window.hubCrew = { strip, sheet, closeSheet, view, summary, until };
})();
