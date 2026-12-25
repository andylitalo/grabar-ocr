// The labeling screen (docs/phase_12_hosted_labeler.md, "The labeling screen").
// Plain JS, no build step. Each package line shows its readings (the pick screen): a
// number key, or a click, puts that reading in the box, and Enter saves the line (the
// whole-line confirm, R1 design; maintainer, 2026-12-11): saved unedited it is that
// reading picked, edited it is typed text. A line no reading matches is typed in the box
// (where number keys type digits). Trusted labelers also get the adjudication queue on
// the same screen, with the same confirm. The server is authoritative: it folds the text, checks the
// allowlist and refuses a save on a retired region or a lost claim. The browser applies
// the context-free folds as the labeler types and keeps unconfirmed saves in
// localStorage, retrying until the server answers ("Optimistic submit").
//
// A contributor in practice (GET /api/me: `trust` practice) gets the practice pages
// instead, on the same screen (docs/phase_12_hosted_labeler.md, "Contributors"): a save
// there waits for the server, which answers with the feedback (right or not, the key with
// the differences marked, the line's plant); only a line's first save is judged. Admins
// never practise.
//
// Before anything else, a contributor accepts the current contributor agreement (GET /api/me:
// `agreement`; maintainer, 2026-12-15): its screen shows the agreement and privacy note
// (GET /api/agreement) with the credit choice, and "I agree" (POST /api/agreement). Any
// route refusing with code `agreement-required` (the agreement changed since sign-in)
// opens it too; saves it refused stay queued until it is accepted. The header's
// "Agreement and credit" opens it again later, to reread it or change the credit choice.
//
// Saves are never dropped silently. Per signed-in contributor, localStorage holds:
// - the queue: saves the server hasn't answered yet, sent in order and retried on a
//   network error, a 5xx or a 401;
// - the rejected saves: ones the server refused for good (403, 404, 409, 422), kept
//   with their text and the server's reason, shown on their line until saved again.
// Read-modify-writes of both take a Web Lock, so two tabs never overwrite each other,
// and a `storage` event from another tab refreshes this tab's pills.
//
// A module (strict by default): sign-in comes from auth.js, Firebase Auth on Hosting or
// the dev stub locally.
import { setup } from "./auth.js";
import { marked, withMarks } from "./marks.js";
import { LINE_MAX } from "./limits.js";
import { cutLine, loadImage, outline, viewFor } from "./lines.js";
import { Pager, adminBadge, ago, attentionCount, el, plural, rememberAll, wireTopbar }
  from "./chrome.js";

