// The admin page (docs/phase_12_hosted_labeler.md, "Contributors"; maintainer,
// 2026-12-07), one view at a time by the URL's hash under a section nav (the UX redesign,
// maintainer, 2026-12-23: D2):
// - #overview: the lines needing an admin (GET /api/admin/queue), the catch rate, both
//   readings wrong on the pick screen ("R1 design", Part 2(a)), real errors there (the
//   grown checks, Part 3) and the accuracy panel
//   (accuracy.js, GET /api/admin/accuracy), each a section that folds (D4);
// - #people: each contributor's numbers; #people/<id> one person: every number of theirs,
//   their trust and role with their controls and changes, and their practice attempts
//   (GET and POST /api/admin/contributors/{id}/practice, …/trust and …/role). The old
//   #c<id>, which the alert emails link, opens it;
// - #alerts and #plants: every alert, repeats grouped (D7), and every scored plant, with
//   filters, paged on the client (D6);
// - #typos: the typos marked in the print and the verdicts on them (GET and POST
//   /api/admin/typos; "Typos in the print"), loaded when the view first opens;
// - #tools: the working snapshot, and a done line corrected by a report the admin then
//   decides (POST /api/admin/lines/{id}/reports), or marks Not text (…/not-text).
// The numbers come from one GET /api/admin/stats. The server checks the caller is an admin
// (403 otherwise) and never sends a gold answer. Sign-in is the labeling screen's (auth.js): Firebase keeps it per origin,
// so a maintainer signed in there is signed in here; locally the dev stub's id.

import { setup } from "./auth.js";
import { marked } from "./marks.js";
import { LINE_MAX, NOTE_MAX } from "./limits.js";
import { cutLine, loadImage, viewFor } from "./lines.js";
import { $, Pager, QUEUE_CAP, adminBadge, attentionCount, el, plural, rememberAll, stackLabels,
  wireTopbar } from "./chrome.js";
import { accuracyPanel } from "./accuracy.js";

let AUTH = null;
let DATA = null;
let ONLY = null; // the person shown (#people/<id>), or null
let ALPHA = null; // the α typed in, or null for the plan's
let PERSON_BOOK = null; // the book person() shows the trust on, which the trust control sets

async function api(path, { method = "GET", body } = {}) {
  const headers = await AUTH.headers();
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(path, { method, headers,
    body: body === undefined ? undefined : JSON.stringify(body) });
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
  // a PDF page of the book shown and its printed number, the number named with its part in
  // a book with two paginations (GET /api/admin/stats' `parts`: the Ճաշոց's; maintainer,
  // 2026-12-23): "p101 (Part 1, 95)"
  if (p === null || p === undefined) return "–";
  const part = (DATA?.parts || []).find(([first, last]) => first <= p && p <= last);
  return `p${p}` + (number ? ` (${part ? `${part[2]}, ` : ""}${number})` : "");
}

function personLink(id, label) {
  // a person's name, linking their view (#people/<id>)
  if (id === null || id === undefined) return label || "–";
  return el("a", { href: `#people/${id}` }, label);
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
  $("catch-body").hidden = false;
  // folded, the summary says each stratum's ĉ and the bound's c_L
  $("catch-sum").textContent = Object.entries(cr.strata).map(([n, x]) => `${n} ${pct(x.c)}`)
    .concat([`bound c_L ${cr.c_lower_min === null ? "none yet" : pct(cr.c_lower_min, 2)}`])
    .join(" · ");
}

function bothWrong(d) {
  // Part 2(a)'s counts and the rule's reading (admin.both_wrong): does the pick screen
  // need a whole-line confirm?
  const b = d.both_wrong;
  $("both-wrong-count").textContent = `${b.undone} of ${b.plants} undone`;
  $("both-wrong-limits").textContent = b.plants
    ? `(ĉ ${pct(b.undone / b.plants)}; limits ${pct(b.lower)} to ${pct(b.upper)})` : "(no plant yet)";
  const reading = $("both-wrong-reading");
  reading.textContent = { needed: "a confirm is needed", "not needed": "no confirm is needed",
    "collect more": "collect more" }[b.reading] || b.reading;
  reading.className = { needed: "needed", "not needed": "not-needed" }[b.reading] || "collect";
  $("both-sum").textContent = `${b.undone} of ${b.plants} undone · the rule reads ${reading.textContent}`;
  $("both-wrong-detail").textContent = `Of the undone, ${b.typed_first} typed at the first save, `
    + `${b.picked_first} picked and then corrected. Plants kept on ${b.kept_pages} of ${b.pages} `
    + `done pages. Checks in the queue (known-answer items, typed or kept): ${b.known.undone} of `
    + `${b.known.plants} undone. One-option lines, outside the rule: ${b.single.undone} of `
    + `${b.single.plants} undone.`;
}

function grownChecks(d) {
  // Part 3's grown checks (admin.grown): real errors on the pick screen, set against the
  // planted checks of the same weeks, with every answer below for the maintainer to look at
  const g = d.grown;
  const p = g.planted;
  $("grown-count").textContent = `${g.matched} of ${g.answered} matched`
    + ` on ${plural(g.lines, "line")} (${g.answered} of the ${g.target} answers wanted)`;
  $("grown-limits").textContent = g.answered
    ? `(ĉ ${pct(g.matched / g.answered)}; upper limit ${pct(g.upper)})` : "(no answer yet)";
  const reading = $("grown-reading");
  reading.textContent = g.reading;
  reading.className = { "plants easier": "easier", "not shown": "not-shown" }[g.reading] || "collect";
  $("grown-sum").textContent = `${g.matched} of ${g.answered} matched · ${g.reading}`;
  $("grown-detail").textContent = `Planted checks of the same weeks (answered by the `
    + `${plural(p.deciders, "decider")} with a grown check answered, each from when their first `
    + `was drawn): ${p.undone} of ${p.checks} undone, ĉ ${pct(p.c)}. `
    + `Pass A's pooled ĉ: ${pct(g.pass_a_c)}.`
    + (g.left_out ? ` Left out, withdrawn as wrong: ${g.left_out}.` : "");
  const tb = $("grown-items").tBodies[0];
  tb.replaceChildren(...g.items.map((i) => row(
    when(i.at), i.line_id, personLink(i.contributor, i.first_name),
    el("td", { class: "texts" }, el("span", { class: "role" }, "save"),
      el("div", { class: "armenian" }, i.save), el("span", { class: "role" }, "answer"),
      el("div", { class: "armenian answer" }, i.answer)),
    el("td", { class: i.matched ? "ok" : "bad" }, (i.matched ? "matched" : "missed")
      + (i.picked ? ", picked" : ", typed") + (i.withdrawn ? ` (withdrawn: ${i.withdrawn})` : "")),
    num(i.distance), num(i.nearest), num(i.seconds === null ? null : i.seconds.toFixed(1)))));
  if (!g.items.length) tb.append(row(el("td", { colspan: 8, class: "empty" }, "No grown check answered yet.")));
  stackLabels($("grown-items"));
}

