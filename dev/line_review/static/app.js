"use strict";

// Phase 9 review: fix the paddle-filled baseline with ops, then verify the result.
// The server materializes the ops on every save; this page only draws what it returns.

const COLORS = {  // must match the --paddle/--fill/--edited/--ghost/--clean vars in CSS
  paddle: "#3fb37f", fill: "#4c8bf5", edited: "#e05ac4", ghost: "#9aa0ac",
  clean: "#ff9f1c", select: "#ffffff", initial: "#a06cff", title: "#f0b429", split: "#ff5d5d",
  pageno: "#2fbfbf", brk: "#ff5d5d", foreign: "#ff2d2d", head: "#00e5ff",
};
// Another line's ink inside a box (overlap.py): painted over those pixels only, so the
// rest of the letter, outside the box, stays black and shows whose letter it is.
const FOREIGN_INK = "rgba(255, 45, 45, 0.7)";
const STATUS_GLYPH = { unreviewed: "·", fixing: "✎", fixed: "◐", verified: "✓" };
const DRAG_THRESHOLD = 5;  // display px of movement before a press counts as a drag
const MIN_BOX = 8;         // ignore full-res boxes smaller than this (stray clicks)
const CUT_OVERHANG = 20;   // full-res px a split cut extends past the line on each side

const $ = (id) => document.getElementById(id);
const canvas = $("canvas");
const ctx = canvas.getContext("2d");
const pageImg = new Image();

const state = {
  pages: [], statuses: {}, page: null,
  data: null,           // server payload: lines, ghosts, ops, status, ...
  ops: [], titles: [],  // editable copies (ops are the source of truth)
  tool: "select",
  selection: new Set(), // selected line keys
  splitKey: null,       // split tool: line awaiting its cut
  history: [],          // undo stack of {ops, titles}
  hoverKey: null,
  scale: 1,
  flagged: {},          // page -> lines whose crop shows another line's letters
  flagAt: null,         // O: {key, order} of the flagged line jumped to last
};
let drag = null;           // in-progress press/drag (display px)
// In-progress reshape of the one selected line: drag a vertex, an edge, or the body.
let edit = null;           // {key, kind: "vertex"|"edge"|"move", index, start:[fx,fy], ring, idx, preview}
const HANDLE_R = 7;        // display px: grab radius for a vertex dot
const EDGE_R = 5;          // display px: grab distance for an edge
let pendingLetter = null;  // {tool, box, lineKey}

const editable = () => state.data && ["unreviewed", "fixing"].includes(state.data.status)
  && !state.data.baseline_changed;
const toDisp = (v) => v / state.scale;
const toFull = (v) => v * state.scale;
const clone = (x) => JSON.parse(JSON.stringify(x));

// ---- API ----
async function api(method, url, body) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

function flash(text, kind) {
  const el = $("saved");
  el.textContent = text;
  el.className = kind || "";
  clearTimeout(flash.t);
  if (kind === "ok") flash.t = setTimeout(() => { el.textContent = ""; el.className = ""; }, 1500);
}

// ---- geometry ----
const lineByKey = (key) => state.data.lines.find((l) => l.key === key) || null;

function pointInPolygon(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > py) !== (yj > py) && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// kraken polygons carry ~100 points (many duplicates), too dense to drag one by one.
// Handles are a subset of the outline's own points, picked by Ramer-Douglas-Peucker to
// within SIMPLIFY_TOL full-res px; Paddle's 4-point boxes keep every point. A drag moves
// the handles and bends the full outline between them (``draggedBoundary``), so the
// ink-following detail the handles skip is kept, not replaced by the simplified ring.
const SIMPLIFY_TOL = 2.5;
const MAX_RAW_POINTS = 12;

// Ramer-Douglas-Peucker on ring[lo..hi] (indices taken mod the ring's length); returns
// the kept indices, both ends included.
function simplifyIdx(ring, lo, hi) {
  const at = (i) => ring[i % ring.length];
  let far = -1, farD = 0;
  for (let i = lo + 1; i < hi; i++) {
    const d = segmentDistance(at(i)[0], at(i)[1], at(lo), at(hi));
    if (d > farD) { far = i; farD = d; }
  }
  if (farD <= SIMPLIFY_TOL) return [lo, hi];
  return [...simplifyIdx(ring, lo, far).slice(0, -1), ...simplifyIdx(ring, far, hi)];
}

// {ring: the outline without repeated points, idx: ring indices shown as handles}.
function outlineHandles(pts) {
  const ring = pts.filter((p, i) => i === 0 || p[0] !== pts[i - 1][0] || p[1] !== pts[i - 1][1]);
  if (ring.length <= MAX_RAW_POINTS) return { ring, idx: ring.map((_, i) => i) };
  // Cut the ring at the point farthest from the first, simplify both halves as paths.
  let split = 1, best = 0;
  ring.forEach((p, i) => {
    const d = Math.hypot(p[0] - ring[0][0], p[1] - ring[0][1]);
    if (d > best) { best = d; split = i; }
  });
  const a = simplifyIdx(ring, 0, split);
  const b = simplifyIdx(ring, split, ring.length);
  return { ring, idx: [...a, ...b.slice(1, -1)] };
}

// Points shown as handles for a line (used to hit-test them).
function handlePoints(l) {
  const { ring, idx } = outlineHandles(l.boundary);
  return idx.map((i) => ring[i]);
}

// The single selected line, if exactly one is selected (only then are handles shown).
function soleSelected() {
  if (state.selection.size !== 1) return null;
  return lineByKey([...state.selection][0]);
}