const PALETTE = ["՚", "՛", "՜", "՝", "՞", "՟", "։", "֊", "․", "—", "«", "»"];
const SIGNED_OUT = "Your sign-in ran out: sign in again to send your saves.";
const AGREEMENT_REQUIRED = "agreement-required"; // a refusal's `code` (labeler.agreement)
// grabar_shared.text.fold's context rules, mirrored so the hint and the Enter check see
// what the server will store: zero-width characters and the soft hyphen removed, spaces
// collapsed and trimmed, a line-end hyphen after a letter made `֊`, and `-` after a
// space, punctuation or the line start made `—`.
const ZERO_WIDTH = /[​‌‍⁠﻿­]/g;
// The box's words as the server counts them (typos.tokens: str.split, and a word of
// zero-width characters alone dropped): runs of anything but Python's whitespace.
const WORD = /[^\t\n\v\f\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;
const MAX_TYPOS = 8; // the server's cap on a line's marks (typos.MAX_MARKS)
// The rest of the server's reading (grabar_shared.text.normalize, after its fold): chapter
// numerals in a citation upper-cased (CHAPTER, `numeral`), then ՚ before a standalone ի
// (STANDALONE_I). A typo's intended reading is read in its line as the server reads it
// (typos.make), so one the rules read as the printed word is refused here, not with the
// save. The patterns are text.py's, written out (a test compares them).
const NUMERALS = "ԱԲԳԴԵԶԷԸԹԺԻԼԽԾԿՀՁՂՃՄՅՆՇՈՉՊՋՌ"; // Ա (1) .. Ռ (1000), nine to a place
const CHAPTER = [
  /(?<![Ա-Ֆա-և՚-՟])([Ա-Ռա-ռ]{1,4})(?=․ *[0-9]{1,3}․)/dg,
  /(?<![Ա-Ֆա-և՚-՟])վ․ *(?<![Ա-Ֆա-և՚-՟])([Ա-Ռա-ռ]{1,4})(?=․ *[0-9]{1,3})/dg,
  /(?<![Ա-Ֆա-և՚-՟])Սաղ(?:մոս)?(?:․ *| +)(?<![Ա-Ֆա-և՚-՟])([Ա-Ռա-ռ]{1,4})(?=․)/dg,
];
const STANDALONE_I = /(^|\s)ի(?=\s|$|[։.․,՝])/g;
const LETTER = /[Ա-Ֆա-և]/;
const PUNCTUATION = "՚՛՜՝՞՟։֊․—«»(),=";
// The line image (maintainer, 2026-12-05), cut as lines.js cuts it: on a claim's page no
// line is drawn larger than the scale that fits the page's typical line to the screen's
// width, so a short line isn't blown up; a wider line, or one over LINE_MAX_HEIGHT CSS px
// tall, is shrunk to fit.
const LINE_MAX_HEIGHT = 200;
// The end-of-page reveal shows each plant's line cut the same way, compact: at most
// PLANT_LINE_HEIGHT CSS px tall (maintainer, 2026-12-07: the same words can stand on two
// lines of a page, so the id alone didn't say which line a plant was on).
const PLANT_LINE_HEIGHT = 56;
// The readings and the box are set about the size of the line image's text: the page's
// typical line height (not the box's own, which varies with its ascenders and
// descenders) at this line image's scale, times TEXT_PER_LINE, rounded down to one of
// the font sizes in px FONT_STEPS lists, each a class `fs-N` in app.css (the CSP allows
// no inline style). A line shrunk to fit gets a smaller size with it. Every reading of
// the line stays on one line (maintainer, 2026-12-07: "better a little small than a
// little big"): when the widest one needs more than FIT_MARGIN of its row at that size,
// all of them step down together until it fits. The line image follows the screen's
// width, so the size is recomputed on a resize, on each line, and once the bundled font
// has loaded.
const FONT_STEPS = [12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46,
  48, 50, 52, 54, 56, 58, 60, 62, 64, 66, 68, 70, 72, 74, 76, 78, 80, 82, 84, 86, 88];
const TEXT_PER_LINE = 0.7;
const FIT_MARGIN = 0.96;
// Each reading's colour, by its number (app.css, .rc1 to .rc5): its badge, its prefill
// button, and its row and the box's border while it is in the box (maintainer, 2026-12-15).
const READING_COLOURS = 5;
const readingClass = (i) => (i >= 0 && i < READING_COLOURS ? `rc${i + 1}` : "");
// A touch screen (app.css's coarse-pointer block): no number keys to name, and the prefill
// row instead (maintainer, 2026-12-15).
const TOUCH = window.matchMedia("(hover: none) and (pointer: coarse)");
const $ = (id) => document.getElementById(id);
// Enter with nothing in the box, on a line that has readings (the whole-line confirm)
const BOX_FIRST = "Put a reading in the box first (its number, or a click), or type the line.";

const S = {
  uid: null,            // the signed-in user id (Firebase's, or the dev stub's)
  rules: null,          // {char_map, allowed}
  pkg: null,            // the claim's package
  lines: [],            // its package lines, in reading order
  idx: 0,               // the current package line
  img: null,            // the page image
  view: null,           // {k, cx, cy}: the context view, k times the fitted view's scale
                        // with the page point (cx, cy) at its centre (viewMap)
  typical: null,        // {w, h}: the median bbox of the page's lines in page px, or null
  lineView: null,       // {s, r, ox, oy, w, h}: the line image, canvas = (page - o) * s
                        // in CSS px as in viewMap; r the pixel ratio of its bitmap; w, h
                        // the box and its pad in page px
  shownAt: 0,
  retry: null,          // the one retry timer
  signedOut: false,     // the last send got a 401
  refresh: null,        // the one timer for refreshing after another tab's change
  mode: "label",        // "label" (a claim's package), "pick" (the adjudication queue) or
                        // "practice" (a practice page's package: S.pkg.attempt, no claim)
  practice: null,       // GET /api/me's `practice` (where a contributor in practice stands)
  busy: false,          // a practice save is waiting for the server
  unsent: null,         // {region, sig, client_id}: a practice save the server may not
                        // have had, sent again with the same client_id
  item: null,           // the adjudication item shown
  deciding: false,      // a decision is on its way, until the next item shows: a second
                        // Enter sends nothing
  prefill: null,        // the reading put in the box by its prefill button, until the box
                        // is edited: saved unedited, it counts as picking that reading
  typos: [],            // the line's typo marks, [{word, count, printed, intended}] on the
                        // box's words (boxWords), kept on them as the box is edited
  typoText: "",         // the box's text the marks stand on
  typoAt: null,         // the misprint panel, open: {words, sel, anchor, cursor, guess}, the
                        // box's words (boxWords), the chosen ones [lo, hi] or null, the end
                        // a shift+click extends from, the box's selection [start, end] to
                        // give back on closing, and Should be as last prefilled
  agreementNote: null,  // home's notice after "I agree", when it cut a practice save off
  done: 0,              // the end-of-page screen shown, counted (doneScreen), so its
                        // plants, loaded after it, land on it and not on a later one
  books: [],            // GET /api/me's `books`: a finished page of another book names it
};

// --- the server ------------------------------------------------------------------

let AUTH = null; // auth.js: Firebase Auth on Hosting, the dev stub locally

async function headers(json) {
  // The Firebase ID token in Authorization (refreshed by the SDK), or locally X-Dev-User.
  const h = await AUTH.headers();
  if (json) h["Content-Type"] = "application/json";
  return h;
}

async function api(path, { method = "GET", body } = {}) {
  const r = await fetch(path, { method, headers: await headers(body !== undefined),
    body: body === undefined ? undefined : JSON.stringify(body) });
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  // the current agreement isn't accepted (it changed since sign-in): its screen opens
  if (needsAgreement({ status: r.status, data }) && $("agreement").hidden) agreementScreen();
  return { status: r.status, data };
}

function needsAgreement(r) {
  return r.status === 403 && !!r.data && r.data.code === AGREEMENT_REQUIRED;
}

function detail(r) {
  return (r.data && r.data.detail) || `error ${r.status}`;
}

// --- the saves kept in the browser -----------------------------------------------------

const queueKey = () => `labeler.queue.${S.uid}`;
const rejectedKey = () => `labeler.rejected.${S.uid}`;
const lineKey = (claim, region) => `${claim}|${region}`;

function queue() {
  return JSON.parse(localStorage.getItem(queueKey()) || "[]");
}

function rejected() {
  return JSON.parse(localStorage.getItem(rejectedKey()) || "{}");
}

function withStore(fn) {
  // One read-modify-write of the queue and the rejected saves at a time, across tabs.
  if (navigator.locks) return navigator.locks.request(`labeler.store.${S.uid}`, async () => fn());
  return Promise.resolve(fn());
}

function enqueue(item) {
  return withStore(() => {
    localStorage.setItem(queueKey(), JSON.stringify([...queue(), item]));
  });
}

function settle(item, refusal) {
  // The server answered `item`: take it off the queue. A refusal keeps its text and
  // reason among the rejected saves; a later save of the line clears them.
  return withStore(() => {
    localStorage.setItem(queueKey(),
      JSON.stringify(queue().filter((q) => q.client_id !== item.client_id)));
    const rej = rejected();
    const k = lineKey(item.claim, item.region);
    if (refusal) rej[k] = { text: item.text, status: item.status, typos: item.typos, detail: refusal };
    else delete rej[k];
    localStorage.setItem(rejectedKey(), JSON.stringify(rej));
  });
}

function pendingFor(claimId) {
  return queue().filter((q) => q.claim === claimId);
}

function scheduleRetry(ms) {
  if (S.retry) return;
  S.retry = setTimeout(() => { S.retry = null; flush(); }, ms);
}

async function flush() {
  // One tab sends at a time; the others see the result through `storage` events.
  if (!S.uid) return;
  const send = async () => {
    while (queue().length) {
      const item = queue()[0];
      let r;
      try {
        const body = item.key
          ? { client_id: item.client_id, key: item.key, seconds: item.seconds }
          : { client_id: item.client_id, text: item.text, status: item.status,
            seconds: item.seconds };
        if (item.typos && item.typos.length) body.typos = sent(item.typos);
        r = await api(`/api/claims/${item.claim}/lines/${item.region}`, { method: "PUT", body });
      } catch (e) {
        r = null; // offline
      }
      if (!r || r.status >= 500 || r.status === 401 || r.status === 429) {
        // Kept, and retried: a network error, the server, a sign-in that ran out, or the
        // rate limit.
        if (r && r.status === 401) {
          banner(SIGNED_OUT);
          S.signedOut = true;
        }
        scheduleRetry(3000);
        return;
      }
      if (S.signedOut) {  // the server answers again: the sign-in banner is out of date
        S.signedOut = false;
        if ($("banner").textContent === SIGNED_OUT) banner(null);
      }
      // kept: sent again once the agreement is accepted (agreementSubmit flushes)
      if (needsAgreement(r)) return;
      await settle(item, r.status === 200 ? null : detail(r));
      answered(item, r);
    }
  };
  if (navigator.locks) {
    await navigator.locks.request(`labeler.flush.${S.uid}`, { ifAvailable: true },
      async (lock) => { if (lock) await send(); });
  } else {
    await send();
  }
}

// --- screens ---------------------------------------------------------------------

function show(id) {
  // One screen at a time. Its class on the body sets its layout (app.css), and hides the
  // top bar's nav on the label screen, focus mode, and the agreement (chrome.css)
  for (const s of ["signin", "agreement", "home", "books", "label", "done"]) {
    $(s).hidden = s !== id;
    document.body.classList.toggle(`screen-${s}`, s === id); // each screen's layout (app.css)
  }
  // any other screen leaves #books, so the Books link and "Change book" open it again; the
  // sign-in keeps it, for start() to open once signed in
  if (id !== "books" && id !== "signin" && location.hash === "#books") {
    history.replaceState(null, "", location.pathname + location.search);
  }
}

function banner(text) {
  $("banner").hidden = !text;
  $("banner").textContent = text || "";
}

function showSignIn(message, forms = true) {
  $("signin-dev").hidden = !forms || AUTH.mode !== "dev";
  $("signin-firebase").hidden = !forms || AUTH.mode !== "firebase";
  $("signin-msg").textContent = message || "";
  show("signin");
}

async function start() {
  // /#books (a reload, a bookmark, the admin page's Books link) opens the catalogue: read
  // first, since home() shows home, which clears the hash
  const wantBooks = location.hash === "#books";
  let me;
  try {
    S.rules = (await api("/api/text-rules")).data;
    S.uid = await AUTH.ready();
    if (!S.uid) return showSignIn();
    me = await api("/api/me");
  } catch (e) {
    me = { status: 0, data: null }; // offline
  }
  if (me.status === 401 || me.status === 403) {
    // the sign-in isn't accepted, or the account isn't (or no longer) a contributor: say
    // why, and sign out
    const why = me.status === 403 ? detail(me) : "Sign in again.";
    await AUTH.signOut();
    S.uid = null;
    showSignIn(why);
    return;
  }
  if (me.status !== 200) {
    // the server or the network: keep the sign-in (and any saves waiting) and say so
    showSignIn(`The server didn't answer (${me.status || "no connection"}): reload the `
      + "page to try again. Your sign-in and any unsent saves are kept.", false);
    return;
  }
  $("who").textContent = me.data.first_name;
  $("account").hidden = false;
  rememberAll(S.uid); // the folded sections, as this person left them on this device
  if (me.data.agreement.agreed) flush(); // else after "I agree"
  home(me.data);
  // the admin page's menu links "Agreement and credit" here (/#agreement)
  if (location.hash === "#agreement") {
    history.replaceState(null, "", location.pathname);
    if (me.data.agreement.agreed) agreementScreen();
  } else if (wantBooks && me.data.agreement.agreed) {
    booksScreen();
  }
}

// --- the contributor agreement ---------------------------------------------------------

let AGREEMENT = null; // GET /api/agreement as last shown

async function agreementScreen() {
  // The agreement and privacy note, then the credit choice and "I agree" (or, once the
  // current version is accepted, "Save" for the credit choice alone).
  show("agreement");
  S.mode = "label";
  AGREEMENT = null;
  $("agreement-msg").textContent = "";
  $("agreement-lead").textContent = "Loading…";
  $("agreement-ok").disabled = true; // until the texts it agrees to are shown
  let r;
  try {
    r = await api("/api/agreement");
  } catch (e) {
    r = { status: 0, data: null };
  }
  if (r.status !== 200) {
    $("agreement-lead").textContent = "";
    $("agreement-msg").textContent = `The agreement didn't load (${r.status ? detail(r)
      : "no connection"}): reload the page to try again.`;
    return;
  }
  const a = (AGREEMENT = r.data);
  $("agreement-text").innerHTML = a.agreement_html; // rendered on the server, escaped
  $("privacy-text").innerHTML = a.privacy_html;
  $("agreement-credit").checked = a.credit;
  $("agreement-name").textContent = a.credit_name ? ` (${a.credit_name})` : "";
  $("agreement-ok").disabled = false;
  $("agreement-home").hidden = !a.agreed;
  if (a.agreed) {
    $("agreement-title").textContent = "Agreement and credit";
    $("agreement-lead").textContent = `You accepted version ${a.version} on `
      + `${new Date(a.agreed_at).toLocaleDateString()}. You can change how you're credited `
      + "below.";
    $("agreement-ok").textContent = "Save";
  } else {
    $("agreement-title").textContent = a.accepted ? "The agreement has changed" : "The contributor agreement";
    $("agreement-lead").textContent = (a.accepted
      ? `Version ${a.version} replaces the version you accepted. `
      : "Thank you for helping! ")
      + "Please read the contributor agreement and the privacy note below. Press "
      + "\u201cI agree\u201d to start labeling. Anything you've already saved is kept.";
    $("agreement-ok").textContent = "I agree";
  }
  window.scrollTo(0, 0);
}

async function agreementSubmit(e) {
  e.preventDefault();
  if (!AGREEMENT) return;
  const was = AGREEMENT.agreed;
  $("agreement-ok").disabled = true;
  $("agreement-msg").textContent = "";
  let r;
  try {
    r = await api("/api/agreement", { method: "POST",
      body: { version: AGREEMENT.version, credit: $("agreement-credit").checked } });
  } catch (e2) {
    r = { status: 0, data: null };
  }
  $("agreement-ok").disabled = false;
  if (r.status === 409) {
    // a new version since the screen loaded: show it
    await agreementScreen();
    $("agreement-msg").textContent = detail(r);
    return;
  }
  if (r.status !== 200) {
    $("agreement-msg").textContent = `Not saved (${r.status ? detail(r) : "no connection"}): `
      + "try again.";
    return;
  }
  AGREEMENT = null;
  flush(); // saves held back by the agreement go now
  await goHome();
  if (was) $("notice").textContent = "Your credit choice is saved.";
  else if (S.agreementNote) $("notice").textContent = S.agreementNote;
  S.agreementNote = null;
  $("notice").hidden = !$("notice").textContent;
}

function home(me) {
  // The dashboard (maintainer, 2026-12-06; the UX redesign, 2026-12-23: D3, D5): a
  // greeting, the one way on first (my page in progress, Continue labeling, the page I
  // finished last), then the changes waiting for a decider, for admins what waits for them,
  // my progress and the book's, and my finished pages; the folded sections last. Before any
  // of it, the current agreement (agreementScreen).
  if (!me.agreement.agreed) return agreementScreen();
  show("home");
  S.mode = "label";
  S.books = me.books || [];
  S.role = me.role;
  S.agreed = true;
  const name = (me.first_name || "").trim();
  $("hello").textContent = name ? `Hi ${name}` : "Hi there!";
  workingOn(me);
  $("finished-pages").replaceChildren();
  $("finished-wrap").hidden = true; // the dashboard lists them (finishedPages)
  $("home-error").textContent = "";
  $("notice").hidden = !me.notice;
  $("notice").textContent = me.notice || "";
  verifyNote(me.verification);
  pausedNote(me.paused_practice || []);
  $("decide-card").hidden = true;
  $("checks-wrap").hidden = true;
  for (const id of [
    "stats", "tile-current", "empty", "last-wrap", "dash-note", "admin-strip", "team-card",
  ]) {
    $(id).hidden = true;
  }
  // admins: open a chosen page (the server takes `page` from any worker; only admins get
  // the control)
  $("open-card").hidden = me.role !== "admin";
  $("open-msg").textContent = "";
  $("open-list").replaceChildren(); // a page's state may have changed since
  S.practice = me.practice || null;
  // admins are never gated (practice.gate), whatever their trust says
  const away = me.role !== "admin" && (!!me.practice || me.trust === "paused");
  $("practice-card").hidden = !away;
  unseenResult();
  $("continue-wrap").hidden = away;
  if (away) {
    // in practice, or paused: the practice card instead of the dashboard and real pages
    practiceHome(me);
    return;
  }
  dashboard();
  if (me.role === "admin") {
    attention();
  } else {
    teamAccuracy();
  }
}

function workingOn(me) {
  // The book I work on, and the way to the catalogue (#books): home's "Working on" line and
  // the top bar's Books link show once two or more books are served to me, so a screen
  // with one book is as it was; admins always have the Books link, since the catalogue
  // shows them every book in the registry (docs/backlog/book_catalogue.md, BA-6). The
  // queue, the search and my claims are the chosen book's.
  const many = (me.books || []).length > 1;
  const admin = me.role === "admin";
  const title = (me.books || []).find((b) => b.id === me.book)?.title || "";
  $("working-on").hidden = !many;
  $("working-title").textContent = title;
  $("nav").hidden = !admin && !many;
  $("nav-books").hidden = !admin && !many;
  $("nav-admin").hidden = !admin;
  $("nav-book").textContent = title ? ` · ${title}` : "";
  current("nav-label");
}

function current(id) {
  // the top bar's link to the screen shown
  for (const a of ["nav-label", "nav-books"]) {
    if (a === id) $(a).setAttribute("aria-current", "page");
    else $(a).removeAttribute("aria-current");
  }
}

// --- the book catalogue (#books; GET /api/books; docs/backlog/book_catalogue.md, BA-6) --

const BOOKS_SHOWN = 12; // cards to a page
const TRUST_SHOWN = {
  practice: "practice pages first",
  provisional: "provisional",
  trained: "trained",
  paused: "paused",
};
const STATUS_SHOWN = { live: "live", loaded: "admins only", research: "research only" };
let SHELF = null; // GET /api/books as last loaded
let SHELF_PAGER = null;

// A search folds case and compatibility forms (Armenian too: Ա and ա, և and եւ)
const foldSearch = (t) => (t || "").normalize("NFKC").toLocaleLowerCase();

function bookText(b) {
  // what a search reads on a card: its titles, description, edition, language, script and
  // keywords
  const e = b.edition || {};
  return foldSearch([b.title, b.title_en, b.description, e.place, e.press, e.year, b.language,
    b.script, ...(b.keywords || [])].filter((x) => x !== null && x !== undefined).join("\n"));
}

async function booksScreen() {
  if (!S.uid || !S.agreed) return;
  show("books");
  // the view's address, so a reload opens it again (start() showed home first, which
  // cleared it)
  if (location.hash !== "#books") history.replaceState(null, "", "#books");
  S.mode = "label";
  current("nav-books");
  window.scrollTo(0, 0);
  $("books-title").setAttribute("tabindex", "-1");
  $("books-title").focus({ preventScroll: true });
  $("books-msg").textContent = "";
  let r;
  try {
    r = await api("/api/books");
  } catch (e) {
    r = { status: 0, data: null };
  }
  if (r.status !== 200) {
    $("books-msg").textContent = `The books didn't load (${r.status ? detail(r)
      : "no connection"}): reload the page to try again.`;
    return;
  }
  SHELF = r.data;
  const gone = SHELF.unregistered || [];
  // admins: books with pages that the registry doesn't name, served to no one (BA-11)
  $("books-unregistered").hidden = !gone.length;
  $("books-unregistered").textContent = gone.length
    ? `Unregistered, served to no one: ${gone.map((u) => `${u.id} (${plural(u.loaded, "page")})`)
      .join(", ")}. Their pages are loaded, but books/books.toml has no entry for them.`
    : "";
  if (!SHELF_PAGER) {
    SHELF_PAGER = new Pager($("books-pager"), {
      heading: $("books-title"), size: BOOKS_SHOWN, noun: "books", render: drawShelf,
      labels: ["Previous", "Next"],
    });
  }
  filterShelf();
}

function filterShelf() {
  if (!SHELF) return;
  const q = foldSearch($("books-q").value.trim());
  const rows = SHELF.books.filter((b) => !q || bookText(b).includes(q));
  $("books-none").textContent = rows.length || !SHELF.books.length ? ""
    : "No book matches your search.";
  SHELF_PAGER.set(rows);
}

function drawShelf(rows) {
  $("book-cards").replaceChildren(...rows.map(bookCard));
}

function bookCard(b) {
  // A card: the Armenian title, the English title, the edition line and the description;
  // chips for the PDF pages, the parts and the script (and, for admins, the status); how
  // far it is done; my trust on it; "Work on this book" or "Current". A research book
  // (admins only) is greyed out, with no button.
  const admin = S.role === "admin";
  const now = b.id === SHELF.book;
  const e = b.edition || {};
  const chip = (text, cls = "") => el("span", { class: `chip ${cls}`.trim() }, text);
  const chips = [chip(`PDF pp.${b.pages[0]}–${b.pages[1]}`)];
  if (b.parts.length) chips.push(chip(`${b.parts.length} parts`));
  chips.push(chip(b.script));
  // the status, a badge for admins (a research book's, "research only", with its dashed frame)
  if (admin && b.status) chips.push(chip(STATUS_SHOWN[b.status] || b.status, `status-${b.status}`));
  let done;
  if (b.progress && b.progress.pages) {
    const bar = el("progress", { max: b.progress.pages, value: b.progress.pages_done });
    const pct = Math.round((100 * b.progress.pages_done) / b.progress.pages);
    done = el("div", { class: "book-done" }, bar,
      el("span", {}, `${b.progress.pages_done.toLocaleString()} of `
        + `${b.progress.pages.toLocaleString()} pages done (${pct}%)`));
  } else {
    done = el("div", { class: "book-done hint" }, b.loaded ? "No pages to label yet"
      : "No pages loaded");
  }
  const foot = el("div", { class: "book-foot" });
  if (now) {
    foot.append(el("button", { type: "button", class: "round", disabled: true,
      "aria-current": "true" }, "Current"));
  } else if (b.served) {
    const go = el("button", { type: "button", class: "primary round" }, "Work on this book");
    go.setAttribute("aria-label", `Work on this book: ${b.title}`);
    go.onclick = () => chooseBook(b, go);
    foot.append(go);
  }
  if (admin && now) foot.append(el("a", { class: "book-admin", href: "admin.html" }, "Admin view ›"));
  return el("li", { class: `book-card${now ? " current" : ""}${b.status === "research" ? " research" : ""}` },
    el("h2", { lang: "hy" }, b.title),
    el("p", { class: "book-en" }, b.title_en),
    el("p", { class: "book-edition" }, [e.place, e.press, e.year].filter(Boolean).join(", ")),
    el("p", { class: "book-desc" }, b.description),
    el("p", { class: "chips" }, ...chips),
    done,
    // an admin's trust says nothing (practice.gate lets admins through)
    el("p", { class: "book-trust hint" },
      `You: ${admin ? "admin" : TRUST_SHOWN[b.trust] || b.trust}`),
    foot);
}

async function chooseBook(b, button) {
  // POST /api/me/book, then home on that book; refused while I hold a page of another,
  // or have a practice page of another open (the server's reason shows here)
  button.disabled = true;
  $("books-msg").textContent = "";
  let r;
  try {
    r = await api("/api/me/book", { method: "POST", body: { book: b.id } });
  } catch (e) {
    r = { status: 0, data: null };
  }
  button.disabled = false;
  if (r.status !== 200) {
    $("books-msg").textContent = r.status ? detail(r) : "No connection: try again.";
    return;
  }
  history.replaceState(null, "", location.pathname);
  goHome();
}

// The convention for a poorly printed letter (maintainer, 2026-12-08; Phase 12, "Text
// rules"): the practice intro says it before page 1, and each worn note repeats its end.
const TYPO_RULE = "Type a letter as printed only when the print clearly has a misprint: for "
  + "ճոնաւորութիւն, type the ո, even though ճգնաւորութիւն is obviously meant.";
const CONVENTION = "Where a letter is faded or poorly printed and looks like another letter, "
  + "type the letter the word clearly needs. " + TYPO_RULE;

// The practice rule, as home's intro and a set's end state it (maintainer, 2026-12-15;
// Phase 12, "Contributors").
const PRACTICE_RULE = "To pass: don't change any text that was already right, and type lines "
  + "shown blank exactly. Find at least half of the planted mistakes across the set's pages. "
  + "A mistake already in the text that slips past you won't fail you, but fix every one you "
  + "see.";
const WAITING = "No new practice pages are ready yet: the maintainer will let you know.";
const PENDING = "Your result waits on a key you flagged: the maintainer will check it and "
  + "let you know.";
const BLOCKED = "Thank you for your work on the practice pages. The maintainer will be in "
  + "touch about next steps.";

const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const VERIFY_NOTE = "You passed a one-page practice set for this book. A check is under "
  + "way: the planted mistakes in your first real pages of it confirm it.";

function verifyNote(v) {
  // Provisional on this book (GET /api/me's `verification`; maintainer, 2026-12-23): a
  // one-page practice set passed, and the first planted mistakes in real work decide.
  // Home says only that a check is under way, never its counts.
  $("verify-note").hidden = !v;
  if (!v) return;
  $("verify-note").textContent = VERIFY_NOTE;
}

function pausedNote(kept) {
  // My practice pages kept on other books (GET /api/me's `paused_practice`; BA-11,
  // maintainer, 2026-12-24): paused while a book isn't served, kept as I left it, and
  // picked up from that book's practice card once it is again.
  $("paused-note").hidden = !kept.length;
  $("paused-note").textContent = kept.map((p) => (p.served
    ? `Your practice on ${p.title} is paused: ${pageName(p)} is kept as you left it. `
      + `Choose ${p.title} to pick it up.`
    : `Your practice on ${p.title} is paused while the book is unavailable: `
      + `${pageName(p)} is kept as you left it.`)).join(" ");
}

function practiceHome(me) {
  // Where a contributor in practice stands (GET /api/me's `practice`), and the one way
  // on: start or continue a practice page of a set. Blocked after 3 failed sets, waiting
  // for pages or for a ruling, or paused by the maintainer, home shows only that message.
  const st = me.practice;
  const go = $("practice-go");
  $("practice-cta").hidden = true;
  let title = "", text = "";
  if (!st) {
    text = "Your labeling is paused: the maintainer will be in touch.";
  } else if (st.state === "blocked") {
    text = BLOCKED;
  } else if (st.state === "none" || st.state === "passed") {
    text = "The practice pages aren't ready yet: the maintainer will let you know.";
  } else if (st.state === "waiting") {
    text = WAITING;
  } else if (st.state === "pending") {
    title = "Practice";
    text = PENDING;
  } else {
    const at = practiceAt(st.next);
    $("practice-cta").hidden = false;
    if (st.state === "active" && st.paused) {
      // paused while the book wasn't served (BA-11): the same page, as I left it
      title = "Practice";
      text = "Your practice page was paused while this book was unavailable. It is kept as "
        + "you left it.";
      go.textContent = `Pick up practice page ${at} where you left it`;
    } else if (st.state === "active") {
      title = "Practice";
      text = "You have a practice page open.";
      go.textContent = `Continue practice page ${at}`;
    } else if (st.set) {
      title = `Practice set ${st.set.n}`;
      text = `Next: practice page ${at}. ${PRACTICE_RULE}`;
      go.textContent = `Start practice page ${at}`;
    } else if (st.last) {
      title = `Practice set ${st.last.n + 1}`;
      text = `Your last practice set wasn't passed. Here are ${count(st.pages.length, "new "
        + "practice page")}, with the same rules. ${PRACTICE_RULE}`;
      go.textContent = `Start practice page ${at}`;
    } else if (st.short) {
      title = "Practice first";
      text = "You're trained on another book, so this book's practice is one page. After "
        + "each line you save, you'll see whether it matches the answer key, with the "
        + `differences marked, and any planted mistake on it. ${PRACTICE_RULE} Then your first `
        + "planted mistakes in real work confirm it. " + CONVENTION;
      go.textContent = `Start practice page ${at}`;
    } else {
      title = "Practice first";
      text = `Before real pages, you'll label a set of ${count(st.pages.length, "practice page")}. `
        + "After each line you save, you'll see whether it matches the answer key, with the "
        + `differences marked, and any planted mistake on it. ${PRACTICE_RULE} If a set isn't `
        + "passed, you'll get new pages. " + CONVENTION;
      go.textContent = `Start practice page ${at}`;
    }
  }
  $("practice-title").hidden = !title;
  $("practice-title").textContent = title;
  $("practice-text").textContent = text;
}

const resultKey = () => `labeler.practice.result.${S.uid}`;

function unseenResult() {
  // A practice page that ended (its last first save) whose result wasn't shown, say after
  // a reload: home offers it (GET /api/practice/{id}/result).
  const id = localStorage.getItem(resultKey());
  $("practice-result-wrap").hidden = !id;
  $("practice-result").onclick = id ? () => practiceResult(Number(id)) : null;
}

function practiceAt(page, pages = (S.practice?.pages || []).map((x) => x.page)) {
  // "k of n": the practice page's place in its set (`pages`, by default the open set's or
  // the next set's).
  const i = pages.indexOf(page);
  return `${i < 0 ? "?" : i + 1} of ${pages.length}`;
}

async function practiceGo() {
  // My open practice page, else my set's next one, else a new set's first (POST
  // /api/practice).
  $("home-error").textContent = "";
  const r = await api("/api/practice", { method: "POST" });
  if (r.status !== 200) {
    // from home, or from a practice page's end (its Next)
    const out = $("done").hidden ? $("home-error") : $("done-outcome");
    out.hidden = false;
    out.textContent = detail(r);
    return;
  }
  // a page that ended on this call (its last line retired by a bad-crop fix): home offers
  // its result again after a reload, as after its last save
  if (r.data.attempt.state !== "active") localStorage.setItem(resultKey(), `${r.data.attempt.id}`);
  await enter(r.data, "practice");
}

async function dashboard() {
  // GET /api/progress: my counts, my page in progress, the book's, the changes waiting.
  // The tiles show only once their numbers are in; a failure says so in one quiet line.
  let r;
  try {
    r = await api("/api/progress");
  } catch (e) {
    r = { status: 0 }; // offline
  }
  if (r.status !== 200) {
    $("dash-note").hidden = false;
    return;
  }
  $("stats").hidden = false;
  const { mine, current, book, decide } = r.data;
  const fresh = !current && !mine.pages_done && !mine.lines_saved;
  $("tile-pages").hidden = fresh;
  $("tile-lines").hidden = fresh;
  $("empty").hidden = !fresh;
  $("mine-pages").textContent = mine.pages_done.toLocaleString();
  $("mine-lines").textContent = mine.lines_saved.toLocaleString();
  $("tile-current").hidden = !current;
  if (current) {
    $("current-page").textContent = pageName(current);
    $("current-note").textContent = `${current.saved} of ${current.lines} lines saved`;
    $("current-bar").max = Math.max(1, current.lines);
    $("current-bar").value = current.saved;
  }
  // the pages done of the pages to label, and how far those reach into the book
  // (maintainer, 2026-12-06)
  $("book-pages").textContent = `${book.pages_done} of ${book.pages}`;
  $("book-note").textContent = `${book.pages} of ${book.total} pages in the book have lines to label`;
  $("book-bar").max = Math.max(1, book.pages);
  $("book-bar").value = book.pages_done;
  finishedPages(r.data.finished, mine.pages_done);
  const waiting = decide && decide.count;
  // the checks among the items I decided (R1 design: known-answer items), once there is one
  const checks = decide && decide.checks;
  const checked = checks && checks.of;
  // the strip shows while changes wait or I have check results; with none waiting, the
  // results stay and Decide changes goes
  $("decide-card").hidden = !(waiting || checked);
  $("decide").hidden = !waiting;
  // the count only: no line is named, so none marks the check it isn't (orchestrator,
  // 2026-12-11)
  $("decide-count").textContent = waiting ? `(${decide.count})` : "(none waiting)";
  $("checks-wrap").hidden = !checked;
  if (checked) $("checks-count").textContent = `${checks.found} of ${checks.of}`;
}

async function checkResults() {
  // The checks I answered on the pick screen (GET /api/pick/checks), each as a page's
  // reveal shows a plant: the planted span and what to look for. No line image: the
  // checks come from many pages.
  doneScreen("Checks in the queue");
  const seq = S.done;
  const r = await api("/api/pick/checks");
  if (S.done !== seq) return;
  if (r.status !== 200) {
    $("done-summary").textContent = `The checks didn't load (${detail(r)}).`;
    return;
  }
  const found = r.data.filter((p) => p.found === true).length;
  $("done-summary").textContent = `Some items to decide carry a mistake planted in both `
    + `readings. You found ${found} of ${r.data.length}.`;
  // no line id: the server names no line, which would mark it as gold
  const n = r.data.length;
  const checks = r.data.map((p, i) => ({ ...p, line_id: `Check ${n - i}` }));
  await revealPlants(checks, seq, () => Promise.resolve(null));
}

const FINISHED_SIZE = 10; // rows to a page (D6, phase 1: paged on the client)
const FIN = { rows: [], sort: "latest", pager: null };

function printedAs(e) {
  // A page's printed number, named with its part in a book with two paginations, whose
  // parts both start at 1 (GET /api/me's `books[].parts`: the Ճաշոց's; maintainer,
  // 2026-12-23): "Part 1, printed 95". "" when none is printed.
  if (!e.page_number) return "";
  // a kept practice page's book may not be served: its own `parts` (paused_practice)
  const parts = e.parts || S.books.find((b) => b.id === e.book)?.parts || [];
  const part = parts.find(([first, last]) => first <= e.page && e.page <= last);
  return part ? `${part[2]}, printed ${e.page_number}` : `printed ${e.page_number}`;
}

const pageName = (e) => `Page ${e.page}` + (e.page_number ? ` (${printedAs(e)})` : "");

function finishedPages(rows, total) {
  // The pages I finished that the server lists (every one I can still correct, and the
  // latest 50 of the others: claims.FINISHED_SHOWN), the latest first as it sends them, or
  // in printed page order (by the printed number, then the PDF page; one with no printed
  // number last), found by a PDF or printed page number, ten to a page (maintainer,
  // 2026-12-23: D5, D6). The latest is tagged "Last finished", and the hero links it. Each
  // row is one button, to its results (its end-of-page reveal again; maintainer,
  // 2026-12-07), which have Correct this page while I can still correct it. `total` is
  // every page I finished (mine.pages_done), so a line says how many earlier ones aren't
  // listed.
  FIN.rows = rows;
  $("finished-wrap").hidden = !rows.length;
  $("finished-count").textContent = rows.length ? `(${rows.length.toLocaleString()})` : "";
  const more = Math.max(0, total - rows.length);
  $("finished-more").hidden = !more;
  $("finished-more").textContent = more
    ? `${more.toLocaleString()} earlier finished ${more === 1 ? "page isn't" : "pages aren't"} `
      + "listed."
    : "";
  const last = rows[0];
  $("last-wrap").hidden = !last;
  if (last) {
    $("last-link").textContent = `${pageName(last)}, its results`;
    $("last-link").onclick = () => finished(last.id, null, last);
  }
  drawFinished();
}

function drawFinished(keep = false) {
  // The finished pages as the find box and the order choose, on the pager's page.
  const q = $("finished-q").value.trim().toLowerCase();
  let rows = FIN.rows;
  if (q) {
    rows = rows.filter((e) => String(e.page).startsWith(q)
      || String(e.page_number || "").toLowerCase().startsWith(q));
  }
  if (FIN.sort === "page") {
    const printed = (e) => {
      const n = parseInt(e.page_number, 10);
      return Number.isNaN(n) ? Infinity : n;
    };
    rows = [...rows].sort((a, b) => (printed(a) - printed(b)) || (a.page - b.page));
  }
  FIN.pager.labels(...(FIN.sort === "page" ? ["Previous", "Next"] : ["Newer", "Older"]));
  FIN.pager.set(rows, { keep });
}

function finishedRow(e) {
  // One finished page: its name, when I finished it, whether I can still correct it, all
  // one button to its results; its accessible name says the same, so no two rows read
  // alike.
  const last = e === FIN.rows[0];
  const when = e.ended_at ? `finished ${ago(e.ended_at)}` : "finished";
  // a second book's page names its book (rows come from every book I worked on)
  const book = S.books.length > 1 ? S.books.find((b) => b.id === e.book)?.title : null;
  const b = el("button", { type: "button" },
    el("span", { class: "pg" }, `Page ${e.page}`,
      e.page_number ? el("span", { class: "pr" }, ` · ${printedAs(e)}`) : null,
      book ? el("span", { class: "bk" }, ` · ${book}`) : null,
      last ? el("span", { class: "tag" }, "Last finished") : null),
    el("span", { class: "when" }, when),
    el("span", { class: e.editable ? "state" : "state closed" }, e.editable ? "can correct" : "closed"),
    el("span", { class: "chev", "aria-hidden": "true" }, "›"));
  b.setAttribute("aria-label", `${pageName(e)}${book ? `, ${book}` : ""}, ${when}, `
    + `${e.editable ? "you can still correct it" : "closed"}${last ? ", last finished" : ""}: results`);
  b.onclick = () => finished(e.id, null, e);
  return el("li", { class: last ? "last" : null }, b);
}

function finishedSort(sort) {
  FIN.sort = sort;
  $("sort-latest").setAttribute("aria-pressed", String(sort === "latest"));
  $("sort-page").setAttribute("aria-pressed", String(sort === "page"));
  drawFinished();
}

async function attention() {
  // Admins: how many lines wait for the maintainer (GET /api/admin/queue: a pativ, a bad
  // crop, an unlisted character), as the top bar's badge and home's one admin strip; the
  // lines themselves are on the admin page's Overview (maintainer, 2026-12-23: D3).
  let r;
  try {
    r = await api("/api/admin/queue");
  } catch (e) {
    r = { status: 0 };
  }
  const n = r.status === 200 ? r.data.length : null;
  adminBadge(n || 0);
  const text = $("admin-attention");
  if (n) text.replaceChildren(el("a", { href: "admin.html#overview" }, attentionCount(n)));
  else text.textContent = n === 0 ? "Nothing needs your attention."
    : "What needs your attention didn't load.";
  $("admin-strip").hidden = false;
}

// The contributors' kinds of line (labeler.accuracy.TEAM_SLICES), in the server's order;
// colours .acc-k0 to .acc-k2, as the admins' pie starts.
const TEAM_SLICES = [
  ["machine", "Machine text, not reviewed by people"],
  ["reviewed", "Reviewed by people"],
  ["practice", "Practice pages: the answer key"],
];

async function teamAccuracy() {
  // Contributors: GET /api/accuracy (DC1, DC8 as changed): how accurate the book is, its
  // lines by kind and the team's lines to each release bar. Aggregates only: nobody is
  // named or counted. The estimate and the catch rate move only when a round of the audit
  // is complete; before the first, the estimate is the rough one, marked so. Shown only
  // once its numbers are in.
  let r;
  try {
    r = await api("/api/accuracy");
  } catch (e) {
    return;
  }
  if (r.status !== 200) return;
  const d = r.data;
  const pct = (x, digits = 1) => `${(100 * x).toFixed(digits)}%`;
  // a lower bound never rounds up (as the admins' panel shows it)
  const pctFloor = (x, digits = 1) => {
    const scale = 10 ** digits;
    return `${(Math.floor(100 * x * scale + 1e-9) / scale).toFixed(digits)}%`;
  };
  const num = (x) => Number(x).toLocaleString();
  const est = d.estimate;
  const look = est ? est.look : null;
  // the look the estimate stands on; a rough estimate stands on none
  $("team-asof").textContent = look
    ? `as of the audit's ${pct(look.share, 0)} round`
      + (look.at ? `, ${new Date(look.at).toLocaleDateString()}` : "")
    : est && est.basis === "rough" ? "the machine draft's rough estimate" : "";

  if (est && est.basis === "look") {
    $("team-point").textContent = pct(1 - est.point / d.lines);
    $("team-point-label").textContent = "of lines right (estimate)";
    $("team-point-note").textContent =
      `about ${num(Math.round(est.point))} of ${num(d.lines)} lines wrong`;
  } else if (est && est.basis === "rough") {
    $("team-point").textContent = `≈${pct(1 - est.point / d.lines)}`;
    $("team-point-label").textContent = "of lines right (rough)";
    $("team-point-note").textContent = "rough: the machine text before review, from the "
      + "sample checked before R0; "
      + `about ${num(Math.round(est.point))} of ${num(d.lines)} lines wrong`;
  } else {
    $("team-point").textContent = "–";
    $("team-point-label").textContent = "of lines right (estimate)";
    $("team-point-note").textContent = "not known yet";
  }
  const sure = est && est.bound != null;
  // a small round's bound can exceed the book's lines: never below 0% right
  const most = sure ? Math.min(est.bound, d.lines) : null;
  $("team-lower").textContent = sure ? pctFloor(1 - most / d.lines) : "–";
  $("team-lower-note").textContent = sure
    ? `at most ${num(most)} lines wrong`
    : "not yet: it comes from the audit's complete rounds";
  // a book whose release bar counts letters (the Ճաշոց's; maintainer, 2026-12-23): the
  // figures are counted on letters, the exact text's said beside them
  if (est && est.counted_on === "letters") {
    $("team-point-label").textContent += ", counted on letters";
    if (est.exact.point != null) {
      $("team-point-note").textContent += `; the exact text: about ${num(Math.round(est.exact.point))}`;
    }
    if (sure && est.exact.bound != null) {
      $("team-lower-note").textContent += `; the exact text: at most ${num(Math.min(est.exact.bound, d.lines))}`;
    }
  }
  const cr = d.catch_rate;
  $("team-catch").textContent = cr && cr.plants ? pct(cr.caught / cr.plants, 0) : "–";
  $("team-catch-note").textContent = cr
    ? `${num(cr.caught)} of ${num(cr.plants)}, by the audit's last complete round`
    : "from the audit's first complete round";
  if (cr && est && est.counted_on === "letters") {
    $("team-catch-note").textContent += " (the plants that change letters)";
  }

  // the lines by kind: one bar, and a table naming each kind with its count and share
  const total = d.lines || 1;
  const bar = $("team-bar");
  const tbody = $("team-slices");
  bar.querySelectorAll("rect").forEach((el) => el.remove());
  tbody.innerHTML = "";
  let x = 0;
  TEAM_SLICES.forEach(([key, label], k) => {
    const n = d.slices[key] || 0;
    if (n) {
      const seg = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      const w = (100 * n) / total;
      for (const [a, v] of [["x", x], ["y", 0], ["width", w], ["height", 1]]) {
        seg.setAttribute(a, v);
      }
      seg.setAttribute("class", `acc-k${k}`);
      const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
      title.textContent = `${label}: ${num(n)} lines (${pct(n / total)})`;
      seg.append(title);
      bar.append(seg);
      x += w;
    }
    const sw = document.createElement("span");
    sw.className = `acc-swatch acc-k${k}`;
    const tr = document.createElement("tr");
    [sw, label, num(n), pct(n / total)].forEach((v, i) => {
      const td = document.createElement("td");
      if (i >= 2) td.className = "num";
      if (v instanceof Node) td.append(v); else td.textContent = v;
      tr.append(td);
    });
    tbody.append(tr);
  });

  // the team's lines to each release bar (the book's 95% bound ≤ 1%, 0.5%, 0.1% wrong),
  // as held at the latest look
  const bars = $("team-bars");
  bars.innerHTML = "";
  if (!d.bars || !d.bars.length) {
    // held from a look, like the estimate: none before the audit's first complete round
    // (or none projected: a letters bar with no letters-only stage-0 rate)
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 2;
    td.className = "hint";
    td.textContent = "from the audit's first complete round";
    tr.append(td);
    bars.append(tr);
  }
  for (const b of d.bars || []) {
    const right = (100 - parseFloat(b.bar)).toFixed(1).replace(/\.0$/, "");
    const lines = b.lines == null ? "not in this cycle" : b.lines === 0 ? "reached" : num(b.lines);
    const tr = document.createElement("tr");
    for (const [v, cls] of [[`${right}% right`, ""], [lines, "num"]]) {
      const td = document.createElement("td");
      td.className = cls;
      td.textContent = v;
      tr.append(td);
    }
    bars.append(tr);
  }
  // folded, the summary says the first tile and the catch rate (D4)
  const sum = [`${$("team-point").textContent} ${$("team-point-label").textContent}`];
  if (cr && cr.plants) sum.push(`${$("team-catch").textContent} of planted mistakes found`);
  $("team-sum").textContent = sum.join(" · ");
  $("team-card").hidden = false;
}

async function goHome() {
  S.pkg = null;
  home((await api("/api/me")).data);
}

function toHome() {
  // The label screen's Home button, and the header's title on any screen (maintainer,
  // 2026-12-15): saves still queued stay queued, and are sent from home as from anywhere.
  if (!S.uid) return;
  S.mode = "label";
  goHome();
}

async function claim(page, error = "home-error", book = null) {
  // No page: my page in progress, else the next free one of my chosen book (POST
  // /api/claims); a page names its book (default: my chosen one). A refusal's reason goes
  // in `error`.
  const body = page ? (book ? { page, book } : { page }) : {};
  const r = await api("/api/claims", { method: "POST", body });
  if (r.status !== 200) {
    $(error).textContent = detail(r);
    return;
  }
  await enter(r.data);
}

// a page's state in the search (claims.search_pages), as Open a page shows it
const PAGE_STATES = {
  claimed: "being labeled", done: "done", practice: "a practice page",
  closed: "not open to you", // with why for admins only (claims.search_pages)
};
const OPEN_SHOWN = 20; // matches listed, at most

async function findPages(e) {
  // Admins: Open a page (home). The pages matching a PDF page, a printed page number or a
  // section title (GET /api/pages?q=), each with its state; a free one opens for pass A
  // through POST /api/claims {page}, whose refusal (gold not ready, no lines to check, a
  // page already held) shows as the server gives it.
  e.preventDefault();
  const q = $("open-q").value.trim();
  const ul = $("open-list");
  $("open-msg").textContent = "";
  ul.innerHTML = "";
  if (!q) return;
  const r = await api(`/api/pages?q=${encodeURIComponent(q)}`);
  if (r.status !== 200) {
    $("open-msg").textContent = detail(r);
    return;
  }
  if (!r.data.length) { // not an error: the list's muted line
    const li = document.createElement("li");
    li.className = "more";
    li.textContent = "No page matches.";
    ul.appendChild(li);
    return;
  }
  for (const p of r.data.slice(0, OPEN_SHOWN)) {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.className = "id";
    name.textContent = pageName(p);
    const title = document.createElement("span");
    title.className = "text";
    // the layout's section titles: each a letter with its box (strings in older seeds)
    const titles = (p.section_titles || []).map((t) => (typeof t === "string" ? t : t.letter))
      .filter(Boolean);
    title.textContent = titles.length ? `section ${titles.join(", ")}` : "";
    let state;
    if (p.state === "free") {
      state = document.createElement("button");
      state.className = "link state";
      state.textContent = "Open";
      state.onclick = () => claim(p.page, "open-msg", p.book);
    } else {
      state = document.createElement("span");
      state.className = "state";
      state.textContent = (PAGE_STATES[p.state] || p.state)
        + (p.why && p.why.length ? `: ${p.why.join("; ")}` : "");
    }
    li.append(name, title, state);
    ul.appendChild(li);
  }
  if (r.data.length > OPEN_SHOWN) {
    const li = document.createElement("li");
    li.className = "more";
    li.textContent = "More pages match: narrow the search.";
    ul.appendChild(li);
  }
}

async function openClaim(id) {
  const r = await api(`/api/claims/${id}`);
  if (r.status !== 200) return goHome();
  await enter(r.data);
}

// --- a claim -----------------------------------------------------------------------

async function enter(pkg, mode = "label") {
  // A claim's package (`label`), or a practice page's (`practice`: no Can't finish, a
  // banner with the page's place in the order, saves that wait for the feedback).
  S.pkg = pkg;
  S.lines = pkg.lines.filter((l) => l.in_package);
  S.typical = typical(pkg.lines);
  const p = pkg.page;
  $("page-title").textContent = pageName(p);
  banner(null);
  S.mode = mode;
  S.busy = false;
  S.unsent = null;
  lineButtons(true);
  const practice = mode === "practice";
  $("release").hidden = practice;
  $("typo").hidden = practice; // practice takes no marks (the server refuses them)
  // nor Illegible, Bad crop or Unlisted: every practice save is done (maintainer,
  // 2026-12-15; the server refuses the others)
  $("trouble").hidden = practice;
  $("practice-banner").hidden = !practice;
  if (practice) {
    $("practice-at").textContent = `Practice set ${pkg.set.n}: page `
      + practiceAt(pkg.attempt.page, pkg.set.pages);
  }
  show("label");
  // The line shows before the page image loads (a background tab can hold up decoding).
  S.img = null;
  const first = S.lines.findIndex((l) => !status(l));
  go(first < 0 ? 0 : first);
  told();
  const img = await loadImageFrom(practice ? `/api/practice/${pkg.attempt.id}/image`
    : `/api/claims/${pkg.claim.id}/image`);
  if (S.pkg !== pkg) return;
  S.img = img;
  drawLine();
  draw();
}

async function loadImageFrom(url,
  failed = "The page image didn't load; the lines can still be typed.") {
  // Loaded once per claim (lines.js, loadImage); the line views are cut from it in the
  // canvas. Without it the line can still be typed.
  try {
    return await loadImage(url, await headers(false));
  } catch (e) {
    if (failed) banner(failed); // the label screen's; the reveal passes none
    return null;
  }
}

function line() {
  return S.lines[S.idx];
}

function status(l) {
  // "pending" (the server hasn't answered), "error" (refused, text kept), "saved", or "".
  // A practice line: "saved" (right the first time), "wrong" (not), or "".
  if (S.mode === "practice") {
    if (!l.saved) return "";
    return l.saved.feedback.first_correct ? "saved" : "wrong";
  }
  const id = S.pkg.claim.id;
  if (queue().some((q) => q.claim === id && q.region === l.region)) return "pending";
  if (rejected()[lineKey(id, l.region)]) return "error";
  return l.saved ? "saved" : "";
}

function latest(l) {
  // The line's latest save as {text, key, typos, status}: unsent, else refused, else saved;
  // or null.
  if (S.mode === "practice") {
    return l.saved ? { text: l.saved.text, key: l.saved.pick, status: l.saved.status } : null;
  }
  const id = S.pkg.claim.id;
  const pending = queue().filter((q) => q.claim === id && q.region === l.region);
  if (pending.length) return pending[pending.length - 1];
  const rej = rejected()[lineKey(id, l.region)];
  if (rej) return rej;
  if (l.saved) return { text: l.saved.text, key: l.saved.pick, typos: l.saved.typos,
    status: l.saved.status };
  return null;
}

function textFor(l) {
  // What the box shows: the latest typed text; empty when an option was picked or
  // nothing is saved yet (the readings show above it).
  const last = latest(l);
  return last && !last.key ? last.text : "";
}

function options(opts, picked) {
  // The readings, numbered, each with every span where it differs from the others
  // marked. Which one came from where isn't shown, and the order is the server's shuffle.
  // A click, like its number key, puts the reading in the box: nothing is saved until
  // Enter confirms the line (the whole-line confirm).
  const ol = $("options");
  ol.innerHTML = "";
  opts.forEach((o, i) => {
    const li = document.createElement("li");
    li.className = [readingClass(i), o.key === picked ? "picked" : ""].join(" ").trim();
    li.dataset.key = o.key;
    const n = document.createElement("span");
    n.className = "n";
    n.textContent = `${i + 1}`;
    const t = document.createElement("span");
    t.className = "reading";
    t.append(...withMarks(o.text, o.marks));
    li.append(n, t);
    li.onclick = () => prefill(o);
    ol.appendChild(li);
  });
  $("options-wrap").hidden = !opts.length;
  prefillMarks();
}

function go(i) {
  if (S.mode === "pick" || !S.lines.length) return;
  S.idx = Math.max(0, Math.min(S.lines.length - 1, i));
  const l = line();
  // its place among the package's lines, as "N of M saved" counts them; the id on hover
  // (maintainer, 2026-12-15)
  $("line-id").textContent = `Line ${S.idx + 1} of ${S.lines.length}`;
  $("line-id").title = l.line_id;
  const box = $("text");
  box.value = textFor(l);
  const last = latest(l);
  options(l.options, last && last.key);
  prefillButtons(l.options);
  $("pick-typos").hidden = true;
  const marks = last && last.typos && last.typos.length ? last.typos : [];
  const keyed = marks.length && last.key ? l.options.find((o) => o.key === last.key) : null;
  if (keyed) prefill(keyed, false); // a reading picked with marks: back in the box, marked
  typoRestore(marks);
  prompts();
  $("line-error").textContent = "";
  feedback(l);
  focusLine();
  S.shownAt = Date.now();
  layoutLine();
  resetView();
  hint();
  pills();
}

function keyList(n) {
  // The number keys of n readings: "1", "1 or 2", "1, 2 or 3".
  const k = Array.from({ length: n }, (_, i) => `${i + 1}`);
  return k.length < 2 ? k.join("") : `${k.slice(0, -1).join(", ")} or ${k[k.length - 1]}`;
}

function caption(n, touch) {
  // The caption above n readings, [its bold start, the rest] (maintainer, 2026-12-15); one
  // reading has no highlights, so its caption says nothing of them (orchestrator, with the
  // maintainer's approval, 2026-12-15).
  const check = "Check the whole line against the image before saving.";
  if (n === 1) {
    const copy = touch ? "Tap it to copy it into the box."
      : "Press 1 (or click it) to copy it into the box.";
    return ["Machine reading.", `${copy} Mistakes can be anywhere. ${check}`];
  }
  const copy = touch ? "Tap one to copy it into the box."
    : `Press ${keyList(n)} (or click one) to copy it into the box.`;
  return ["Machine readings.", `${copy} Highlights show where the readings disagree, but `
    + `mistakes can be anywhere. ${check}`];
}

function prompts() {
  // The words that follow the readings shown and the device (maintainer, 2026-12-15): the
  // caption above the readings, the box's placeholder and the palette's label. A touch
  // screen has no number keys to name.
  const item = S.mode === "pick" ? S.item : line();
  const n = item ? item.options.length : 0;
  const touch = TOUCH.matches;
  const [title, rest] = caption(n, touch);
  const strong = document.createElement("strong");
  strong.textContent = title;
  // none without readings (their list, and the caption with it, is hidden then)
  $("caption").replaceChildren(...(n ? [strong, ` ${rest}`] : []));
  $("text").placeholder = (n && !touch ? `Press ${keyList(n)}, or type the line` : "Type the line")
    + ", then Enter to save";
  $("palette-label").textContent = touch ? "Tap to insert a character:" : "Insert a character:";
  if (S.typoAt) typoRender(); // the misprint panel's words follow the device too
}

// The line statuses' buttons and the status each saves (STATUS_NAMES names them).
const STATUS_BUTTONS = { illegible: "illegible", "bad-crop": "bad-crop", invalid: "unlisted" };

function statusMarks() {
  // Illegible, Bad crop and Unlisted character are quiet until the line's latest save has
  // that status: then that one is red (maintainer, 2026-12-15).
  const l = S.mode === "pick" ? null : line();
  const last = l ? latest(l) : null;
  for (const [st, id] of Object.entries(STATUS_BUTTONS)) {
    const on = !!last && last.status === st;
    $(id).classList.toggle("set", on);
    $(id).setAttribute("aria-pressed", `${on}`);
    // the latest save may still be queued, or refused: "marked", not "saved"
    $(id).title = on ? `Marked ${STATUS_NAMES[st]}` : "";
  }
}

function step(d) {
  // Back/Next and the arrow keys: the line before or after. At either end nothing
  // happens: go() on the same line would show it again from its save, dropping what is
  // typed or prefilled in the box and not yet saved.
  const i = S.idx + d;
  if (i < 0 || i >= S.lines.length) return;
  go(i);
}

function focusLine() {
  // The readings when there are some and nothing is typed, else the box.
  const box = $("text");
  if (!$("options-wrap").hidden && !box.value) $("options").focus();
  else {
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }
}

function shown() {
  // The readings on screen: the package line's, or the adjudication item's.
  return S.mode === "pick" ? S.item.options : line().options;
}

function prefillButtons(opts) {
  // "Prefill with: 1 2" above the box (maintainer, 2026-12-07): a button per reading puts
  // its text in the box, to fix a letter or two. None on a line shown blank. Kept out of
  // the Tab order, so Enter and the number keys never land on one. Shown on a touch screen
  // only (app.css), where no number key fills the box (maintainer, 2026-12-15).
  const div = $("prefill");
  for (const b of div.querySelectorAll("button")) b.remove();
  S.prefill = null;
  opts.forEach((o, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.tabIndex = -1;
    b.dataset.key = o.key;
    if (readingClass(i)) b.className = readingClass(i);
    b.textContent = `${i + 1}`;
    b.title = `Put reading ${i + 1} in the box to edit it (Alt/⌥+${i + 1})`;
    b.onclick = () => prefill(o);
    div.appendChild(b);
  });
  div.hidden = !opts.length;
  prefillMarks();
}

function prefill(o, follow = true) {
  // The reading's text as shown replaces the box's, the cursor at its end; its button
  // stays highlighted until the box is edited. The typo marks follow their words.
  const box = $("text");
  box.value = o.text;
  S.prefill = o;
  prefillMarks();
  if (follow) typoEdited();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
  hint();
  $("line-error").textContent = "";
}

function edited() {
  // Any edit of the box: the text is typed now, not the prefilled reading.
  if (!S.prefill) return;
  S.prefill = null;
  prefillMarks();
}

function prefillMarks() {
  // The reading in the box, unedited: its prefill button lit, its row in the readings, and
  // the box's border, in its colour.
  for (const b of $("prefill").querySelectorAll("button")) {
    const on = !!S.prefill && b.dataset.key === S.prefill.key;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", `${on}`);
  }
  for (const li of $("options").children) {
    const boxed = !!S.prefill && li.dataset.key === S.prefill.key;
    li.classList.toggle("boxed", boxed);
    if (boxed) li.setAttribute("aria-current", "true");
    else li.removeAttribute("aria-current");
  }
  // the box's border in the reading's colour while it holds that reading unedited
  const box = $("text");
  const rows = [...$("options").children];
  const at = S.prefill ? rows.findIndex((li) => li.classList.contains("boxed")) : -1;
  for (let i = 0; i < READING_COLOURS; i++) box.classList.toggle(readingClass(i), i === at);
}

function prefilled() {
  // The prefilled reading when the box still holds it unedited, else null.
  return S.prefill && $("text").value === S.prefill.text ? S.prefill : null;
}

function altPrefill(e) {
  // Alt (⌥) + a number prefills that reading. By e.code: ⌥ + a digit types a symbol on a
  // Mac, so e.key isn't the digit there. Ctrl+Alt is AltGr on Windows, left alone.
  const m = /^Digit([1-9])$/.exec(e.code);
  if (!e.altKey || e.ctrlKey || e.metaKey || !m) return false;
  const o = shown()[Number(m[1]) - 1];
  if (!o) return false;
  e.preventDefault();
  if (!e.repeat) prefill(o);
  return true;
}

function boxSwitch(e) {
  // In the box, a plain number key 1..n switches the reading in it, as a click on the
  // reading would, while the box holds a reading unedited (its row lit), the caret at its
  // end and nothing selected (maintainer, 2026-12-11: so `1`, `2`, Enter saves reading 2
  // and never "…2"). Otherwise the key types its digit: an edited box, the caret
  // elsewhere, a selection, or a digit above n. The same on every item, a check as any.
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !/^[1-9]$/.test(e.key)) return false;
  const o = shown()[Number(e.key) - 1];
  const box = $("text");
  const end = box.value.length;
  if (!o || !prefilled() || box.selectionStart !== end || box.selectionEnd !== end) return false;
  e.preventDefault();
  if (!e.repeat) prefill(o);
  return true;
}