const NUMBERS = new Map(); // contributor id → [[column, value]]: the person view's list (D9)

function cellText(td) {
  // a cell's words, its parts joined: "trained, since 12/23/26"
  return [...td.childNodes].map((n) => n.textContent.trim()).filter(Boolean).join(", ");
}

function people(d) {
  const tb = $("people").tBodies[0];
  tb.replaceChildren();
  NUMBERS.clear();
  const heads = [...$("people").tHead.rows[0].cells].map((c) => c.textContent.trim());
  for (const c of d.contributors) {
    const name = personLink(c.id, `${c.first_name} ${c.last_name || ""}`.trim());
    const who = el("td", {}, name, el("span", { class: "role" }, c.role + (c.disabled ? ", disabled" : "")));
    // admins never practise: their trust doesn't gate them
    const trust = c.role === "admin"
      ? el("td", { class: "trust admin" }, "–", el("span", { class: "role" }, "admins aren't gated"))
      : el("td", { class: `trust ${c.trust}` }, c.trust,
        el("span", { class: "role" }, `since ${when(c.trust_at)}`));
    const recent = num(c.recent.plants ? `${c.recent.misses} of ${c.recent.plants}` : "–");
    recent.title = `misses among the last ${c.recent.window} checked plants; ${c.recent.alert_at} alert`;
    if (c.recent.misses >= c.recent.alert_at) recent.classList.add("bad");
    const gold = num(c.gold.lines ? `${c.gold.agree} of ${c.gold.lines}` : "–");
    if (c.gold.agree < c.gold.lines) gold.classList.add("bad");
    const alerts = num(c.alerts);
    if (c.alerts) alerts.classList.add("bad");
    // known-answer items answered on the pick screen (admin.contributors: checks)
    const checks = num(c.checks.of ? `${c.checks.found} of ${c.checks.of}` : "–");
    if (c.checks.found < c.checks.of) checks.classList.add("bad");
    // the contributor agreement: the latest version accepted and when, and the credit choice
    const agreed = c.agreement
      ? el("td", {}, `v${c.agreement.version}`,
        el("span", { class: "role" }, `${when(c.agreement.agreed_at)}, ${c.credit ? "named" : "anonymous"}`))
      : el("td", { class: "bad" }, "not yet");
    // pages requeued after a failed check (labeler.requeue) are no longer done: said beside
    const done = num(c.requeued ? `${c.pages_done} (${c.requeued} requeued)` : c.pages_done);
    const tr = row(who, trust, agreed, done, num(c.releases), num(c.lines), num(duration(c.seconds)),
      num(c.plants.scored), num(c.plants.caught), num(c.plants.missed), num(c.plants.not_checked),
      num(pct(c.plants.c)), recent, gold, num(c.decisions), checks, alerts, when(c.last_save));
    NUMBERS.set(c.id, [...tr.cells].slice(1).map((td, i) => [heads[i + 1], cellText(td), td.className]));
    tb.append(tr);
  }
  $("n-people").textContent = String(d.contributors.length);
}

// --- alerts and plants: filtered, grouped, paged (D6, D7) --------------------------------

const PHONE = window.matchMedia("(max-width: 640px)");
const PAGE_SIZE = 25; // rows to a page on the admin page (D6, phase 1)
const PLANTS_PHONE = 10; // plants' rows are tall: fewer on a phone
const PAGERS = {};

function filterOptions(select, options) {
  // a filter's choices, the one chosen kept when it is still there
  const was = select.value;
  select.replaceChildren(select.options[0], ...options.map(([v, label]) => el("option", { value: v }, label)));
  select.value = options.some(([v]) => v === was) ? was : "";
}

function filters() {
  const names = DATA.contributors.map((c) => [String(c.id), `${c.first_name} ${c.last_name || ""}`.trim()]);
  filterOptions($("alerts-who"), names);
  filterOptions($("plants-who"), names);
  const kinds = [...new Set(DATA.alerts.map((a) => a.kind))].sort();
  filterOptions($("alerts-kind"), kinds.map((k) => [k, k]));
}

function grouped(alerts) {
  // A person's alerts of one kind as one row, the latest's, with how many and the first's
  // time: the plant-miss alert fires again on each new miss while its window holds, so most
  // of the list is repeats. In the newest-first order the route sends.
  const by = new Map();
  for (const a of alerts) {
    const k = `${a.contributor}|${a.kind}`;
    if (by.has(k)) by.get(k).all.push(a);
    else by.set(k, { ...a, all: [a] });
  }
  return [...by.values()];
}

function alertRow(a) {
  const { claim, region, ...rest } = a.detail;
  // a failed check's pages finished while provisional: as the page column shows a page
  const shown = (k, v) => k === "pages" && Array.isArray(v)
    ? v.map((x) => page(x.page, x.page_number)).join(" ") || "none" : JSON.stringify(v);
  const detail = Object.entries(rest).map(([k, v]) => `${k} ${shown(k, v)}`).join(", ");
  const n = a.all ? a.all.length : 1;
  const kind = el("td", { class: "kind" }, a.kind, n > 1 ? el("span", { class: "times" }, ` ×${n}`) : null,
    n > 1 ? el("span", { class: "role" }, `since ${when(a.all[n - 1].at)}`) : null);
  const tr = row(when(a.at), kind, personLink(a.contributor, a.first_name), page(a.page, a.page_number),
    el("td", { class: "id" }, a.line_id || "–"), detail + (claim ? ` (claim ${claim})` : ""));
  if (n > 1) tr.className = "group";
  return tr;
}