function segmentDistance(px, py, [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const len2 = dx * dx + dy * dy;
  const t = len2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2)) : 0;
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

// What a press at display (x, y) grabs on the selected line: a vertex, an edge, or the body.
function hitHandle(dispX, dispY) {
  const l = soleSelected();
  if (!l) return null;
  const pts = handlePoints(l);
  for (let i = 0; i < pts.length; i++) {
    if (Math.hypot(toDisp(pts[i][0]) - dispX, toDisp(pts[i][1]) - dispY) <= HANDLE_R) {
      return { key: l.key, kind: "vertex", index: i };
    }
  }
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i].map(toDisp), b = pts[(i + 1) % pts.length].map(toDisp);
    if (segmentDistance(dispX, dispY, a, b) <= EDGE_R) return { key: l.key, kind: "edge", index: i };
  }
  if (pointInPolygon(toFull(dispX), toFull(dispY), pts)) return { key: l.key, kind: "move", index: -1 };
  return null;
}

// The full outline after dragging ``edit`` by (dx, dy) full-res px. Dragged handles move
// by (dx, dy); every outline point between two handles moves by a share of that, by how
// far along the outline it lies, so a point between two still handles stays put and a
// vertex drag pulls its neighbouring stretch with it like a rubber band.
function draggedBoundary(e, dx, dy) {
  const { ring, idx } = e;
  const h = idx.length;
  const moves = (j) => e.kind === "move" || j === e.index || (e.kind === "edge" && j === (e.index + 1) % h);
  const weight = new Array(ring.length).fill(0);
  for (let j = 0; j < h; j++) {
    const a = idx[j], b = j + 1 < h ? idx[j + 1] : idx[0] + ring.length;
    const wa = moves(j) ? 1 : 0, wb = moves((j + 1) % h) ? 1 : 0;
    const run = [0];  // arc length from ring[a] to each point up to ring[b]
    for (let i = a + 1; i <= b; i++) {
      const p = ring[(i - 1) % ring.length], q = ring[i % ring.length];
      run.push(run[run.length - 1] + Math.hypot(q[0] - p[0], q[1] - p[1]));
    }
    const total = run[run.length - 1] || 1;
    for (let i = a; i < b; i++) weight[i % ring.length] = wa + (wb - wa) * (run[i - a] / total);
  }
  return ring.map(([x, y], i) => (weight[i]
    ? [Math.round(x + weight[i] * dx), Math.round(y + weight[i] * dy)] : [x, y]));
}

function hitLine(dispX, dispY) {
  const fx = toFull(dispX), fy = toFull(dispY);
  let best = null, bestArea = Infinity;
  for (const l of state.data.lines) {
    if (!pointInPolygon(fx, fy, l.boundary)) continue;
    const area = (l.bbox[2] - l.bbox[0]) * (l.bbox[3] - l.bbox[1]);
    if (area < bestArea) { best = l; bestArea = area; }
  }
  return best;
}

function dragToBox(d) {
  const x1 = toFull(Math.min(d.startX, d.curX)), y1 = toFull(Math.min(d.startY, d.curY));
  const x2 = toFull(Math.max(d.startX, d.curX)), y2 = toFull(Math.max(d.startY, d.curY));
  if (x2 - x1 < MIN_BOX || y2 - y1 < MIN_BOX) return null;
  return [Math.round(x1), Math.round(y1), Math.round(x2), Math.round(y2)];
}

const boxPolygon = ([x1, y1, x2, y2]) => [[x1, y1], [x2, y1], [x2, y2], [x1, y2]];

// The upper of the lines adjacent to the right of an initial box, in the nearest
// column to the right (same rule as the survey UI).
function computeTargetLine(box) {
  const [bx1, by1, bx2, by2] = box;
  const cands = state.data.lines.filter((l) => {
    const [x1, y1, x2, y2] = l.bbox;
    return x2 > bx2 && x1 >= bx1 && Math.min(by2, y2) - Math.max(by1, y1) > 0.2 * (by2 - by1);
  });
  if (!cands.length) return null;
  const minLeft = Math.min(...cands.map((l) => l.bbox[0]));
  const nearest = cands.filter((l) => l.bbox[0] <= minLeft + Math.max(bx2 - bx1, 60));
  nearest.sort((a, b) => a.bbox[1] - b.bbox[1]);
  return nearest[0];
}

// A new add key, past every one the page has used: in the current ops, and (from the
// server) in removed ops and minted or retired ids. A reused key would inherit the old
// line's id on re-verify.
function nextKey(prefix) {
  let max = 0;
  const used = [...state.ops.filter((op) => op.op === "add").map((op) => op.key),
    ...(state.data.used_add_keys || [])];
  for (const key of used) {
    const m = String(key).match(new RegExp(`^${prefix}_(\\d+)$`));
    if (m) max = Math.max(max, parseInt(m[1], 10));
  }
  return `${prefix}_${String(max + 1).padStart(3, "0")}`;
}

// A section-title letter: 1 to 4 Armenian letters (must match materialize.TITLE_LETTER).
const TITLE_LETTER = /^[\u0531-\u0556\u0561-\u0587]{1,4}$/;

function nextTitleId() {
  let max = 0;
  for (const t of state.titles) max = Math.max(max, parseInt((t.id.match(/(\d+)$/) || [])[1] || "0", 10));
  return `title_${String(max + 1).padStart(3, "0")}`;
}

// ---- drawing ----
function tracePolygon(points) {
  ctx.beginPath();
  ctx.moveTo(toDisp(points[0][0]), toDisp(points[0][1]));
  for (const [x, y] of points.slice(1)) ctx.lineTo(toDisp(x), toDisp(y));
  ctx.closePath();
}

