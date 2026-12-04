// The labeling screen (docs/phase_12_hosted_labeler.md, "The labeling screen").
// Plain JS, no build step. The server is authoritative: it folds the text, checks the
// allowlist and refuses a save on a retired region or a lost claim. The browser applies
// the context-free folds as the labeler types and keeps unconfirmed saves in
// localStorage, retrying until the server answers ("Optimistic submit").
"use strict";

const PALETTE = ["՚", "՛", "՜", "՝", "՞", "՟", "։", "֊", "․", "—", "«", "»"];
const QUEUE_KEY = "labeler.queue";
const UID_KEY = "labeler.uid";
const $ = (id) => document.getElementById(id);

const S = {
  uid: localStorage.getItem(UID_KEY),
  rules: null,          // {char_map, allowed}
  pkg: null,            // the claim's package
  lines: [],            // its package lines, in reading order
  idx: 0,               // the current package line
  img: null,            // the page image
  view: null,           // {s, ox, oy}: canvas = (page - o) * s
  shownAt: 0,
  status: {},           // region -> "saved" | "pending" | "error"
  errors: {},           // region -> message
  flushing: false,
};

// --- the server ------------------------------------------------------------------

function headers(json) {
  // Local runs sign in with a contributor id (LABELER_AUTH=dev). The Firebase sign-in
  // (an ID token in Authorization) comes with the deploy.
  const h = { "X-Dev-User": S.uid || "" };
  if (json) h["Content-Type"] = "application/json";
  return h;
}

async function api(path, { method = "GET", body } = {}) {
  const r = await fetch(path, { method, headers: headers(body !== undefined),
    body: body === undefined ? undefined : JSON.stringify(body) });
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  return { status: r.status, data };
}

function detail(r) {
  return (r.data && r.data.detail) || `error ${r.status}`;
}

// --- screens ---------------------------------------------------------------------

function show(id) {
  for (const s of ["signin", "home", "label", "done"]) $(s).hidden = s !== id;
}

async function start() {
  S.rules = (await api("/api/text-rules")).data;
  if (!S.uid) return show("signin");
  const me = await api("/api/me");
  if (me.status !== 200) {
    localStorage.removeItem(UID_KEY);
    S.uid = null;
    show("signin");
    return;
  }
  $("who").textContent = me.data.first_name;
  $("sign-out").hidden = false;
  flush();
  home(me.data);
}

function home(me) {
  show("home");
  $("home-error").textContent = "";
  $("notice").hidden = !me.notice;
  $("notice").textContent = me.notice || "";
  const c = $("continue");
  c.hidden = !me.claim;
  $("next-page").hidden = !!me.claim; // one page at a time
  if (me.claim) {
    c.textContent = `Continue page ${me.claim.page}`;
    c.onclick = () => openClaim(me.claim.id);
  }
}

async function goHome() {
  home((await api("/api/me")).data);
}

async function claim(page) {
  const r = await api("/api/claims", { method: "POST", body: page ? { page } : {} });
  if (r.status !== 200) {
    $("home-error").textContent = detail(r);
    return;
  }
  await enter(r.data);
}

async function openClaim(id) {
  const r = await api(`/api/claims/${id}`);
  if (r.status !== 200) return goHome();
  await enter(r.data);
}

async function search(q) {
  const r = await api(`/api/pages?q=${encodeURIComponent(q)}`);
  const ul = $("search-results");
  ul.innerHTML = "";
  for (const p of r.data || []) {
    const li = document.createElement("li");
    li.textContent = `p${p.page} (printed ${p.page_number || "–"}): ${p.state}`;
    if (p.state === "free") {
      li.className = "free";
      li.onclick = () => claim(p.page);
    }
    ul.appendChild(li);
  }
}

// --- a claim -----------------------------------------------------------------------

async function enter(pkg) {
  S.pkg = pkg;
  S.lines = pkg.lines.filter((l) => l.in_package);
  S.status = {};
  S.errors = {};
  for (const l of S.lines) if (l.saved) S.status[l.region] = "saved";
  for (const q of queue()) if (q.claim === pkg.claim.id) S.status[q.region] = "pending";
  const p = pkg.page;
  $("page-title").textContent = `Page ${p.page}` + (p.page_number ? ` (printed ${p.page_number})` : "");
  $("banner").hidden = true;
  show("label");
  S.img = await loadImage(pkg.claim.id);
  const first = S.lines.findIndex((l) => !S.status[l.region]);
  go(first < 0 ? 0 : first);
}