function alertsView(keep = false) {
  const who = $("alerts-who").value;
  const kind = $("alerts-kind").value;
  let alerts = DATA.alerts.filter((a) => (!who || String(a.contributor) === who) && (!kind || a.kind === kind));
  const shown = alerts.length;
  if ($("alerts-group").checked) alerts = grouped(alerts);
  $("alerts-count").textContent = shown === DATA.alerts.length ? String(shown)
    : `${shown} of ${DATA.alerts.length}`;
  $("n-alerts").textContent = String(DATA.alerts.length);
  PAGERS.alerts.set(alerts, { keep });
}

function drawAlerts(rows) {
  const ta = $("alerts").tBodies[0];
  ta.replaceChildren(...rows.map(alertRow));
  if (!rows.length) ta.append(row(el("td", { colspan: "6", class: "empty" }, "No alerts.")));
  stackLabels($("alerts"));
}

function plantRow(p) {
  const result = p.found === true ? el("td", { class: "ok" }, "found ✓")
    : p.found === false ? el("td", { class: "bad" }, "slipped by",
      // kept and marked as a typo in the print: still a miss (claims.typo_on_plant)
      p.typo_marked ? el("span", { class: "role" }, "marked as a typo") : null)
    : el("td", { class: "muted" }, `not checked (${p.status})`);
  // as the end-of-page reveal shows it: as shown, before the change, what to look for
  const texts = el("td", { class: "texts" }, marked(p.shown, p.pos, p.planted),
    marked(p.original, p.pos, p.was), el("div", { class: "note" }, p.note));
  // a practice plant has no claim, pass or stratum: its attempt instead; a known-answer
  // item on the pick screen has none of them
  const where = p.source === "practice" ? `practice, attempt ${p.attempt}`
    : p.source === "known" ? "a check in the queue (known-answer item)"
    : `${p.stratum}, ${p.source}, pass ${p.pass}`;
  const type = el("td", {}, p.type, el("span", { class: "role" }, where));
  return row(when(p.at), personLink(p.contributor, p.first_name), page(p.page, p.page_number),
    el("td", { class: "id" }, p.line_id), type, result, texts);
}

const RESULTS = { found: (p) => p.found === true, slipped: (p) => p.found === false,
  unchecked: (p) => p.found !== true && p.found !== false };

function plantsView(keep = false) {
  const who = $("plants-who").value;
  const result = RESULTS[$("plants-result").value];
  const source = $("plants-source").value;
  const plants = DATA.plants.filter((p) => (!who || String(p.contributor) === who)
    && (!result || result(p)) && (!source || p.source === source));
  const found = plants.filter((p) => p.found === true).length;
  const slipped = plants.filter((p) => p.found === false).length;
  $("plants-count").textContent = `${plants.length}: ${found} found, ${slipped} slipped by, `
    + `${plants.length - found - slipped} not checked`;
  $("n-plants").textContent = String(DATA.plants.length);
  PAGERS.plants.set(plants, { keep });
}

function drawPlants(rows) {
  const tp = $("plants").tBodies[0];
  tp.replaceChildren(...rows.map(plantRow));
  if (!rows.length) tp.append(row(el("td", { colspan: "7", class: "empty" }, "No scored plants.")));
  stackLabels($("plants"));
}

// --- the overview: what needs an admin, the key numbers ----------------------------------

const WHY = { "needs-review": "pativ", "bad-crop": "bad crop", invalid: "unlisted character" };
let QUEUE = null; // GET /api/admin/queue, or null when it didn't load

async function attention() {
  // The lines whose latest save needs an admin (a pativ, a bad crop, an unlisted
  // character), newest first, paged; their count on the top bar's badge and the Overview.
  const r = await api(`/api/admin/queue?book=${encodeURIComponent(DATA.book)}`);
  QUEUE = r.status === 200 ? r.data : null;
  const n = QUEUE ? QUEUE.length : 0;
  adminBadge(n);
  $("n-overview").hidden = !n;
  $("n-overview").textContent = n ? String(n) : "";
  $("attention-sum").textContent = !QUEUE ? "didn't load" : n
    ? `${attentionCount(n)}: ${[...new Set(QUEUE.map((q) => WHY[q.why] || q.why))].join(", ")}`
    : "nothing waits";
  PAGERS.attention.set(QUEUE || []);
  kpis();
}

function drawAttention(rows) {
  const tb = $("attention").tBodies[0];
  tb.replaceChildren(...rows.map((q) => row(when(q.at), el("td", { class: "id" }, q.line_id),
    WHY[q.why] || q.why, q.contributor, el("td", { class: "armenian" }, q.raw_text || q.text || "–"))));
  if (!rows.length) {
    tb.append(row(el("td", { colspan: "5", class: "empty" },
      QUEUE ? "Nothing needs your attention." : "The lines didn't load.")));
  }
  stackLabels($("attention"));
}

function kpis() {
  // The overview's few numbers, each linking where it is listed.
  const week = Date.now() - 7 * 864e5;
  const recent = DATA.alerts.filter((a) => new Date(a.at).getTime() >= week).length;
  const cr = DATA.catch_rate;
  const tile = (value, label, link, cls = null) => el("div", { class: "kpi" },
    el("div", { class: cls ? `v ${cls}` : "v" }, value), el("div", { class: "l" }, label),
    link ? el("a", { href: link[0] }, link[1]) : null);
  const b = DATA.both_wrong;
  $("kpis").replaceChildren(
    tile(QUEUE ? (QUEUE.length >= QUEUE_CAP ? `${QUEUE_CAP}+` : String(QUEUE.length)) : "–",
      "lines need your attention", null),
    tile(String(recent), "alerts in the last 7 days", ["#alerts", "Alerts ›"]),
    tile(cr.c_lower_min === null ? "–" : pct(cr.c_lower_min, 2), "lowest c_L over the strata: every bound uses it", null),
    tile({ needed: "needed", "not needed": "not needed", "collect more": "collect more" }[b.reading] || b.reading,
      "a whole-line confirm on the pick screen (both readings wrong)", null,
      b.reading === "needed" ? "bad" : null),
    tile(String(DATA.contributors.length), "people", ["#people", "People ›"]));
}