function strokeBox(box, color, width, dash) {
  const [x1, y1, x2, y2] = box;
  ctx.setLineDash(dash || []);
  ctx.lineWidth = width;
  ctx.strokeStyle = color;
  ctx.strokeRect(toDisp(x1), toDisp(y1), toDisp(x2 - x1), toDisp(y2 - y1));
  ctx.setLineDash([]);
}

function lineColor(l) {
  if (!editable()) return COLORS.clean;
  if (l.edited || l.source === "human") return COLORS.edited;
  return l.source === "kraken-fill" ? COLORS.fill : COLORS.paddle;
}

const SELECT_HINT = "Drag a dot, an edge or the box to reshape it. P = it's the page number.";

function draw() {
  if (state.tool === "select" && editable()) {
    const hint = $("tool-hint");
    if (soleSelected()) hint.textContent = SELECT_HINT;
    else if (hint.textContent === SELECT_HINT) hint.textContent = "";
  }
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (pageImg.complete && pageImg.naturalWidth) ctx.drawImage(pageImg, 0, 0, canvas.width, canvas.height);
  if (!state.data) return;
  const clean = !editable();

  if (!clean) {
    for (const g of state.data.ghosts) {
      tracePolygon(g.boundary);
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = COLORS.ghost;
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  const flagged = flaggedKeys();
  for (const l of state.data.lines) {
    const color = lineColor(l);
    const hover = l.key === state.hoverKey;
    const selected = !clean && state.selection.has(l.key);
    const boundary = edit && edit.key === l.key ? edit.preview : l.boundary;
    tracePolygon(boundary);
    if (selected) { ctx.fillStyle = color + "55"; ctx.fill(); }
    else if (hover) { ctx.fillStyle = color + "33"; ctx.fill(); }
    ctx.lineWidth = selected ? 2.5 : clean ? 2 : (hover ? 2.5 : 1.5);
    ctx.strokeStyle = selected ? COLORS.select : color;
    ctx.stroke();
    if (selected && state.selection.size === 1) {
      const handles = edit && edit.key === l.key ? edit.idx.map((i) => edit.preview[i]) : handlePoints(l);
      for (const [x, y] of handles) {
        ctx.beginPath();
        ctx.arc(toDisp(x), toDisp(y), 4, 0, 2 * Math.PI);
        ctx.fillStyle = COLORS.select;
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = color;
        ctx.stroke();
      }
    }
    if (l.key === state.splitKey) strokeBox(l.bbox, COLORS.split, 3, [4, 3]);
    if (flagged.has(l.key)) {
      tracePolygon(boundary);
      ctx.setLineDash([7, 4]);
      ctx.lineWidth = 3;
      ctx.strokeStyle = COLORS.foreign;
      ctx.stroke();
      ctx.setLineDash([]);
    }
    // reading-order number at the line's left edge
    ctx.font = clean ? "bold 13px sans-serif" : "11px sans-serif";
    const tag = String(l.order);
    const tx = toDisp(l.bbox[0]) - (clean ? ctx.measureText(tag).width + 6 : -2);
    const ty = toDisp(l.bbox[1]) + (clean ? toDisp(l.bbox[3] - l.bbox[1]) / 2 + 5 : 11);
    if (clean) {
      ctx.fillStyle = "#000000aa";
      ctx.fillRect(tx - 2, ty - 12, ctx.measureText(tag).width + 4, 15);
    }
    ctx.fillStyle = color;
    ctx.fillText(tag, tx, ty);
  }

  // Vol I season headings (Title tool, Shift-click): a filled band, a thick outline and
  // a "§" tag on the right, so they stand apart from every line colour.
  const heads = state.data.section_heads || [];
  for (const l of state.data.lines) {
    const n = heads.indexOf(l.id);
    if (!l.id || n < 0) continue;
    tracePolygon(l.boundary);
    ctx.fillStyle = COLORS.head + "40";
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = COLORS.head;
    ctx.stroke();
    ctx.font = "bold 13px sans-serif";
    const tag = `§${n + 1}`;
    const tx = toDisp(l.bbox[2]) + 4, ty = toDisp(l.bbox[1]) + toDisp(l.bbox[3] - l.bbox[1]) / 2 + 5;
    ctx.fillStyle = "#000000aa";
    ctx.fillRect(tx - 2, ty - 12, ctx.measureText(tag).width + 4, 15);
    ctx.fillStyle = COLORS.head;
    ctx.fillText(tag, tx, ty);
  }

  // Each intruding piece of a letter is ringed (a 2 px tip is hard to see at page scale)
  // and its pixels painted.
  const px = Math.max(1, toDisp(1));
  ctx.fillStyle = FOREIGN_INK;
  for (const f of state.data.foreign_ink || []) {
    for (const [x, y] of f.pixels) ctx.fillRect(toDisp(x), toDisp(y), px, px);
  }
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = COLORS.foreign;
  for (const f of state.data.foreign_ink || []) {
    for (const [x1, y1, x2, y2] of f.spots) {
      ctx.strokeRect(toDisp(x1) - 3, toDisp(y1) - 3, toDisp(x2 - x1 + 1) + 6, toDisp(y2 - y1 + 1) + 6);
    }
  }

  if (!clean) {
    for (const op of state.ops) {
      if (op.op !== "initial") continue;
      const [x1, y1] = op.box;
      strokeBox(op.box, COLORS.initial, 2, [3, 3]);
      ctx.fillStyle = COLORS.initial;
      ctx.font = "bold 12px sans-serif";
      ctx.fillText(op.letter || "I", toDisp(x1) + 2, toDisp(y1) + 13);
    }
  }
  for (const op of state.ops) {
    if (op.op !== "break") continue;
    ctx.setLineDash([10, 6]);
    ctx.lineWidth = 2;
    ctx.strokeStyle = COLORS.brk;
    ctx.beginPath();
    ctx.moveTo(0, toDisp(op.y));
    ctx.lineTo(canvas.width, toDisp(op.y));
    ctx.stroke();
    ctx.setLineDash([]);
  }
  if (state.data.page_number) {
    const { box, value } = state.data.page_number;
    strokeBox(box, COLORS.pageno, 2.5, [6, 3]);
    ctx.fillStyle = COLORS.pageno;
    ctx.font = "bold 12px sans-serif";
    ctx.fillText(`page no. ${value}`, toDisp(box[0]), toDisp(box[1]) - 4);
  }
  for (const t of state.titles) {
    strokeBox(t.box, COLORS.title, 2.5);
    ctx.fillStyle = COLORS.title;
    ctx.font = "bold 12px sans-serif";
    ctx.fillText(t.letter, toDisp(t.box[0]) + 2, toDisp(t.box[1]) + 13);
  }

  if (drag && drag.moved && state.tool !== "split") {
    const x = Math.min(drag.startX, drag.curX), y = Math.min(drag.startY, drag.curY);
    const c = state.tool === "title" ? COLORS.title : state.tool === "initial" ? COLORS.initial : COLORS.edited;
    ctx.setLineDash([5, 3]);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = c;
    ctx.strokeRect(x, y, Math.abs(drag.curX - drag.startX), Math.abs(drag.curY - drag.startY));
    ctx.setLineDash([]);
  }
}

// ---- side panel ----
const escapeHtml = (v) => String(v).replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const isAutoReshape = (op) => op.op === "reshape" && op.auto === true;

function opLabel(op) {
  switch (op.op) {
    case "delete": return `delete ${op.line}`;
    case "add": return `add ${op.key}`;
    case "reshape": return `reshape ${op.line}${op.auto ? " (auto)" : ""}`;
    case "split": return `split ${op.line}`;
    case "merge": return `merge ${op.lines.join(" + ")}`;
    case "initial": return `initial ${op.letter || "?"} → ${op.line}`;
    case "grow": return `grow ${op.line} (no longer offered)`;
    case "page_number": return `page number ${op.value}${op.auto ? " (auto)" : ""}`;
    case "break": return `gutter break at y ${op.y}`;
    case "order": return "reading order";
    case "dismiss_ink": return "dismiss ink";
    default: return op.op;
  }
}

function renderPanel() {
  const d = state.data;
  const help = {
    unreviewed: "Fix the boxes: click to select (Shift adds), <b>Delete</b> removes, <b>M</b> merges, drag adds a line. <b>Enter</b> = Mark fixed.",
    fixing: "Fix the boxes: click to select (Shift adds), <b>Delete</b> removes, <b>M</b> merges, drag adds a line. <b>Enter</b> = Mark fixed.",
    fixed: "Clean view: the boxes as they will be saved, numbered in reading order. <b>Enter</b> = Mark verified, <b>R</b> = Resume fixing.",
    verified: "Verified and locked. Ids are minted; hover a line to see its id. <b>R</b> = Resume fixing.",
  };
  $("help").innerHTML = help[d.status];
  // The automatic unclip reshapes (dev/line_review/unclip.py), often 50+ a page, show as
  // one row; its × removes them all. A hand reshape of such a line is a later op, which
  // wins; the auto op stays (and × keeps the hand one).
  const unclipped = state.ops.filter(isAutoReshape);
  const rows = state.ops.length - unclipped.length + (unclipped.length ? 1 : 0);
  let html = `<h2>Edits (${rows})</h2>`;
  if (!state.ops.length) html += "<p>None.</p>";
  state.ops.forEach((op, i) => {
    if (isAutoReshape(op)) {
      if (op !== unclipped[0]) return;
      html += `<div class="op"><span>${i + 1}. ${unclipped.length} boxes extended over cut letters (auto)</span>` +
        `<button class="del" data-auto-reshapes="1" title="Remove all of them">&times;</button></div>`;
      return;
    }
    html += `<div class="op"><span>${i + 1}. ${escapeHtml(opLabel(op))}</span>` +
      `<button class="del" data-op="${i}" title="Remove this edit">&times;</button></div>`;
  });
  html += `<h2>Section titles (${state.titles.length})</h2>`;
  if (!state.titles.length) html += "<p>None.</p>";
  state.titles.forEach((t, i) => {
    html += `<div class="op"><span>${escapeHtml(t.letter)}</span>` +
      `<button class="del" data-title="${i}" title="Remove">&times;</button></div>`;
  });
  if (d.vol_one) {
    const heads = d.section_heads || [];
    html += `<h2>Season headings (${heads.length})</h2>`;
    html += heads.length ? heads.map((id, i) => `<div class="op"><span>§${i + 1} ${escapeHtml(id)}</span></div>`).join("")
      : "<p>None. Title tool (T), Shift-click a line to mark it.</p>";
  }
  $("op-list").innerHTML = html;
}

function renderHeader() {
  const d = state.data;
  document.body.classList.toggle("clean", !editable());
  document.body.classList.toggle("marking", d.status === "verified" && !!d.vol_one);
  const badge = $("status-badge");
  badge.textContent = d.status;
  badge.className = d.status;
  const adv = $("advance");
  adv.style.display = d.status === "verified" ? "none" : "";
  adv.textContent = d.status === "fixed" ? "Mark verified" : "Mark fixed";
  $("resume").style.display = ["fixed", "verified"].includes(d.status) ? "" : "none";
  $("undo").disabled = !editable() || !state.history.length;
  $("count").textContent = `${d.lines.length} lines`;
  const opt = $("page-select").querySelector(`option[value="${state.page}"]`);
  if (opt) opt.textContent = pageLabel(state.page);
  const vals = Object.values(state.statuses);
  const n = (s) => vals.filter((v) => v === s).length;
  $("progress").textContent = `${n("verified")} verified · ${n("fixed")} fixed · ${vals.length} pages`;

  const warn = [];
  if (d.baseline_changed) warn.push("paddle-filled changed since this page's review began, so its edits can't be applied safely. Edits are disabled.");
  if (d.error) warn.push(`Edits failed to apply: ${d.error}`);
  if (d.blank_marker && d.lines.length) warn.push(`This page has a blank marker (data/pages/blank/), but ${d.lines.length} lines remain: delete them, or the marker is wrong.`);
  if (!d.blank_marker && !d.lines.length) warn.push("No lines and no blank marker: is this page really blank?");
  for (const [keep, drop] of d.duplicates || []) {
    warn.push(`Lines ${keep} and ${drop} are the same line boxed twice (one hides the other): delete ${drop}.`);
  }
  if ((d.foreign_ink || []).length) {
    const each = d.foreign_ink.map((f) => `${f.line} (${f.px} px of ${f.other})`).join(", ");
    warn.push(`Boxes showing another line's letters, in red: ${each}. O = next.`);
  }
  if (d.page_number && d.expected_page_number !== null && d.page_number.value !== d.expected_page_number) {
    warn.push(`Printed page number ${d.page_number.value} isn't the expected ${d.expected_page_number} (the book's pagination): check it.`);
  }
  $("banner").textContent = warn.join("  ");
}

const pageLabel = (p) => `${STATUS_GLYPH[state.statuses[p] || "unreviewed"]} page ${p}` +
  (state.flagged[p] ? `  ⚠${state.flagged[p]}` : "");

// Keys of the lines whose crop shows another line's letters (keys, not reading-order
// numbers: an edit can renumber the lines).
const flaggedKeys = () => new Set((state.data?.foreign_ink || []).map((f) => f.line_key));

function flagText(order) {
  return (state.data?.foreign_ink || []).filter((f) => f.line === order)
    .map((f) => `line ${order}: ${f.px} px of line ${f.other}'s letters`).join("; ");
}

function refreshPageLabels() {
  for (const opt of $("page-select").options) opt.textContent = pageLabel(Number(opt.value));
}

// The page list's flag counts, as far as the server has computed them (overlap.warm).
async function refreshFlags() {
  try {
    const { flagged } = await api("GET", "/api/pages");
    state.flagged = Object.fromEntries(Object.entries(flagged).map(([p, n]) => [Number(p), n]));
    if (state.data) state.flagged[state.page] = flaggedKeys().size;
    refreshPageLabels();
  } catch (e) { /* the counts are a convenience */ }
}

// O: select the next flagged line after the one jumped to last (in reading order,
// wrapping) and scroll it into view. By position, not by index into the list, so fixing
// a flag doesn't make the next O skip one: the list has shrunk, but the next line after
// the fixed one is still the next flag.
function nextFlag() {
  const keys = flaggedKeys();
  const flagged = state.data.lines.filter((x) => keys.has(x.key));   // in reading order
  if (!flagged.length) { setHint("No box on this page shows another line's letters."); return; }
  const last = state.flagAt &&
    (state.data.lines.find((x) => x.key === state.flagAt.key)?.order ?? state.flagAt.order);
  const l = flagged.find((x) => x.order > (last || 0)) || flagged[0];
  state.flagAt = { key: l.key, order: l.order };
  if (editable()) { state.selection = new Set([l.key]); }
  state.hoverKey = l.key;
  const top = canvas.getBoundingClientRect().top + window.scrollY + toDisp(l.bbox[1]);
  window.scrollTo(0, Math.max(0, top - window.innerHeight / 3));
  draw();
  setHint(flagText(l.order));   // after draw, which sets the select tool's hint
}

function render() {
  renderHeader();
  renderPanel();
  draw();
}

function applyPayload(d) {
  state.data = d;
  state.ops = clone(d.ops);
  state.titles = clone(d.section_titles);
  state.statuses[state.page] = d.status;
  state.flagged[state.page] = flaggedKeys().size;
  if ($("page-select").options.length) refreshPageLabels();
  const keys = new Set(d.lines.map((l) => l.key));
  state.selection = new Set([...state.selection].filter((k) => keys.has(k)));
  if (state.splitKey && !keys.has(state.splitKey)) state.splitKey = null;
}

// ---- one request at a time ----
// Every page load and save runs through this queue, in order, so a save always builds on
// the result of the one before it and lands on the page it was made on. A job made on
// one page that only gets to run after a load of another is dropped, not applied there.
let queue = Promise.resolve();

function enqueue(job, page) {
  const run = queue.then(() => {
    if (page !== undefined && page !== state.page) {
      flash(`dropped an edit made on page ${page}`, "err");
      return undefined;
    }
    return job();
  });
  queue = run.catch((e) => flash(e.message, "err"));
  return run;
}

// ---- saving edits ----
// ``build`` returns {ops, titles} from the state at save time, after earlier saves landed.
function commit(build) {
  return enqueue(async () => {
    if (!editable()) return;
    const { ops, titles } = build();
    const before = { ops: clone(state.ops), titles: clone(state.titles) };
    try {
      const d = await api("PUT", `/api/pages/${state.page}/ops`,
        { ops, section_titles: titles, revision: state.data.revision });
      state.history.push(before);
      applyPayload(d);
      flash("saved", "ok");
    } catch (e) {
      flash(e.message, "err");
    }
    render();
  }, state.page);
}

// ``op`` is an op, or a function making one at save time (e.g. to pick a fresh key).
const pushOp = (op) => commit(() => ({
  ops: [...state.ops, typeof op === "function" ? op() : op], titles: state.titles,
}));

// Save a reshape. Back-to-back reshapes of the same line collapse into one op, so a
// box adjusted in several drags is still one edit (undo steps back drag by drag).
function commitReshape(key, boundary) {
  commit(() => {
    const last = state.ops[state.ops.length - 1];
    const op = { op: "reshape", line: key, boundary };
    const ops = last && last.op === "reshape" && last.line === key
      ? [...state.ops.slice(0, -1), op] : [...state.ops, op];
    return { ops, titles: state.titles };
  });
}

function undo() {
  enqueue(async () => {
    if (!editable() || !state.history.length) return;
    const prev = state.history.pop();
    try {
      applyPayload(await api("PUT", `/api/pages/${state.page}/ops`,
        { ops: prev.ops, section_titles: prev.titles, revision: state.data.revision }));
      flash("undone", "ok");
    } catch (e) {
      state.history.push(prev);
      flash(e.message, "err");
    }
    render();
  }, state.page);
}

function deleteSelected() {
  if (!state.selection.size) return;
  const keys = [...state.selection];
  state.selection.clear();
  commit(() => ({ ops: [...state.ops, ...keys.map((k) => ({ op: "delete", line: k }))], titles: state.titles }));
}

function mergeSelected() {
  if (state.selection.size < 2) { setHint("Select 2 or more lines (Shift-click) to merge."); return; }
  const order = state.data.lines.map((l) => l.key).filter((k) => state.selection.has(k));
  state.selection.clear();
  pushOp({ op: "merge", lines: order });
}

function deleteAll() {
  if (!state.data.lines.length) return;
  commit(() => ({ ops: [...state.ops, ...state.data.lines.map((l) => ({ op: "delete", line: l.key }))],
    titles: state.titles }));
}

// ---- status ----
// Only one status change at a time: a second Enter (or R) while one is in flight is
// ignored, so a double press can't mark fixed and then verified, or skip a page.
let statusBusy = false;

function changeStatus(decide) {
  if (statusBusy) return;
  statusBusy = true;
  enqueue(async () => {
    const status = decide(state.data.status);  // decided at run time, after earlier saves
    if (!status) return;
    try {
      applyPayload(await api("POST", `/api/pages/${state.page}/status`,
        { status, revision: state.data.revision }));
      state.history = [];
      state.selection.clear();
      state.splitKey = null;
      flash(status, "ok");
    } catch (e) {
      flash(e.message, "err");
      render();
      return;
    }
    render();
    // Load the next page inside this job, so it finishes before any queued keypress runs.
    if (status === "verified") await showStep(1);
  }, state.page).finally(() => { statusBusy = false; }).catch(() => {});
}

const advance = () => changeStatus((s) =>
  s === "unreviewed" || s === "fixing" ? "fixed" : s === "fixed" ? "verified" : null);
const resume = () => changeStatus((s) => (s === "fixed" || s === "verified" ? "fixing" : null));

// ---- tools ----
function setHint(text) { $("tool-hint").textContent = text; }

function setTool(tool) {
  state.tool = tool;
  state.selection.clear();
  state.splitKey = null;
  setHint({
    select: "", split: "Click a line to split.",
    break: "Click at the height where the gutter is interrupted.",
    initial: "Drag a box around the drop-cap.", title: "Drag a box (or click a line) over the title letter. Shift-click a line: Vol I season heading on/off.",
  }[tool]);
  document.querySelectorAll(".tool").forEach((b) => b.classList.toggle("active", b.dataset.tool === tool));
  draw();
}

function openLetterModal(tool, box, lineKey) {
  pendingLetter = { tool, box, lineKey };
  $("letter-title").textContent = { title: "Section-title letter", initial: "Initial letter",
    page: "Printed page number" }[tool];
  $("letter-hint").textContent = {
    title: "Type the section letter (required), then Enter.",
    initial: "Type the letter (optional), then Enter. It joins the upper line on its right.",
    page: "The number printed on the page. Pre-filled with the book's number for this page; Enter to confirm.",
  }[tool];
  $("letter-hint").classList.remove("error");
  $("letter-input").value = tool === "page" ? state.data.expected_page_number || "" : "";
  $("letter-backdrop").classList.add("show");
  setTimeout(() => $("letter-input").focus(), 0);
}

function closeLetterModal() {
  pendingLetter = null;
  $("letter-backdrop").classList.remove("show");
}

function confirmLetter() {
  if (!pendingLetter) return;
  const letter = $("letter-input").value.trim();
  const { tool, box, lineKey } = pendingLetter;
  if (tool === "page") {
    if (!letter) { $("letter-input").focus(); return; }
    closeLetterModal();
    pushOp({ op: "page_number", line: lineKey, value: letter });
    return;
  }
  if (tool === "title") {
    if (!TITLE_LETTER.test(letter)) {
      $("letter-hint").textContent = letter
        ? `"${letter}" isn't a section letter: type 1 to 4 Armenian letters (e.g. Ա or ԺԲ), with no spaces, digits or punctuation.`
        : "A section title needs its letter: type 1 to 4 Armenian letters.";
      $("letter-hint").classList.add("error");
      $("letter-input").focus();
      return;
    }
    closeLetterModal();
    commit(() => ({ ops: state.ops,
      titles: [...state.titles, { id: nextTitleId(), letter, box, source_line: lineKey || null }] }));
    return;
  }
  closeLetterModal();
  const target = computeTargetLine(box);
  if (!target) { setHint("No line to the right of that box to attach the initial to."); return; }
  pushOp({ op: "initial", box, line: target.key, letter });
}

// ---- Vol I season headings ----
// Title tool + Shift-click toggles a line as a season heading. Not an op: it's saved on
// its own endpoint, on verified pages, and leaves the page verified.
function toggleHead(line) {
  enqueue(async () => {
    const d = state.data;
    if (!d.vol_one) { setHint("Season headings are marked in Vol I only (pp.453-551)."); return; }
    if (d.status !== "verified" || !line.id) {
      setHint("Season headings are marked on verified pages: verify this page first."); return;
    }
    const heads = d.section_heads || [];
    const on = !heads.includes(line.id);
    try {
      applyPayload(await api("PUT", `/api/pages/${state.page}/section_heads`, {
        section_heads: on ? [...heads, line.id] : heads.filter((h) => h !== line.id),
        revision: d.revision }));
      flash(`${line.id}: season heading ${on ? "marked" : "unmarked"}`, "ok");
    } catch (e) {
      flash(e.message, "err");
    }
    render();
  }, state.page);
}

// ---- canvas interaction ----
function canvasPos(ev) {
  const r = canvas.getBoundingClientRect();
  return { x: ev.clientX - r.left, y: ev.clientY - r.top };
}

const marksHead = (ev) => state.tool === "title" && ev.shiftKey;

canvas.addEventListener("mousedown", (ev) => {
  if (!editable() && !marksHead(ev)) return;
  const { x, y } = canvasPos(ev);
  drag = { startX: x, startY: y, curX: x, curY: y, moved: false };
  const h = state.tool === "select" && !ev.shiftKey ? hitHandle(x, y) : null;
  if (h) {
    const l = lineByKey(h.key);
    const { ring, idx } = outlineHandles(l.boundary);
    edit = { ...h, start: [toFull(x), toFull(y)], ring: clone(ring), idx, preview: clone(ring) };
  }
});

canvas.addEventListener("mousemove", (ev) => {
  if (!state.data) return;
  const { x, y } = canvasPos(ev);
  if (drag) {
    drag.curX = x; drag.curY = y;
    if (Math.abs(x - drag.startX) > DRAG_THRESHOLD || Math.abs(y - drag.startY) > DRAG_THRESHOLD) drag.moved = true;
    if (drag.moved && edit) {
      edit.preview = draggedBoundary(edit, toFull(x) - edit.start[0], toFull(y) - edit.start[1]);
      draw();
      return;
    }
    if (drag.moved) { draw(); return; }
  }
  if (editable() && state.tool === "select") {
    const h = hitHandle(x, y);
    canvas.style.cursor = !h ? "crosshair" : h.kind === "move" ? "move" : "grab";
  }
  const l = hitLine(x, y);
  const key = l ? l.key : null;
  if (key !== state.hoverKey) {
    state.hoverKey = key;
    const flag = l ? flagText(l.order) : "";
    if (!editable() && l) setHint((l.id ? `${l.id}  (${l.key})` : l.key) + (flag ? `  ${flag}` : ""));
    else if (flag) setHint(flag);
    draw();
  }
});

canvas.addEventListener("mouseup", (ev) => {
  const d = drag;
  const e = edit;
  drag = null;
  edit = null;
  if (d && !d.moved && marksHead(ev)) {
    const { x, y } = canvasPos(ev);
    const line = hitLine(x, y);
    if (line) toggleHead(line);
    return;
  }
  if (!editable() || !d) return;
  const { x, y } = canvasPos(ev);
  const line = hitLine(x, y);

  if (e && d.moved) { commitReshape(e.key, e.preview); return; }

  if (state.tool === "select") {
    if (d.moved) {
      const box = dragToBox(d);
      if (box) pushOp(() => ({ op: "add", key: nextKey("add"), boundary: boxPolygon(box) }));
      else draw();
      return;
    }
    if (!line) { state.selection.clear(); draw(); return; }
    if (!ev.shiftKey) state.selection = new Set([line.key]);
    else if (state.selection.has(line.key)) state.selection.delete(line.key);
    else state.selection.add(line.key);
    draw();
    return;
  }
  if (state.tool === "split") {
    if (!state.splitKey) {
      if (line) { state.splitKey = line.key; setHint("Click the cut: vertical, or Shift-click for horizontal."); draw(); }
      return;
    }
    const target = lineByKey(state.splitKey);
    const [x1, y1, x2, y2] = target.bbox;
    const fx = toFull(x), fy = toFull(y);
    state.splitKey = null;
    setHint("Click a line to split.");
    const cut = ev.shiftKey
      ? [[x1 - CUT_OVERHANG, Math.round(fy)], [x2 + CUT_OVERHANG, Math.round(fy)]]
      : [[Math.round(fx), y1 - CUT_OVERHANG], [Math.round(fx), y2 + CUT_OVERHANG]];
    pushOp({ op: "split", line: target.key, cut });
    return;
  }
  if (state.tool === "break") {
    if (!d.moved) pushOp({ op: "break", y: Math.round(toFull(y)) });
    return;
  }
  if (state.tool === "initial" || state.tool === "title") {
    const box = d.moved ? dragToBox(d) : (line ? line.bbox.map(Math.round) : null);
    if (box) openLetterModal(state.tool, box, line ? line.key : null);
    else draw();
  }
});

canvas.addEventListener("mouseleave", () => {
  drag = null;
  if (edit) { edit = null; draw(); }
  if (state.hoverKey) { state.hoverKey = null; draw(); }
});

// ---- controls ----
$("op-list").addEventListener("click", (ev) => {
  const btn = ev.target.closest("button.del");
  if (!btn || !editable()) return;
  // Match by content, not index: an earlier save may still be landing and shift the list.
  const same = (a) => (b) => JSON.stringify(a) === JSON.stringify(b);
  if (btn.dataset.autoReshapes !== undefined) {
    commit(() => ({ ops: state.ops.filter((op) => !isAutoReshape(op)), titles: state.titles }));
  } else if (btn.dataset.op !== undefined) {
    const target = state.ops[Number(btn.dataset.op)];
    commit(() => {
      const i = state.ops.findIndex(same(target));
      return { ops: i < 0 ? state.ops : state.ops.filter((_, j) => j !== i), titles: state.titles };
    });
  } else {
    const target = state.titles[Number(btn.dataset.title)];
    commit(() => {
      const i = state.titles.findIndex(same(target));
      return { ops: state.ops, titles: i < 0 ? state.titles : state.titles.filter((_, j) => j !== i) };
    });
  }
});
document.querySelectorAll(".tool").forEach((b) => b.addEventListener("click", () => setTool(b.dataset.tool)));
$("delete-all").addEventListener("click", deleteAll);
$("advance").addEventListener("click", advance);
$("resume").addEventListener("click", resume);
$("undo").addEventListener("click", undo);
$("prev").addEventListener("click", () => step(-1));
$("next").addEventListener("click", () => step(1));
$("page-select").addEventListener("change", (ev) => loadPage(Number(ev.target.value)));
$("letter-ok").addEventListener("click", confirmLetter);
$("letter-cancel").addEventListener("click", closeLetterModal);
$("letter-input").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") { ev.preventDefault(); confirmLetter(); }
  else if (ev.key === "Escape") { ev.preventDefault(); closeLetterModal(); }
  ev.stopPropagation();
});

