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

  const STATE = { running: "Working", done: "Done", failed: "Failed", stopped: "Stopped" };
  const DOT = { running: "working", done: "finished", failed: "needs", stopped: "ended" };
  const KIND = { agent: "Helper", workflow: "Workflow", command: "Command", monitor: "Monitor", timer: "Timer" };
  const PROMPT = { prompt: "You asked", command: "Command", answer: "You answered", interrupt: "You stopped Claude", shell: "Shell line", peer: "Another session wrote", auto: "Claude woke itself", compact: "Summarised" };
  const SIZES = [["xl", 1100], ["l", 720], ["m", 420], ["s", 0]];  // a crew layer's width, as its grid and map read it
  const now = () => Date.now() / 1000;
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
    : x.summary ? short(x.summary, 140) : x.status === "running" ? `Running for ${span(now() - x.at)}` : STATE[x.status];
  const flowLine = (x) => {
    const agents = x.agents || [];
    const done = agents.filter((a) => a.status === "done").length, working = agents.filter((a) => a.status === "running").length;
    const phase = [...agents].reverse().find((a) => a.status === "running");
    if (x.status === "running") return agents.length ? `${phase && phase.phase ? `${phase.phase}: ` : ""}${working} working, ${done} done` : "Starting";
    return x.summary ? short(x.summary, 140) : `${countOf(agents.length, "agent")} · ${STATE[x.status]}`;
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
        api(`/api/sessions/${encodeURIComponent(sid)}/crew`).then((data) => { f.data = data; f.error = false; }).catch(() => { f.error = true; })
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
    document.querySelectorAll("[data-until]").forEach((el) => { el.textContent = until(Number(el.dataset.until)); });
    document.querySelectorAll("[data-since]").forEach((el) => { el.textContent = span(now() - Number(el.dataset.since)); });
    document.querySelectorAll("[data-ring]").forEach((el) => {
      const [from, to] = el.dataset.ring.split(":").map(Number), share = to > from ? Math.min(1, Math.max(0, (to - now()) / (to - from))) : 0;
      el.style.setProperty("--left", share.toFixed(3));
    });
  };
  setInterval(() => { if (!document.hidden) tick(); }, 1000);
  const ring = (from, to, label) => h("span", { class: "crew-ring", role: "img", "aria-label": label, "data-ring": `${from}:${to}`, style: `--left:${to > from ? Math.min(1, Math.max(0, (to - now()) / (to - from))).toFixed(3) : 0}` });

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
    const m = summary(s);
    if (!m.any || s.kind !== "claude") return null;
    const orbs = [...m.list.filter((x) => x.state === "running"), ...m.list.filter((x) => x.state !== "running")].slice(0, 5);
    const words = [m.helpers ? `${m.helpers} working` : m.failed ? `${m.failed} failed` : "", m.flow ? `workflow ${m.flow.title}` : "", m.loop ? `loop wakes in ${until(m.loop.next)}` : "", m.goal ? `goal checked ${countOf(m.goal.checks, "time")}` : ""].filter(Boolean);
    const pill = h("button", { type: "button", class: `crew-strip ${m.failed ? "trouble" : ""}`, "aria-haspopup": "dialog", "aria-label": `What Claude runs beside itself: ${words.join(", ")}`, title: "What Claude runs beside itself",
      onclick: (e) => open && open(e.currentTarget) },
      orbs.length ? h("span", { class: "crew-orbs", "aria-hidden": "true" }, orbs.map((x) => h("i", { class: `o-${x.state}` }))) : null,
      m.helpers || m.failed ? h("span", { class: "crew-count" }, h("b", { textContent: m.helpers || m.failed }), h("span", { class: "crew-word", textContent: m.helpers ? " working" : " failed" })) : null,
      m.flow && m.flow.phases && m.flow.phases.length ? h("span", { class: "crew-phases", "aria-hidden": "true" }, m.flow.phases.slice(0, 6).map(() => h("i"))) : null,
      m.loop ? h("span", { class: "crew-chip loop" }, ring(m.loop.next - 1200, m.loop.next, "Loop"), h("span", { "data-until": m.loop.next, textContent: until(m.loop.next) })) : null,
      m.goal ? h("span", { class: "crew-chip goal" }, uiIcon("goal"), h("span", { class: "crew-word", textContent: "goal " }), h("span", { textContent: `${m.goal.checks}` })) : null);
    return pill;
  };

  // ── The sheet: who is working, what repeats, the goal, your latest prompts, and the two views ──
  let openSheet = null;
  const closeSheet = (focus = true) => { if (!openSheet) return; const { el, anchor, stop } = openSheet; openSheet = null; stop(); el.remove(); if (focus && anchor && anchor.isConnected) anchor.focus(); };
  const sheet = (anchor, sid, { onJump, onView } = {}) => {
    if (openSheet && openSheet.sid === sid) { closeSheet(); return; }
    closeSheet(false);
    const body = h("div", { class: "crew-sheet-body" }, h("div", { class: "empty-line", role: "status", textContent: "Loading…" }));
    const el = h("div", { class: "crew-sheet", role: "dialog", "aria-label": "What Claude runs beside itself", tabindex: "-1" }, body);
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
      const helpers = data.helpers || [];
      const working = helpers.filter((x) => x.status === "running");
      const done = helpers.filter((x) => x.status !== "running").slice(-8).reverse();
      const prompts = (data.prompts || []).filter((p) => p.kind !== "compact").slice(-5).reverse();
      const row = (x) => h("button", { type: "button", class: `crew-line s-${x.status}`, onclick: () => { closeSheet(false); onView && onView("crew", x.id); } },
        dot(DOT[x.status]), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: x.title }), h("small", { dir: "auto", textContent: `${KIND[x.kind] || x.kind} · ${helperNow(x)}` })),
        x.status === "running" ? h("span", { class: "crew-time", "data-since": x.at, textContent: span(now() - x.at) }) : null);
      fill(body,
        working.length ? h("section", {}, h("h3", { class: "go", textContent: `Working now · ${working.length}` }), working.map(row)) : null,
        data.loop || data.goal ? h("section", {}, h("h3", { textContent: "On repeat" }),
          data.loop ? h("div", { class: "crew-line static" }, uiIcon("loop"), h("span", { class: "crew-line-main" }, h("b", { textContent: data.loop.prompt ? `Loop: ${short(data.loop.prompt, 60)}` : "Loop" }),
            h("small", { textContent: data.loop.next ? `Wake-up ${data.loop.count + 1} in ` : `${countOf(data.loop.count, "wake-up")}, none waiting` }, data.loop.next ? h("span", { "data-until": data.loop.next, textContent: until(data.loop.next) }) : null))) : null,
          data.goal ? h("div", { class: "crew-line static" }, uiIcon("goal"), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: `Goal: ${short(data.goal.text, 80)}` }),
            h("small", { dir: "auto", textContent: data.goal.checks ? `Checked ${countOf(data.goal.checks, "time")}. Last: ${short(data.goal.last, 120)}` : "Not checked yet" }))) : null) : null,
        prompts.length ? h("section", {}, h("h3", { textContent: "Your latest prompts" }), prompts.map((p) => h("button", { type: "button", class: "crew-line prompt", onclick: () => { closeSheet(false); onJump && onJump(p); } },
          h("span", { class: `crew-pt k-${p.kind}`, "aria-hidden": "true" }), h("span", { class: "crew-line-main" }, h("b", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 90) }),
            h("small", { textContent: [PROMPT[p.kind], clock(p.at), p.helpers ? countOf(p.helpers, "helper") : ""].filter(Boolean).join(" · ") }))))) : null,
        done.length ? h("section", {}, h("h3", { textContent: "Done" }), done.map(row)) : null,
        !working.length && !done.length && !data.loop && !data.goal ? h("div", { class: "empty-line", textContent: "Claude is working alone." }) : null,
        onView ? h("div", { class: "crew-sheet-acts" },
          h("button", { type: "button", class: "btn", "data-key": "crew", onclick: () => { closeSheet(false); onView("crew"); } }, uiIcon("grid"), h("span", { textContent: "Crew view" })),
          h("button", { type: "button", class: "btn", "data-key": "map", onclick: () => { closeSheet(false); onView("map"); } }, uiIcon("flow"), h("span", { textContent: "Map" }))) : null);
      place();
    };
    const stop = watch(sid, draw);
    openSheet = { el, anchor, sid, stop };
    const away = (e) => { if (!openSheet || openSheet.el !== el) { document.removeEventListener("pointerdown", away, true); return; } if (!el.contains(e.target) && !anchor.contains(e.target)) closeSheet(false); };
    setTimeout(() => document.addEventListener("pointerdown", away, true), 0);
    el.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeSheet(); } });
    requestAnimationFrame(() => el.focus({ preventScroll: true }));
  };

  // ── The timeline of your prompts: one point each; a click goes back to it ──
  const timeline = (data, { onJump, size }) => {
    const prompts = data.prompts || [];
    if (!prompts.length) return h("div", { class: "crew-rail empty" }, h("span", { textContent: "Your prompts show here as you send them." }));
    const shown = size === "s" ? prompts.slice(-40) : prompts.slice(-160);
    const points = shown.map((p) => h("button", { type: "button", class: `crew-point k-${p.kind} ${p.helpers ? "has" : ""}`, tabindex: "-1", "data-n": p.n,
      "aria-label": `${PROMPT[p.kind] || "Prompt"} ${p.n}: ${short(p.text, 120)}${p.helpers ? `. Started ${countOf(p.helpers, "helper")}` : ""}. Go back to it`,
      onclick: () => onJump && onJump(p) },
      h("span", { class: "crew-pt", "aria-hidden": "true" }), p.helpers ? h("span", { class: "crew-pt-n", "aria-hidden": "true", textContent: p.helpers }) : null,
      h("span", { class: "crew-tip", role: "presentation" }, h("small", { textContent: [`#${p.n}`, PROMPT[p.kind], clock(p.at)].filter(Boolean).join(" · ") }),
        h("span", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 220) }),
        p.steps || p.helpers ? h("small", { textContent: [p.steps ? countOf(p.steps, "step") : "", p.helpers ? countOf(p.helpers, "helper") : ""].filter(Boolean).join(" · ") } ) : null)));
    if (points.length) points[points.length - 1].tabIndex = 0;
    // Arrow keys move along the points, Home and End jump to the ends: one stop in the tab order for the whole line.
    const keys = (e) => {
      const at = points.indexOf(document.activeElement);
      if (at < 0) return;
      const to = e.key === "ArrowLeft" ? at - 1 : e.key === "ArrowRight" ? at + 1 : e.key === "Home" ? 0 : e.key === "End" ? points.length - 1 : null;
      if (to === null) return;
      e.preventDefault();
      const next = points[Math.max(0, Math.min(points.length - 1, to))];
      points.forEach((p) => { p.tabIndex = -1; });
      next.tabIndex = 0; next.focus(); next.scrollIntoView({ block: "nearest", inline: "nearest" });
    };
    const line = h("div", { class: "crew-points", role: "toolbar", "aria-label": `Your prompts: ${prompts.length}. Pick one to go back to it`, onkeydown: keys }, points);
    const rail = h("div", { class: "crew-rail" }, h("span", { class: "crew-rail-label", textContent: prompts.length > shown.length ? `Last ${shown.length} of ${prompts.length} prompts` : countOf(prompts.length, "prompt") }), h("div", { class: "crew-rail-track" }, line));
    requestAnimationFrame(() => { const track = rail.querySelector(".crew-rail-track"); if (track) track.scrollLeft = track.scrollWidth; });
    return rail;
  };

  // ── Tiles: Claude itself, the loop, the goal, each helper ──
  const promptChip = (n, onJump, data) => {
    const p = n && (data.prompts || []).find((x) => x.n === n);
    return p ? h("button", { type: "button", class: "crew-from", title: `Started by prompt ${n}: ${short(p.text, 120)}. Go back to it`, onclick: (e) => { e.stopPropagation(); onJump(p); } }, `#${n}`) : null;
  };
  const leadTile = (data, s) => {
    const lead = data.lead || {};
    const working = s && s.state === "working";
    return h("article", { class: `crew-tile lead ${working ? "s-running" : ""}`, "aria-label": "Claude" },
      h("header", {}, dot(working ? "working" : s && s.state === "needs" ? "needs" : "finished"), h("b", { textContent: "Claude" }),
        h("span", { class: "crew-meta" }, [modelName(lead.model) || lead.model, lead.at ? span(now() - lead.at) : ""].filter(Boolean).join(" · "))),
      h("p", { class: "crew-big", dir: "auto", textContent: working ? lead.now || "Thinking" : lead.said ? short(lead.said, 160) : "Waiting for you" }),
      traceBar(lead.trace),
      h("footer", {}, h("span", { textContent: `${lead.tools || 0} tool calls` }), h("span", { textContent: countOf((data.helpers || []).length, "helper") })));
  };
  const loopTile = (loop) => h("article", { class: "crew-tile loop", "aria-label": "Loop" },
    h("header", {}, uiIcon("loop"), h("b", { textContent: "Loop" }), h("span", { class: "crew-meta", textContent: countOf(loop.count, "wake-up") })),
    loop.next ? h("div", { class: "crew-dial" }, ring(loop.next - 1800, loop.next, "Time to the next wake-up"), h("span", {}, h("b", { class: "mono", "data-until": loop.next, textContent: until(loop.next) }), h("small", { textContent: `until wake-up ${loop.count + 1}` })))
      : h("p", { class: "crew-now", textContent: "No wake-up waiting" }),
    loop.reason ? h("p", { class: "crew-quote", dir: "auto", textContent: `“${short(loop.reason, 140)}”` }) : null,
    h("div", { class: "crew-ticks", "aria-hidden": "true" }, (loop.wakes || []).slice(-16).map(() => h("i"))));
  const goalTile = (goal) => h("article", { class: "crew-tile goal", "aria-label": "Goal" },
    h("header", {}, uiIcon("goal"), h("b", { textContent: "Goal" }), h("span", { class: "crew-meta", textContent: goal.checks ? countOf(goal.checks, "check") : "Not checked yet" })),
    h("p", { class: "crew-now strong", dir: "auto", textContent: short(goal.text, 160) }),
    h("div", { class: "crew-checks", "aria-hidden": "true" }, Array.from({ length: Math.min(goal.checks, 12) }, () => h("i"))),
    goal.last ? h("p", { class: "crew-quote", dir: "auto", textContent: `Last check: ${short(goal.last, 160)}` }) : null);
  const tile = (x, ctx) => h("article", { class: `crew-tile s-${x.status} ${ctx.picked === x.id ? "picked" : ""}`, tabindex: "0", role: "button", "aria-expanded": ctx.picked === x.id ? "true" : "false",
    "aria-label": `${KIND[x.kind] || x.kind} ${x.title}: ${STATE[x.status]}. ${helperNow(x)}`, "data-id": x.id,
    onclick: () => ctx.pick(x.id), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ctx.pick(x.id); } } },
    h("header", {}, dot(DOT[x.status]), h("b", { dir: "auto", textContent: x.title || KIND[x.kind] }), h("span", { class: "crew-kind", textContent: x.type && x.kind === "agent" && x.type !== "general-purpose" ? x.type : KIND[x.kind] })),
    h("p", { class: "crew-now", dir: "auto", textContent: helperNow(x) }),
    x.trace && x.trace.length ? traceBar(x.trace) : x.kind === "command" || x.kind === "monitor" ? h("span", { class: `crew-bar ${x.status}`, "aria-hidden": "true" }) : null,
    h("footer", {}, promptChip(x.prompt, ctx.onJump, ctx.data),
      x.status === "running" ? h("span", { "data-since": x.at, textContent: span(now() - x.at) }) : x.end && x.at ? h("span", { textContent: span(x.end - x.at) }) : null,
      x.tools ? h("span", { textContent: `${x.tools} tools` }) : null, x.model ? h("span", { textContent: modelName(x.model) || x.model }) : null));
  const flowGroup = (x, ctx) => {
    const agents = x.agents || [];
    const phases = x.phases && x.phases.length ? x.phases : [...new Set(agents.map((a) => a.phase || "Agents"))];
    const byPhase = phases.map((name) => ({ name, list: agents.filter((a) => (a.phase || "Agents") === name) }));
    const loose = agents.filter((a) => a.phase && !phases.includes(a.phase));
    if (loose.length) byPhase.push({ name: "Other", list: loose });
    const agentTile = (a) => h("article", { class: `crew-tile small s-${a.status} ${ctx.picked === `${x.id}:${a.id}` ? "picked" : ""}`, tabindex: "0", role: "button", "aria-label": `${a.label}: ${STATE[a.status]}`,
      onclick: () => ctx.pick(`${x.id}:${a.id}`), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ctx.pick(`${x.id}:${a.id}`); } } },
      h("header", {}, dot(DOT[a.status]), h("b", { dir: "auto", textContent: a.label || "Agent" })),
      h("p", { class: "crew-now", dir: "auto", textContent: a.status === "running" ? a.now || "Starting" : firstLine(a.result) || STATE[a.status] }),
      a.trace && a.trace.length ? traceBar(a.trace) : null);
    return h("section", { class: `crew-flow s-${x.status}`, "aria-label": `Workflow ${x.title}` },
      h("header", {}, uiIcon("flow"), h("b", { dir: "auto", textContent: x.title }), h("span", { class: "crew-meta", textContent: flowLine(x) }),
        promptChip(x.prompt, ctx.onJump, ctx.data), x.status === "running" ? h("span", { class: "crew-meta mono", "data-since": x.at, textContent: span(now() - x.at) }) : null),
      byPhase.length ? h("ol", { class: "crew-phase-bar", "aria-label": "Phases" }, byPhase.map((p) => {
        const done = p.list.filter((a) => a.status === "done").length, run = p.list.some((a) => a.status === "running");
        return h("li", { class: run ? "run" : p.list.length && done === p.list.length ? "done" : "wait" }, h("span", { dir: "auto", textContent: p.name }), h("small", { textContent: p.list.length ? `${done}/${p.list.length}` : "waiting" }));
      })) : null,
      agents.length ? h("div", { class: "crew-phases-grid" }, byPhase.filter((p) => p.list.length).map((p) => h("div", { class: "crew-phase" }, h("h4", { dir: "auto", textContent: p.name }), h("div", { class: "crew-grid tight" }, p.list.map(agentTile)))))
        : h("p", { class: "crew-now", textContent: x.summary || "Its agents show here as they start." }));
  };

  // What a picked tile says in full: what it was asked and what it reported.
  const detail = (id, data, ctx) => {
    if (!id) return null;
    const [top, inner] = id.split(":");
    const x = (data.helpers || []).find((y) => y.id === top || y.id === id);
    if (!x) return null;
    const a = inner && x.agents ? x.agents.find((y) => y.id === inner) : null;
    const title = a ? a.label : x.title;
    const status = a ? a.status : x.status;
    const report = a ? a.result : x.kind === "agent" ? x.result : x.summary;
    return h("aside", { class: "crew-detail", "aria-label": `About ${title}` },
      h("header", {}, dot(DOT[status]), h("b", { dir: "auto", textContent: title }), h("button", { type: "button", class: "icon", "aria-label": "Close", title: "Close", onclick: () => ctx.pick(null) }, uiIcon("close"))),
      h("p", { class: "crew-meta", textContent: [a ? `In ${x.title}${a.phase ? `, ${a.phase}` : ""}` : KIND[x.kind], STATE[status], x.at ? `started ${clock(x.at)}` : "", (a || x).model ? modelName((a || x).model) : ""].filter(Boolean).join(" · ") }),
      !a && x.prompt ? h("p", {}, promptChip(x.prompt, ctx.onJump, data), h("span", { class: "crew-meta", textContent: " started it" })) : null,
      status === "running" && (a ? a.now : x.now) ? h("div", { class: "crew-block" }, h("h4", { textContent: "Now" }), h("p", { dir: "auto", textContent: a ? a.now : x.now })) : null,
      report ? h("div", { class: "crew-block" }, h("h4", { textContent: status === "running" ? "Last said" : "Reported" }), markdown(String(report).slice(0, 4000), { sid: ctx.sid })) : null,
      !a && x.asked ? h("div", { class: "crew-block" }, h("h4", { textContent: "Asked" }), h("p", { dir: "auto", class: "crew-asked", textContent: x.asked })) : null,
      !a && x.kind === "timer" && x.runs ? h("div", { class: "crew-block" }, h("h4", { textContent: "Runs" }), h("p", { dir: "auto", textContent: x.runs })) : null);
  };

  const crewBody = (data, ctx) => {
    const helpers = data.helpers || [];
    const flows = helpers.filter((x) => x.kind === "workflow");
    const shownFlows = [...flows.filter((x) => x.status === "running"), ...flows.filter((x) => x.status !== "running").slice(-1)];
    const working = helpers.filter((x) => x.kind !== "workflow" && x.status === "running");
    const finished = helpers.filter((x) => x.kind !== "workflow" && x.status !== "running").reverse();
    const folded = ctx.size === "s" ? 3 : 8;
    const top = h("div", { class: "crew-grid top" }, leadTile(data, ctx.session()), data.loop ? loopTile(data.loop) : null, data.goal ? goalTile(data.goal) : null);
    return h("div", { class: "crew-board" }, top,
      shownFlows.map((x) => flowGroup(x, ctx)),
      working.length ? h("section", { class: "crew-sec" }, h("h3", { class: "go", textContent: `Working now · ${working.length}` }), h("div", { class: "crew-grid" }, working.map((x) => tile(x, ctx)))) : null,
      finished.length ? h("section", { class: "crew-sec" }, h("h3", { textContent: `Done · ${finished.length}` }),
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
    const node = (x) => h("button", { type: "button", class: `map-node s-${x.status} k-${x.kind} ${ctx.picked === x.id ? "picked" : ""}`, "data-id": x.id, onclick: () => ctx.pick(x.id),
      "aria-label": `${KIND[x.kind]} ${x.title}: ${STATE[x.status]}` },
      h("span", { class: "map-node-top" }, dot(DOT[x.status]), h("b", { dir: "auto", textContent: x.title || KIND[x.kind] })), h("small", { dir: "auto", textContent: helperNow(x) }));
    const flowNode = (x) => {
      const agents = x.agents || [];
      const phases = x.phases && x.phases.length ? x.phases : [...new Set(agents.map((a) => a.phase || "Agents"))];
      return h("div", { class: `map-flow s-${x.status}`, "data-id": x.id },
        h("button", { type: "button", class: `map-flow-head ${ctx.picked === x.id ? "picked" : ""}`, onclick: () => ctx.pick(x.id) }, dot(DOT[x.status]), h("b", { dir: "auto", textContent: x.title }), h("small", { textContent: flowLine(x) })),
        h("div", { class: "map-phases" }, phases.map((name, i) => h("div", { class: "map-phase" }, h("h4", { dir: "auto", textContent: name }),
          agents.filter((a) => (a.phase || "Agents") === name).slice(0, 12).map((a) => h("button", { type: "button", class: `map-node small s-${a.status} ${ctx.picked === `${x.id}:${a.id}` ? "picked" : ""}`, onclick: () => ctx.pick(`${x.id}:${a.id}`), "aria-label": `${a.label}: ${STATE[a.status]}` },
            h("span", { class: "map-node-top" }, dot(DOT[a.status]), h("b", { dir: "auto", textContent: a.label })))),
          i < phases.length - 1 ? h("span", { class: "map-phase-arrow", "aria-hidden": "true" }) : null))));
    };
    const lead = data.lead || {};
    const s = ctx.session();
    return h("div", { class: "crew-map" },
      h("div", { class: "map-lead-col" },
        data.loop ? h("div", { class: "map-side loop" }, uiIcon("loop"), h("span", {}, h("b", { textContent: "Loop" }), h("small", {}, data.loop.next ? h("span", { "data-until": data.loop.next, textContent: until(data.loop.next) }) : "idle", ` · ${countOf(data.loop.count, "wake-up")}`))) : null,
        h("div", { class: `map-lead ${s && s.state === "working" ? "s-running" : ""}` }, dot(s && s.state === "working" ? "working" : "finished"), h("span", {}, h("b", { textContent: "Claude" }), h("small", { dir: "auto", textContent: short(lead.now || lead.said || "", 70) }))),
        data.goal ? h("div", { class: "map-side goal" }, uiIcon("goal"), h("span", {}, h("b", { textContent: "Goal" }), h("small", { textContent: data.goal.checks ? countOf(data.goal.checks, "check") : "not checked" }))) : null),
      h("ol", { class: "map-rows" },
        orphans.length ? h("li", { class: "map-row" }, h("div", { class: "map-prompt none" }, h("small", { textContent: "Before your first prompt" })), h("div", { class: "map-kids" }, orphans.map((x) => x.kind === "workflow" ? flowNode(x) : node(x)))) : null,
        rows.map((p) => h("li", { class: "map-row" },
          h("button", { type: "button", class: `map-prompt k-${p.kind}`, onclick: () => ctx.onJump(p), title: "Go back to this prompt" }, h("small", { textContent: `#${p.n} · ${clock(p.at)}` }), h("span", { dir: "auto", textContent: short(p.text || PROMPT[p.kind], 90) })),
          h("div", { class: "map-kids" }, byPrompt.get(p.n).map((x) => x.kind === "workflow" ? flowNode(x) : node(x)))))),
      !rows.length && !orphans.length ? h("div", { class: "empty-line crew-alone", textContent: "Nothing to map yet: Claude hasn't started a helper in this session." }) : null);
  };

  // ── A pane's crew layer: Crew or Map over the pane's body, sized by the pane itself ──
  const view = (sid, mode, { onJump, session: sessionOf }) => {
    const el = h("div", { class: "crew-layer", role: "tabpanel", id: `crew-${sid}`, tabindex: "-1" });
    const top = h("div", { class: "crew-top" });
    const main = h("div", { class: "crew-main" });
    const side = h("div", { class: "crew-side" });
    el.append(top, h("div", { class: "crew-split" }, main, side));
    const ctx = { sid, mode, picked: null, allDone: false, size: "", data: null, onJump: (p) => onJump(p), session: () => sessionOf(sid) };
    // Picking redraws the tiles, so the keys go back to the tile picked (or, closing, the one that was), not the page
    const refocus = (id) => requestAnimationFrame(() => { const t = id && main.querySelector(`[data-id="${CSS.escape(id)}"]`); if (t) t.focus({ preventScroll: true }); else el.focus({ preventScroll: true }); });
    ctx.pick = (id) => { const was = ctx.picked; ctx.picked = ctx.picked === id ? null : id; draw(true); refocus(ctx.picked || was); };
    ctx.toggleDone = () => { ctx.allDone = !ctx.allDone; draw(true); };
    let sig = "";
    const draw = (force) => {
      const data = ctx.data;
      if (!data) return;
      el.dataset.mode = ctx.mode;
      const s = ctx.session();
      const key = JSON.stringify([ctx.mode, ctx.size, ctx.picked, ctx.allDone, s && s.state, data.prompts, data.helpers, data.loop && [data.loop.count, data.loop.next], data.goal, data.lead && [data.lead.now, data.lead.tools]]);
      if (!force && key === sig) return;
      sig = key;
      const keep = main.scrollTop, keepX = main.scrollLeft;
      fill(top, timeline(data, { onJump: ctx.onJump, size: ctx.size }));
      fill(main, ctx.mode === "map" ? mapBody(data, ctx) : crewBody(data, ctx));
      const more = detail(ctx.picked, data, ctx);
      fill(side, more);
      el.classList.toggle("with-detail", !!more);
      main.scrollTop = keep; main.scrollLeft = keepX;
      if (ctx.mode === "map") requestAnimationFrame(() => wires(main));
    };
    const resize = new ResizeObserver(() => {
      const w = el.clientWidth;
      const size = (SIZES.find(([, min]) => w >= min) || SIZES[SIZES.length - 1])[0];
      if (size !== ctx.size) { ctx.size = size; el.dataset.size = size; draw(true); } else if (ctx.mode === "map") wires(main);  // the first look sets it too: ctx.size starts empty
    });
    resize.observe(el);
    let stop = null;
    const loading = setTimeout(() => { if (!ctx.data) fill(main, h("div", { class: "empty-line", role: "status", textContent: "Loading…" })); }, 200);
    const start = () => { if (!stop) stop = watch(sid, (data, error) => { if (data) { clearTimeout(loading); ctx.data = data; draw(); } else if (error && !ctx.data) fill(main, retryLine("Couldn't load what Claude runs.", () => feed(sid).load())); }); };
    start();
    el.crewClose = () => ctx.pick(null);  // Escape, from the page's keys (app.js), wherever the focus is
    return {
      el,
      setMode: (m) => { ctx.mode = m; ctx.picked = null; draw(true); },
      pick: (id) => { ctx.picked = id; draw(true); requestAnimationFrame(() => { const t = el.querySelector(`[data-id="${CSS.escape(id)}"]`); if (t) t.scrollIntoView({ block: "nearest" }); }); },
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