// --- one person: trust, role and practice -----------------------------------------------

const nameOf = (id) => {
  const c = DATA.contributors.find((x) => x.id === id);
  return c ? `${c.first_name} ${c.last_name || ""}`.trim() : `#${id}`;
};

function personNumbers(id) {
  // The person view (D9): every number of the contributors table as a list, and links to
  // their alerts and plants (the Alerts and Plants views, filtered to them).
  const dl = $("person-numbers");
  dl.replaceChildren();
  for (const [k, v, cls] of NUMBERS.get(id) || []) {
    dl.append(el("div", { class: cls.includes("bad") ? "bad" : null }, el("dt", {}, k), el("dd", {}, v || "–")));
  }
  const alerts = DATA.alerts.filter((a) => a.contributor === id).length;
  const plants = DATA.plants.filter((p) => p.contributor === id).length;
  const go = (view, n, noun) => {
    const a = el("a", { href: `#${view}` }, `Their ${plural(n, noun)} ›`);
    a.addEventListener("click", () => {
      // their rows only: the view's Who filter set to them, its other filters cleared
      for (const f of $(`v-${view}`).querySelectorAll(".filters select")) f.value = "";
      $(`${view}-who`).value = String(id);
      if (view === "alerts") alertsView(); else plantsView();
    });
    return a;
  };
  $("person-links").replaceChildren(go("alerts", alerts, "alert"), " ", go("plants", plants, "plant"));
}

async function person() {
  // The person shown: their trust and role with their controls and changes, and their
  // practice attempts (GET /api/admin/contributors/{id}/practice; keys shown, to admins
  // only), on the book the page shows (DATA.book), named in the request: never the book
  // chosen since, in another tab.
  $("person").hidden = ONLY === null;
  if (ONLY === null) return;
  const id = ONLY;
  $("person-name").textContent = nameOf(id);
  personNumbers(id);
  $("trust-msg").textContent = "";
  $("role-msg").textContent = "";
  const r = await api(`/api/admin/contributors/${id}/practice?book=${encodeURIComponent(DATA.book)}`);
  if (ONLY !== id) return;
  if (r.status !== 200) {
    $("person-state").textContent = `Their trust didn't load (${detail(r)}).`;
    return;
  }
  const d = r.data;
  PERSON_BOOK = d.book;
  // admins aren't gated (practice.gate): no control, so nobody pauses an admin by mistake;
  // nor a role control: admins are set by labeler.cli add-contributor (409 here)
  const entry = DATA.contributors.find((x) => x.id === id);
  const admin = entry?.role === "admin";
  for (const f of ["trust-form", "trust-help", "role-form", "role-help"]) $(f).hidden = admin;
  $("trust-to").value = d.trust; // provisional shows as it is, though it can't be chosen
  $("trust-book").textContent = d.book_title;
  if (!admin) $("role-to").value = d.role;
  // what the maintainer judges by (the R1 design): not a gate
  $("role-basis").textContent = entry ? `${entry.pages_done} pages done, plants caught `
    + `${entry.plants.caught} of ${entry.plants.caught + entry.plants.missed}, gold agreement `
    + `${entry.gold.agree} of ${entry.gold.lines}, ${entry.decisions} decisions, checks found `
    + `${entry.checks.found} of ${entry.checks.of}` : "";
  let state = `Trust (${d.book_title}): ${d.trust} since ${when(d.trust_at)}.`;
  const v = d.verification; // provisional: the check after a one-page practice set
  if (v) state += ` Check after a one-page set: ${v.caught} of ${v.checked} found, of ${v.of} `
    + `(needs ${v.needed}), over ${v.pages} ${v.pages === 1 ? "page" : "pages"} finished since.`;
  const st = d.practice;
  if (st) {
    const where = { todo: "to do", active: "a page open",
      pending: "waiting on your ruling on a flagged key",
      waiting: "no practice pages left they haven't practised",
      blocked: `blocked after ${st.failed_sets} failed sets`,
      passed: "passed", none: "no practice pages loaded" }[st.state] || st.state;
    const next = st.pages.map((p) => `p${p.page}${p.done ? " (done)" : ""}`).join(", ");
    state += ` Practice (${where}; ${st.failed_sets} of ${st.max_sets} sets failed)`
      + (next && !["blocked", "passed", "waiting"].includes(st.state)
        ? `: ${st.set ? `set ${st.set.n}` : "next set"} ${next}.` : ".");
  }
  if (d.claim) state += ` Holds ${page(d.claim.page, d.claim.page_number)}.`;
  if (!admin) state += ` Role: ${d.role === "trusted" ? "trusted labeler" : d.role}.`;
  if (admin) state = "An admin: trust doesn't gate them, they never practise, and their role "
    + "is set by labeler.cli add-contributor.";
  $("person-state").textContent = state;

  const tc = $("trust-changes").tBodies[0];
  tc.replaceChildren();
  for (const c of d.changes) {
    const by = c.source === "admin" ? `${nameOf(c.admin)} (admin page)`
      : c.source === "practice" ? "passing a practice set"
      : c.source === "verification" ? "the check after a one-page set" : "the CLI";
    tc.append(row(when(c.at), c.trust, by, c.note || "–"));
  }
  if (!d.changes.length) tc.append(row(el("td", { colspan: "4", class: "empty" }, "No changes.")));

  const rc = $("role-changes").tBodies[0];
  rc.replaceChildren();
  for (const c of d.role_changes) rc.append(row(when(c.at), c.role, nameOf(c.admin), c.note));
  if (!d.role_changes.length) rc.append(row(el("td", { colspan: "4", class: "empty" }, "No changes.")));

  const ts = $("sets").tBodies[0];
  ts.replaceChildren();
  const setN = Object.fromEntries(d.sets.map((x) => [x.id, x.n]));
  for (const x of [...d.sets].reverse()) {
    const v = x.verdict || {};
    const flagged = el("td", { class: "texts" });
    for (const f of d.disputes.filter((f) => f.set === x.id)) {
      flagged.append(el("div", {}, el("span", { class: "id" }, f.line_id),
        ` #${f.id} ${f.ruling || "not ruled"}${f.ruling ? "" : f.key_changed ? " (key reloaded)" : ""}`
        + (f.note ? `: ${f.note}` : "")));
    }
    const cls = x.state === "passed" ? "ok" : x.state === "failed" ? "bad" : "";
    // a set that failed at a page's new error leaves its other pages unstarted
    const pages = x.pages.map((p) => (x.state !== "active" && v.pages && !v.pages.includes(p)
      ? `p${p} (not started)` : `p${p}`)).join(", ");
    ts.append(row(when(x.started_at), num(x.n), pages,
      el("td", { class: cls }, x.state), num(v.new_errors ?? "–"),
      num(v.plants === undefined ? "–" : `${v.caught} of ${v.plants}`), flagged));
  }
  if (!d.sets.length) ts.append(row(el("td", { colspan: "7", class: "empty" }, "No practice sets.")));

  const ta = $("attempts").tBodies[0];
  ta.replaceChildren();
  for (const a of [...d.attempts].reverse()) {
    const judged = a.lines.filter((l) => l.correct !== null);
    const right = judged.filter((l) => l.correct).length;
    const scored = a.plants.filter((p) => p.caught !== null && p.caught !== undefined);
    const found = a.plants.filter((p) => p.caught === true).length;
    const details = el("td", { class: "texts" });
    for (const l of a.lines.filter((x) => x.correct === false)) {
      const notes = [l.new_errors ? `${l.new_errors} new` : "no new error",
        l.disputed ? `flagged, ${l.ruling || "not ruled"}` : ""].filter(Boolean).join("; ");
      details.append(el("div", { class: "attempt-line" }, el("span", { class: "id" }, l.line_id),
        l.status === "done" ? el("span", { class: "armenian" }, l.first) : `marked ${l.status}`,
        el("span", { class: "role" }, "key"), el("span", { class: "armenian" }, l.key),
        el("span", { class: "role" }, notes)));
    }
    for (const p of a.plants) {
      const res = p.caught === true ? "found" : p.caught === false ? "slipped by" : "not scored";
      details.append(el("div", { class: "attempt-plant" }, el("span", { class: "id" }, p.line_id),
        `${p.type}: `, el("span", { class: "armenian" }, `${p.original || "∅"} → ${p.planted || "∅"}`),
        ` ${res}`));
    }
    const stateCell = el("td", { class: a.state === "passed" ? "ok" : a.state === "failed" ? "bad" : "" }, a.state);
    ta.append(row(when(a.started_at), page(a.page), num(a.set ? setN[a.set] : "–"), stateCell,
      num(`${right} of ${a.lines.length}`), num(`${found} of ${scored.length || a.plants.length}`), details));
  }
  if (!d.attempts.length) ta.append(row(el("td", { colspan: "7", class: "empty" }, "No practice attempts.")));
}