document.addEventListener("keydown", (ev) => {
  if (pendingLetter || !state.data) return;
  if (ev.target.tagName === "SELECT") return;
  if ((ev.metaKey || ev.ctrlKey) && (ev.key === "z" || ev.key === "Z")) { ev.preventDefault(); undo(); return; }
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  if (ev.key === "ArrowLeft") { step(-1); return; }
  if (ev.key === "ArrowRight") { step(1); return; }
  if (ev.key === "Enter") { ev.preventDefault(); advance(); return; }
  if (ev.key === "o" || ev.key === "O") { nextFlag(); return; }
  if (!editable()) {
    if (ev.key === "r" || ev.key === "R") resume();
    // Title (T) works on a verified page for Shift-click season headings; V leaves it.
    else if (ev.key === "t" || ev.key === "T") setTool("title");
    else if (ev.key === "v" || ev.key === "V") setTool("select");
    return;
  }
  if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); deleteSelected(); return; }
  if (ev.key === "Escape") { state.selection.clear(); state.splitKey = null; setHint(""); draw(); return; }
  const k = ev.key.toLowerCase();
  if (k === "m") { mergeSelected(); return; }
  if (k === "p") {
    const l = soleSelected();
    if (!l) { setHint("Select the page-number box first (drag one if it's missing), then press P."); return; }
    if (state.data.page_number) { setHint("This page already has a page number; remove that edit first."); return; }
    openLetterModal("page", l.bbox, l.key);
    return;
  }
  const tool = { v: "select", s: "split", i: "initial", t: "title", b: "break" }[k];
  if (tool) setTool(tool);
});