function told() {
  // Before the first labeling on this device: planted mistakes, once (maintainer,
  // 2026-12-06). Closed with × or Got it, it never shows again here.
  // While it shows, the page behind it is inert: Tab can't reach the readings or the box,
  // where a number key would fill the box and Enter save the line.
  if (localStorage.getItem("labeler.told") === "1") return;
  behind(true);
  $("told").hidden = false;
  $("told-ok").focus();
}

function closeTold() {
  localStorage.setItem("labeler.told", "1");
  $("told").hidden = true;
  behind(false);
  if (!$("label").hidden) focusLine();
}

function behind(inert) {
  for (const el of document.querySelectorAll("body > header, body > main")) el.inert = inert;
}

function pills() {
  statusMarks();
  const div = $("pills");
  div.innerHTML = "";
  S.lines.forEach((l, i) => {
    const st = status(l);
    const b = document.createElement("span");
    b.className = `pill ${st} ${i === S.idx ? "current" : ""}`;
    b.title = `Line ${i + 1}${{ pending: " (unsaved)", error: " (refused)",
      wrong: " (not right the first time)" }[st] || ""}`;
    b.onclick = () => { if (i !== S.idx) go(i); }; // the line shown: nothing, as step()
    div.appendChild(b);
  });
  if (S.mode === "practice") {
    // a practice save is never queued: its error stays as practiceSave put it
    const saved = S.lines.filter((l) => l.saved).length;
    const right = S.lines.filter((l) => status(l) === "saved").length;
    $("progress").textContent = `${saved} of ${S.lines.length} saved, ${right} right the first time`;
    return;
  }
  const saved = S.lines.filter((l) => status(l) === "saved").length;
  $("progress").textContent = `${saved} of ${S.lines.length} saved`;
  const rej = rejected()[lineKey(S.pkg.claim.id, line().region)];
  $("line-error").textContent = rej ? `Not saved: ${rej.detail}` : "";
}