async function setTrust(e) {
  // POST …/trust with a required note; asks first when the change releases a page they
  // hold (any change away from trained does: practice.set_trust). On the book shown
  // (PERSON_BOOK), named in both requests.
  e.preventDefault();
  const id = ONLY;
  const book = encodeURIComponent(PERSON_BOOK);
  const to = $("trust-to").value;
  const note = $("trust-note").value.trim();
  if (to === "provisional") { // shown, not settable: pick practice, trained or paused
    $("trust-msg").textContent = "Provisional is set by the practice result: choose practice, "
      + "trained or paused.";
    return;
  }
  if (!note) {
    $("trust-msg").textContent = "A note is required: why the change.";
    $("trust-note").focus();
    return;
  }
  const now = await api(`/api/admin/contributors/${id}/practice?book=${book}`); // the claim held now
  if (now.status !== 200) {
    $("trust-msg").textContent = detail(now);
    return;
  }
  const held = now.data.claim;
  if (held && to !== "trained" && !confirm(`${nameOf(id)} holds ${page(held.page, held.page_number)}. `
      + `Setting their trust to ${to} releases it back to the queue (not counted as a Can't `
      + "finish). Go ahead?")) return;
  const r = await api(`/api/admin/contributors/${id}/trust?book=${book}`,
    { method: "POST", body: { trust: to, note } });
  if (r.status !== 200) {
    $("trust-msg").textContent = detail(r);
    return;
  }
  $("trust-note").value = "";
  await load(ALPHA);
  $("trust-msg").textContent = `Set to ${r.data.trust}.`;
}

async function setRole(e) {
  // POST …/role: trusted or back to contributor, with a required note (admin.set_role).
  e.preventDefault();
  const id = ONLY;
  const to = $("role-to").value;
  const note = $("role-note").value.trim();
  if (!note) {
    $("role-msg").textContent = "A note is required: why the change.";
    $("role-note").focus();
    return;
  }
  const r = await api(`/api/admin/contributors/${id}/role`, { method: "POST", body: { role: to, note } });
  if (r.status !== 200) {
    $("role-msg").textContent = detail(r);
    return;
  }
  $("role-note").value = "";
  await load(ALPHA);
  $("role-msg").textContent = r.data.role === "trusted" ? "Now a trusted labeler." : "Set back to contributor.";
}

// --- typos in the print ----------------------------------------------------------------

const TYPO_LINE_HEIGHT = 64; // the line image's CSS px at most, as the reveal's plants
const IMAGES = new Map(); // page → a promise of its image (or null), loaded once

function pageImage(pageNo) {
  // The page image (lines.js, loadImage), or null; once per page.
  if (!IMAGES.has(pageNo)) {
    IMAGES.set(pageNo, (async () => {
      try {
        return await loadImage(`/api/admin/pages/${pageNo}/image`, await AUTH.headers());
      } catch (e) {
        return null;
      }
    })());
  }
  return IMAGES.get(pageNo);
}

function lineImage(ln) {
  // The line cut from its page, as the labeler sees it; taken away when there's no image.
  const c = el("canvas", { class: "typo-crop" });
  const wrap = el("div", { class: "typo-line" }, c);
  if (!ln.bbox || !ln.boundary) {
    wrap.hidden = true;
    return wrap;
  }
  requestAnimationFrame(async () => { // once laid out: the view takes the row's width
    cutLine(c, ln.boundary, viewFor(c, ln.bbox, TYPO_LINE_HEIGHT), null);
    const img = await pageImage(ln.page);
    if (img) cutLine(c, ln.boundary, viewFor(c, ln.bbox, TYPO_LINE_HEIGHT), img);
    else wrap.hidden = true;
  });
  return wrap;
}