// ---- pages ----
function fitCanvas() {
  const w = Math.min(900, state.data.width);
  canvas.width = w;
  canvas.height = Math.round(state.data.height * (w / state.data.width));
  state.scale = state.data.width / w;
}

// Load a page, after any saves already queued for the current one.
const loadPage = (page) => enqueue(() => showPage(page));

async function showPage(page) {
  state.page = page;
  $("page-select").value = String(page);
  state.history = [];
  state.selection.clear();
  state.splitKey = null;
  state.hoverKey = null;
  state.flagAt = null;
  applyPayload(await api("GET", `/api/pages/${page}`));
  refreshFlags();
  await new Promise((resolve) => {
    pageImg.onload = resolve;
    pageImg.onerror = resolve;
    pageImg.src = `/api/pages/${page}/image.png`;
  });
  fitCanvas();
  setHint("");
  render();
}

// Move ``delta`` pages from the page current when the step runs (two quick presses
// move two pages, not one twice).
const step = (delta) => enqueue(() => showStep(delta));

function showStep(delta) {
  const j = state.pages.indexOf(state.page) + delta;
  if (j >= 0 && j < state.pages.length) return showPage(state.pages[j]);
  return undefined;
}

async function init() {
  const { statuses, flagged } = await api("GET", "/api/pages");
  state.flagged = Object.fromEntries(Object.entries(flagged || {}).map(([p, n]) => [Number(p), n]));
  state.statuses = Object.fromEntries(Object.entries(statuses).map(([p, s]) => [Number(p), s]));
  state.pages = Object.keys(state.statuses).map(Number).sort((a, b) => a - b);
  $("page-select").innerHTML = state.pages.map((p) => `<option value="${p}">${pageLabel(p)}</option>`).join("");
  const first = state.pages.find((p) => state.statuses[p] !== "verified") ?? state.pages[0];
  if (first !== undefined) loadPage(first);
  else $("count").textContent = "No paddle-filled pages found.";
}

init();