// --- typing ------------------------------------------------------------------------

function applyCharMap() {
  const box = $("text");
  const mapped = mapChars(box.value);
  if (mapped !== box.value) {
    const pos = box.selectionStart;
    box.value = mapped;
    box.setSelectionRange(pos, pos);
  }
  hint();
}

function serverFold(raw) {
  const text = [...raw.normalize("NFC").replace(ZERO_WIDTH, "").split(/\s+/).filter(Boolean)
    .join(" ")].map((c) => S.rules.char_map[c] || c);
  const out = [];
  text.forEach((c, i) => {
    const prev = out[out.length - 1];
    if ("-‐֊".includes(c) && i === text.length - 1 && LETTER.test(prev || "")) c = "֊";
    else if (c === "-" && (prev === undefined || prev === " " || PUNCTUATION.includes(prev))) c = "—";
    out.push(c);
  });
  return out.join("");
}

function numeral(word) {
  // text.numeral: at most one letter per decimal place, the places falling
  const places = [...word].map((c) => NUMERALS.indexOf(c.toUpperCase()));
  return places.every((p) => p >= 0)
    && places.every((p, i) => i === 0 || Math.floor(places[i - 1] / 9) > Math.floor(p / 9));
}

function serverRead(raw) {
  // `raw` as the server stores it (text.normalize): folded, chapter numerals upper-cased,
  // and the ՚ի rule.
  let text = serverFold(raw);
  const spans = new Set();
  for (const re of CHAPTER) {
    for (const m of text.matchAll(re)) if (numeral(m[1])) spans.add(m.indices[1].join(","));
  }
  for (const span of spans) {
    const [a, b] = span.split(",").map(Number);
    text = text.slice(0, a) + text.slice(a, b).toUpperCase() + text.slice(b);
  }
  return text.replace(STANDALONE_I, "$1՚ի");
}