function verdictForm(ln, place, onDone) {
  // The verdict on words place.word.. of the line's final text: what was meant (prefilled
  // with the most given reading, or the verdict's), the class of a typo, the public note,
  // and the three verdicts. None while the line waits for a decision.
  const intended = el("input", { class: "armenian", size: "24", autocomplete: "off", spellcheck: "false",
    lang: "hy", "aria-label": "what was meant" });
  intended.maxLength = LINE_MAX;
  const given = [...(place.intended || [])].sort((a, b) => b.marks.length - a.marks.length);
  intended.value = place.verdict ? place.verdict.intended : given.length ? given[0].text : place.printed;
  const cls = el("select", { "aria-label": "class" },
    el("option", { value: "consequential" }, "consequential"),
    el("option", { value: "inconsequential" }, "inconsequential"));
  if (place.verdict && place.verdict.class) cls.value = place.verdict.class;
  const note = el("input", { size: "40", autocomplete: "off" });
  note.maxLength = NOTE_MAX;
  note.value = place.verdict && place.verdict.note ? place.verdict.note : "";
  const msg = el("span", { class: "hint" });
  const send = async (verdict) => {
    const body = { line_id: ln.line_id, text: ln.text, word: place.word, printed: place.printed,
      intended: intended.value.trim(), verdict, note: note.value.trim() || null };
    if (verdict === "typo") body.class = cls.value;
    if (verdict === "misread" && !confirm(`Correct ${ln.line_id}: «${place.printed}» → `
        + `«${body.intended || "∅"}»? The line's text changes by a decision.`)) return;
    msg.textContent = "…";
    const r = await api("/api/admin/typos", { method: "POST", body });
    if (r.status !== 200) {
      msg.textContent = detail(r);
      return;
    }
    msg.textContent = "";
    const name = { typo: `a typo (${body.class})`, "not-typo": "not a typo", misread: "a misread" }[verdict];
    $("typo-msg").textContent = `Saved: ${ln.line_id}, «${place.printed}» → «${r.data.intended || "∅"}», `
      + `${name}.` + (r.data.decision ? " The line is corrected: the place has left the list." : "");
    await onDone();
  };
  const button = (label, verdict) => {
    const b = el("button", { type: "button" }, label);
    b.addEventListener("click", () => send(verdict));
    return b;
  };
  const form = el("div", { class: "typo-form" },
    el("label", {}, "Meant ", intended),
    el("label", {}, "Class of a typo ", cls),
    el("label", {}, "Public note (published in typos.jsonl) ", note),
    el("span", { class: "buttons" }, button("Typo", "typo"), button("Not a typo", "not-typo"),
      button("Misread", "misread")),
    msg);
  if (ln.waiting) {
    for (const x of form.querySelectorAll("input, select, button")) x.disabled = true;
    msg.textContent = "Waits for a decision on the line's change.";
  }
  return form;
}

function placeHead(ln, extra = []) {
  return el("div", { class: "typo-head" }, el("span", { class: "id" }, ln.line_id),
    `${page(ln.page, ln.page_number)}, ${ln.status}`,
    ln.waiting ? el("span", { class: "bad" }, "waiting for a decision") : null, ...extra);
}

function typoItem(row) {
  // One place: the line, its text with the place marked, who marked what, the verdict.
  const given = el("ul", { class: "typo-given" });
  for (const r of row.intended) {
    const who = r.marks.map((m) => `${m.by} (pass ${m.pass}, ${when(m.at)})`).join(", ");
    given.append(el("li", {}, el("span", { class: "armenian" }, `${row.printed} → ${r.text || "∅"}`),
      ` marked by ${who}`));
  }
  if (!row.intended.length) given.append(el("li", { class: "muted" }, "Not marked: judged from the line."));
  const v = row.verdict;
  const verdict = v ? el("div", { class: "typo-verdict" },
    `${v.verdict === "typo" ? `Typo (${v.class})` : v.verdict === "not-typo" ? "Not a typo" : "Misread"}`
    + `, meant «${v.intended || "∅"}», by ${v.by} ${when(v.at)}` + (v.note ? `. Note: ${v.note}` : ""))
    : null;
  return el("li", { class: v ? "judged" : "" }, placeHead(row), lineImage(row),
    marked(row.text, row.at, row.text.slice(row.at, row.end)), given, verdict, verdictForm(row, row, loadTypos));
}

let TYPOS = null; // GET /api/admin/typos once loaded: the view's first opening loads it

async function loadTypos() {
  // The typos marked (not yet judged first, as the route sends them): the open ones, a
  // queue, ten to a page, then the judged in a folded section. Again after each verdict,
  // keeping the page: never on load(), whose α and trust changes would drop a verdict form
  // being filled in.
  const keep = TYPOS !== null;
  const r = await api("/api/admin/typos");
  if (r.status !== 200) {
    $("typos-count").textContent = "";
    $("typo-list").replaceChildren(el("li", { class: "empty" }, `The typos didn't load (${detail(r)}).`));
    return;
  }
  TYPOS = r.data;
  const open = TYPOS.filter((x) => !x.verdict);
  const judged = TYPOS.filter((x) => x.verdict);
  $("typos-count").textContent = `${TYPOS.length}: ${open.length} not yet judged`;
  $("n-typos").textContent = open.length ? `${open.length} open` : "";
  $("typo-open-count").textContent = `(${open.length})`;
  $("typo-judged-count").textContent = `${judged.length} with a verdict`;
  PAGERS.typos.set(open, { keep });
  PAGERS.judged.set(judged, { keep });
}

function drawTypos(ol, empty) {
  return (rows) => {
    ol.replaceChildren(...rows.map(typoItem));
    if (!rows.length) ol.append(el("li", { class: "empty" }, empty));
  };
}

