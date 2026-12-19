"use strict";
// Settings › Notifications & sound, "On your iPhone" (docs/design/ios/plan.md H2): whether this Mac can send notices to
// the Context Hub app (the apns block, hub_apns.py), each iPhone that turned notices on with its switches (the phone's
// own prefs, api.md §8.2), its quiet hours, and "Send a test notice". Everything reads /api/push (hub_notify.py).
// It asks nothing while the section isn't open: section() starts a look every 10 s that stops once the block has left
// the page. A redraw waits while a field in it has the focus or a press is down (hubKit.redrawIfChanged).
(() => {
  const K = window.hubKit;
  const hk = K.h;  // only ever sets text
  const NO_ANSWER_ = "The hub didn't answer. Check the connection and try again.";
  const P = { el: null, body: null, data: null, err: "", at: 0, busy: false, timer: 0, said: K.bag(), quiet: K.bag() };
  const SWITCHES = [
    ["needs", "Something needs you", "A question, a permission, a plan or a role's gate. Time-sensitive."],
    ["error", "A session stops with an error", ""],
    ["finished", "A session finishes", "Quietly, in Notification Center."],
    ["catcher", "The Dream Catcher has something for you", ""],
    ["prs", "A pull request waits for you", ""],
    ["text", "Show what Claude asks in notices", "The iPhone fetches the words from this Mac over Tailscale. Apple only ever carries the project's name."],
    ["activity", "Live Activity on the Lock Screen", "What works and what waits, while sessions run."],
    ["activity_text", "Show names and questions in the Live Activity", "Session names and what Claude asks pass through Apple to show there."],
  ];
  const hhmm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const day = (at) => new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const when = (at) => (new Date(at * 1000).toDateString() === new Date().toDateString() ? hhmm(at) : `${day(at)}, ${hhmm(at)}`);

  const call = async (method, path, body) => {
    const options = method === "GET" ? {} : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
    const response = await fetch(path, options).catch(() => { throw Object.assign(new Error(NO_ANSWER_), { offline: true }); });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(typeof data.error === "string" && data.error ? data.error : NO_ANSWER_), { status: response.status, data });
    return data;
  };
  const fresh = (force) => {
    if (P.busy || (!force && Date.now() - P.at < 4000)) return Promise.resolve();
    P.busy = true;
    return call("GET", "/api/push").then((d) => { P.data = d; P.err = ""; P.at = Date.now(); draw(); }, (e) => { P.err = e.message; draw(); }).finally(() => { P.busy = false; });
  };
  const watch = () => {
    clearInterval(P.timer);
    P.timer = setInterval(() => { if (!P.el || !P.el.isConnected) { clearInterval(P.timer); P.timer = 0; return; } fresh(false); }, 10000);
  };

  const section = () => {
    if (!P.el) {
      P.body = hk("div", { class: "pn-body" });
      P.el = hk("div", { class: "pn-section", "data-key": "pn-section" }, hk("h3", { class: "set-sub", id: "on-your-iphone", textContent: "On your iPhone" }), P.body);
    }
    fresh(!P.data);
    if (!P.timer) watch();
    draw();
    return P.el;
  };
  const draw = () => {
    if (!P.el) return;
    K.redrawIfChanged("pn-section", [P.data, P.err, P.said, P.quiet], paint, () => P.el);
  };
  const paint = () => {
    const was = document.activeElement, wasKey = was && P.el.contains(was) && was.dataset && was.dataset.key;
    P.body.replaceChildren(...parts());
    if (wasKey) { const t = P.el.querySelector(`[data-key="${CSS.escape(wasKey)}"]`); if (t && document.activeElement !== t) t.focus({ preventScroll: true }); }
  };
  const row = (name, help, control, key) => hk("div", { class: "set-row", "data-key": key },
    hk("div", { class: "set-label" }, hk("span", { class: "set-name", textContent: name }), help ? hk("span", { class: "set-help", textContent: help }) : null),
    hk("div", { class: "set-control" }, control));
  const parts = () => {
    const d = P.data;
    if (!d && !P.err) return [hk("div", { class: "empty-line", role: "status", textContent: "Checking…" })];
    if (!d) {
      const b = hk("button", { type: "button", class: "btn", "data-key": "pn-retry" }, "Try again");
      b.onclick = () => fresh(true);
      return [hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: `The hub didn't answer, so this can't show your iPhones. ${P.err === NO_ANSWER_ ? "" : P.err}`.trim() }), b)];
    }
    const out = [row("Push from this Mac", d.ready ? "Ready." : d.problem, hk("span", { class: `pn-state ${d.ready ? "ok" : "bad"}`, textContent: d.ready ? "Ready" : "Not set up" }), "pn-ready")];
    if (P.err) out.unshift(hk("div", { class: "fail-line", role: "alert", textContent: "The hub didn't answer just now; this is what it said last." }));
    if (!(d.devices || []).length) {
      out.push(hk("p", { class: "set-note pn-none", "data-key": "pn-none", textContent: "No iPhone has turned notices on yet. Pair one in Settings › Access, open the Context Hub app on it and allow notices." }));
      return out;
    }
    d.devices.forEach((dev) => out.push(device(dev, d.ready)));
    return out;
  };
  const device = (dev, ready) => {
    const p = dev.prefs || {};
    const facts = [dev.registered_at ? `Notices on since ${day(dev.registered_at)}` : "", dev.last_sent ? `last sent ${when(dev.last_sent)}` : "",
      dev.last_error && dev.last_error.at > (dev.last_sent || 0) ? `last try ${when(dev.last_error.at)}: ${dev.last_error.words}` : ""].filter(Boolean).join(" · ");
    const kids = [hk("div", { class: "pn-dev-head" }, hk("span", { class: "pn-dev-name", textContent: dev.name }), hk("span", { class: "set-help", textContent: facts }))];
    SWITCHES.forEach(([key, name, help]) => {
      if (key === "activity_text" && !p.activity) return;  // the activity is off: its text has nothing to show in
      kids.push(toggle(dev, key, name, help, !!p[key]));
    });
    kids.push(quiet(dev, p.quiet));
    const said = P.said[dev.id] || null;
    const test = hk("button", { type: "button", class: "btn", "data-key": `pn-test-${dev.id}`, "aria-describedby": `pn-test-said-${dev.id}` }, "Send a test notice");
    test.onclick = () => sendTest(dev, test);
    if (!ready || !dev.notices) test.setAttribute("aria-disabled", "true");
    kids.push(hk("div", { class: "pn-test" }, test,
      hk("span", { class: `pn-said ${said && said.bad ? "bad" : ""}`, id: `pn-test-said-${dev.id}`, role: said && said.bad ? "alert" : "status", "data-key": `pn-said-${dev.id}`,
        textContent: said ? said.text : !ready ? "This Mac can't send notices yet." : !dev.notices ? "Notices are off on that iPhone." : "" })));
    return hk("div", { class: "pn-dev", role: "group", "aria-label": dev.name, "data-key": `pn-dev-${dev.id}` }, ...kids);
  };
  // A switch is the whole row (44 px and more): the name, what it means, and the switch drawn at its end.
  const toggle = (dev, key, name, help, on) => {
    const id = `pn-${dev.id}-${key}`;
    const b = hk("button", { type: "button", role: "switch", class: "pn-switch", "aria-checked": on ? "true" : "false", "aria-labelledby": `${id}-n`, "aria-describedby": help ? `${id}-h` : undefined, "data-key": id },
      hk("span", { class: "pn-text" }, hk("span", { class: "set-name", id: `${id}-n`, textContent: name }), help ? hk("span", { class: "set-help", id: `${id}-h`, textContent: help }) : null),
      hk("span", { class: `switch ${on ? "on" : ""}`, "aria-hidden": "true" }));
    b.onclick = () => save(dev, { [key]: !on }, b);
    return b;
  };
  const quiet = (dev, q) => {
    const id = `pn-${dev.id}-quiet`;
    const held = P.quiet[dev.id] || null;  // what is typed and not kept yet
    const on = !!q;
    const sw = hk("button", { type: "button", role: "switch", class: "pn-switch", "aria-checked": on ? "true" : "false", "aria-labelledby": `${id}-n`, "aria-describedby": `${id}-h`, "data-key": id },
      hk("span", { class: "pn-text" }, hk("span", { class: "set-name", id: `${id}-n`, textContent: "Quiet hours" }),
        hk("span", { class: "set-help", id: `${id}-h`, textContent: on ? `From ${q.from} to ${q.to}, every notice arrives quietly, with no sound.` : "Every notice arrives quietly, with no sound, between two times." })),
      hk("span", { class: `switch ${on ? "on" : ""}`, "aria-hidden": "true" }));
    sw.onclick = () => { delete P.quiet[dev.id]; save(dev, { quiet: on ? null : { from: "22:30", to: "07:30" } }, sw); };
    if (!on) return sw;
    const field = (which, label) => {
      const f = hk("input", { type: "text", class: "inp pn-time", inputmode: "numeric", maxlength: "5", autocomplete: "off", spellcheck: false, "aria-label": label, placeholder: which === "from" ? "22:30" : "07:30",
        "data-key": `${id}-${which}`, value: held ? held[which] : q[which] });
      f.addEventListener("input", () => { P.quiet[dev.id] = { ...(P.quiet[dev.id] || q), [which]: f.value }; });
      f.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); keep(); } });
      return f;
    };
    const keep = () => {
      const now = P.quiet[dev.id] || q;
      const okTime = (t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t);
      if (!okTime(now.from) || !okTime(now.to)) { P.said[dev.id] = { text: "Write the hours as 22:30 and 07:30.", bad: true }; draw(); return; }
      save(dev, { quiet: { from: now.from, to: now.to } }, keepBtn).then((ok) => { if (ok) delete P.quiet[dev.id]; draw(); });
    };
    const keepBtn = hk("button", { type: "button", class: "btn", "data-key": `${id}-keep` }, "Keep these hours");
    keepBtn.onclick = keep;
    return hk("div", { class: "pn-quiet" }, sw, hk("div", { class: "pn-hours" }, hk("span", { textContent: "From" }), field("from", "Quiet from"), hk("span", { textContent: "to" }), field("to", "Quiet until"), keepBtn));
  };
  const save = async (dev, change, button) => {
    try {
      const got = await call("PUT", `/api/push/devices/${encodeURIComponent(dev.id)}/prefs`, change);
      const d = P.data && (P.data.devices || []).find((x) => x.id === dev.id);
      if (d) d.prefs = got.prefs;
      delete P.said[dev.id];  // the switch says it
      draw();
      return true;
    } catch (e) {
      if (e.data && e.data.unpaired) return false;  // the shared line under the row says why (ui/access.js)
      P.said[dev.id] = { text: e.message, bad: true };
      draw();
      return false;
    }
  };
  const sendTest = async (dev, button) => {
    if (button.getAttribute("aria-disabled") === "true") return;
    P.said[dev.id] = { text: "Sending…", bad: false };
    draw();
    try {
      const got = await call("POST", "/api/push/test", { device: dev.id });
      P.said[dev.id] = got.ok ? { text: "Sent", bad: false } : { text: got.error || NO_ANSWER_, bad: true };
    } catch (e) {
      if (e.data && e.data.unpaired) { delete P.said[dev.id]; draw(); return; }
      P.said[dev.id] = { text: e.message, bad: true };
    }
    draw();
    fresh(true);
  };

  window.hubPush = { section, refresh: () => fresh(true) };  // refresh: a look now (the browser check's "poll")
})();