function unlistedNow() {
  // What the server would refuse: characters outside the allowlist after its fold (so a
  // mid-word `-` is listed, a line-end one isn't).
  return [...new Set([...serverFold($("text").value)].filter((c) => !S.rules.allowed.includes(c)))];
}

function hint() {
  const bad = unlistedNow();
  $("hint").textContent = bad.length
    ? `Not in the allowlist: ${bad.map((c) => `"${c}" U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`).join(", ")}. Fix it, or press Unlisted character.`
    : "";
}

function insert(c) {
  const box = $("text");
  const a = box.selectionStart, b = box.selectionEnd;
  box.value = box.value.slice(0, a) + c + box.value.slice(b);
  box.setSelectionRange(a + c.length, a + c.length);
  box.focus();
  edited();
  typoEdited();
  hint();
}

// --- misprints in the book ---------------------------------------------------------------
// (docs/phase_12_hosted_labeler.md, "Typo in print" and "Typos in the print"; maintainer,
// 2026-12-08, the panel 2026-12-21). A true typo in the print, a "misprint" on the screen
// (the code and the API say typo), is typed as printed and marked: ⌥/Alt+T or "Misprint
// in the book?" opens a panel with the box's words as chips, on a place chosen as
// typoDefault says, with the words as printed and what they should be. The marks ride
// with the line's save, on word indices of the box's text, as the server anchors them; a
// line with none sends none.

const TYPO_ASK = "Which word is misprinted?";
const TYPO_TAP = "Tap the misprinted word";
const TYPO_EMPTY = "Put the line in the box first: press a reading's number, or type it.";
const TYPO_FULL = `This line has ${MAX_TYPOS} misprints marked, the most a line can take. `
  + "Remove one to add another.";
const TYPO_SAME = "Should be is the same as the print. If the print is right, cancel.";
const TYPO_FIXED = "The box has the corrected word. Type the misprint, as the book has it, in "
  + "As printed.";
const TYPO_SPLIT = "The text rules would split or join words here: mark the words around it too.";
const TYPO_NO_PRINT = "Type the word as the book has it in As printed.";
const TOUCH_SLOP = 8; // px a touch moves sideways on the chips before it is a drag
// The most words the place where the box differs from the readings may have for the panel
// to open on it (maintainer, 2026-12-21): a longer one, a reading's whole other line say,
// opens with nothing chosen.
const TYPO_PLACE_MAX = 3;

function boxWords(raw) {
  // [{text, start, end}]: the words of `raw` as typos.tokens counts them
  const out = [];
  for (const m of raw.matchAll(WORD)) {
    if (m[0].replace(ZERO_WIDTH, "")) out.push({ text: m[0], start: m.index, end: m.index + m[0].length });
  }
  return out;
}

function typoKey(e) {
  // ⌥/Alt+T, by e.code: ⌥+T types † on a Mac, so e.key isn't "t" there
  return e.code === "KeyT" && e.altKey && !e.ctrlKey && !e.metaKey;
}

function wordMatch(a, b) {
  // For each of a's words, the index of b's word it is paired with in a longest common
  // subsequence of the words, or -1.
  const n = a.length, m = b.length;
  const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  }
  const match = new Array(n).fill(-1);
  for (let i = 0, j = 0; i < n && j < m;) {
    if (a[i] === b[j]) match[i++] = j++;
    else if (L[i + 1][j] >= L[i][j + 1]) i++;
    else j++;
  }
  return match;
}

function counterpart(a, b, first, count, match = wordMatch(a, b)) {
  // b's words where a's words first..first+count-1 stand: between the nearest words the
  // two share (wordMatch, or `match` when the caller has it) before and after them.
  const m = b.length;
  let lo = -1, hi = m;
  for (let i = first - 1; i >= 0; i--) if (match[i] >= 0) { lo = match[i]; break; }
  for (let i = first + count; i < a.length; i++) if (match[i] >= 0) { hi = match[i]; break; }
  return b.slice(lo + 1, hi);
}

function typoGuess(words, first, count) {
  // What another reading shown has where the chosen words stand, when exactly those words
  // differ there (the correctors often fix a typo): the reading shares none of them, and
  // shares the words on either side (or the line ends there), so a neighbouring word that
  // differs never joins the guess (maintainer, 2026-12-21). null when no reading does.
  const printed = words.slice(first, first + count).join(" ");
  for (const o of shown()) {
    const b = o.text.split(" ").filter(Boolean);
    const match = wordMatch(words, b);
    const before = first === 0 || match[first - 1] >= 0;
    const after = first + count === words.length || match[first + count] >= 0;
    if (!before || !after || match.slice(first, first + count).some((j) => j >= 0)) continue;
    const there = counterpart(words, b, first, count, match);
    if (there.length && there.length <= count + 1 && there.join(" ") !== printed) return there.join(" ");
  }
  return null;
}

function typoPlaces(words, readings) {
  // Where the box's words differ from the readings': each [lo, hi], a run of the box's
  // words that a reading doesn't share, between two words they do share (hi < lo: the
  // reading has words where the box has none), the readings' runs merged where they
  // overlap.
  const places = [];
  for (const b of readings) {
    const match = wordMatch(words, b);
    const shared = [[-1, -1], ...match.map((j, i) => [i, j]).filter(([, j]) => j >= 0),
      [words.length, b.length]];
    for (let k = 1; k < shared.length; k++) {
      const [i0, j0] = shared[k - 1], [i1, j1] = shared[k];
      if (i1 - i0 > 1 || j1 - j0 > 1) places.push([i0 + 1, i1 - 1]);
    }
  }
  places.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const out = [];
  for (const p of places) {
    const q = out[out.length - 1];
    if (q && q[0] <= q[1] && p[0] <= q[1]) q[1] = Math.max(q[1], p[1]);
    else if (!q || q[0] !== p[0] || q[1] !== p[1]) out.push([...p]);
  }
  return out;
}

function typoDefault(raw, ws, a, b, places) {
  // The words the panel opens on, [lo, hi], or null (maintainer, 2026-12-21): those a
  // selection in the box touches; else the word the caret is in, unless the caret is at
  // the very end of the box (where it sits after a reading is put in, or the line typed);
  // else the one place where the box differs from the readings shown (typoPlaces), when it
  // has at most TYPO_PLACE_MAX words.
  if (a !== b) {
    const hit = ws.flatMap((w, i) => (w.start < b && w.end > a ? [i] : []));
    if (hit.length) return [hit[0], hit[hit.length - 1]];
  } else if (a < raw.length) {
    const i = ws.findIndex((w) => w.start <= a && a <= w.end);
    if (i >= 0) return [i, i];
  }
  if (places.length !== 1) return null;
  const [lo, hi] = places[0];
  return lo <= hi && hi - lo + 1 <= TYPO_PLACE_MAX ? places[0] : null;
}

function typoOpen(from = null) {
  // The panel on `from` (a mark's chip: its words and its reading) or on typoDefault's
  // place. Without a keyboard, no field takes the focus (it would bring up the on-screen
  // keyboard over the panel).
  if (S.mode !== "label") return;
  const box = $("text");
  const ws = boxWords(box.value);
  const a = box.selectionStart, b = box.selectionEnd;
  const words = ws.map((w) => w.text);
  let sel = null;
  if (from) sel = [from.word, from.word + from.count - 1];
  else if (ws.length) {
    sel = typoDefault(box.value, ws, a, b,
      typoPlaces(words, shown().map((o) => o.text.split(" ").filter(Boolean))));
  }
  S.typoAt = { words: ws, sel: null, anchor: sel ? sel[0] : 0, cursor: [a, b], guess: "" };
  $("line-error").textContent = "";
  $("typo-field").hidden = false;
  typoSelect(sel, from ? from.intended : null);
  if (TOUCH.matches) {
    if (document.activeElement) document.activeElement.blur();
  } else if (S.typoAt.sel) {
    focusEnd($("typo-meant"));
  } else if (ws.length) {
    $("typo-words").focus();
  }
  $("typo-field").scrollIntoView({ block: "nearest" });
}

function focusEnd(field) {
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
}

function typoSelect(sel, intended = null) {
  // The words chosen (the default, a chip, a drag, the arrows): both fields prefilled
  // again, As printed with the words, Should be with `intended`, else their mark's
  // reading, else what another reading has there (typoGuess), else the words.
  const at = S.typoAt;
  at.sel = sel;
  let printed = "", meant = "";
  if (sel) {
    const words = at.words.map((w) => w.text);
    const [lo, hi] = sel;
    printed = words.slice(lo, hi + 1).join(" ");
    const had = S.typos.find((m) => m.word === lo && m.count === hi - lo + 1);
    if (intended !== null) meant = intended;
    else if (had) meant = had.intended;
    else meant = typoGuess(words, lo, hi - lo + 1) ?? printed;
  }
  $("typo-printed").value = printed;
  $("typo-meant").value = meant;
  at.guess = meant;
  typoRender();
}

function typoPick(i, extend) {
  // A chip clicked or tapped (extend: shift+click, a drag, Shift + an arrow): that word,
  // or the words from the anchor to it.
  const at = S.typoAt;
  const sel = extend && at.sel ? [Math.min(at.anchor, i), Math.max(at.anchor, i)] : [i, i];
  if (!extend || !at.sel) at.anchor = i;
  if (at.sel && at.sel[0] === sel[0] && at.sel[1] === sel[1]) return;
  typoSelect(sel);
}

function typoArrow(e) {
  // ←/→ on the chips move the choice a word; Shift + ←/→ extend it.
  const at = S.typoAt;
  const n = at.words.length;
  if (!n) return;
  e.preventDefault();
  const d = e.key === "ArrowLeft" ? -1 : 1;
  const clamp = (i) => Math.max(0, Math.min(n - 1, i));
  if (!at.sel) typoPick(d < 0 ? n - 1 : 0, false);
  else if (e.shiftKey) typoPick(clamp((at.anchor === at.sel[0] ? at.sel[1] : at.sel[0]) + d), true);
  else typoPick(clamp(d < 0 ? at.sel[0] - 1 : at.sel[1] + 1), false);
}

function typoState() {
  // What Mark would store, {mark, replaces}, or why it can't, {msg}: the cap, As
  // printed empty, a word split or joined, Should be read as the print (the text rules,
  // readIn), a character outside the allowlist. `replaces`: the words chosen overlap a
  // mark, which this one replaces.
  const at = S.typoAt;
  if (!at.words.length) return {};
  const sel = at.sel;
  const others = sel ? S.typos.filter((m) => m.word + m.count <= sel[0] || sel[1] < m.word) : S.typos;
  const replaces = others.length < S.typos.length;
  if (others.length >= MAX_TYPOS) return { msg: TYPO_FULL, replaces };
  if (!sel) return {};
  const [lo, hi] = sel;
  const words = at.words.map((w) => w.text);
  const printed = boxWords(mapChars($("typo-printed").value)).map((w) => w.text);
  if (!printed.length) return { msg: TYPO_NO_PRINT, replaces };
  // the line as it will be: As printed in place of the words chosen
  const toks = [...words.slice(0, lo), ...printed, ...words.slice(hi + 1)];
  const intended = $("typo-meant").value.trim().split(/\s+/).filter(Boolean).join(" ");
  const meant = readIn(toks, lo, printed.length, intended);
  const asPrinted = readIn(toks, lo, printed.length, printed.join(" "));
  if (meant === null || asPrinted === null) return { msg: TYPO_SPLIT, replaces };
  if (meant === asPrinted) {
    // Mark waits; said only once a field was changed from its prefill, so nothing is
    // shown or read out as the panel opens. Should be changed to the box's words, As
    // printed untouched: the box has the corrected word, not the print.
    const untouched = printed.join(" ") === words.slice(lo, hi + 1).join(" ");
    if (intended === at.guess && untouched) return { replaces };
    return { msg: untouched ? TYPO_FIXED : TYPO_SAME, fixed: untouched, replaces };
  }
  const bad = [...new Set([...meant].filter((c) => !S.rules.allowed.includes(c)))];
  if (bad.length) return { msg: `Not in the allowlist: ${bad.join(" ")}`, replaces };
  return { mark: { word: lo, count: printed.length, printed: printed.join(" "), intended },
    replaces };
}

function mapChars(s) {
  // the box's character map (applyCharMap), on text put into the box
  return [...s].map((c) => S.rules.char_map[c] || c).join("");
}

function typoRender() {
  // The chips (chosen ones amber, marked words underlined), the fields and Mark as the
  // choice allows, and what stops a mark.
  const at = S.typoAt;
  const sel = at.sel;
  const row = $("typo-words");
  row.replaceChildren(...at.words.map((w, i) => {
    const c = document.createElement("span");
    const on = !!sel && sel[0] <= i && i <= sel[1];
    c.className = "w";
    c.classList.toggle("on", on);
    c.classList.toggle("marked", S.typos.some((m) => m.word <= i && i < m.word + m.count));
    c.dataset.i = `${i}`;
    c.id = `typo-w-${i}`;
    c.setAttribute("role", "option");
    c.setAttribute("aria-selected", `${on}`);
    c.textContent = w.text;
    return c;
  }));
  // the end that moves (the arrows, a drag), for a screen reader
  if (sel) row.setAttribute("aria-activedescendant", `typo-w-${at.anchor === sel[0] ? sel[1] : sel[0]}`);
  else row.removeAttribute("aria-activedescendant");
  const empty = !at.words.length;
  row.hidden = empty;
  $("typo-how").hidden = empty;
  // by device (maintainer, 2026-12-21): no shift+click, Enter or Esc on a touch screen
  const touch = TOUCH.matches;
  $("typo-how").textContent = touch ? "(drag for several)" : "(drag or shift+click for several)";
  $("typo-cancel").textContent = touch ? "Cancel" : "Cancel (Esc)";
  $("typo-prompt").textContent = empty ? TYPO_EMPTY : sel ? TYPO_ASK : TYPO_TAP;
  for (const id of ["typo-printed", "typo-swap", "typo-meant"]) $(id).disabled = !sel;
  const st = typoState();
  $("typo-ok").disabled = !st.mark;
  $("typo-ok").textContent = (st.replaces ? "Replace mark" : "Mark misprint") + (touch ? "" : " ⏎");
  $("typo-msg").textContent = st.msg || "";
}

function typoSwap() {
  // ⇄: As printed and Should be trade places
  const p = $("typo-printed"), m = $("typo-meant");
  [p.value, m.value] = [m.value, p.value];
  typoRender();
}

function typoRewrite(raw, ws, marks, sel, mark) {
  // The box with `mark` made on the chosen words `sel` of `raw` (its words `ws`): As
  // printed (mark.printed) in their place when it was edited, the marks they overlap
  // replaced by `mark`, and the marks after them moved by the change in the word count.
  // Unedited, the box is kept as it is, its spacing too, so a reading in it unedited
  // still counts as picked. {text, marks}.
  const [lo, hi] = sel;
  const chosen = ws.slice(lo, hi + 1).map((w) => w.text).join(" ");
  const text = mark.printed === chosen ? raw
    : raw.slice(0, ws[lo].start) + mark.printed + raw.slice(ws[hi].end);
  const shift = mark.count - (hi - lo + 1);
  const kept = marks.filter((m) => m.word + m.count <= lo || hi < m.word)
    .map((m) => (m.word > hi ? { ...m, word: m.word + shift } : m));
  return { text, marks: [...kept, mark].sort((x, y) => x.word - y.word) };
}

function typoConfirm() {
  // Mark: As printed, if edited, replaces the chosen words in the box (typoRewrite); the
  // mark is stored (count: As printed's words), and the box gets the focus back, the caret
  // after the marked words. Should be typed as the box has it sends the focus to As
  // printed.
  const at = S.typoAt;
  if (!at) return;
  const st = typoState();
  if (!st.mark) {
    if (st.fixed) {
      $("typo-printed").focus();
      $("typo-printed").select();
    }
    return;
  }
  const box = $("text");
  const { text, marks } = typoRewrite(box.value, at.words, S.typos, at.sel, st.mark);
  if (text !== box.value) {
    box.value = text;
    edited();
    hint();
  }
  S.typos = marks;
  S.typoText = box.value;
  const end = boxWords(box.value)[at.sel[0] + st.mark.count - 1].end;
  typoHide();
  typoChips();
  box.focus();
  box.setSelectionRange(end, end);
}

