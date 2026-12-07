// The admin page (docs/phase_12_hosted_labeler.md, "Contributors"; maintainer, 2026-12-07):
// the catch rate, each contributor's numbers, every alert and every scored plant, from
// GET /api/admin/stats. The server checks the caller is an admin (403 otherwise) and never
// sends a gold answer. Sign-in is the labeling screen's (auth.js): Firebase keeps it per
// origin, so a maintainer signed in there is signed in here; locally the dev stub's id.

import { setup } from "./auth.js";

const SIGNS = /^[՛՜՞]+/; // as app.js: a changed accent at a span's start is marked apart
const $ = (id) => document.getElementById(id);
let AUTH = null;
let DATA = null;
let ONLY = null; // a contributor id: show only their alerts and plants

async function api(path) {
  const r = await fetch(path, { headers: await AUTH.headers() });
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  return { status: r.status, data };
}

function detail(r) {
  // the server's reason: a string, or FastAPI's list of validation errors
  const d = r.data && r.data.detail;
  if (Array.isArray(d)) return d.map((e) => e.msg || JSON.stringify(e)).join("; ");
  return d || `The server said ${r.status}.`;
}

function say(text) {
  $("msg").textContent = text;
  $("msg").hidden = !text;
}

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined));
  return e;
}

// a table row: each cell a <td> already, or its contents
const row = (...cells) => el("tr", {}, ...cells.map((c) =>
  (c instanceof Node && c.tagName === "TD" ? c : el("td", {}, c ?? "–"))));
const num = (v) => el("td", { class: "num" }, v === null || v === undefined ? "–" : String(v));
const pct = (v, digits = 1) => (v === null || v === undefined ? "–" : `${(100 * v).toFixed(digits)}%`);
const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined,
  { dateStyle: "short", timeStyle: "short" }) : "–");