async function loadImage(claimId) {
  // Loaded once per claim; the line views are cut from it in the canvas.
  const r = await fetch(`/api/claims/${claimId}/image`, { headers: headers(false) });
  if (!r.ok) return null;
  const img = new Image();
  img.src = URL.createObjectURL(await r.blob());
  await img.decode();
  return img;
}

function line() {
  return S.lines[S.idx];
}

function textFor(l) {
  const pending = queue().filter((q) => q.claim === S.pkg.claim.id && q.region === l.region);
  if (pending.length) return pending[pending.length - 1].text;
  if (l.saved) return l.saved.text;
  return l.prefill || "";
}

function go(i) {
  if (!S.lines.length) return;
  S.idx = Math.max(0, Math.min(S.lines.length - 1, i));
  const l = line();
  $("line-id").textContent = l.line_id;
  const box = $("text");
  box.value = textFor(l);
  box.placeholder = l.prefill === null ? "type the line" : "";
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
  $("line-error").textContent = S.errors[l.region] || "";
  S.shownAt = Date.now();
  resetView();
  hint();
  pills();
}

function pills() {
  const div = $("pills");
  div.innerHTML = "";
  S.lines.forEach((l, i) => {
    const b = document.createElement("span");
    b.className = `pill ${S.status[l.region] || ""} ${i === S.idx ? "current" : ""}`;
    b.title = `${l.line_id}${S.status[l.region] === "pending" ? " (unsaved)" : ""}`;
    b.onclick = () => go(i);
    div.appendChild(b);
  });
  const saved = S.lines.filter((l) => S.status[l.region] === "saved").length;
  $("progress").textContent = `${saved} of ${S.lines.length} saved`;
}

// --- typing ------------------------------------------------------------------------

function applyCharMap() {
  const box = $("text");
  const map = S.rules.char_map;
  const mapped = [...box.value].map((c) => map[c] || c).join("");
  if (mapped !== box.value) {
    const pos = box.selectionStart;
    box.value = mapped;
    box.setSelectionRange(pos, pos);
  }
  hint();
}

function hint() {
  // `-` and `‐` are left to the server's dash rules (a line-end hyphen becomes `֊`).
  const bad = [...new Set([...$("text").value].filter(
    (c) => !S.rules.allowed.includes(c) && c !== "-" && c !== "‐"))];
  $("hint").textContent = bad.length
    ? `Not in the allowlist: ${bad.map((c) => `"${c}" U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`).join(", ")}`
    : "";
}

function insert(c) {
  const box = $("text");
  const a = box.selectionStart, b = box.selectionEnd;
  box.value = box.value.slice(0, a) + c + box.value.slice(b);
  box.setSelectionRange(a + c.length, a + c.length);
  box.focus();
  hint();
}

// --- saving (optimistic) ---------------------------------------------------------------

function queue() {
  return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
}

function setQueue(q) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(q));
}

function submit(status) {
  const l = line();
  const item = { claim: S.pkg.claim.id, region: l.region, client_id: crypto.randomUUID(),
    text: $("text").value, status, seconds: (Date.now() - S.shownAt) / 1000 };
  setQueue([...queue(), item]);
  S.status[l.region] = "pending";
  delete S.errors[l.region];
  flush();
  // The next line shows at once; the save runs in the background.
  if (S.idx < S.lines.length - 1) go(S.idx + 1);
  else pills();
}

async function flush() {
  if (S.flushing) return;
  S.flushing = true;
  try {
    while (queue().length) {
      const item = queue()[0];
      let r;
      try {
        r = await api(`/api/claims/${item.claim}/lines/${item.region}`, { method: "PUT",
          body: { client_id: item.client_id, text: item.text, status: item.status,
            seconds: item.seconds } });
      } catch (e) {
        r = null; // offline: keep it and retry
      }
      if (!r || r.status >= 500) {
        setTimeout(flush, 3000);
        return;
      }
      setQueue(queue().filter((q) => q.client_id !== item.client_id));
      confirmed(item, r);
    }
  } finally {
    S.flushing = false;
  }
}

function confirmed(item, r) {
  const here = S.pkg && S.pkg.claim.id === item.claim;
  const l = here && S.lines.find((x) => x.region === item.region);
  if (r.status === 200) {
    if (l) {
      l.saved = r.data;
      if (!queue().some((q) => q.region === item.region && q.claim === item.claim)) {
        S.status[item.region] = "saved";
      }
      if (r.data.claim_state === "done" && !queue().some((q) => q.claim === item.claim)
          && S.lines.every((x) => S.status[x.region] === "saved")) {
        return finished();
      }
    }
  } else if (l) {
    S.status[item.region] = "error";
    S.errors[item.region] = detail(r);
    if (r.status === 409) {
      $("banner").hidden = false;
      $("banner").textContent = `${detail(r)} (${l.line_id})`;
    }
  }
  if (here && $("label").hidden === false) {
    pills();
    $("line-error").textContent = S.errors[line().region] || "";
  }
}