function typoHide() {
  S.typoAt = null;
  $("typo-field").hidden = true;
}

function typoClose() {
  // Cancel, Esc or ✕: the panel closes and the box's caret comes back
  if (!S.typoAt) return;
  const [a, b] = S.typoAt.cursor;
  typoHide();
  const box = $("text");
  box.focus();
  box.setSelectionRange(a, b);
}

function typoKeys(e) {
  // In the panel: Esc cancels; Enter in a field or on the chips marks; ←/→ on the chips
  // choose. None of them reaches the line's save.
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    typoClose();
  } else if (e.key === "Enter" && (e.target.tagName === "INPUT" || e.target.id === "typo-words")) {
    e.preventDefault();
    if (!e.repeat) typoConfirm();
  } else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && e.target.id === "typo-words") {
    typoArrow(e);
  }
}

function wireTypoWords() {
  // A click or tap on a chip chooses its word; shift+click, or a drag across the chips,
  // the words between. The row pans the page vertically only (app.css). A touch chooses on
  // lifting, or on its first sideways move (a drag), never on landing, so a scroll that
  // starts on a chip changes nothing. With a mouse, Should be then takes the focus.
  const row = $("typo-words");
  let drag = false;
  let touch = null; // a touch that landed on a chip: {i, x, y}, until it moves or lifts
  const chipAt = (e) => {
    const el = document.elementFromPoint(e.clientX, e.clientY);
    const c = el && el.closest(".typo-words .w");
    return c ? Number(c.dataset.i) : -1;
  };
  row.addEventListener("pointerdown", (e) => {
    const i = chipAt(e);
    if (!S.typoAt || i < 0) return;
    if (e.pointerType === "touch") {
      touch = { i, x: e.clientX, y: e.clientY };
      return;
    }
    e.preventDefault();
    drag = true;
    row.setPointerCapture(e.pointerId);
    typoPick(i, e.shiftKey);
  });
  row.addEventListener("pointermove", (e) => {
    if (touch) {
      const dx = Math.abs(e.clientX - touch.x), dy = Math.abs(e.clientY - touch.y);
      if (dx < TOUCH_SLOP || dx <= dy) return;
      typoPick(touch.i, false); // sideways: a drag from the chip it landed on
      touch = null;
      drag = true;
      row.setPointerCapture(e.pointerId); // the row: the chips are drawn again as it goes
    }
    if (!drag) return;
    const i = chipAt(e);
    if (i >= 0) typoPick(i, true);
  });
  row.addEventListener("pointerup", (e) => {
    if (touch) typoPick(touch.i, false); // a tap
    touch = null;
    if (!drag) return;
    drag = false;
    if (e.pointerType === "mouse" && S.typoAt && S.typoAt.sel) focusEnd($("typo-meant"));
  });
  row.addEventListener("pointercancel", () => { drag = false; touch = null; }); // a scroll
}

function readIn(toks, word, count, words) {
  // `words` in place of toks[word..word+count-1], the line read as the server reads it
  // (serverRead), and those words taken back: typos._in_line. null if the reading split or
  // joined a word (the server refuses that mark).
  const add = words ? words.split(" ") : [];
  const read = serverRead([...toks.slice(0, word), ...add, ...toks.slice(word + count)].join(" "));
  const out = read ? read.split(" ") : [];
  if (out.length !== toks.length - count + add.length) return null;
  return out.slice(word, word + add.length).join(" ");
}

function typoNotice(text) {
  $("typo-notice").textContent = text;
}

function typoDropped(marks) {
  // The notice for marks taken off because their words changed, naming the words
  const words = marks.map((m) => `«${m.printed}»`).join(", ");
  return marks.length === 1
    ? `The misprint mark on ${words} was removed: that word changed. Mark it again if you need to.`
    : `The misprint marks on ${words} were removed: those words changed. Mark them again if you need to.`;
}

function standing(now, words, i, free = () => true) {
  // Where `words` stand in the box's words `now`: at i, else at their one place elsewhere
  // in the line; -1 if neither. `free(j)`: j is open to them.
  const at = (j) => words.every((w, k) => now[j + k] === w);
  if (at(i) && free(i)) return i;
  const all = now.map((_, j) => j).filter((j) => at(j) && free(j));
  return all.length === 1 ? all[0] : -1;
}

function typoEdited() {
  // The box was edited (typed, the palette, a prefill): the marks follow their words, and
  // an open panel shows the box's words again, its choice kept where its words still
  // stand (standing) and cleared otherwise.
  typoFollow();
  const at = S.typoAt;
  if (!at) return;
  const box = $("text");
  const ws = boxWords(box.value);
  at.cursor = [box.selectionStart, box.selectionEnd];
  let sel = null;
  if (at.sel) {
    const [lo, hi] = at.sel;
    const i = standing(ws.map((w) => w.text), at.words.slice(lo, hi + 1).map((w) => w.text), lo);
    if (i >= 0) {
      sel = [i, i + hi - lo];
      at.anchor += i - lo;
    }
  }
  at.words = ws;
  if (sel) {
    at.sel = sel;
    typoRender(); // the fields keep what was typed in them
  } else {
    typoSelect(null);
  }
}

function typoStale() {
  // Before a save: a mark whose words aren't the box's at its place is taken off, with a
  // notice, and the save waits for another Enter. The server would refuse the whole line.
  const now = boxWords($("text").value).map((w) => w.text);
  const kept = S.typos.filter((m) => now.slice(m.word, m.word + m.count).join(" ") === m.printed);
  if (kept.length === S.typos.length) return false;
  typoNotice(typoDropped(S.typos.filter((m) => !kept.includes(m))));
  S.typos = kept;
  typoChips();
  return true;
}

function typoChips() {
  // The line's marks under the box, "Misprint: X → Y ×": the text opens the panel on the
  // mark, × takes it off.
  const div = $("typos");
  div.replaceChildren();
  for (const m of S.typos) {
    const open = document.createElement("button");
    open.type = "button";
    open.className = "open";
    open.textContent = `Misprint: ${m.printed} → ${m.intended || "∅"}`;
    open.title = "Change this mark";
    open.onclick = () => typoOpen(m);
    const x = document.createElement("button");
    x.type = "button";
    x.tabIndex = -1;
    x.className = "x";
    x.textContent = "×";
    x.title = "Not a misprint: take the mark off";
    x.onclick = () => {
      S.typos = S.typos.filter((t) => t !== m);
      typoChips();
      if (S.typoAt) typoRender();
      $("text").focus();
    };
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.lang = "hy";
    chip.append(open, x);
    div.appendChild(chip);
  }
  div.hidden = !S.typos.length;
}

function typoFollow() {
  // The box changed: each mark stays on its words, where they still stand at its place or
  // stand once elsewhere in the line (standing); otherwise it is dropped (its words were
  // edited), with a notice naming them.
  const box = $("text").value;
  if (box === S.typoText) return;
  const now = boxWords(box).map((w) => w.text);
  const kept = [], dropped = [];
  for (const m of S.typos) {
    const p = m.printed.split(" ");
    const free = (i) => kept.every((k) => k.word + k.count <= i || i + p.length <= k.word);
    const i = standing(now, p, m.word, free);
    if (i >= 0) kept.push({ ...m, word: i });
    else dropped.push(m);
  }
  if (dropped.length) typoNotice(typoDropped(dropped));
  S.typos = kept.sort((x, y) => x.word - y.word);
  S.typoText = box;
  typoChips();
}

function typoRestore(marks) {
  // The line's marks as last saved (the queue, a refused save, the package), each kept
  // where its words stand in the box (typoFollow).
  typoHide();
  typoNotice("");
  S.typos = (marks || []).map(({ word, printed, intended }) => ({ word, printed, intended,
    count: printed.split(" ").length }));
  S.typoText = null;
  typoFollow();
}

const sent = (marks) => marks.map(({ word, printed, intended }) => ({ word, printed, intended }));

function pickTypos(opts) {
  // The pick screen: the words a reading's contributor marked as a typo in the print,
  // once each, with the readings that have them.
  const by = new Map();
  opts.forEach((o, i) => {
    for (const t of o.typos || []) {
      const k = `${t.printed}\n${t.intended}`;
      if (!by.has(k)) by.set(k, { ...t, readings: [] });
      by.get(k).readings.push(i + 1);
    }
  });
  const ul = $("pick-typos");
  ul.replaceChildren();
  for (const t of by.values()) {
    const li = document.createElement("li");
    li.lang = "hy";
    const which = t.readings.length === opts.length ? "every reading"
      : `reading ${t.readings.join(" and ")}`;
    li.textContent = `«${t.printed}» marked as a misprint in the book (meant «${t.intended || "∅"}»), `
      + `in ${which}. Check the page.`;
    ul.appendChild(li);
  }
  ul.hidden = !by.size;
}

// --- saving (optimistic) ---------------------------------------------------------------

async function pick(o) {
  // A reading confirmed (Enter on it in the box, unedited: submit): saved as that reading
  // picked, done; the next line shows at once. Only submit calls it, so every pick has
  // been in the box first (the whole-line confirm).
  if (S.mode === "pick") return decide({ key: o.key });
  if (S.mode === "practice") return practiceSave({ key: o.key });
  const l = line();
  // with the box's typo marks: the reading is the one in the box, and submit has checked
  // the marks (typoStale)
  const item = { claim: S.pkg.claim.id, region: l.region, client_id: crypto.randomUUID(),
    key: o.key, text: o.text, status: "done", seconds: (Date.now() - S.shownAt) / 1000 };
  if (S.typos.length) item.typos = S.typos;
  if (S.idx < S.lines.length - 1) go(S.idx + 1);
  else {
    // the last line stays: the box is cleared, so a second Enter saves nothing again
    $("text").value = "";
    S.prefill = null;
    typoRestore([]);
    options(l.options, o.key);
    prefillButtons(l.options);
    focusLine();
    hint();
  }
  await enqueue(item);
  pills();
  flush();
}

async function submit(status_) {
  // The reading in the box (its number key, a click or ⌥ + its number) saved unedited is
  // that reading picked (`key`); edited, it is typed text (the whole-line confirm). A
  // stale typo mark stops the save once (typoStale).
  if (S.mode === "label" && status_ === "done" && typoStale()) return;
  if (status_ === "done" && prefilled()) return pick(prefilled());
  if (S.mode === "pick") return status_ === "done" ? decide({ text: $("text").value }) : null;
  if (S.mode === "practice" && status_ !== "done") return; // no line statuses in practice
  if (S.mode === "practice" && status_ === "done" && line().saved
      && $("text").value === textFor(line())) {
    // Enter on a saved practice line left as it is moves on; edited, it is saved again
    return practiceNext();
  }
  if (status_ === "done" && !$("text").value.trim() && line().options.length) {
    $("line-error").textContent = BOX_FIRST;
    return;
  }
  if (status_ === "done" && unlistedNow().length) {
    $("line-error").textContent = "This line has characters outside the allowlist (above).";
    return;
  }
  if (S.mode === "practice") return practiceSave({ text: $("text").value });
  const l = line();
  const seconds = (Date.now() - S.shownAt) / 1000;
  const item = { claim: S.pkg.claim.id, region: l.region, client_id: crypto.randomUUID(),
    text: $("text").value, status: status_, seconds };
  // marks go only with a line saved done (a status says the line can't be read)
  if (status_ === "done" && S.typos.length) item.typos = S.typos;
  // The next line shows at once, before anything is awaited, so a second Enter saves
  // that line and not this one again; the save runs in the background.
  if (S.idx < S.lines.length - 1) go(S.idx + 1);
  await enqueue(item);
  pills();
  flush();
}

function answered(item, r) {
  if (!S.pkg || !S.pkg.claim || S.pkg.claim.id !== item.claim) return;
  const l = S.lines.find((x) => x.region === item.region);
  if (!l) return;
  if (r.status === 200) l.saved = r.data;
  else if (r.status === 409) banner(`${detail(r)} (Line ${S.lines.indexOf(l) + 1})`);
  if ($("label").hidden) return;
  pills();
  if (r.status === 200 && r.data.claim_state === "done" && !pendingFor(item.claim).length
      && S.lines.every((x) => status(x) === "saved")) finished(item.claim, S.lines.length);
}

function div(className, ...children) {
  const d = document.createElement("div");
  d.className = className;
  d.append(...children);
  return d;
}

async function finished(claimId, lines = null, row = null) {
  // The end-of-page reveal: lines done, time taken, and each hidden error found or not.
  // Shown when a page is done (`lines` its count), and again from home's list of
  // finished pages (`row`, GET /api/progress's), named by its page, with Correct this
  // page while I can still correct it, else why not (maintainer, 2026-12-23: D5).
  doneScreen(row ? pageName(row) : "Page done");
  const seq = S.done;
  if (row) {
    $("done-correct-wrap").hidden = !row.editable;
    $("done-correct").onclick = row.editable ? () => openClaim(row.id) : null;
    $("done-closed").hidden = row.editable;
  }
  const r = await api(`/api/claims/${claimId}/reveal`);
  if (S.done !== seq) return; // another end-of-page screen since: this answer is stale
  if (r.status !== 200) {
    $("done-summary").textContent = lines === null
      ? `This page's results didn't load (${detail(r)}).` : `${lines} lines saved. Thank you.`;
    return;
  }
  const d = r.data;
  const found = d.plants.filter((p) => p.found === true).length;
  const slipped = d.plants.filter((p) => p.found === false).length;
  let text = `${d.lines} lines done in ${Math.max(1, Math.round(d.seconds / 60))} min. Thank you.`;
  if (found + slipped) {
    text += ` Hidden errors: ${found} found` + (slipped ? `, ${slipped} slipped by.` : " ✓");
  }
  $("done-summary").textContent = text;
  await revealPlants(d.plants, seq, () => claimImage(claimId));
}

function claimImage(claimId) {
  // The claim's page image: the one the label screen loaded when it is that claim's (the
  // reveal right after its last line), else loaded, quietly (the reveal has no banner).
  const here = S.pkg && S.pkg.claim && S.pkg.claim.id === claimId && S.img;
  return here ? Promise.resolve(S.img) : loadImageFrom(`/api/claims/${claimId}/image`, null);
}

async function revealPlants(plants, seq, image) {
  // The reveal's plants (the page's reveal, and a practice page's result), each with its
  // place on the page and its line cut from the page image as the label screen cuts it.
  // `image` loads the page image, once and only for a plant whose line has a box; the
  // lines show on white until it arrives, and are taken away if it doesn't. `seq`: the
  // end-of-page screen they belong to (S.done), so a late answer never lands on another.
  if (S.done !== seq) return;
  const crops = [];
  for (const p of plants) {
    const li = plantItem(p);
    if (p.bbox && p.boundary) {
      const c = document.createElement("canvas");
      c.className = "plant-crop";
      li.insertBefore(div("plant-line", c), li.children[1] || null);
      crops.push([c, p]);
    }
    $("done-plants").appendChild(li);
  }
  if (!crops.length) return;
  for (const [c, p] of crops) cutLine(c, p.boundary, viewFor(c, p.bbox, PLANT_LINE_HEIGHT), null);
  const img = await image();
  for (const [c, p] of crops) {
    if (img) cutLine(c, p.boundary, viewFor(c, p.bbox, PLANT_LINE_HEIGHT), img);
    else c.parentElement.hidden = true;
  }
}

function doneScreen(title) {
  // The end-of-page screen, empty, with Home as its one way on.
  S.done = (S.done || 0) + 1;
  show("done");
  $("done-title").textContent = title;
  $("done-summary").textContent = "";
  $("done-plants").innerHTML = "";
  $("done-outcome").hidden = true;
  $("done-correct-wrap").hidden = true;
  $("done-closed").hidden = true;
  $("done-home").textContent = "Home";
  $("done-home").onclick = goHome;
}

function plantItem(p, full = false) {
  // A scored plant (claims.plant_view) as the reveal shows it: found, not checked, or
  // slipped by with the reading as shown, the planted change marked, what it read before
  // and what to look for. `full` (the practice feedback): the change and the note
  // whatever the result.
  // In the reveal, the line's place on the page too (`place`), as "line 71 of 92".
  const li = document.createElement("li");
  const id = document.createElement("span");
  id.className = "id";
  id.textContent = p.line_id;
  const head = [id];
  if (p.place) {
    const at = document.createElement("span");
    at.className = "place";
    at.textContent = `line ${p.place.n} of ${p.place.of}`;
    head.push(at);
  }
  const what = p.found === true ? "found ✓"
    : p.found === null ? `not checked (marked ${p.status})` : "slipped by";
  if (!full && p.found !== false) {
    li.append(div("plant-head", ...head, what));
    return li;
  }
  li.append(div("plant-head", ...head, `${full ? "Planted mistake " : ""}${what}. It showed`),
    marked(p.shown, p.pos, p.planted),
    div("was", "Before the planted change it read"), marked(p.original, p.pos, p.was),
    div("note", p.note));
  // marked as a typo in the print, which the page doesn't have (typos.carry drops the mark)
  if (p.typo_marked) {
    li.append(div("note typo-note", "You marked this word as a misprint in the book, but the "
      + "page doesn't have it: the change was planted. Check the page before marking a misprint."));
  }
  return li;
}