async function findLine(e) {
  // A live line by its id, for a verdict on a place nobody marked: click a word, shift +
  // click another to take the words between, then give the verdict.
  e.preventDefault();
  const id = $("typo-line-id").value.trim();
  $("typo-find-msg").textContent = "";
  $("typo-msg").textContent = "";
  $("typo-added").replaceChildren();
  if (!id) return;
  const r = await api(`/api/admin/typos/lines/${encodeURIComponent(id)}`);
  if (r.status !== 200) {
    $("typo-find-msg").textContent = detail(r);
    return;
  }
  const ln = r.data;
  if (!ln.text) {
    $("typo-find-msg").textContent = `${ln.line_id} has no text to judge (${ln.status}).`;
    return;
  }
  const words = ln.text.split(" ");
  let sel = [0, 0];
  const form = el("div");
  const buttons = words.map((w, i) => {
    const b = el("button", { type: "button", class: "word armenian" }, w);
    b.addEventListener("click", (ev) => {
      sel = ev.shiftKey ? [Math.min(sel[0], i), Math.max(sel[1], i)] : [i, i];
      show();
    });
    return b;
  });
  const show = () => {
    buttons.forEach((b, i) => b.classList.toggle("on", sel[0] <= i && i <= sel[1]));
    const count = sel[1] - sel[0] + 1;
    const printed = words.slice(sel[0], sel[1] + 1).join(" ");
    const had = ln.places.find((p) => p.word === sel[0] && p.count === count);
    form.replaceChildren(verdictForm(ln, had || { word: sel[0], count, printed, intended: [] },
      async () => {
        $("typo-added").replaceChildren();
        await loadTypos();
      }));
  };
  $("typo-added").replaceChildren(el("div", { class: "typo-card" }, placeHead(ln), lineImage(ln),
    el("div", { class: "typo-words" }, ...buttons), form));
  show();
}

// --- correcting a line ---------------------------------------------------------------------

async function findCorrect(e) {
  // A live line by its id (GET /api/admin/typos/lines/{id}: its final text, status and
  // crop; an unprefixed id names a line of the chosen book), with a box for the corrected
  // text: sent as a report (POST /api/admin/lines/{id}/reports, adjudicate.admin_report),
  // which the admin then decides on the pick screen, on a page reviewed or not. Not text
  // (POST /api/admin/lines/{id}/not-text, claims.not_text) takes a line that holds no
  // text out of the layout. The server refuses a practice page's line, the line's own
  // text, a correction already waiting, and Not text on a gold line, on a page being
  // labeled or on a line with a change waiting for a decision.
  e.preventDefault();
  const id = $("correct-line-id").value.trim();
  const card = $("correct-card");
  $("correct-find-msg").textContent = "";
  card.replaceChildren();
  if (!id) return;
  const r = await api(`/api/admin/typos/lines/${encodeURIComponent(id)}`);
  if (r.status !== 200) {
    $("correct-find-msg").textContent = detail(r);
    return;
  }
  const ln = r.data;
  const box = el("input", { class: "armenian", size: "48", autocomplete: "off", spellcheck: "false",
    lang: "hy", "aria-label": "the corrected text" });
  box.maxLength = LINE_MAX;
  box.value = ln.text || "";
  const msg = el("span", { class: "hint", "aria-live": "polite" });
  const send = el("button", { type: "submit" }, "Report the correction");
  const none = el("button", { type: "button" }, "Not text");
  const form = el("form", { class: "typo-form" }, el("label", {}, "Corrected ", box), send, none, msg);
  none.addEventListener("click", async () => {
    if (!confirm(`${ln.line_id} holds no text (an ornament, or a second box over a line)? `
      + "It leaves the layout: nobody is shown it again, and the export keeps it with no text.")) return;
    none.disabled = true;
    send.disabled = true;
    msg.textContent = "…";
    const rr = await api(`/api/admin/lines/${encodeURIComponent(ln.line_id)}/not-text`,
      { method: "POST" });
    if (rr.status !== 200) {
      none.disabled = false;
      send.disabled = false;
      msg.textContent = detail(rr);
      return;
    }
    box.disabled = true;
    msg.textContent = `${rr.data.line_id} is marked Not text: it has left the layout.`;
  });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = box.value.trim();
    if (!text || text === ln.text) {
      msg.textContent = "Change the text first.";
      return;
    }
    send.disabled = true;
    none.disabled = true;
    msg.textContent = "…";
    const rr = await api(`/api/admin/lines/${encodeURIComponent(ln.line_id)}/reports`,
      { method: "POST", body: { text } });
    if (rr.status !== 200) {
      send.disabled = false;
      none.disabled = false;
      msg.textContent = detail(rr);
      return;
    }
    box.disabled = true;
    msg.textContent = `Reported «${rr.data.text}»: decide it on the pick screen (Labeling, `
      + "Decide changes); the line's final text changes once it is decided.";
  });
  const current = ln.text
    ? el("div", { class: "armenian" }, ln.text)
    : el("div", { class: "muted" }, `No text (${ln.status}).`);
  card.replaceChildren(el("div", { class: "typo-card" }, placeHead(ln), lineImage(ln), current, form));
}

// --- the working snapshot ----------------------------------------------------------------