function duration(seconds) {
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

function page(p, number) {
  return p === null || p === undefined ? "–" : `p${p}` + (number ? ` (${number})` : "");
}

function marked(text, pos, span) {
  // `text` with the changed span marked (a caret where something was left out), as the
  // end-of-page reveal shows it.
  const out = el("div", { class: "armenian" });
  const s = span || "‸";
  const lead = s.match(SIGNS)?.[0] ?? "";
  const marks = [[lead, "sign"], [s.slice(lead.length), ""]]
    .filter(([part]) => part)
    .map(([part, cls]) => el("mark", cls ? { class: cls } : {}, part));
  out.append(text.slice(0, pos), ...marks, text.slice(pos + (span || "").length));
  return out;
}

function only(id) {
  // show only this person's alerts and plants (null: everyone); kept in the URL's hash
  ONLY = id;
  history.replaceState(null, "", id === null ? location.pathname : `#c${id}`);
  lists();
}

function personLink(id, label) {
  if (id === null || id === undefined) return label || "–";
  const b = el("button", { class: "link" }, label);
  b.addEventListener("click", () => only(id));
  return b;
}

// --- the sections ----------------------------------------------------------------------

function catchRate(d) {
  $("alpha").value = String(d.alpha);
  $("alpha-from").textContent = d.alpha_from === "plan"
    ? "the audit plan's α per look (the bound's)" : "as typed";
  const tb = $("catch-rate").tBodies[0];
  tb.replaceChildren();
  const cr = d.catch_rate;
  for (const [name, s] of Object.entries(cr.strata)) {
    tb.append(row(name, num(s.plants), num(s.caught), num(pct(s.c)), num(pct(s.c_lower, 2)),
      num(s.lines), num(s.placed), num(pct(s.realized_rate, 2)), num(s.skipped)));
  }
  const p = cr.pooled;
  const pooled = row(el("td", {}, "pooled", el("span", { class: "role" }, "information only; no bound uses it")), num(p.plants), num(p.caught), num(pct(p.c)), num(pct(p.c_lower, 2)),
    "", "", "", "");
  pooled.className = "pooled";
  tb.append(pooled);
  $("bound").textContent = cr.c_lower_min === null
    ? "none yet (a stratum has no plants)" : pct(cr.c_lower_min, 2);
}

function people(d) {
  const tb = $("people").tBodies[0];
  tb.replaceChildren();
  for (const c of d.contributors) {
    const name = personLink(c.id, `${c.first_name} ${c.last_name || ""}`.trim());
    const who = el("td", {}, name, el("span", { class: "role" }, c.role + (c.disabled ? ", disabled" : "")));
    const recent = num(c.recent.plants ? `${c.recent.misses} of ${c.recent.plants}` : "–");
    recent.title = `misses among the last ${c.recent.window} checked plants; ${c.recent.alert_at} alert`;
    if (c.recent.misses >= c.recent.alert_at) recent.classList.add("bad");
    const gold = num(c.gold.lines ? `${c.gold.agree} of ${c.gold.lines}` : "–");
    if (c.gold.agree < c.gold.lines) gold.classList.add("bad");
    const alerts = num(c.alerts);
    if (c.alerts) alerts.classList.add("bad");
    tb.append(row(who, num(c.pages_done), num(c.releases), num(c.lines), num(duration(c.seconds)),
      num(c.plants.scored), num(c.plants.caught), num(c.plants.missed), num(c.plants.not_checked),
      num(pct(c.plants.c)), recent, gold, alerts, when(c.last_save)));
  }
}

function lists() {
  const name = ONLY === null ? null : DATA.contributors.find((c) => c.id === ONLY)?.first_name;
  $("filter").hidden = ONLY === null;
  $("filter-name").textContent = name || "";
  const mine = (x) => ONLY === null || x.contributor === ONLY;

  const alerts = DATA.alerts.filter(mine);
  $("alerts-count").textContent = String(alerts.length);
  const ta = $("alerts").tBodies[0];
  ta.replaceChildren();
  for (const a of alerts) {
    const { claim, region, ...rest } = a.detail;
    const detail = Object.entries(rest).map(([k, v]) => `${k} ${JSON.stringify(v)}`).join(", ");
    const kind = el("td", { class: "kind" }, a.kind);
    ta.append(row(when(a.at), kind, personLink(a.contributor, a.first_name), page(a.page, a.page_number),
      el("td", { class: "id" }, a.line_id || "–"), detail + (claim ? ` (claim ${claim})` : "")));
  }
  if (!alerts.length) ta.append(row(el("td", { colspan: "6", class: "empty" }, "No alerts.")));

  const plants = DATA.plants.filter(mine);
  const found = plants.filter((p) => p.found === true).length;
  const slipped = plants.filter((p) => p.found === false).length;
  $("plants-count").textContent = `${plants.length}: ${found} found, ${slipped} slipped by, `
    + `${plants.length - found - slipped} not checked`;
  const tp = $("plants").tBodies[0];
  tp.replaceChildren();
  for (const p of plants) {
    const result = p.found === true ? el("td", { class: "ok" }, "found ✓")
      : p.found === false ? el("td", { class: "bad" }, "slipped by")
      : el("td", { class: "muted" }, `not checked (${p.status})`);
    const texts = el("td", { class: "texts" }, marked(p.shown, p.pos, p.planted),
      marked(p.original, p.pos, p.was));
    const type = el("td", {}, p.type, el("span", { class: "role" }, `${p.stratum}, ${p.source}, pass ${p.pass}`));
    tp.append(row(when(p.at), p.first_name, page(p.page, p.page_number),
      el("td", { class: "id" }, p.line_id), type, result, texts));
  }
  if (!plants.length) tp.append(row(el("td", { colspan: "7", class: "empty" }, "No scored plants yet.")));
}

// --- loading ---------------------------------------------------------------------------

async function load(alpha) {
  const q = alpha ? `?alpha=${encodeURIComponent(alpha)}` : "";
  const r = await api(`/api/admin/stats${q}`);
  $("alpha-section").hidden = r.status === 401 || r.status === 403;
  if (r.status === 401) return say("Sign in on the labeling page first, then come back.");
  if (r.status === 403) return say("This page is for admins.");
  if (r.status !== 200) return say(detail(r));
  say("");
  DATA = r.data;
  catchRate(DATA);
  people(DATA);
  lists();
  $("stats").hidden = false;
}

async function main() {
  try {
    AUTH = await setup();
  } catch (e) {
    return say(String(e.message || e));
  }
  const uid = await AUTH.ready();
  if (!uid) return say("Sign in on the labeling page first, then come back.");
  $("who").textContent = AUTH.mode === "dev" ? `dev: ${uid}` : "";
  $("alpha-form").addEventListener("submit", (e) => { e.preventDefault(); load($("alpha").value.trim()); });
  $("filter-clear").addEventListener("click", () => only(null));
  const m = location.hash.match(/^#c(\d+)$/);
  if (m) ONLY = Number(m[1]);
  await load(null);
}

main();