function finished() {
  const secs = S.lines.reduce((t, l) => t + ((l.saved && l.saved.seconds) || 0), 0);
  $("done-summary").textContent =
    `${S.lines.length} lines saved in ${Math.round(secs / 60)} min. Thank you.`;
  show("done");
}

// --- the context view --------------------------------------------------------------

function canvas() {
  const c = $("view");
  const w = c.clientWidth, h = c.clientHeight;
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  return c;
}

function resetView() {
  // Opens on the full line, legible, with some page around it.
  const c = canvas();
  const [x1, y1, x2, y2] = line().bbox;
  const s = Math.min((c.width - 40) / (x2 - x1), (c.height * 0.4) / Math.max(1, y2 - y1));
  S.view = { s, ox: (x1 + x2) / 2 - c.width / 2 / s, oy: (y1 + y2) / 2 - c.height / 2 / s };
  draw();
}

function draw() {
  const c = canvas(), g = c.getContext("2d"), v = S.view;
  g.fillStyle = "#ddd";
  g.fillRect(0, 0, c.width, c.height);
  if (!S.img || !v) return;
  g.drawImage(S.img, -v.ox * v.s, -v.oy * v.s, S.img.width * v.s, S.img.height * v.s);
  g.strokeStyle = "rgba(255, 140, 0, 0.9)";
  g.lineWidth = 2;
  g.beginPath();
  line().boundary.forEach(([x, y], i) => {
    const px = (x - v.ox) * v.s, py = (y - v.oy) * v.s;
    if (i) g.lineTo(px, py); else g.moveTo(px, py);
  });
  g.closePath();
  g.stroke();
}

function zoom(f, cx, cy) {
  const v = S.view, c = canvas();
  cx = cx ?? c.width / 2;
  cy = cy ?? c.height / 2;
  const px = v.ox + cx / v.s, py = v.oy + cy / v.s;
  v.s *= f;
  v.ox = px - cx / v.s;
  v.oy = py - cy / v.s;
  draw();
}

function wireView() {
  const c = $("view");
  let drag = null;
  c.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = c.getBoundingClientRect();
    zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  c.addEventListener("mousedown", (e) => {
    drag = { x: e.clientX, y: e.clientY };
    c.classList.add("dragging");
  });
  window.addEventListener("mouseup", () => { drag = null; c.classList.remove("dragging"); });
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    S.view.ox -= (e.clientX - drag.x) / S.view.s;
    S.view.oy -= (e.clientY - drag.y) / S.view.s;
    drag = { x: e.clientX, y: e.clientY };
    draw();
  });
  window.addEventListener("resize", () => S.lines.length && draw());
}

// --- wiring ------------------------------------------------------------------------

function wire() {
  $("signin-form").onsubmit = (e) => {
    e.preventDefault();
    S.uid = $("signin-uid").value.trim();
    localStorage.setItem(UID_KEY, S.uid);
    start();
  };
  $("sign-out").onclick = () => { localStorage.removeItem(UID_KEY); location.reload(); };
  $("next-page").onclick = () => claim(null);
  $("search-form").onsubmit = (e) => { e.preventDefault(); search($("search-q").value); };
  $("home-btn").onclick = goHome;
  $("done-home").onclick = goHome;
  $("release").onclick = async () => {
    if (!confirm("Release this page? Someone else will label it.")) return;
    await api(`/api/claims/${S.pkg.claim.id}/release`, { method: "POST" });
    goHome();
  };
  $("text").addEventListener("input", applyCharMap);
  $("text").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); submit("done"); }
    else if (e.key === "ArrowUp") { e.preventDefault(); go(S.idx - 1); }
    else if (e.key === "ArrowDown") { e.preventDefault(); go(S.idx + 1); }
    else if (e.key === "Escape") { e.preventDefault(); resetView(); }
  });
  $("submit").onclick = () => submit("done");
  $("back").onclick = () => go(S.idx - 1);
  $("next").onclick = () => go(S.idx + 1);
  $("illegible").onclick = () => submit("illegible");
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
}

wire();
start();