// --- practice (a contributor in practice) ----------------------------------------------

const STATUS_NAMES = { illegible: "Illegible", "bad-crop": "Bad crop", invalid: "Unlisted character" };

async function practiceSave(body) {
  // A practice save waits for the server, which answers with the feedback: never queued.
  // One that may not have arrived (no connection, a 5xx, the rate limit) is sent again
  // with the same client_id when the line is saved the same way, so the server judges it
  // once.
  if (S.busy) return;
  const l = line();
  const a = S.pkg.attempt;
  if (a.state !== "active") {
    $("line-error").textContent = "This practice page has ended: see the result.";
    return;
  }
  const sig = JSON.stringify([a.id, l.region, body]);
  const clientId = S.unsent && S.unsent.sig === sig ? S.unsent.client_id : crypto.randomUUID();
  S.unsent = { sig, client_id: clientId };
  S.busy = true;
  $("submit").disabled = true;
  $("line-error").textContent = "";
  $("hint").textContent = "Saving…";
  let r;
  try {
    r = await api(`/api/practice/${a.id}/lines/${l.region}`, { method: "PUT",
      body: { client_id: clientId, seconds: (Date.now() - S.shownAt) / 1000, ...body } });
  } catch (e) {
    r = null; // offline
  }
  S.busy = false;
  $("submit").disabled = false;
  if (S.mode !== "practice" || !S.pkg || S.pkg.attempt.id !== a.id) return;
  hint();
  if (!r || r.status >= 500 || r.status === 429 || r.status === 401) {
    if (r && r.status === 401) banner(SIGNED_OUT);
    const why = !r ? "no connection" : r.status === 401 ? "sign in again" : detail(r);
    if (line() === l) $("line-error").textContent = `Not saved (${why}): save again to retry.`;
    return;
  }
  if (needsAgreement(r)) {
    // the agreement screen is open (api): this line alone is unsaved, and S.unsent keeps
    // its client_id for the save again after "I agree"
    S.agreementNote = "Agreement accepted. On your practice page, the line you were on "
      + "wasn't saved; the lines before it are. Open the page and save that line again.";
    if (line() === l) $("line-error").textContent = "Not saved: accept the agreement, then "
      + "save this line again.";
    return;
  }
  S.unsent = null;
  if (r.status === 409) {
    // the page ended, was stopped (a trust change), or the line was replaced (a bad-crop
    // fix): home says where things stand
    await goHome();
    $("home-error").textContent = `Not saved: ${detail(r)}`;
    return;
  }
  if (r.status !== 200) {
    // refused: an unlisted character, or a status other than done (422)
    if (line() === l) $("line-error").textContent = `Not saved: ${detail(r)}`;
    return;
  }
  l.saved = r.data;
  S.pkg.attempt = r.data.attempt; // ended once every line has a first save
  if (r.data.attempt.state !== "active") localStorage.setItem(resultKey(), `${a.id}`);
  pills();
  if (line() !== l) return;
  const f = r.data.feedback;
  if (r.data.judged && f.correct && !(f.plant && f.plant.found === false)) {
    // right the first time: on to the next line at once, as a review page moves on, with
    // a tick for a moment and no click (maintainer, 2026-12-08); the feedback waits only
    // on a line that isn't right
    flashRight(l);
    return practiceNext();
  }
  options(l.options, l.saved.pick);
  $("text").value = textFor(l);
  edited();
  hint();
  feedback(l);
  $("fb-next").focus();
}

function flashRight(l) {
  // "✓ Line 7 right" beside the progress for a moment (app.css, .fb-flash), as the
  // screen moves on from a line right the first time.
  const flash = $("fb-flash");
  flash.textContent = `✓ Line ${S.lines.indexOf(l) + 1} right`
    + (l.saved.feedback.plant ? ", planted mistake found" : "");
  flash.classList.remove("on");
  void flash.offsetWidth; // restart the fade when two lines are right in a row
  flash.classList.add("on");
}

function feedback(l) {
  // A practice line's feedback once it has a save (practice.py's `_answer`): right or
  // not, the key with the spans where the save differs marked, and the line's planted
  // mistake with its note. A later save of the line gets the same feedback, and says it
  // isn't judged.
  const s = S.mode === "practice" ? l.saved : null;
  $("feedback").hidden = !s;
  if (!s) return;
  const f = s.feedback;
  const verdict = $("fb-verdict");
  // a difference is a new error only where the text started from was right
  // (practice.marked): a mistake left in from the readings is not one
  verdict.className = `fb-verdict ${!s.judged ? "again" : f.correct ? "ok" : "bad"}`;
  verdict.textContent = !s.judged
    ? `Saved again, not judged: it ${f.correct ? "matches" : "differs from"} the key. `
      + `Your first save, the one that counts, was ${f.first_correct ? "right" : "not right"}.`
    : f.correct ? "Right ✓ Your line matches the key."
    // a line shown blank has no readings: its own wording (maintainer, 2026-12-15)
    : f.new_errors ? `${f.new_errors === 1 ? "New error" : `${f.new_errors} new errors`}: `
      + (l.options.length ? "you changed text that was already right."
        : "a line shown blank must be typed exactly.")
    : "Not right, but no new error: each difference was already in the text you started from.";
  const rows = $("fb-lines");
  rows.innerHTML = "";
  const row = (label, ...nodes) => {
    const t = document.createElement("div");
    t.className = "fb-text";
    t.append(...nodes);
    rows.append(div("fb-row", div("fb-label", label), t));
  };
  // each difference (practice.differences) marked on both sides: a run left out as a
  // caret in yours, a run yours has extra struck through and a caret in the key's place
  const done = s.status === "done";
  if (!f.correct) {
    row("Yours", ...(done
      ? withMarks(s.text, f.diffs.map((d) => [...d.saved, d.key[0] === d.key[1] ? "extra" : ""]))
      : [`marked ${STATUS_NAMES[s.status] || s.status}`]));
  }
  row("Key", ...withMarks(f.key, f.correct ? [] : f.diffs.map((d) => d.key)));
  if (!f.correct && done) rows.append(differenceList(s.text, f.key, f.diffs), ...wornNotes(f.key, f.diffs));
  const plant = $("fb-plant");
  plant.innerHTML = "";
  if (f.plant) plant.appendChild(plantItem(f.plant, true));
  plant.hidden = !f.plant;
  disputeRow(l);
  $("fb-next").textContent = S.pkg.attempt.state === "active" ? "Next line ⏎" : "See the result ⏎";
}

function disputeRow(l) {
  // "The key looks wrong" (practice.dispute): offered on a line whose first save differs
  // from the key while its set is open or failed (the feedback's `can_dispute`); once
  // sent, what became of it. The ruling re-scores the set as if the key had been right.
  const f = l.saved.feedback;
  const btn = $("fb-dispute");
  const msg = $("fb-dispute-msg");
  btn.hidden = !f.can_dispute;
  msg.textContent = !f.dispute ? ""
    : f.dispute.ruling === "key-right" ? "You flagged this key; the maintainer checked it: "
      + "the key is right."
    : f.dispute.ruling === "key-fixed" ? "You flagged this key; the maintainer fixed it."
    : "You flagged this key: the maintainer will check it. If the key is wrong, this line "
      + "won't count against you.";
  $("fb-dispute-row").hidden = btn.hidden && !msg.textContent;
  btn.onclick = () => practiceDispute(l);
}

async function practiceDispute(l) {
  // POST …/dispute: the line's latest save comes back with its feedback.
  const a = S.pkg.attempt;
  $("fb-dispute").disabled = true;
  let r;
  try {
    r = await api(`/api/practice/${a.id}/lines/${l.region}/dispute`, { method: "POST" });
  } catch (e) {
    r = null;
  }
  $("fb-dispute").disabled = false;
  if (S.mode !== "practice" || !S.pkg || S.pkg.attempt.id !== a.id) return;
  if (!r || r.status !== 200) {
    $("fb-dispute-msg").textContent = `Not sent (${r ? detail(r) : "no connection"}).`;
    return;
  }
  l.saved = { ...l.saved, ...r.data };
  if (line() === l) disputeRow(l);
}

function differenceList(saved, key, diffs) {
  // Every difference in words, under the rows: "2 differences: word 2, ե where the key
  // has է; word 3, ո missing." A run of spaces reads "a space"; a run with letters
  // shows them without its edge spaces.
  const out = div("fb-diffs", `${diffs.length} difference${diffs.length === 1 ? "" : "s"}: `);
  const chars = (t) => {
    if (!t.trim()) return document.createTextNode("a space");
    const c = document.createElement("span");
    c.className = "armenian";
    c.textContent = t.trim();
    return c;
  };
  diffs.forEach((d, i) => {
    const [a, b] = d.words;
    const yours = saved.slice(...d.saved), keyed = key.slice(...d.key);
    out.append(i ? "; " : "", a === b ? `word ${a}, ` : `words ${a}–${b}, `);
    if (yours && keyed) out.append(chars(yours), " where the key has ", chars(keyed));
    else if (keyed) out.append(chars(keyed), " missing");
    else out.append(chars(yours), " extra");
    if (d.new) out.append(" (a new error)");
  });
  out.append(".");
  return out;
}

function wornNotes(key, diffs) {
  // One note per difference at a poorly printed letter where the save has its look-alike
  // (practice.worn: d.worn), after the save only: the key's word and letter, as the key
  // above already shows them. The line still differs from the key.
  // the key's words without the punctuation at their edges (word 3 of "… զայս։" is զայս)
  const edges = /^[^\u0531-\u0587\u055A-\u055F]+|[^\u0531-\u0587\u055A-\u055F]+$/g;
  const words = (key.match(/\S+/g) || []).map((w) => w.replace(edges, ""));
  const arm = (t) => {
    const c = document.createElement("span");
    c.className = "armenian";
    c.textContent = t;
    return c;
  };
  return diffs.filter((d) => d.worn).map((d) => {
    const w = d.words[0];
    const out = div("fb-worn", `Poorly printed letter (word ${w}): on the page this letter looks like `);
    out.append(arm(d.worn.looks_like), ", because of faded ink, the printing or the scan, but the "
      + "word is clearly ", arm(words[w - 1] || ""), ", so type ", arm(d.worn.intended), ". ",
      TYPO_RULE);
    return out;
  });
}

function practiceNext() {
  // The next line without a save (after this one, wrapping round); once the page has
  // ended, its result.
  if (S.pkg.attempt.state !== "active") return practiceResult(S.pkg.attempt.id);
  const n = S.lines.length;
  for (let k = 1; k <= n; k++) {
    const i = (S.idx + k) % n;
    if (!S.lines[i].saved) return go(i);
  }
  return go(S.idx + 1);
}

async function practiceResult(attemptId) {
  // The end of a practice page (GET /api/practice/{id}/result): its lines right the first
  // time, its new errors and its planted mistakes found, then where its set stands and
  // the way on: the set's next page, real pages once the set is passed, a new set after a
  // failed one, or the message that ends practice for now (waiting for pages or for a
  // ruling, or blocked after 3 failed sets).
  doneScreen("Practice page");
  const seq = S.done;
  const r = await api(`/api/practice/${attemptId}/result`);
  if (S.done !== seq) return; // another end-of-page screen since: this answer is stale
  if (r.status !== 200) {
    $("done-summary").textContent = `The result didn't load (${detail(r)}).`;
    return;
  }
  localStorage.removeItem(resultKey());
  const d = r.data;
  const set = d.set; // null only for a page from before sets
  const at = set ? practiceAt(d.attempt.page, set.pages) : "";
  const found = d.plants.filter((p) => p.found === true).length;
  // a set not failed with a new error has it on a key flagged and not yet ruled on
  const flagged = d.new_errors && set && set.state !== "failed" ? " (on a key you flagged)" : "";
  $("done-summary").textContent = `${d.right} of ${d.lines} lines right the first time, `
    + `${count(d.new_errors, "new error")}${flagged}; planted mistakes found ${found} of `
    + `${d.plants.length}.`;
  S.practice = d.practice; // null once trained (or paused meanwhile)
  const st = d.practice;
  const state = set ? set.state : d.attempt.state;
  $("done-title").textContent = !set ? "Practice page" : state === "active"
    ? `Practice page ${at}: done`
    : `Practice set ${set.n}: ${{ passed: "passed", failed: "not passed",
      pending: "waiting on a flagged key" }[state] || state}`;
  const button = $("done-home");
  let text;
  if (d.trust === "trained" || d.trust === "provisional") {
    text = d.trust === "trained"
      ? "You've passed the practice pages: real pages are open to you now."
      : `Real pages are open to you now. ${VERIFY_NOTE}`; // a one-page set passed
    button.textContent = "Start labeling";
    button.onclick = async () => { await goHome(); claim(null); }; // as Continue labeling
  } else if (!st) {
    text = "Your labeling is paused: the maintainer will be in touch.";
  } else if (state === "pending" || st.state === "pending") {
    text = PENDING;
  } else if (state === "active" && st.state === "todo") {
    const left = set.pages.length > 1 ? ` To pass, find at least ${set.needed} `
      + `of the planted mistakes over ${set.pages.length === 2 ? "both" : `its ${set.pages.length}`} `
      + "pages, with no new errors." : "";
    text = `Next: practice page ${practiceAt(st.next, set.pages)}.${left}`;
    button.textContent = `Start practice page ${practiceAt(st.next, set.pages)}`;
    button.onclick = practiceGo;
  } else {
    const why = !set ? "" : set.new_errors
      ? `This set had ${count(set.new_errors, "new error")}: text that was already right was changed. `
      : `Planted mistakes found: ${set.caught} of ${set.plants}; at least ${set.needed} were needed. `;
    if (st.state === "blocked") text = why + BLOCKED;
    else if (st.state === "waiting") text = why + WAITING;
    else {
      text = `${why}You'll get ${count(st.pages.length, "new practice page")}. ${PRACTICE_RULE}`;
      button.textContent = "Start the next set";
      button.onclick = practiceGo;
    }
  }
  $("done-outcome").textContent = text;
  $("done-outcome").hidden = false;
  // The plants, after the way on is shown, so a slow page or image never holds up the
  // button. Where each plant's line is comes from the practice page's package (its lines
  // in reading order), as the reveal's comes from the server.
  const pkg = await api(`/api/practice/${attemptId}`).catch(() => ({ status: 0 }));
  if (S.done !== seq) return;
  const lines = pkg.status === 200 ? pkg.data.lines : [];
  revealPlants(placed(d.plants, lines), seq,
    () => loadImageFrom(`/api/practice/${attemptId}/image`, null));
}

function placed(plants, lines) {
  // The plants with their lines' place among the page's lines and their geometry.
  const at = new Map(lines.map((l, i) => [l.line_id,
    { place: { n: i + 1, of: lines.length }, bbox: l.bbox, boundary: l.boundary }]));
  return plants.map((p) => ({ ...p, ...(at.get(p.line_id) || {}) }));
}

async function refreshFromServer() {
  // Another tab changed the saves: reread this claim's saves and redraw the pills.
  S.refresh = null;
  if (!S.pkg || !S.pkg.claim || $("label").hidden) return;
  const r = await api(`/api/claims/${S.pkg.claim.id}`);
  if (r.status !== 200) return;
  const saved = Object.fromEntries(r.data.lines.map((l) => [l.region, l.saved]));
  for (const l of S.lines) l.saved = saved[l.region] || null;
  pills();
}

async function release() {
  const id = S.pkg.claim.id;
  await flush();
  if (pendingFor(id).length) {
    alert("Some saves on this page aren't confirmed yet. Wait for them, then try again.");
    return;
  }
  if (!confirm("Release this page? Someone else will label it.")) return;
  await api(`/api/claims/${id}/release`, { method: "POST" });
  goHome();
}

async function signOut() {
  const n = queue().length;
  if (n && !confirm(`${n} save(s) aren't confirmed yet. They stay in this browser and are `
      + "sent when you sign in again. Sign out?")) return;
  await AUTH.signOut();
  location.reload();
}

async function signIn(e) {
  e.preventDefault();
  $("signin-msg").textContent = "";
  try {
    if (AUTH.mode === "dev") await AUTH.signIn($("signin-uid").value);
    else await AUTH.signIn($("signin-email").value, $("signin-password").value);
  } catch (err) {
    $("signin-msg").textContent = signInError(err);
    return;
  }
  start();
}

function signInError(err) {
  const code = (err && err.code) || "";
  if (["auth/invalid-credential", "auth/wrong-password", "auth/user-not-found",
    "auth/invalid-email"].includes(code)) return "That email and password don't match an account.";
  if (code === "auth/user-disabled") return "This account is disabled.";
  if (code === "auth/too-many-requests") return "Too many tries: wait a few minutes.";
  if (code === "auth/network-request-failed") return "No connection: try again.";
  return `Sign-in failed (${code || err})`;
}

async function resetPassword() {
  const email = $("signin-email").value;
  if (!email) {
    $("signin-msg").textContent = "Type your email first.";
    return;
  }
  try {
    await AUTH.reset(email);
    $("signin-msg").textContent = "If that address has an account, an email with a link to "
      + "set your password is on its way.";
  } catch (err) {
    $("signin-msg").textContent = signInError(err);
  }
}

