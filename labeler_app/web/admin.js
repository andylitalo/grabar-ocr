// The admin page (docs/phase_12_hosted_labeler.md, "Contributors"; maintainer, 2026-12-07):
// the catch rate, each contributor's numbers, every alert and every scored plant, from
// GET /api/admin/stats. A name shows that person alone: their alerts and plants, and their
// trust with its control, its changes and their practice attempts (GET and POST
// /api/admin/contributors/{id}/practice and …/trust). The server checks the caller is an admin (403 otherwise) and never
// sends a gold answer. Below them, the typos marked in the print and the verdicts on them
// (GET and POST /api/admin/typos; docs/phase_12_hosted_labeler.md, "Typos in the print"). Sign-in is the labeling screen's (auth.js): Firebase keeps it per
// origin, so a maintainer signed in there is signed in here; locally the dev stub's id.

import { setup } from "./auth.js";
import { marked } from "./marks.js";
import { LINE_MAX, NOTE_MAX } from "./limits.js";
import { cutLine, viewFor } from "./lines.js";

const $ = (id) => document.getElementById(id);
let AUTH = null;
let DATA = null;
let ONLY = null; // a contributor id: show only their alerts and plants
let ALPHA = null; // the α typed in, or null for the plan's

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

function only(id) {
  // show only this person's alerts and plants (null: everyone); kept in the URL's hash
  ONLY = id;
  history.replaceState(null, "", id === null ? location.pathname : `#c${id}`);
  lists();
  person();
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
    tb.append(row(who, trust, num(c.pages_done), num(c.releases), num(c.lines), num(duration(c.seconds)),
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
      : p.found === false ? el("td", { class: "bad" }, "slipped by",
        // kept and marked as a typo in the print: still a miss (claims.typo_on_plant)
        p.typo_marked ? el("span", { class: "role" }, "marked as a typo") : null)
      : el("td", { class: "muted" }, `not checked (${p.status})`);
    // as the end-of-page reveal shows it: as shown, before the change, what to look for
    const texts = el("td", { class: "texts" }, marked(p.shown, p.pos, p.planted),
      marked(p.original, p.pos, p.was), el("div", { class: "note" }, p.note));
    // a practice plant has no claim, pass or stratum: its attempt instead
    const where = p.source === "practice" ? `practice, attempt ${p.attempt}`
      : `${p.stratum}, ${p.source}, pass ${p.pass}`;
    const type = el("td", {}, p.type, el("span", { class: "role" }, where));
    tp.append(row(when(p.at), p.first_name, page(p.page, p.page_number),
      el("td", { class: "id" }, p.line_id), type, result, texts));
  }
  if (!plants.length) tp.append(row(el("td", { colspan: "7", class: "empty" }, "No scored plants yet.")));
}

// --- one person: trust and practice -----------------------------------------------------

const nameOf = (id) => {
  const c = DATA.contributors.find((x) => x.id === id);
  return c ? `${c.first_name} ${c.last_name || ""}`.trim() : `#${id}`;
};

async function person() {
  // The person shown: their trust and its control, its changes, and their practice
  // attempts (GET /api/admin/contributors/{id}/practice; keys shown, to admins only).
  $("person").hidden = ONLY === null;
  if (ONLY === null) return;
  const id = ONLY;
  $("person-name").textContent = nameOf(id);
  $("trust-msg").textContent = "";
  const r = await api(`/api/admin/contributors/${id}/practice`);
  if (ONLY !== id) return;
  if (r.status !== 200) {
    $("person-state").textContent = `Their trust didn't load (${detail(r)}).`;
    return;
  }
  const d = r.data;
  // admins aren't gated (practice.gate): no control, so nobody pauses an admin by mistake
  const admin = DATA.contributors.find((c) => c.id === id)?.role === "admin";
  $("trust-form").hidden = admin;
  $("trust-help").hidden = admin;
  $("trust-to").value = d.trust;
  let state = `Trust: ${d.trust} since ${when(d.trust_at)}.`;
  const st = d.practice;
  if (st) {
    const pages = st.pages.map((p) => `p${p.page}: ${p.passed ? "passed"
      : p.tries ? `failed ${p.failed} of ${st.tries}` : "not tried"}`).join(", ");
    const where = { todo: "to do", active: "a page open", blocked: "blocked (a page failed twice)",
      passed: "passed", none: "no practice pages loaded" }[st.state] || st.state;
    state += ` Practice (${where})` + (pages ? `: ${pages}.` : ".");
  }
  if (d.claim) state += ` Holds ${page(d.claim.page, d.claim.page_number)}.`;
  if (admin) state = "An admin: trust doesn't gate them, and they never practise.";
  $("person-state").textContent = state;

  const tc = $("trust-changes").tBodies[0];
  tc.replaceChildren();
  for (const c of d.changes) {
    const by = c.source === "admin" ? `${nameOf(c.admin)} (admin page)`
      : c.source === "practice" ? "passing the practice pages" : "the CLI";
    tc.append(row(when(c.at), c.trust, by, c.note || "–"));
  }
  if (!d.changes.length) tc.append(row(el("td", { colspan: "4", class: "empty" }, "No changes.")));

  const ta = $("attempts").tBodies[0];
  ta.replaceChildren();
  for (const a of [...d.attempts].reverse()) {
    const judged = a.lines.filter((l) => l.correct !== null);
    const right = judged.filter((l) => l.correct).length;
    const scored = a.plants.filter((p) => p.caught !== null && p.caught !== undefined);
    const found = a.plants.filter((p) => p.caught === true).length;
    const details = el("td", { class: "texts" });
    for (const l of a.lines.filter((x) => x.correct === false)) {
      details.append(el("div", { class: "attempt-line" }, el("span", { class: "id" }, l.line_id),
        l.status === "done" ? el("span", { class: "armenian" }, l.first) : `marked ${l.status}`,
        el("span", { class: "role" }, "key"), el("span", { class: "armenian" }, l.key)));
    }
    for (const p of a.plants) {
      const res = p.caught === true ? "found" : p.caught === false ? "slipped by" : "not scored";
      details.append(el("div", { class: "attempt-plant" }, el("span", { class: "id" }, p.line_id),
        `${p.type}: `, el("span", { class: "armenian" }, `${p.original || "∅"} → ${p.planted || "∅"}`),
        ` ${res}`));
    }
    const stateCell = el("td", { class: a.state === "passed" ? "ok" : a.state === "failed" ? "bad" : "" }, a.state);
    ta.append(row(when(a.started_at), page(a.page), num(a.try), stateCell,
      num(`${right} of ${a.lines.length}`), num(`${found} of ${scored.length || a.plants.length}`), details));
  }
  if (!d.attempts.length) ta.append(row(el("td", { colspan: "7", class: "empty" }, "No practice attempts.")));
}

async function setTrust(e) {
  // POST …/trust with a required note; asks first when the change releases a page they
  // hold (any change away from trained does: practice.set_trust).
  e.preventDefault();
  const id = ONLY;
  const to = $("trust-to").value;
  const note = $("trust-note").value.trim();
  if (!note) {
    $("trust-msg").textContent = "A note is required: why the change.";
    $("trust-note").focus();
    return;
  }
  const now = await api(`/api/admin/contributors/${id}/practice`); // the claim held now
  if (now.status !== 200) {
    $("trust-msg").textContent = detail(now);
    return;
  }
  const held = now.data.claim;
  if (held && to !== "trained" && !confirm(`${nameOf(id)} holds ${page(held.page, held.page_number)}. `
      + `Setting their trust to ${to} releases it back to the queue (not counted as a Can't `
      + "finish). Go ahead?")) return;
  const r = await api(`/api/admin/contributors/${id}/trust`, { method: "POST", body: { trust: to, note } });
  if (r.status !== 200) {
    $("trust-msg").textContent = detail(r);
    return;
  }
  $("trust-note").value = "";
  await load(ALPHA);
  $("trust-msg").textContent = `Set to ${r.data.trust}.`;
}

// --- typos in the print ----------------------------------------------------------------

const TYPO_LINE_HEIGHT = 64; // the line image's CSS px at most, as the reveal's plants
const IMAGES = new Map(); // page → a promise of its image (or null), loaded once

function pageImage(pageNo) {
  // The page image, as the labeling screen loads it: a signed URL in the cloud, the file
  // locally. The canvas only draws it, never reads its pixels, so it needs no CORS.
  if (!IMAGES.has(pageNo)) {
    IMAGES.set(pageNo, (async () => {
      try {
        const r = await fetch(`/api/admin/pages/${pageNo}/image`, { headers: await AUTH.headers() });
        if (!r.ok) return null;
        const img = new Image();
        const json = (r.headers.get("content-type") || "").startsWith("application/json");
        img.src = json ? (await r.json()).url : URL.createObjectURL(await r.blob());
        await img.decode();
        return img;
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

function wordsAt(text, word, count) {
  // [at, end): the code points of words word..word+count-1 of a text as read
  const ws = text.split(" ");
  const at = ws.slice(0, word).reduce((n, w) => n + w.length + 1, 0);
  return [at, at + ws.slice(word, word + count).join(" ").length];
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
  const [at, end] = wordsAt(row.text, row.word, row.count);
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
    marked(row.text, at, row.text.slice(at, end)), given, verdict, verdictForm(row, row, loadTypos));
}

async function loadTypos() {
  const r = await api("/api/admin/typos");
  const ol = $("typo-list");
  if (r.status !== 200) {
    $("typos-count").textContent = "";
    ol.replaceChildren(el("li", { class: "empty" }, `The typos didn't load (${detail(r)}).`));
    return;
  }
  const open = r.data.filter((x) => !x.verdict).length;
  $("typos-count").textContent = `${r.data.length}: ${open} not yet judged`;
  const items = r.data.map(typoItem);
  ol.replaceChildren(...items);
  if (!items.length) ol.append(el("li", { class: "empty" }, "No typos marked yet."));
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

// --- loading ---------------------------------------------------------------------------

async function load(alpha) {
  ALPHA = alpha || null;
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
  await person();
  $("stats").hidden = false;
  await loadTypos();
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
  $("trust-form").addEventListener("submit", setTrust);
  $("trust-note").maxLength = NOTE_MAX; // the server's cap (limits.js)
  $("typo-find").addEventListener("submit", findLine);
  const m = location.hash.match(/^#c(\d+)$/);
  if (m) ONLY = Number(m[1]);
  await load(null);
}

main();
