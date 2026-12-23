// What the labeling screen and the admin page share around their content (the UX redesign;
// maintainer, 2026-12-23: D1, D4, D6, D10): the top bar's account menu, the admin badge,
// sections that remember whether they are open, one pager for every list paged on the
// client, and tables that stack as cards on a phone. A module both pages import, as
// marks.js and lines.js are (the CSP allows scripts from the site only). Styles are in
// chrome.css; nothing here sets a style.

export const $ = (id) => document.getElementById(id);

export function el(tag, attrs = {}, ...children) {
  // An element with its attributes (`class` as the class name) and its children; null and
  // undefined children are skipped.
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}

export const plural = (n, noun) => `${n.toLocaleString()} ${noun}${n === 1 ? "" : "s"}`;

// --- the top bar -------------------------------------------------------------------------

export function wireTopbar() {
  // The account menu (a <details>): Esc closes it and gives the focus back to its summary,
  // a click outside it or on one of its items closes it.
  const menu = $("account");
  if (!menu) return;
  menu.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && menu.open) {
      e.preventDefault();
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });
  document.addEventListener("click", (e) => {
    if (menu.open && !menu.contains(e.target)) menu.open = false;
  });
  for (const item of menu.querySelectorAll(".menu button, .menu a")) {
    item.addEventListener("click", () => { menu.open = false; });
  }
}

export const QUEUE_CAP = 200; // claims.admin_queue's limit: the lines GET /api/admin/queue sends

export function attentionCount(n) {
  // "29 lines need your attention" (GET /api/admin/queue's length, which stops at its cap)
  const many = n >= QUEUE_CAP ? `${QUEUE_CAP}+ lines` : plural(n, "line");
  return `${many} need${n === 1 ? "s" : ""} your attention`;
}

export function adminBadge(n) {
  // The top bar's Admin link: how many lines wait for an admin, as a badge, and in its name.
  const badge = $("nav-badge");
  const link = $("nav-admin");
  if (!badge || !link) return;
  badge.hidden = !n;
  badge.textContent = n ? (n >= QUEUE_CAP ? `${QUEUE_CAP}+` : String(n)) : "";
  if (n) link.setAttribute("aria-label", `Admin: ${attentionCount(n)}`);
  else link.removeAttribute("aria-label");
}

// --- sections that remember (D4) ---------------------------------------------------------

export function remember(details, uid) {
  // A <details class="fold"> keeps its open state per person and device, in localStorage
  // under labeler.fold.<uid>.<id>; until it is toggled, its markup's default holds (action
  // items open, reference panels closed).
  if (!uid || !details.id || details.dataset.remembered === uid) return;
  details.dataset.remembered = uid;
  const key = `labeler.fold.${uid}.${details.id}`;
  const was = localStorage.getItem(key);
  if (was !== null) details.open = was === "1";
  details.addEventListener("toggle", () => {
    if (details.dataset.remembered === uid) localStorage.setItem(key, details.open ? "1" : "0");
  });
}

export function rememberAll(uid, root = document) {
  for (const d of root.querySelectorAll("details.fold")) remember(d, uid);
}

// --- the pager (D6, phase 1: on the client) ----------------------------------------------

export class Pager {
  // One list's rows, `size` to a page: "11–20 of 300" in a live region, and Newer / Older
  // (Previous / Next in page order). A page change draws the rows and moves the focus to
  // the list's heading, so a keyboard or a screen reader lands on the new rows. `render`
  // gets the page's rows and the index of its first.
  constructor(root, { heading, size, noun, render, labels = ["Newer", "Older"] }) {
    this.heading = heading;
    this.size = size;
    this.noun = noun;
    this.render = render;
    this.rows = [];
    this.at = 0;
    this.range = el("span", { class: "range", "aria-live": "polite" });
    this.prev = el("button", { type: "button" });
    this.next = el("button", { type: "button" });
    this.prev.addEventListener("click", () => this.turn(-1));
    this.next.addEventListener("click", () => this.turn(1));
    this.buttons = el("span", { class: "btns" }, this.prev, this.next);
    root.classList.add("pager");
    root.replaceChildren(this.range, this.buttons);
    this.labels(...labels);
  }

  labels(back, on) {
    // the buttons' words, with the list's noun in their names ("Older alerts")
    this.prev.replaceChildren(el("span", { "aria-hidden": "true" }, "‹ "), back);
    this.next.replaceChildren(on, el("span", { "aria-hidden": "true" }, " ›"));
    this.prev.setAttribute("aria-label", `${back} ${this.noun}`);
    this.next.setAttribute("aria-label", `${on} ${this.noun}`);
  }

  set(rows, { keep = false } = {}) {
    // New rows (a filter, a sort, a reload): back to the first page, unless `keep`
    this.rows = rows;
    if (!keep) this.at = 0;
    this.draw(false);
  }

  resize(size) {
    if (size === this.size) return;
    this.size = size;
    this.at = Math.floor(this.at / size) * size;
    this.draw(false);
  }

  turn(d) {
    this.at = Math.max(0, this.at + d * this.size);
    this.draw(true);
  }

  draw(focus) {
    const n = this.rows.length;
    this.at = Math.min(this.at, Math.max(0, Math.floor((n - 1) / this.size) * this.size));
    const end = Math.min(this.at + this.size, n);
    this.render(this.rows.slice(this.at, end), this.at);
    this.range.textContent = n ? `${(this.at + 1).toLocaleString()}–${end.toLocaleString()} `
      + `of ${n.toLocaleString()}` : "";
    this.buttons.hidden = n <= this.size;
    this.prev.disabled = this.at === 0;
    this.next.disabled = end >= n;
    if (focus && this.heading) {
      this.heading.setAttribute("tabindex", "-1");
      this.heading.focus();
    }
  }
}

// --- tables on a phone (D10) -------------------------------------------------------------

export function stackLabels(table) {
  // A table.stack shows each row as a card on a phone: each cell is labelled by its
  // column's header (data-h, shown by chrome.css), read from the table's head.
  const heads = [...table.tHead.rows[0].cells].map((c) => c.textContent.trim());
  for (const tr of table.tBodies[0].rows) {
    [...tr.cells].forEach((td, i) => {
      if (td.colSpan === 1 && heads[i]) td.dataset.h = heads[i];
    });
  }
}

// --- times ---------------------------------------------------------------------------------

export function ago(iso, now = new Date()) {
  // "today, 12:15 PM", "yesterday, 3:02 PM", "3 days ago", else the date: by calendar day
  const t = new Date(iso);
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(t)) / 864e5);
  const time = t.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (days <= 0) return `today, ${time}`;
  if (days === 1) return `yesterday, ${time}`;
  if (days < 7) return `${days} days ago`;
  return t.toLocaleDateString(undefined, t.getFullYear() === now.getFullYear()
    ? { month: "short", day: "numeric" } : { year: "numeric", month: "short", day: "numeric" });
}