async function downloadSnapshot(button) {
  // GET /api/admin/snapshot (labeler.snapshot), saved under the name the server gives it.
  const msg = $("snapshot-msg");
  const before = msg.textContent;
  const buttons = [$("snapshot-txt"), $("snapshot-jsonl")];
  buttons.forEach((b) => { b.disabled = true; });
  msg.textContent = "Preparing the download: this can take a few seconds.";
  try {
    const r = await fetch(`/api/admin/snapshot?format=${button.dataset.format}`,
      { headers: await AUTH.headers() });
    if (!r.ok) {
      let d = null;
      try { d = await r.json(); } catch (e) { /* no body */ }
      msg.textContent = `The download failed: ${detail({ status: r.status, data: d })}`;
      return;
    }
    const m = (r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/);
    const url = URL.createObjectURL(await r.blob());
    const a = el("a", { href: url, download: m ? m[1] : `snapshot.${button.dataset.format}` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    msg.textContent = before;
  } catch (e) {
    msg.textContent = "The download failed: check your connection and try again.";
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

// --- loading ---------------------------------------------------------------------------

async function load(alpha) {
  ALPHA = alpha || null;
  const q = alpha ? `?alpha=${encodeURIComponent(alpha)}` : "";
  const r = await api(`/api/admin/stats${q}`);
  const out = r.status === 401 || r.status === 403;
  $("views").hidden = out;
  $("subnav").hidden = out;
  $("snapshot").hidden = out;
  $("nav").hidden = out || r.status === 0; // Labeling | Admin: for admins only (D1)
  if (r.status === 401) return say("Sign in on the labeling page first, then come back.");
  if (r.status === 403) return say("This page is for admins.");
  if (r.status !== 200) {
    // e.g. no audit plan and no α typed in (422): the catch rate's α form, open
    $("fold-catch").open = true;
    return say(detail(r));
  }
  say("");
  DATA = r.data;
  // the book shown (the admin's chosen one, picked on home), named once there are two
  $("book").textContent = DATA.books.length > 1 ? DATA.title : "";
  unregistered(DATA.unregistered || []);
  catchRate(DATA);
  bothWrong(DATA);
  grownChecks(DATA);
  people(DATA);
  filters();
  alertsView(true);
  plantsView(true);
  route(false);
  kpis();
}

// --- the views ---------------------------------------------------------------------------

const VIEWS = { overview: "Overview", people: "People", alerts: "Alerts", plants: "Plants",
  typos: "Typos", tools: "Tools" };

function where() {
  // The view and the person in the hash: #people/<id> is one person; the old #c<id> (the
  // alert emails link it) becomes #people/<id>; anything else is the overview.
  const old = location.hash.match(/^#c(\d+)$/);
  if (old) history.replaceState(null, "", `#people/${old[1]}`);
  const m = location.hash.match(/^#([a-z]+)(?:\/(\d+))?$/);
  const view = m && VIEWS[m[1]] ? m[1] : "overview";
  return { view, id: view === "people" && m[2] ? Number(m[2]) : null };
}

function route(focus) {
  // One view at a time; the section nav marks it, the title names it, and on a change the
  // focus goes to its heading. A person's view loads their trust and practice.
  const { view, id } = where();
  for (const v of document.querySelectorAll("#views > .view")) v.hidden = v.dataset.view !== view;
  for (const a of $("subnav").querySelectorAll("a")) {
    a.setAttribute("aria-current", String(a.getAttribute("href") === `#${view}`));
  }
  const name = id !== null && DATA ? nameOf(id) : null;
  document.title = `${name ? `${name} · ` : ""}${VIEWS[view]} · Admin · Grabar OCR labeler`;
  if (DATA) {
    ONLY = id;
    $("people-all").hidden = id !== null;
    person();
    if (view === "typos" && TYPOS === null) loadTypos();
  }
  if (focus) {
    // one person: the focus on their name; otherwise on the view's heading
    $(id !== null && DATA ? "person-h" : `h-${view}`).focus();
    window.scrollTo(0, 0);
  }
}

let UID = null;

async function signOut() {
  // As the labeling screen's: saves still queued in this browser stay for the next sign-in
  const n = JSON.parse(localStorage.getItem(`labeler.queue.${UID}`) || "[]").length;
  if (n && !confirm(`${n} save(s) aren't confirmed yet. They stay in this browser and are `
      + "sent when you sign in again. Sign out?")) return;
  await AUTH.signOut();
  location.href = "/";
}

async function main() {
  try {
    AUTH = await setup();
  } catch (e) {
    return say(String(e.message || e));
  }
  const uid = (UID = await AUTH.ready());
  if (!uid) return say("Sign in on the labeling page first, then come back.");
  wireTopbar();
  $("sign-out").addEventListener("click", signOut);
  rememberAll(uid);
  if (AUTH.mode === "dev") {
    $("account-who").textContent = `Local run: ${uid}`;
    $("account-who").hidden = false;
  }
  api("/api/me").then((me) => {
    if (me.status !== 200) return;
    $("who").textContent = me.data.first_name;
    $("account").hidden = false;
  });
  PAGERS.attention = new Pager($("attention-pager"), { heading: $("attention-h"), size: PAGE_SIZE,
    noun: "lines", render: drawAttention });
  PAGERS.alerts = new Pager($("alerts-pager"), { heading: $("h-alerts"), size: PAGE_SIZE,
    noun: "alerts", render: drawAlerts });
  PAGERS.plants = new Pager($("plants-pager"), { heading: $("h-plants"),
    size: PHONE.matches ? PLANTS_PHONE : PAGE_SIZE, noun: "plants", render: drawPlants });
  PHONE.addEventListener("change", () => PAGERS.plants.resize(PHONE.matches ? PLANTS_PHONE : PAGE_SIZE));
  PAGERS.typos = new Pager($("typo-pager"), { heading: $("typo-open-h"), size: 10,
    noun: "typos not yet judged", render: drawTypos($("typo-list"), "None waits for a verdict.") });
  PAGERS.judged = new Pager($("judged-pager"), { heading: $("typo-judged-h"), size: 10,
    noun: "judged typos", render: drawTypos($("typo-judged"), "None judged yet.") });
  for (const id of ["alerts-who", "alerts-kind", "alerts-group"]) $(id).addEventListener("change", () => alertsView());
  for (const id of ["plants-who", "plants-result", "plants-source"]) $(id).addEventListener("change", () => plantsView());
  $("alpha-form").addEventListener("submit", (e) => { e.preventDefault(); load($("alpha").value.trim()); });
  $("trust-form").addEventListener("submit", setTrust);
  $("role-form").addEventListener("submit", setRole);
  $("trust-note").maxLength = NOTE_MAX; // the server's cap (limits.js)
  $("role-note").maxLength = NOTE_MAX;
  $("typo-find").addEventListener("submit", findLine);
  $("correct-find").addEventListener("submit", findCorrect);
  $("snapshot-txt").addEventListener("click", (e) => downloadSnapshot(e.currentTarget));
  $("snapshot-jsonl").addEventListener("click", (e) => downloadSnapshot(e.currentTarget));
  addEventListener("hashchange", () => route(true));
  route(false); // the old #c<id> becomes #people/<id> before anything reads the hash
  await load(null);
  if (!DATA) return;
  attention();
  accuracyPanel(api, DATA.book);
}

main();

function unregistered(books) {
  // Books whose pages are loaded but which the registry (books/books.toml) doesn't name:
  // served to no one until they are registered again (BA-11)
  const note = $("unregistered");
  note.hidden = !books.length;
  note.textContent = books.length
    ? `Unregistered, served to no one: ${books.join(", ")}. Their pages are loaded, but `
      + "books/books.toml has no entry for them."
    : "";
}