// --- the adjudication queue (trusted labelers) ---------------------------------------

async function nextItem() {
  // The next item, leased to me for 5 minutes: two readings, shuffled, differences marked.
  const r = await api("/api/pick/next?queue=adjudication");
  if (r.status !== 200) {
    // e.g. 403 when set back to contributor mid-queue (admin.set_role): home, saying why
    if (S.mode === "pick") { S.item = null; await goHome(); }
    $("home-error").textContent = detail(r);
    return;
  }
  if (!r.data.item) {
    S.mode = "label";
    await goHome();
    $("home-error").textContent = "Nothing to decide right now.";
    return;
  }
  const it = r.data.item;
  S.mode = "pick";
  S.item = it;
  S.pkg = null;
  S.typical = null;
  show("label");
  banner(null);
  $("page-title").textContent = `Decide: ${it.line_id} (page ${it.page.page})`;
  $("progress").textContent = "";
  $("pills").innerHTML = "";
  $("line-id").textContent = it.line_id;
  $("line-id").title = "";
  $("line-error").textContent = "";
  lineButtons(false);
  $("text").value = "";
  options(it.options, null);
  prefillButtons(it.options);
  prompts();
  typoRestore([]);
  pickTypos(it.options);
  $("options").focus();
  S.shownAt = Date.now();
  S.img = null;
  layoutLine();
  resetView();
  const img = await loadImageFrom(`/api/pick/${it.id}/image`);
  if (S.item !== it) return;
  S.img = img;
  drawLine();
  draw();
}

async function decide(choice) {
  // One decision at a time: a second Enter before the next item shows sends nothing. The
  // same for every item, a known-answer item as a real one.
  const it = S.item;
  if (!it || S.deciding) return;
  S.deciding = true;
  try {
    let r;
    try {
      r = await api(`/api/pick/${it.id}`, { method: "POST", body: { client_id: crypto.randomUUID(),
        seconds: (Date.now() - S.shownAt) / 1000, ...choice } });
    } catch (e) {
      $("line-error").textContent = "Not sent (no connection): press Enter to try again.";
      return;
    }
    if (r.status !== 200) {
      $("line-error").textContent = detail(r);
      // 409: the item ran out or changed; 403: no longer a decider. nextItem goes on or home
      if (r.status !== 409 && r.status !== 403) return;
    }
    await nextItem();
  } finally {
    S.deciding = false;
  }
}

function lineButtons(on) {
  // Back, Next, the line statuses and Can't finish belong to a claim, not to a decision;
  // nor do a practice page's banner and feedback.
  for (const id of ["release", "back", "next", "trouble", "typo", "illegible", "bad-crop", "unlisted"]) {
    $(id).hidden = !on;
  }
  if (!on) for (const id of ["practice-banner", "feedback"]) $(id).hidden = true;
}

// --- the line image and the context view -------------------------------------------

function fit(c) {
  // The canvas's bitmap at the device's pixel ratio, for its CSS size; returns the CSS
  // size. The context view takes its height from app.css.
  const r = window.devicePixelRatio || 1;
  const w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) {
    c.width = Math.round(w * r);
    c.height = Math.round(h * r);
  }
  return { w, h, r };
}

function focus() {
  // What the views show: the package line, or the adjudication item.
  return S.mode === "pick" ? S.item : line();
}

function layoutLine() {
  // Sizes the line image for the line shown: as wide as the screen allows, at most
  // LINE_MAX_HEIGHT tall. The canvas's width comes from app.css and its height from the
  // bitmap's aspect ratio, so only the bitmap is set here, at the device's pixel ratio.
  // The readings and the box get a font size class (textSize).
  const [, y1, , y2] = focus().bbox;
  S.lineView = viewFor($("line"), focus().bbox, LINE_MAX_HEIGHT, S.typical && S.typical.w);
  textSize((S.typical ? S.typical.h : y2 - y1) * S.lineView.s * TEXT_PER_LINE);
  drawLine();
}

function stepAtMost(px) {
  // The largest of FONT_STEPS not above px; the smallest when all are.
  return FONT_STEPS.reduce((a, b) => (b <= px ? b : a), FONT_STEPS[0]);
}

function setStep(n) {
  const label = $("label");
  for (const k of FONT_STEPS) label.classList.toggle(`fs-${k}`, k === n);
}

function textSize(px) {
  // The box's size (the step), and the readings' with it (app.css: --reading-scale of it,
  // at least 12 px): the step at or below px, lowered until the widest reading, as it would
  // be at the box's size, takes at most FIT_MARGIN of its row, so typed text fits the box.
  // One size for all, so their letters line up. Text width scales with the font size, so
  // one measure gives the size, and a check steps down while any still overflows
  // (rounding, kerning).
  let step = stepAtMost(px);
  setStep(step);
  const spans = $("options-wrap").hidden ? [] : [...$("options").querySelectorAll(".reading")];
  const room = spans.filter((t) => t.clientWidth > 0);
  if (!room.length) return;
  const widths = () => room.map((t) => {
    // the text's own width, on one line (app.css: white-space: nowrap), at the box's size
    // (its drawn size over the step), over its row's
    const r = document.createRange();
    r.selectNodeContents(t);
    const drawn = parseFloat(getComputedStyle(t).fontSize) / step;
    return r.getBoundingClientRect().width / drawn / t.clientWidth;
  });
  const need = Math.max(...widths());
  if (need > FIT_MARGIN) setStep(step = stepAtMost((step * FIT_MARGIN) / need));
  for (let i = FONT_STEPS.indexOf(step); i > 0 && Math.max(...widths()) > FIT_MARGIN; i--) {
    setStep(step = FONT_STEPS[i - 1]);
  }
}

function typical(lines) {
  // The median width and height of the lines' bboxes, or null for none.
  if (!lines.length) return null;
  const median = (xs) => xs.sort((a, b) => a - b)[Math.floor(xs.length / 2)];
  return { w: median(lines.map((l) => l.bbox[2] - l.bbox[0])),
    h: median(lines.map((l) => l.bbox[3] - l.bbox[1])) };
}

function drawLine() {
  // The line's box alone, cut from the page image, on white. Drawn when the line is laid
  // out and when the page image arrives; panning the context view leaves it alone.
  const v = S.lineView;
  cutLine($("line"), S.img && v ? focus().boundary : null, v, S.img);
}

// The context view's opening view fits the whole line to the panel's width, 20 px clear
// on each side, and its height to 0.4 of the panel's, with the line in the middle. The
// view follows the window's width (maintainer, 2026-12-07): S.view keeps the zoom and
// the pan relative to that fitted view, so a resize refits it, and ±, the wheel, a pinch
// and a drag act on top of it.
function fitScale(w, h) {
  const [x1, y1, x2, y2] = focus().bbox;
  return Math.min(Math.max(1, w - 40) / Math.max(1, x2 - x1), (h * 0.4) / Math.max(1, y2 - y1));
}

function viewMap(w, h) {
  // The view for a w × h CSS px panel as {s, ox, oy}: canvas = (page - o) * s.
  const v = S.view, s = fitScale(w, h) * v.k;
  return { s, ox: v.cx - w / 2 / s, oy: v.cy - h / 2 / s };
}

function resetView() {
  // Opens on the full line, legible, with some page around it.
  const [x1, y1, x2, y2] = focus().bbox;
  S.view = { k: 1, cx: (x1 + x2) / 2, cy: (y1 + y2) / 2 };
  draw();
}

function draw() {
  // The context view.
  const c = $("view"), g = c.getContext("2d");
  const { w, h, r } = fit(c);
  g.setTransform(r, 0, 0, r, 0, 0);
  g.fillStyle = "#2a2c33"; // app.css's --panel
  g.fillRect(0, 0, w, h);
  if (!S.img || !S.view) return;
  const m = viewMap(w, h);
  g.drawImage(S.img, -m.ox * m.s, -m.oy * m.s, S.img.width * m.s, S.img.height * m.s);
  g.strokeStyle = "rgba(255, 140, 0, 0.9)";
  g.lineWidth = 2;
  outline(g, focus().boundary, m);
  g.stroke();
}

function zoom(f, cx, cy) {
  // By f, the page point at (cx, cy) on the panel (its centre by default) staying put.
  const v = S.view, c = $("view"), w = c.clientWidth, h = c.clientHeight;
  if (!v) return;
  cx = cx ?? w / 2;
  cy = cy ?? h / 2;
  const m = viewMap(w, h);
  const px = m.ox + cx / m.s, py = m.oy + cy / m.s;
  v.k *= f;
  v.cx = px + (w / 2 - cx) / (m.s * f);
  v.cy = py + (h / 2 - cy) / (m.s * f);
  draw();
}

function pan(dx, dy) {
  // By (dx, dy) CSS px on the panel.
  const v = S.view, c = $("view");
  if (!v) return;
  const { s } = viewMap(c.clientWidth, c.clientHeight);
  v.cx -= dx / s;
  v.cy -= dy / s;
  draw();
}

function wireView() {
  const c = $("view");
  let drag = null;
  c.addEventListener("wheel", (e) => {
    // ctrl/⌘ + wheel, or a trackpad pinch (a wheel event with ctrlKey), zooms; a plain
    // wheel scrolls the page (maintainer, 2026-12-06)
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const r = c.getBoundingClientRect();
    zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  // Safari on macOS sends a trackpad pinch as gesture events, not a ctrlKey wheel: the
  // view zooms by the change in e.scale, and the page itself doesn't zoom. Not yet tried
  // in Safari.
  let scale = 1;
  c.addEventListener("gesturestart", (e) => { e.preventDefault(); scale = 1; });
  c.addEventListener("gesturechange", (e) => {
    e.preventDefault();
    const r = c.getBoundingClientRect();
    zoom(e.scale / scale, e.clientX - r.left, e.clientY - r.top);
    scale = e.scale;
  });
  c.addEventListener("gestureend", (e) => e.preventDefault());
  c.addEventListener("mousedown", (e) => {
    drag = { x: e.clientX, y: e.clientY };
    c.classList.add("dragging");
  });
  window.addEventListener("mouseup", () => { drag = null; c.classList.remove("dragging"); });
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    const d = { x: e.clientX, y: e.clientY };
    pan(d.x - drag.x, d.y - drag.y);
    drag = d;
  });
  let resized = false;
  window.addEventListener("resize", () => {
    // the line image, the readings' size and the context view follow the width, once per
    // frame, so no reading runs past its row while the window is dragged
    if (resized) return;
    resized = true;
    requestAnimationFrame(() => { resized = false; relayout(); });
  });
  // the readings were measured in a fallback font until the bundled one arrived
  document.fonts.load('1em "Labeler Noto Sans Armenian"', "Ա").then(relayout, () => {});
}

function relayout() {
  if ($("label").hidden || !(S.mode === "pick" ? S.item : S.lines.length)) return;
  layoutLine();
  draw();
}

// --- wiring ------------------------------------------------------------------------

function wire() {
  $("signin-dev").onsubmit = signIn;
  $("signin-firebase").onsubmit = signIn;
  $("signin-reset").onclick = resetPassword;
  $("sign-out").onclick = signOut;
  wireTopbar();
  FIN.pager = new Pager($("finished-pager"), { heading: $("finished-h"), size: FINISHED_SIZE,
    noun: "finished pages", render: (rows) => {
      $("finished-pages").replaceChildren(...rows.map(finishedRow));
      if (!rows.length) {
        $("finished-pages").append(el("li", { class: "none" }, "No finished page matches."));
      }
    } });
  $("finished-q").addEventListener("input", () => drawFinished());
  $("sort-latest").onclick = () => finishedSort("latest");
  $("sort-page").onclick = () => finishedSort("page");
  $("told-ok").onclick = closeTold;
  $("told-close").onclick = closeTold;
  document.addEventListener("keydown", (e) => {
    // Esc closes the pop-up wherever the focus is (the page behind it is inert)
    if (e.key === "Escape" && !$("told").hidden) { e.preventDefault(); closeTold(); }
  });
  $("continue").onclick = () => claim(null);
  $("open-form").onsubmit = findPages;
  $("practice-go").onclick = practiceGo;
  $("fb-next").onclick = practiceNext;
  $("home-btn").onclick = toHome;
  $("books-q").addEventListener("input", filterShelf);
  // #books opens the catalogue (the top bar's Books link, home's "Change book"); leaving
  // it (Back, the Labeling link) goes home
  window.addEventListener("hashchange", () => {
    if (location.hash === "#books") booksScreen();
    else if (!$("books").hidden) goHome();
  });
  $("nav-label").onclick = (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    toHome();
  };
  $("title-home").onclick = (e) => {
    // a plain click goes home in the page; ⌘/ctrl/shift + click, or the middle button,
    // opens it as a link does
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    toHome();
  };
  TOUCH.addEventListener("change", prompts);
  $("done-home").onclick = goHome;
  $("release").onclick = release;
  // the one box for a label, a practice line and a decision: the server's cap (limits.js)
  $("text").maxLength = LINE_MAX;
  $("text").addEventListener("input", () => { edited(); applyCharMap(); typoEdited(); });
  $("options").addEventListener("keydown", (e) => {
    // A number key puts that reading in the box, as Alt + a number does (checked first:
    // e.key is the digit under Alt on Windows), and Enter there confirms the line (the
    // whole-line confirm); any other key goes to the box.
    if (altPrefill(e)) return;
    if (typoKey(e)) { e.preventDefault(); if (!e.repeat) typoOpen(); return; }
    const opts = shown();
    const n = Number(e.key);
    if (Number.isInteger(n) && n >= 1 && n <= opts.length) {
      e.preventDefault();
      if (!e.repeat) prefill(opts[n - 1]);
    } else if (e.key === "Enter") {
      // Enter saves only what is in the box: with nothing there, it says so
      e.preventDefault();
      if (e.repeat) return;
      if ($("text").value) submit("done");
      else $("line-error").textContent = BOX_FIRST;
    } else if (e.key === "ArrowUp" && S.mode !== "pick") { e.preventDefault(); step(-1); }
    else if (e.key === "ArrowDown" && S.mode !== "pick") { e.preventDefault(); step(1); }
    else if (e.key === "Escape") { e.preventDefault(); resetView(); }
    else if (e.key.length === 1 && !e.metaKey && !e.ctrlKey) { $("text").focus(); }
  });
  $("decide").onclick = nextItem;
  $("agreement-form").onsubmit = agreementSubmit;
  $("agreement-home").onclick = goHome;
  $("agreement-link").onclick = agreementScreen;
  $("checks-results").onclick = checkResults;
  $("text").addEventListener("keydown", (e) => {
    // number keys type digits here, except that one switches an unedited reading with the
    // caret at its end (boxSwitch); Alt + a number prefills that reading; Alt + T marks
    // a typo in the print
    if (altPrefill(e)) return;
    if (boxSwitch(e)) return;
    if (typoKey(e)) { e.preventDefault(); if (!e.repeat) typoOpen(); return; }
    if (e.key === "Enter") { e.preventDefault(); if (!e.repeat) submit("done"); }
    else if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
    else if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
    else if (e.key === "Escape") { e.preventDefault(); resetView(); }
  });
  $("submit").onclick = () => submit("done");
  $("back").onclick = () => step(-1);
  $("next").onclick = () => step(1);
  $("illegible").onclick = () => submit("illegible");
  $("typo").onclick = () => typoOpen();
  $("typo-ok").onclick = typoConfirm;
  $("typo-cancel").onclick = typoClose;
  $("typo-close").onclick = typoClose;
  $("typo-swap").onclick = typoSwap;
  $("typo-printed").maxLength = LINE_MAX;
  $("typo-meant").maxLength = LINE_MAX;
  $("typo-printed").addEventListener("input", typoRender);
  $("typo-meant").addEventListener("input", typoRender);
  // Enter marks the misprint, Esc closes the panel: neither reaches the line's save
  $("typo-field").addEventListener("keydown", typoKeys);
  wireTypoWords();
  $("bad-crop").onclick = () => submit("bad-crop");
  $("unlisted").onclick = () => submit("invalid");
  $("zoom-in").onclick = () => zoom(1.25);
  $("zoom-out").onclick = () => zoom(0.8);
  $("reset-view").onclick = resetView;
  for (const c of PALETTE) {
    const b = document.createElement("button");
    b.textContent = c;
    b.title = `U+${c.codePointAt(0).toString(16).toUpperCase()}`;
    b.onclick = () => insert(c);
    $("palette").appendChild(b);
  }
  wireView();
  window.addEventListener("online", flush);
  window.addEventListener("storage", (e) => {
    // Another tab sent or queued a save: redraw from the queue, and reread the saves.
    if (!S.uid || (e.key !== queueKey() && e.key !== rejectedKey())) return;
    if (S.pkg && !$("label").hidden) pills();
    if (!S.refresh) S.refresh = setTimeout(refreshFromServer, 300);
  });
}

try {
  AUTH = await setup();
} catch (err) {
  $("signin-msg").textContent = `${err.message}: reload the page to try again.`;
  show("signin");
}
if (AUTH) {
  wire();
  start();
}
