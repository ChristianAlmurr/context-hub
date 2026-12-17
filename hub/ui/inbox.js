// ── The inbox (feature_inbox): everything that waits on you, in one list you can clear ──
// What needs you (a question, a permission, an error, what a dream left) and the finished turns you haven't looked at.
// It is no second list: its rows are Home's (waitingRows and finishedNow in app.js), a question is answered in place by
// Home's own sheet (needsList), a finish is Home's row with Mark read. A bell on the sidebar's top row carries the one
// count of the sidebar and opens it as a panel over the sidebar; on a phone the bottom bar's Inbox does, as a sheet. With
// the bell there, the sidebar's foot card and Home's count in the sidebar step aside. Opening a session reads it, as ever.
// A classic script after app.js: it uses app.js's helpers, and app.js reaches it through window.hubInbox.
(() => {
  const FILTERS = [["all", "All"], ["needs", "Needs you"], ["finished", "Finished"], ["errors", "Errors"]];
  const unread = () => finishedNow().filter((s) => !isRead(s));
  const kindOf = (row) => row.state === "error" ? "errors" : "needs";
  // Counted as Home counts (homeNeeds: every dream question, though the list shows a project's first with "n more").
  const counts = () => {
    const waiting = homeNeeds(), fin = unread().length, errors = waitingRows().filter((r) => kindOf(r) === "errors").length;
    return { all: waiting + fin, needs: waiting - errors, finished: fin, errors, loud: waiting > 0 };
  };
  const words = (c) => [c.needs ? `${c.needs} ${c.needs === 1 ? "needs" : "need"} you` : "", c.errors ? countOf(c.errors, "error") : "", c.finished ? `${c.finished} finished` : ""].filter(Boolean).join(", ");
  const labelOf = (c) => c.all ? `Inbox, ${words(c)}` : "Inbox, nothing waits on you";

  // ── The bell: a quiet glyph; a number only when something waits, rose while anything needs you or failed ──
  const paintBell = (button, c = counts()) => {
    const n = c.all > 99 ? "99+" : String(c.all), had = button.querySelector(".inbox-n");
    button.setAttribute("aria-label", labelOf(c));
    button.setAttribute("aria-expanded", panel ? "true" : "false");
    button.classList.toggle("on", !!panel);
    if (!c.all) { if (had) had.remove(); return button; }
    const badge = had || button.appendChild(h("span", { class: "inbox-n", "aria-hidden": "true" }));
    badge.textContent = n;
    badge.classList.toggle("loud", c.loud);
    return button;
  };
  const bell = (cls = "") => inboxOn() ? paintBell(h("button", { type: "button", class: `inbox-bell ${cls}`, "data-key": "inbox", "data-label": "Inbox", "aria-haspopup": "dialog", onclick: (e) => toggle(e.currentTarget) }, uiIcon("bell"))) : null;

  // ── The panel ──
  let panel = null;
  const close = (refocus = true) => {
    if (!panel) return;
    const { el, needs, from } = panel;
    panel = null;
    needs.leave();
    el.remove();
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("keydown", lost, true);
    paintBells();
    if (typeof drawPhoneBar === "function") drawPhoneBar();
    if (refocus) { const to = from && from.isConnected ? from : document.querySelector('[data-key="inbox"], [data-key="pb:inbox"]'); if (to && to.offsetParent) to.focus({ preventScroll: true }); }
  };
  // A button that went (Mark read, the last of a kind) leaves the focus on the page: Esc still closes, Tab comes back in.
  const lost = (e) => {
    if (!panel || (document.activeElement && document.activeElement !== document.body)) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") { e.preventDefault(); panel.el.focus({ preventScroll: true }); }
  };
  const away = (e) => { if (panel && !panel.el.contains(e.target) && !e.target.closest('[data-key="inbox"], [data-key="pb:inbox"], .popup, dialog, #toast')) close(false); };
  const place = () => {
    if (!panel) return;
    const el = panel.el;
    el.classList.toggle("sheet", phone.matches);
    if (phone.matches) {  // a sheet that sits on the bottom bar, so the Inbox tab stays in reach to close it
      const bar = document.getElementById("phone-bar"), foot = bar && !bar.hidden && bar.offsetHeight ? innerHeight - bar.getBoundingClientRect().top : 0;
      el.style.left = el.style.top = el.style.width = ""; el.style.bottom = `${Math.max(0, Math.round(foot))}px`; el.style.maxHeight = `${Math.round((innerHeight - foot) * 0.85)}px`;
      return;
    }
    el.style.bottom = "";
    // Over the sidebar, under its top row, whichever side it sits on; on a narrow window it keeps 8px from each edge.
    const s = side.getBoundingClientRect(), w = Math.min(400, innerWidth - 16), top = Math.max(8, Math.round(s.top + 44));
    const left = sidebarAt() === "right" ? Math.max(8, Math.min(innerWidth - w - 8, s.right - w - 8)) : Math.max(8, Math.min(innerWidth - w - 8, s.left + 8));
    el.style.width = `${w}px`; el.style.left = `${left}px`; el.style.top = `${top}px`; el.style.maxHeight = `${innerHeight - top - 12}px`;
  };
  const open = (from) => {
    if (panel || !inboxOn()) return;
    const title = h("h2", { id: "inbox-title", textContent: "Inbox" }), acts = h("span", { class: "inbox-acts" });
    const closeBtn = h("button", { type: "button", class: "icon", "data-key": "inbox-close", "aria-label": "Close the inbox", title: "Close (esc)", onclick: () => close() }, uiIcon("close"));
    const chips = h("div", { class: "inbox-chips", role: "group", "aria-label": "Show" }), list = h("div", { class: "inbox-list" });
    const empty = h("p", { class: "inbox-empty", role: "status" }), done = h("div", { class: "hm-needs inbox-done", role: "group", "aria-label": "Finished" });
    const el = h("div", { class: "inbox-panel", role: "dialog", "aria-labelledby": "inbox-title", tabindex: "-1" }, h("div", { class: "inbox-head" }, title, acts, closeBtn), chips, list, empty);
    const needs = needsList({ redraw: () => draw() });
    list.append(needs.el, done);
    panel = { el, needs, from, filter: "all", chips, acts, done, empty, row_: rowKeeper(), sig: "" };
    el.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !isTyping(e.target)) { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (e.key === "Tab") {  // the focus stays in the panel while it is open
        const all = [...el.querySelectorAll("a[href], button, textarea, input, [tabindex='0']")].filter((x) => x.offsetParent && !x.disabled);
        if (!all.length) return;
        if (e.shiftKey && document.activeElement === all[0]) { e.preventDefault(); all[all.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === all[all.length - 1]) { e.preventDefault(); all[0].focus(); }
      }
    });
    document.body.append(el);
    place();
    draw();
    paintBells();
    if (typeof drawPhoneBar === "function") drawPhoneBar();
    if (!stillMotion() && el.animate) el.animate([{ opacity: 0, transform: phone.matches ? "translateY(12px)" : "translateY(-6px)" }, { opacity: 1, transform: "none" }], { duration: 160, easing: "cubic-bezier(.23, 1, .32, 1)" });
    setTimeout(() => document.addEventListener("pointerdown", away, true), 0);
    document.addEventListener("keydown", lost, true);
    const first = el.querySelector(".inbox-chips button.on, .hm-wait .q-t, .rv-row .q-t, [data-key='inbox-close']");
    (phone.matches ? el : first || el).focus({ preventScroll: true });
  };
  const toggle = (from) => { if (panel) close(); else open(from); };

  // A finish here goes to its session, which reads it: in its pane if one shows it, split in beside if there is room.
  const finishedRowEl = (row) => calmRow({ ...row, open: () => { close(false); openWaiting(row.sid); } });
  const markAll = () => {
    const ids = unread().map((s) => s.id);
    if (!ids.length) return;
    setRead(ids, true);
    toast(ids.length === 1 ? "Marked read" : `Marked ${ids.length} read`);
    render();
  };
  const draw = () => {
    if (!panel) return;
    if (!inboxOn()) { close(false); return; }
    const p = panel, c = counts();
    if (p.filter !== "all" && !c[p.filter]) p.filter = "all";  // a filter left with nothing goes back to all
    const kinds = FILTERS.filter(([k]) => k !== "all" && c[k]);
    const sig = JSON.stringify([p.filter, c]);
    if (sig !== p.sig) {
      p.sig = sig;
      const focus = p.chips.contains(document.activeElement) ? document.activeElement.dataset.key : "";
      fill(p.chips, kinds.length > 1 ? FILTERS.filter(([k]) => k === "all" || c[k]).map(([k, word]) => h("button", { type: "button", class: p.filter === k ? "on" : "", "aria-pressed": p.filter === k ? "true" : "false", "data-key": `inbox-f:${k}`,
        onclick: () => { p.filter = k; draw(); } }, h("span", { textContent: word }), h("span", { class: "n", textContent: c[k] }))) : null);
      p.chips.hidden = kinds.length < 2;
      if (focus) { const again = p.chips.querySelector(`[data-key="${focus}"]`); if (again) again.focus({ preventScroll: true }); }
      fill(p.acts, c.finished ? h("button", { type: "button", class: "rv-link", "data-key": "inbox-read-all", textContent: "Mark all read", onclick: markAll }) : null);
    }
    const show = (k) => p.filter === "all" || p.filter === k;
    p.needs.draw(waitingRows().filter((r) => show(kindOf(r))));
    const keep = (row) => p.row_(row.nav, calmFacts(row), () => finishedRowEl(row));
    const finished = show("finished") ? unread().map((s) => finishedRow(s, (row) => { setRead([row.sid], true); toast("Marked read"); render(); })).sort((a, b) => (b.at || 0) - (a.at || 0)) : [];
    arrange(p.done, finished.map(keep));
    p.done.hidden = !finished.length;
    const nothing = !c.all;
    p.empty.hidden = !nothing;
    p.empty.textContent = nothing ? "Nothing waits on you." : "";
    place();
  };

  // Every bell on the page follows the counts in place, so a poll never rebuilds what is under the pointer.
  const paintBells = () => { const c = counts(); document.querySelectorAll(".inbox-bell").forEach((b) => paintBell(b, c)); };
  addEventListener("resize", () => place());
  addEventListener("hashchange", () => close(false));
  window.hubInbox = {
    bell, open, close, toggle, counts, labelOf,
    isOpen: () => !!panel,
    draw() { paintBells(); draw(); },
  };
})();
