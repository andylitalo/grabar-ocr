// The Տօնացոյց reader (docs/phase_13_reading_edition.md, "The reader module"; step 4).
//
// One ES module, no dependencies, no build step. It defines two elements:
//
//   <grabar-reader unit="p456/87affe0d65bb8eb6" view="normalized">  a unit's text, as
//       normalized (paragraphs, words joined, changes marked) or as printed (line by
//       line), with the page numbers in the margin; a click on a word opens the scan.
//   <grabar-scan line="p458.003">  a page of the scan with lines boxed, zoom and pan.
//
// It reads an edition's static files (edition/src/edition/bundle.py, version 2) from the
// roots that editions.json, beside this module, names. Shadow DOM keeps the host's styles
// out; colours and fonts are CSS custom properties (--grabar-*), and parts are exported.
// The attributes, events, properties and parts are listed in edition/README.md, "The
// reader".
//
// The public interface is the elements: their attributes, events, CSS custom properties
// and parts (edition/README.md, "The reader"). The functions exported below are internal
// (@internal): pure helpers (no DOM) the elements use and reader_web/tests/ runs under
// Node, liable to change without notice. The elements are defined only where
// customElements exists, so Node can import this file.

const MODULE = import.meta.url;
export const FORMAT = "grabar-edition reader";
export const VERSION = 2; // the reader files' format; any other is refused
export const EDITIONS_FORMAT = "grabar-reader editions";
export const EDITIONS_VERSION = 1;
const STORE = "grabar-reader:"; // localStorage keys: view, grey, focus
const FONT = "Grabar Reader Armenian";
const FONT_FILE = "fonts/NotoSansArmenian-v2.008.woff2";

/**
 * @typedef {[number, number, number, number]} Box  x0, y0, x1, y1 in render pixels
 * @typedef {{x: number, y: number, w: number, h: number}} View  an SVG viewBox
 * @typedef {[number, number, string, number, number, number, (string|null)?, (string|null)?, string?]} Segment
 *   r_start, r_end, op, line index, l_start, l_end, then rule, decision and status when any
 * @typedef {[string, number, string, 'body'|'title', 'l'|'r'|'w'|'s']} UnitLine
 *   line id, page, text as printed, kind, side of the page
 * @typedef {{format: string, version: number, kind: 'unit', edition: string, source: string,
 *   release: string, unit: {id: string, parent: string|null, key: string|null, title: string|null},
 *   lines: UnitLine[], text: string, sha256: string, segments: Segment[], pages: number[],
 *   decisions: Record<string, {action: string|null, quoted: string, replacement: string|null,
 *   note: string|null, decided_by: string|null, decided_at: string|null}>}} Unit
 * @typedef {{format: string, version: number, kind: 'page', edition: string, source: string,
 *   page: number, printed: string|null, width: number, height: number,
 *   images: [number, number, string][], lines: Record<string, {bbox: Box,
 *   boundary: [number, number][], unit: string|null}>}} Page
 * @typedef {{id: string, parent: string|null, kind: string, key: string|null, title: string|null,
 *   file?: string|null, pages?: [number, number]|null, lines?: number}} UnitEntry
 * @typedef {{format: string, version: number, kind: 'index', edition: Record<string, any>,
 *   source: Record<string, any>, release: {id: string, kind: string, at: string,
 *   book: {lines?: number, point?: number|null, bound?: number|null}|null},
 *   pages: [number, string|null, string|null][], units: UnitEntry[],
 *   rules: Record<string, {kind: string, action: string|null, note: string|null}>,
 *   retired: Record<string, string[]>, translations: any[]}} Index
 * @typedef {{format: string, version: number, current: string|null, data: string,
 *   images: string, embed_report?: string|null, editions: {id: string, release: string}[]}} Editions
 * @typedef {{id: string, root: URL, images: URL, index: Index}} Edition
 * @typedef {{index: number, id: string, page: number, l: [number, number]}} SpanLine
 */

// --- the files --------------------------------------------------------------------------

export class ReaderError extends Error {}

/**
 * An edition file of `kind` (index, unit or page) in this reader's format, or an error.
 * @param {any} doc
 * @param {'index'|'unit'|'page'} kind
 * @returns {any}
 * @internal
 */
export function checkFile(doc, kind) {
  if (!doc || doc.format !== FORMAT || doc.kind !== kind) {
    throw new ReaderError(`not a reader ${kind} file`);
  }
  if (doc.version !== VERSION) {
    throw new ReaderError(`reader files version ${doc.version}: this reader reads only version ${VERSION}`);
  }
  return doc;
}

/**
 * @param {any} doc
 * @returns {Editions}
 * @internal
 */
export function checkEditions(doc) {
  if (!doc || doc.format !== EDITIONS_FORMAT || doc.version !== EDITIONS_VERSION) {
    throw new ReaderError(`not an editions file of version ${EDITIONS_VERSION}`);
  }
  return doc;
}

/**
 * The edition's folder and the image root, resolved against editions.json's own URL.
 * @param {Editions} editions
 * @param {string|URL} editionsURL
 * @param {string} id
 * @returns {{root: URL, images: URL}}
 * @internal
 */
export function editionURLs(editions, editionsURL, id) {
  if (!editions.editions.some((e) => e.id === id)) throw new ReaderError(`no edition ${id}`);
  const data = new URL(editions.data, editionsURL);
  return { root: new URL(`${encodeURIComponent(id)}/`, data), images: new URL(editions.images, editionsURL) };
}

/**
 * A unit id as the file name bundle.py writes: p456/87affe0d65bb8eb6 -> p456-87affe0d65bb8eb6
 * @param {string} unitId
 * @returns {string}
 * @internal
 */
export function fileName(unitId) {
  return unitId.replaceAll("/", "-");
}

const LINE_ID = /^(?:([^:\s]+):)?p(\d+)\.(\d+)$/;

/**
 * {source, page, n} of a line id (J1915:p458.003, or bare p458.003: the default source's)
 * @param {string|null} id
 * @returns {{source: string|null, page: number, n: number}|null}
 * @internal
 */
export function parseLine(id) {
  const m = LINE_ID.exec(id || "");
  return m ? { source: m[1] || null, page: Number(m[2]), n: Number(m[3]) } : null;
}

/**
 * @param {string} id
 * @returns {string}
 * @internal
 */
export function bareLine(id) {
  return id.includes(":") ? id.slice(id.indexOf(":") + 1) : id;
}

/**
 * A line id followed through the layout's retired ids to the lines that replace it
 * (all of them, for a split); [] for a line deleted with no successor.
 * @param {Index} index
 * @param {string} id
 * @returns {string[]}
 * @internal
 */
export function successors(index, id) {
  const retired = index.retired || {};
  const out = [];
  const seen = new Set();
  const walk = (x) => {
    if (seen.has(x)) return;
    seen.add(x);
    if (x in retired) retired[x].forEach(walk);
    else out.push(x);
  };
  walk(bareLine(id));
  return out;
}

/**
 * A section of the index by its id or its natural key.
 * @param {Index} index
 * @param {string} ref
 * @returns {UnitEntry|null}
 * @internal
 */
export function findUnit(index, ref) {
  return index.units.find((u) => u.kind !== "volume" && (u.id === ref || (u.key && u.key === ref))) || null;
}

/**
 * [page, printed, volume] of a page, and its place in the source.
 * @param {Index} index
 * @param {number} page
 * @returns {{page: number, printed: string|null, volume: string|null, at: number}|null}
 * @internal
 */
export function pageInfo(index, page) {
  const i = index.pages.findIndex((p) => p[0] === page);
  return i < 0 ? null : { page, printed: index.pages[i][1], volume: index.pages[i][2], at: i };
}

/**
 * A page pill: the printed number, else the project's in brackets.
 * @param {number} page
 * @param {string|null|undefined} printed
 * @returns {string}
 * @internal
 */
export function pageLabel(page, printed) {
  return printed ? String(printed) : `[${page}]`;
}

/**
 * @param {number} page
 * @param {string|null|undefined} printed
 * @returns {string}
 * @internal
 */
export function pageTitle(page, printed) {
  return printed ? `page ${printed} (PDF page ${page})` : `PDF page ${page} (no number printed)`;
}

// --- the text ---------------------------------------------------------------------------

// a segment: [r_start, r_end, op, line index, l_start, l_end, rule?, decision?, status?]
export const R0 = 0, R1 = 1, OP = 2, LINE = 3, L0 = 4, L1 = 5, RULE = 6, DECISION = 7;

/**
 * The segment each reading character comes from (the "one entry per character").
 * @param {Unit} unit
 * @returns {Int32Array}
 * @internal
 */
export function charSegments(unit) {
  const at = new Int32Array(unit.text.length).fill(-1);
  unit.segments.forEach((s, i) => {
    for (let r = s[R0]; r < s[R1]; r++) at[r] = i;
  });
  return at;
}

const SPACE = /\s/;

/**
 * The run of characters between spaces or newlines around `at`.
 * @param {string} text
 * @param {number} at
 * @returns {[number, number]}
 * @internal
 */
export function wordSpan(text, at) {
  let a = at, b = at;
  while (a > 0 && !SPACE.test(text[a - 1])) a--;
  while (b < text.length && !SPACE.test(text[b])) b++;
  return [a, b];
}

/**
 * [start, end] of each paragraph (the reading's newlines part them).
 * @param {string} text
 * @returns {[number, number][]}
 * @internal
 */
export function paragraphs(text) {
  const out = [];
  let a = 0;
  for (let i = 0; i <= text.length; i++) {
    if (i === text.length || text[i] === "\n") {
      out.push([a, i]);
      a = i + 1;
    }
  }
  return out;
}

/**
 * [start, end] of each word in text[a:b].
 * @param {string} text
 * @param {number} a
 * @param {number} b
 * @returns {[number, number][]}
 * @internal
 */
export function words(text, a, b) {
  const out = [];
  let i = a;
  while (i < b) {
    while (i < b && SPACE.test(text[i])) i++;
    if (i >= b) break;
    const s = i;
    while (i < b && !SPACE.test(text[i])) i++;
    out.push([s, i]);
  }
  return out;
}

/**
 * The indices of the segments a span [a, b) of the reading touches, including the
 * empty ones (a join, a delete) inside it or at its edges: a word's whole story.
 * @param {Unit} unit
 * @param {Int32Array} at  charSegments(unit)
 * @param {number} a
 * @param {number} b
 * @returns {number[]}
 * @internal
 */
export function segmentRange(unit, at, a, b) {
  if (b <= a) return [];
  let lo = at[a], hi = at[b - 1];
  const segs = unit.segments;
  while (lo > 0 && segs[lo - 1][R1] === segs[lo - 1][R0] && segs[lo - 1][R0] >= a) lo--;
  while (hi + 1 < segs.length && segs[hi + 1][R1] === segs[hi + 1][R0] && segs[hi + 1][R0] <= b) hi++;
  const out = [];
  for (let i = lo; i <= hi; i++) if (segs[i][OP] !== "break") out.push(i);
  return out;
}

/**
 * The lines a span of the reading comes from, in order, each with the part of its
 * text: a joined word gives both of its lines; an added character, the line of the
 * word it extends (the insert's anchor).
 * @param {Unit} unit
 * @param {Int32Array} at  charSegments(unit)
 * @param {number} a
 * @param {number} b
 * @returns {SpanLine[]}
 * @internal
 */
export function spanLines(unit, at, a, b) {
  const out = new Map();
  for (const i of segmentRange(unit, at, a, b)) {
    const s = unit.segments[i];
    const [id, page] = unit.lines[s[LINE]];
    // a copy gives only the characters of the span; any other op, its whole line span
    const l = s[OP] === "copy"
      ? [s[L0] + Math.max(0, a - s[R0]), s[L0] + Math.min(s[R1], b) - s[R0]] : [s[L0], s[L1]];
    const prev = out.get(s[LINE]);
    if (prev) {
      prev.l[0] = Math.min(prev.l[0], l[0]);
      prev.l[1] = Math.max(prev.l[1], l[1]);
    } else {
      out.set(s[LINE], { index: s[LINE], id, page, l });
    }
  }
  return [...out.values()];
}

/**
 * The span of the reading a line gives ([start, end]), or null.
 * @param {Unit} unit
 * @param {number} lineIndex
 * @returns {[number, number]|null}
 * @internal
 */
export function lineSpan(unit, lineIndex) {
  let a = Infinity, b = -Infinity;
  for (const x of unit.segments) {
    if (x[LINE] !== lineIndex || x[R1] <= x[R0] || x[OP] === "break") continue;
    a = Math.min(a, x[R0]);
    b = Math.max(b, x[R1]);
  }
  return b > a ? [a, b] : null;
}

/**
 * How a reading character is marked: added lighter, corrected underlined.
 * @param {string} op
 * @returns {''|'add'|'cor'}
 * @internal
 */
export function charClass(op) {
  return op === "insert" ? "add" : op === "correct" ? "cor" : "";
}

/**
 * What a segment changed, in words, or null for a plain copy or break.
 * @param {Unit} unit
 * @param {Index['rules']} rules
 * @param {number} i
 * @returns {string|null}
 * @internal
 */
export function segmentNote(unit, rules, i) {
  const s = unit.segments[i];
  const [id, , text] = unit.lines[s[LINE]];
  const printed = text.slice(s[L0], s[L1]);
  const rule = s[RULE] ? rules?.[s[RULE]] : null;
  const dec = s[DECISION] ? unit.decisions?.[s[DECISION]] : null;
  const why = dec?.note || rule?.note;
  const tail = why ? ` (${why})` : "";
  switch (s[OP]) {
    case "join": {
      const next = unit.lines[s[LINE] + 1];
      return `joined across the line end: ${id}${next ? ` + ${next[0]}` : ""}`;
    }
    case "insert":
      return `added: expanded from ${printed}, ${id}${tail}`;
    case "delete":
      return `dropped ${printed}, ${id}${tail}`;
    case "correct":
      return `corrected from ${printed}, ${id}${tail}`;
    case "copy":
      return rule && rule.kind === "join" && rule.action === "compound"
        ? `a compound: the hyphen kept, ${id}` : null;
    default:
      return null;
  }
}

/**
 * Every change inside a word, as lines of a hover.
 * @param {Unit} unit
 * @param {Index['rules']} rules
 * @param {Int32Array} at
 * @param {number} a
 * @param {number} b
 * @returns {string[]}
 * @internal
 */
export function wordNotes(unit, rules, at, a, b) {
  const out = [];
  for (const i of segmentRange(unit, at, a, b)) {
    const n = segmentNote(unit, rules, i);
    if (n && !out.includes(n)) out.push(n);
  }
  return out;
}

/**
 * Where each page starts in the reading: [{page, r}] (r, the first character from a
 * line on that page).
 * @param {Unit} unit
 * @returns {{page: number, r: number}[]}
 * @internal
 */
export function pagePills(unit) {
  const out = [];
  let last = null;
  for (const s of unit.segments) {
    if (s[R1] <= s[R0] || s[OP] === "break") continue;
    const page = unit.lines[s[LINE]][1];
    if (page !== last) {
      out.push({ page, r: s[R0] });
      last = page;
    }
  }
  return out;
}

/**
 * A paragraph read only from heading lines (the layout's section_heads).
 * @param {Unit} unit
 * @param {Int32Array} at
 * @param {number} a
 * @param {number} b
 * @returns {boolean}
 * @internal
 */
export function isHeading(unit, at, a, b) {
  let any = false;
  for (const i of segmentRange(unit, at, a, b)) {
    const s = unit.segments[i];
    if (s[R1] <= s[R0]) continue;
    if (unit.lines[s[LINE]][3] !== "title") return false;
    any = true;
  }
  return any;
}

/**
 * The release's estimate of wrong lines, in a sentence (corpus/book.grabar.draft.md).
 * @param {Index['release']} release
 * @returns {string}
 * @internal
 */
export function estimateText(release) {
  const b = release.book || {};
  const kind = release.kind === "draft" ? `Machine draft ${release.id}, not yet reviewed`
    : `Release ${release.id}`;
  if (b.point == null || !b.lines) return `${kind}.`;
  const n = (x) => Math.round(x).toLocaleString("en-US");
  const pct = ((100 * b.point) / b.lines).toFixed(1);
  let s = `${kind}: about ${n(b.point)} of ${n(b.lines)} lines may be wrong (${pct}%, a point estimate)`;
  if (b.bound != null) s += `; at most ${n(b.bound)} (95% upper bound)`;
  return `${s}.`;
}

/**
 * The text a choice in the reader stands for: a word of the reading, a word of a line as
 * printed, or (a cited line) the whole lines.
 * @param {Unit} unit
 * @param {{r?: [number, number], line?: number, l?: [number, number], lines: {index: number}[]}} sel
 * @returns {string}
 * @internal
 */
export function selectionText(unit, sel) {
  if (sel.r) return unit.text.slice(...sel.r);
  if (sel.line != null && sel.l) return unit.lines[sel.line][2].slice(...sel.l);
  return sel.lines.map((x) => unit.lines[x.index][2]).join("\n");
}

// --- the scan ---------------------------------------------------------------------------

/**
 * @param {Box[]} boxes
 * @returns {Box}
 * @internal
 */
export function union(boxes) {
  const [x0, y0, x1, y1] = boxes.reduce(
    (u, b) => [Math.min(u[0], b[0]), Math.min(u[1], b[1]), Math.max(u[2], b[2]), Math.max(u[3], b[3])],
    [Infinity, Infinity, -Infinity, -Infinity]);
  return [x0, y0, x1, y1];
}

/**
 * How much two boxes share across, as a fraction of the narrower.
 * @param {Box} a
 * @param {Box} b
 * @returns {number}
 */
function overlapX(a, b) {
  const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]);
  return w / Math.max(1, Math.min(a[2] - a[0], b[2] - b[0]));
}

/**
 * The boxes of up to n lines before and after each of `ids` on a page, in its column
 * (lines in reading order, sharing at least half their width with the target).
 * @param {Page} page
 * @param {string[]} ids
 * @param {number} n
 * @returns {Box[]}
 * @internal
 */
export function contextBoxes(page, ids, n) {
  const order = Object.keys(page.lines);
  const out = [];
  for (const id of ids) {
    const i = order.indexOf(id);
    if (i < 0) continue;
    const box = page.lines[id].bbox;
    for (let j = Math.max(0, i - n); j <= Math.min(order.length - 1, i + n); j++) {
      const b = page.lines[order[j]].bbox;
      if (overlapX(box, b) >= 0.5) out.push(b);
    }
  }
  return out;
}

/**
 * The target lines ({id, page}) cut into views: lines share one when they are on the
 * same page, in the same column and within a few line heights; otherwise each gets its
 * own, stacked (a word joined across a column or a page).
 * @param {{id: string, page: number}[]} targets
 * @param {Map<number, Page>} pages
 * @returns {{page: number, ids: string[], boxes: Box[]}[]}
 * @internal
 */
export function groupViews(targets, pages) {
  const groups = [];
  for (const t of targets) {
    const box = pages.get(t.page)?.lines[t.id]?.bbox;
    if (!box) continue;
    const g = groups.find((x) => {
      if (x.page !== t.page) return false;
      const u = union(x.boxes);
      const lh = Math.max(1, box[3] - box[1]);
      return overlapX(u, box) >= 0.5 && Math.max(u[1] - box[3], box[1] - u[3]) < 4 * lh;
    });
    if (g) {
      g.ids.push(t.id);
      g.boxes.push(box);
    } else {
      groups.push({ page: t.page, ids: [t.id], boxes: [box] });
    }
  }
  return groups;
}

/**
 * A viewBox {x, y, w, h} of the given aspect (w / h) holding every box, padded.
 * @param {Box[]} boxes
 * @param {number} aspect
 * @param {number} [pad]
 * @returns {View}
 * @internal
 */
export function openingView(boxes, aspect, pad = 24) {
  const [x0, y0, x1, y1] = union(boxes);
  let w = x1 - x0 + 2 * pad, h = y1 - y0 + 2 * pad;
  if (w / h < aspect) w = h * aspect;
  else h = w / aspect;
  return { x: (x0 + x1) / 2 - w / 2, y: (y0 + y1) / 2 - h / 2, w, h };
}

/**
 * A whole page's width, from its top.
 * @param {Page} page
 * @param {number} aspect
 * @returns {View}
 * @internal
 */
export function pageView(page, aspect) {
  const w = page.width, h = w / aspect;
  return { x: 0, y: 0, w, h };
}

/**
 * v zoomed by f (more than 1: closer), the point at (fx, fy) of the view staying put.
 * @param {View} v
 * @param {number} f
 * @param {number} [fx]
 * @param {number} [fy]
 * @returns {View}
 * @internal
 */
export function zoomAbout(v, f, fx = 0.5, fy = 0.5) {
  const w = v.w / f, h = v.h / f;
  return { x: v.x + (v.w - w) * fx, y: v.y + (v.h - h) * fy, w, h };
}

/**
 * v at a new aspect, its centre and width kept.
 * @param {View} v
 * @param {number} aspect
 * @returns {View}
 * @internal
 */
export function reshape(v, aspect) {
  const h = v.w / aspect;
  return { x: v.x, y: v.y + (v.h - h) / 2, w: v.w, h };
}

/**
 * The smallest image sharp enough for a view viewW render px wide drawn devicePx
 * device pixels wide (images smallest first, as [width, height, path]).
 * @param {Page['images']} images
 * @param {number} renderW
 * @param {number} devicePx
 * @param {number} viewW
 * @returns {[number, number, string]}
 * @internal
 */
export function pickImage(images, renderW, devicePx, viewW) {
  const need = (devicePx / viewW) * renderW;
  return images.find((im) => im[0] >= need) || images[images.length - 1];
}

// --- embedding ------------------------------------------------------------------------

/**
 * The origin of the page that frames this one: null when it isn't framed, or when the
 * browser doesn't say (location.ancestorOrigins, else the referrer).
 * @param {any} [win]
 * @returns {string|null}
 * @internal
 */
export function embeddingOrigin(win = globalThis) {
  if (!win.top || win.top === win.self) return null;
  const ao = win.location?.ancestorOrigins;
  if (ao && ao.length) return ao[0];
  try {
    return new URL(win.document.referrer).origin;
  } catch {
    return null;
  }
}

/**
 * Framed by another site's page (an unknown framer counts as another): there "Correct
 * this" opens the reader's own page in a top-level tab, not a form inside the frame.
 * @param {any} [win]
 * @returns {boolean}
 * @internal
 */
export function framedByOther(win = globalThis) {
  return !!win.top && win.top !== win.self && embeddingOrigin(win) !== win.location?.origin;
}

/**
 * The reader's own page for a correction, opened in its own tab: step 6's form opens
 * from ?correct= (the line ids) on the reader's site, never inside another site's frame.
 * @param {{edition: string, unit: string, view: string, lines: {id: string}[], r: [number, number]|null}} d
 * @param {string|URL} [base]
 * @returns {URL}
 * @internal
 */
export function correctionURL(d, base = MODULE) {
  const u = new URL("index.html", base);
  u.searchParams.set("edition", d.edition);
  u.searchParams.set("view", d.view);
  u.searchParams.set("correct", d.lines.map((x) => x.id).join(" "));
  if (d.r) u.searchParams.set("r", d.r.join("-"));
  u.hash = d.lines[0]?.id || d.unit;
  return u;
}

/**
 * The embed report hook: the iframe page tells editions.json's embed_report, once per
 * load, which site frames it. embed_report is null by default, and then nothing is sent.
 * @param {string|URL} [editionsURL]
 * @param {any} [win]
 * @returns {Promise<boolean>} whether a report was sent
 * @internal
 */
export async function reportEmbed(editionsURL = new URL("editions.json", MODULE), win = globalThis) {
  const eds = checkEditions(await getJSON(editionsURL));
  const origin = embeddingOrigin(win);
  if (!eds.embed_report || !origin || !win.navigator?.sendBeacon) return false;
  const body = JSON.stringify({ origin, page: win.location.pathname, edition: eds.current });
  return win.navigator.sendBeacon(new URL(eds.embed_report, editionsURL).href, body);
}

// --- loading ----------------------------------------------------------------------------

const cache = new Map();

/**
 * @param {string|URL} url
 * @returns {Promise<any>}
 * @internal
 */
export function getJSON(url) {
  const key = String(url);
  if (!cache.has(key)) {
    cache.set(key, fetch(key, { mode: "cors", credentials: "omit" }).then((r) => {
      if (!r.ok) throw new ReaderError(`${r.status} from ${key}`);
      return r.json();
    }).catch((e) => {
      cache.delete(key);
      throw e;
    }));
  }
  return cache.get(key);
}

/**
 * {id, root, images, index}: an edition (by default the current one) and its index.
 * @param {string|null} id
 * @param {string|URL} [editionsURL]
 * @returns {Promise<Edition>}
 * @internal
 */
export async function loadEdition(id, editionsURL = new URL("editions.json", MODULE)) {
  const eds = checkEditions(await getJSON(editionsURL));
  const want = id || eds.current;
  if (!want) throw new ReaderError("no edition is published yet");
  const { root, images } = editionURLs(eds, editionsURL, want);
  const index = checkFile(await getJSON(new URL("index.json", root)), "index");
  return { id: want, root, images, index };
}

/**
 * @param {Edition} ed
 * @param {UnitEntry} entry
 * @returns {Promise<Unit>}
 * @internal
 */
export async function loadUnit(ed, entry) {
  return checkFile(await getJSON(new URL(entry.file, ed.root)), "unit");
}

/**
 * @param {Edition} ed
 * @param {number} page
 * @returns {Promise<Page>}
 * @internal
 */
export async function loadPage(ed, page) {
  return checkFile(await getJSON(new URL(`pages/${page}.json`, ed.root)), "page");
}

/**
 * The section whose reading holds a line (its page file says), or null.
 * @param {Edition} ed
 * @param {string} id
 * @returns {Promise<UnitEntry|null>}
 * @internal
 */
export async function unitOfLine(ed, id) {
  const p = parseLine(id);
  if (!p) return null;
  const page = await loadPage(ed, p.page);
  const u = page.lines[bareLine(id)]?.unit;
  return u ? findUnit(ed.index, u) : null;
}

/**
 * @param {string} key
 * @param {string} [value]
 * @returns {string|null}
 */
function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(STORE + key);
    localStorage.setItem(STORE + key, value);
  } catch {
    return null; // storage refused (a third-party frame): the choice isn't kept
  }
  return value;
}

// --- the elements -----------------------------------------------------------------------

const CSS = `
:host {
  display: block;
  font-family: var(--grabar-font, "${FONT}", "Noto Sans Armenian", system-ui, sans-serif);
  font-size: var(--grabar-font-size, 1.125rem);
  line-height: var(--grabar-line-height, 1.75);
  color: var(--grabar-fg, #1f2328);
  background: var(--grabar-bg, transparent);
  container-type: inline-size;
}
[hidden] { display: none !important; }
button {
  font: 0.8rem system-ui, sans-serif; color: inherit; background: transparent;
  border: 1px solid color-mix(in srgb, currentColor 25%, transparent); border-radius: 0.4rem;
  padding: 0.2rem 0.55rem; cursor: pointer;
}
button:hover { border-color: var(--grabar-accent, #2f6feb); }
button[aria-pressed="true"] {
  background: var(--grabar-accent, #2f6feb); border-color: var(--grabar-accent, #2f6feb); color: #fff;
}
button:disabled { opacity: 0.4; cursor: default; }
.bar {
  display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; justify-content: space-between;
  font: 0.85rem system-ui, sans-serif; padding: 0.4rem 0; margin-bottom: 0.5rem;
  border-bottom: 1px solid color-mix(in srgb, currentColor 12%, transparent);
}
.bar .title { font-family: var(--grabar-font, "${FONT}", "Noto Sans Armenian", system-ui, sans-serif); font-weight: 600; }
.views { display: flex; gap: 0.25rem; }
.layout { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.5rem; }
@container (min-width: 900px) {
  .layout.open { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .panel { position: sticky; top: var(--grabar-sticky-top, 0); height: calc(100vh - var(--grabar-sticky-top, 0px) - 1rem); }
}
@container (max-width: 899.98px) {
  .panel {
    position: fixed; inset: 0; z-index: 1000; padding: 0.5rem;
    background: var(--grabar-panel-bg, #20232a);
  }
}
.text { position: relative; padding-left: 4.2rem; max-width: 46rem; }
.text p { margin: 0 0 0.9em; }
.text p.h { text-align: center; font-weight: 600; }
.w { cursor: pointer; border-radius: 0.2em; }
.w:hover { background: color-mix(in srgb, var(--grabar-accent, #2f6feb) 10%, transparent); }
.w.sel, .ln.sel { background: color-mix(in srgb, var(--grabar-accent, #2f6feb) 22%, transparent); }
.add { color: var(--grabar-muted, #8b919a); }
.cor {
  text-decoration: underline dotted var(--grabar-mark, #b5651d); text-decoration-thickness: 0.09em;
  text-underline-offset: 0.22em;
}
.pill {
  position: absolute; left: 0; margin-top: 0.3em; font: 0.72rem/1.5 system-ui, sans-serif;
  padding: 0 0.55em; border: 0; border-radius: 1em; cursor: pointer; white-space: nowrap;
  background: var(--grabar-pill-bg, #eceff3); color: var(--grabar-pill-fg, #4b5563);
}
.pill:hover { outline: 1px solid var(--grabar-accent, #2f6feb); }
.ln { white-space: pre-wrap; padding: 0 0.2em; }
.ln.t { text-align: center; font-weight: 600; }
.pagebreak { border-top: 1px solid color-mix(in srgb, currentColor 15%, transparent); margin-top: 0.8em; padding-top: 0.2em; }
.colmark {
  font: 0.7rem system-ui, sans-serif; color: var(--grabar-muted, #8b919a);
  border-top: 1px dashed color-mix(in srgb, currentColor 20%, transparent); margin: 0.4em 0 0.2em; padding-top: 0.1em;
}
.panel { display: flex; flex-direction: column; min-height: 22rem; }
.panel-bar { display: flex; gap: 0.4rem; justify-content: space-between; margin-bottom: 0.4rem; }
.panel grabar-scan { flex: 1; min-height: 0; }
nav.units { display: flex; justify-content: space-between; gap: 1rem; margin: 1.5rem 0 0.5rem; font: 0.85rem system-ui, sans-serif; }
button.link {
  font: inherit; border: 0; padding: 0; background: none; text-align: start;
  color: var(--grabar-accent, #2f6feb); cursor: pointer;
}
nav.units button.link { font: 0.85rem system-ui, sans-serif; }
button.link:hover, footer a:hover { text-decoration: underline; }
footer a { color: var(--grabar-accent, #2f6feb); text-decoration: none; }
.w:focus-visible, button:focus-visible { outline: 2px solid var(--grabar-accent, #2f6feb); outline-offset: 1px; }
.contents h3 { font: 600 0.95rem system-ui, sans-serif; margin: 1.2em 0 0.3em; }
.contents ol { margin: 0; padding-left: 1.4em; }
.contents li { margin: 0.2em 0; }
.contents .pages { font: 0.75rem system-ui, sans-serif; color: var(--grabar-muted, #8b919a); margin-left: 0.5em; }
footer {
  font: 0.75rem/1.5 system-ui, sans-serif; color: var(--grabar-muted, #8b919a);
  border-top: 1px solid color-mix(in srgb, currentColor 12%, transparent); margin-top: 1rem; padding-top: 0.5rem;
}
.msg { font: 0.9rem system-ui, sans-serif; color: var(--grabar-muted, #8b919a); }
`;

const SCAN_CSS = `
:host {
  display: block; position: relative; height: var(--grabar-scan-height, 60vh); min-height: 12rem;
  font: 0.8rem system-ui, sans-serif; color: #e6e6e6;
}
[hidden] { display: none !important; }
.wrap { display: flex; flex-direction: column; height: 100%; background: var(--grabar-panel-bg, #20232a); border-radius: 0.4rem; overflow: hidden; }
.tools { display: flex; flex-wrap: wrap; gap: 0.3rem; align-items: center; padding: 0.35rem; }
.tools .label { flex: 1; text-align: center; white-space: nowrap; }
button {
  font: 0.78rem system-ui, sans-serif; color: inherit; background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.25); border-radius: 0.35rem; padding: 0.15rem 0.5rem; cursor: pointer;
}
button[aria-pressed="true"] { background: var(--grabar-accent, #2f6feb); border-color: var(--grabar-accent, #2f6feb); }
button:disabled { opacity: 0.4; cursor: default; }
.views { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 2px; }
.view { flex: 1; min-height: 0; position: relative; }
.view .cap { position: absolute; top: 0.2rem; left: 0.4rem; font-size: 0.7rem; opacity: 0.75; pointer-events: none; }
svg { display: block; width: 100%; height: 100%; touch-action: none; cursor: grab; user-select: none; }
svg.dragging { cursor: grabbing; }
image { filter: var(--grabar-scan-filter, opacity(1)); }
svg.grey image { filter: grayscale(1) contrast(1.12) var(--grabar-scan-filter, opacity(1)); }
.box { fill: none; stroke: var(--grabar-box, #ff8c00); stroke-width: 3; vector-effect: non-scaling-stroke; }
.dim { fill: rgba(0, 0, 0, 0.55); }
.missing { position: absolute; inset: 0; display: grid; place-items: center; opacity: 0.8; }
`;

let fontAdded = false;

function addFont() {
  // Shadow DOM can't declare a @font-face, so the bundled Armenian font joins the
  // document's fonts once, for Armenian letters only (--grabar-font overrides it).
  if (fontAdded || typeof FontFace === "undefined" || !document.fonts) return;
  fontAdded = true;
  const face = new FontFace(FONT, `url(${new URL(FONT_FILE, MODULE)}) format("woff2")`,
    { unicodeRange: "U+0530-058F, U+FB13-FB17", display: "swap" });
  document.fonts.add(face);
  face.load().catch(() => {});
}

/**
 * @param {string} css
 * @returns {CSSStyleSheet}
 */
function sheet(css) {
  const s = new CSSStyleSheet();
  s.replaceSync(css);
  return s;
}

/**
 * @param {string} tag
 * @param {Record<string, any>} [attrs]
 * @param {...(Node|string)} kids
 * @returns {HTMLElement}
 */
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids);
  return e;
}

const SVG_NS = "http://www.w3.org/2000/svg";

/**
 * @param {string} tag
 * @param {Record<string, any>} [attrs]
 * @returns {SVGElement}
 */
function svgEl(tag, attrs = {}) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

function defineElements() {
  let sheets = null;
  const styles = () => (sheets ||= { reader: sheet(CSS), scan: sheet(SCAN_CSS) });
  let scanIds = 0;

  class GrabarScan extends HTMLElement {
    static get observedAttributes() {
      return ["line", "edition", "context", "focus", "grey"];
    }

    #ed = null;
    #views = [];
    #page = null; // the page shown when moving through the source (no lines boxed)
    #targets = []; // [{id, page}]
    #pending = false;
    #resize = null;
    #uid = ++scanIds;
    #seq = 0; // the latest render: an earlier one still loading is dropped

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.adoptedStyleSheets = [styles().scan];
      const b = (text, title, act) => el("button", { text, title, "aria-label": title, "data-act": act, type: "button" });
      this.$ = {
        prev: b("←", "The previous page (←)", "prev"),
        label: el("span", { class: "label" }),
        next: b("→", "The next page (→)", "next"),
        out: b("−", "Zoom out (−)", "out"),
        in: b("+", "Zoom in (+)", "in"),
        fit: b("Fit", "Back to the line (0)", "fit"),
        focus: b("Focus", "Dim all but the boxed lines", "focus"),
        grey: b("Grey", "Show the scan in grey", "grey"),
        views: el("div", { class: "views" }),
      };
      const tools = el("div", { class: "tools", part: "toolbar" }, this.$.prev, this.$.label,
        this.$.next, this.$.out, this.$.in, this.$.fit, this.$.focus, this.$.grey);
      root.append(el("div", { class: "wrap", part: "scan" }, tools, this.$.views));
      tools.addEventListener("click", (e) => this.#act(e.target.closest("button")?.dataset.act));
      this.addEventListener("keydown", (e) => this.#key(e));
    }

    connectedCallback() {
      if (!this.hasAttribute("tabindex")) this.tabIndex = 0;
      if (typeof ResizeObserver !== "undefined" && !this.#resize) {
        this.#resize = new ResizeObserver(() => this.#reshape());
        this.#resize.observe(this.$.views);
      }
      this.#schedule();
    }

    disconnectedCallback() {
      this.#resize?.disconnect();
      this.#resize = null;
    }

    attributeChangedCallback(name) {
      if (name === "focus" || name === "grey") return this.#styleViews();
      this.#schedule();
    }

    #schedule() {
      if (this.#pending) return;
      this.#pending = true;
      queueMicrotask(() => {
        this.#pending = false;
        if (this.isConnected) this.#load();
      });
    }

    // Focus and Grey: a standalone scan takes them from its attributes; the reader's own
    // scan (data-host) keeps the reader's last choice in localStorage
    get #focusOn() {
      return this.hasAttribute("focus") || (this.hasAttribute("data-host") && store("focus") === "1");
    }

    get #greyOn() {
      return this.hasAttribute("grey") || (this.hasAttribute("data-host") && store("grey") === "1");
    }

    // show({edition, lines, page}): what the reader asks of its own scan (an edition
    // already loaded); the attributes do the same for a host.
    async show({ edition = null, lines = [], page = null }) {
      this.#ed = edition || this.#ed;
      this.#page = page;
      try {
        if (!this.#ed) this.#ed = await loadEdition(this.getAttribute("edition"));
        const ids = lines.flatMap((id) => successors(this.#ed.index, id));
        this.#targets = ids.map((id) => ({ id, page: parseLine(id)?.page })).filter((t) => t.page);
        await this.#render();
      } catch (e) {
        this.#fail(e);
      }
    }

    async #load() {
      const line = (this.getAttribute("line") || "").trim();
      if (!line) return;
      try {
        const want = this.getAttribute("edition");
        if (!this.#ed || (want && want !== this.#ed.id)) this.#ed = await loadEdition(want);
      } catch (e) {
        return this.#fail(e);
      }
      this.show({ lines: line.split(/\s+/) });
    }

    #fail(e) {
      this.$.views.replaceChildren(el("div", { class: "missing", text: String(e.message || e) }));
      this.dispatchEvent(new CustomEvent("grabar-error", {
        bubbles: true, composed: true, detail: { message: String(e.message || e) } }));
    }

    async #render() {
      const ed = this.#ed;
      const seq = ++this.#seq;
      const pages = new Map();
      const want = this.#page != null ? [this.#page] : [...new Set(this.#targets.map((t) => t.page))];
      if (!want.length) throw new ReaderError("no line to show");
      for (const p of want) pages.set(p, await loadPage(ed, p));
      if (seq !== this.#seq) return; // a newer render started meanwhile
      let groups;
      if (this.#page != null) {
        const on = this.#targets.filter((t) => t.page === this.#page);
        groups = [{ page: this.#page, ids: on.map((t) => t.id),
          boxes: on.map((t) => pages.get(this.#page).lines[t.id]?.bbox).filter(Boolean) }];
      } else {
        groups = groupViews(this.#targets, pages);
      }
      this.$.views.replaceChildren();
      this.#views = groups.map((g, k) => this.#view(g, pages.get(g.page), k, groups.length));
      this.#styleViews();
      const first = pageInfo(ed.index, groups[0]?.page ?? want[0]);
      this.$.label.textContent = first ? pageTitle(first.page, first.printed) : "";
      this.$.prev.disabled = !first || first.at === 0;
      this.$.next.disabled = !first || first.at === ed.index.pages.length - 1;
      this.#fit(); // at once, then again once the views are laid out
      requestAnimationFrame(() => this.#fit());
      // internal, for the reader: whether the lines asked for are on show (not composed)
      this.dispatchEvent(new CustomEvent("turn", { detail: {
        boxed: groups.some((g) => g.ids.length) } }));
    }

    #view(g, page, k, n) {
      const id = `m${this.#uid}-${k}`;
      const svg = svgEl("svg", { role: "img", "aria-label": `Scan, ${pageTitle(page.page, page.printed)}` });
      const img = svgEl("image", { x: 0, y: 0, width: page.width, height: page.height, preserveAspectRatio: "none" });
      const mask = svgEl("mask", { id });
      mask.append(svgEl("rect", { x: 0, y: 0, width: page.width, height: page.height, fill: "white" }));
      const polys = g.ids.map((lid) => page.lines[lid]).filter(Boolean)
        .map((ln) => ln.boundary.map((p) => p.join(",")).join(" "));
      for (const pts of polys) mask.append(svgEl("polygon", { points: pts, fill: "black" }));
      const dim = svgEl("rect", { class: "dim", x: 0, y: 0, width: page.width, height: page.height, mask: `url(#${id})` });
      svg.append(svgEl("defs"), img, dim);
      svg.firstChild.append(mask);
      for (const pts of polys) svg.append(svgEl("polygon", { class: "box", points: pts }));
      const box = el("div", { class: "view" }, svg);
      if (n > 1) box.append(el("span", { class: "cap", text: pageTitle(page.page, page.printed) }));
      this.$.views.append(box);
      const v = { page, g, svg, img, dim, vb: null, src: null };
      img.addEventListener("error", () => {
        box.append(el("div", { class: "missing", text: "The scan of this page isn't available." }));
      });
      this.#wire(v);
      return v;
    }

    #styleViews() {
      for (const v of this.#views) {
        v.svg.classList.toggle("grey", this.#greyOn);
        v.dim.style.display = this.#focusOn && v.g.ids.length ? "" : "none";
      }
      this.$.focus.setAttribute("aria-pressed", String(this.#focusOn));
      this.$.grey.setAttribute("aria-pressed", String(this.#greyOn));
    }

    #aspect(v) {
      const r = v.svg.getBoundingClientRect();
      return r.width > 0 && r.height > 0 ? r.width / r.height : 1.4;
    }

    #fit() {
      for (const v of this.#views) {
        const aspect = this.#aspect(v);
        if (v.g.boxes.length) {
          const ctx = contextBoxes(v.page, v.g.ids, Number(this.getAttribute("context") ?? 3));
          v.vb = openingView([...v.g.boxes, ...ctx], aspect);
        } else {
          v.vb = pageView(v.page, aspect);
        }
        this.#apply(v);
      }
    }

    #reshape() {
      for (const v of this.#views) {
        if (!v.vb) continue;
        v.vb = reshape(v.vb, this.#aspect(v));
        this.#apply(v);
      }
    }

    #apply(v) {
      const { x, y, w, h } = v.vb;
      v.svg.setAttribute("viewBox", `${x} ${y} ${w} ${h}`);
      const px = v.svg.getBoundingClientRect().width * (window.devicePixelRatio || 1);
      const im = pickImage(v.page.images, v.page.width, px || 1000, w);
      // never trade a sharper image already shown for a smaller one
      if (!v.src || im[0] > v.src[0]) {
        v.src = im;
        v.img.setAttribute("href", new URL(im[2], this.#ed.images).href);
      }
    }

    #zoom(f, fx, fy, only = null) {
      for (const v of only ? [only] : this.#views) {
        if (!v.vb) continue;
        v.vb = zoomAbout(v.vb, f, fx, fy);
        this.#apply(v);
      }
    }

    #wire(v) {
      const svg = v.svg;
      const pts = new Map();
      let pinch = null;
      const rel = (e) => {
        const r = svg.getBoundingClientRect();
        return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height, r];
      };
      svg.addEventListener("wheel", (e) => {
        // ctrl/⌘ + wheel, or a trackpad pinch (a wheel with ctrlKey), zooms; a plain
        // wheel scrolls the host page (as the labeler's context view)
        if (!e.ctrlKey && !e.metaKey) return;
        e.preventDefault();
        const [fx, fy] = rel(e);
        this.#zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, fx, fy, v);
      }, { passive: false });
      let scale = 1; // Safari's trackpad pinch
      svg.addEventListener("gesturestart", (e) => { e.preventDefault(); scale = 1; });
      svg.addEventListener("gesturechange", (e) => {
        e.preventDefault();
        const [fx, fy] = rel(e);
        this.#zoom(e.scale / scale, fx, fy, v);
        scale = e.scale;
      });
      svg.addEventListener("pointerdown", (e) => {
        svg.setPointerCapture(e.pointerId);
        pts.set(e.pointerId, [e.clientX, e.clientY]);
        svg.classList.add("dragging");
      });
      svg.addEventListener("pointermove", (e) => {
        const was = pts.get(e.pointerId);
        if (!was || !v.vb) return;
        const now = [e.clientX, e.clientY];
        pts.set(e.pointerId, now);
        const r = svg.getBoundingClientRect();
        if (pts.size === 1) {
          v.vb = { ...v.vb, x: v.vb.x - ((now[0] - was[0]) * v.vb.w) / r.width,
            y: v.vb.y - ((now[1] - was[1]) * v.vb.h) / r.height };
          this.#apply(v);
        } else if (pts.size === 2) {
          const [a, b] = [...pts.values()];
          const d = Math.hypot(a[0] - b[0], a[1] - b[1]);
          if (pinch) {
            const fx = ((a[0] + b[0]) / 2 - r.left) / r.width, fy = ((a[1] + b[1]) / 2 - r.top) / r.height;
            this.#zoom(d / pinch, fx, fy, v);
          }
          pinch = d;
        }
      });
      const up = (e) => {
        pts.delete(e.pointerId);
        pinch = null;
        if (!pts.size) svg.classList.remove("dragging");
      };
      svg.addEventListener("pointerup", up);
      svg.addEventListener("pointercancel", up);
    }

    #act(act) {
      if (!act) return;
      if (act === "in") this.#zoom(1.25);
      else if (act === "out") this.#zoom(1 / 1.25);
      else if (act === "fit") {
        // back to the boxed lines from another page, else the opening view
        if (this.#page != null && this.#targets.length) this.show({ lines: this.#targets.map((t) => t.id) });
        else this.#fit();
      } else if (act === "prev" || act === "next") this.#turn(act === "next" ? 1 : -1);
      else if (act === "focus" || act === "grey") {
        const on = act === "focus" ? !this.#focusOn : !this.#greyOn;
        if (this.hasAttribute("data-host")) store(act, on ? "1" : "0");
        this.toggleAttribute(act, on);
        this.#styleViews();
      }
    }

    async #turn(step) {
      const ed = this.#ed;
      const cur = pageInfo(ed.index, this.#views[0]?.page.page);
      if (!cur) return;
      const next = ed.index.pages[cur.at + step];
      if (!next) return;
      this.#page = next[0];
      try {
        await this.#render();
      } catch (e) {
        this.#fail(e);
      }
    }

    #key(e) {
      const k = e.key;
      if (k === "ArrowLeft") this.#act("prev");
      else if (k === "ArrowRight") this.#act("next");
      else if (k === "+" || k === "=") this.#act("in");
      else if (k === "-") this.#act("out");
      else if (k === "0") this.#act("fit");
      else return;
      e.preventDefault();
    }
  }

  class GrabarReader extends HTMLElement {
    static get observedAttributes() {
      return ["edition", "unit", "line", "view", "translation", "scan", "corrections"];
    }

    #ed = null;
    #unit = null; // the unit file
    #entry = null; // its index entry
    #at = null; // charSegments
    #pending = false;
    #shown = null; // what was rendered: "edition|unit|view"
    #sel = null; // the chosen word or line: {r: [a, b]} or {line: i, l: [a, b]}, and its lines
    #lineShown = null; // the line attribute last scrolled to
    #seq = 0; // the latest load: an earlier one still fetching is dropped
    #words = []; // the text's words, in order (the keyboard moves through them)

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.adoptedStyleSheets = [styles().reader];
      const vb = (view, text) => el("button", { type: "button", "data-view": view, text });
      this.$ = {
        title: el("span", { class: "title" }),
        views: el("span", { class: "views" }, vb("normalized", "Normalized"), vb("printed", "As printed")),
        text: el("article", { class: "text", part: "text", lang: "hy",
          "aria-label": "The text. Arrow keys move between words; Enter opens the scan of a word's line." }),
        back: el("button", { type: "button", text: "Back to the text" }),
        correct: el("button", { type: "button", text: "Correct this", hidden: true }),
        scan: document.createElement("grabar-scan"),
        nav: el("nav", { class: "units" }),
        credit: el("footer", { part: "credit" }),
        msg: el("p", { class: "msg", hidden: true }),
      };
      this.$.scan.setAttribute("data-host", "");
      this.$.panel = el("aside", { class: "panel", hidden: true },
        el("div", { class: "panel-bar" }, this.$.back, this.$.correct), this.$.scan);
      this.$.layout = el("div", { class: "layout" }, this.$.text, this.$.panel);
      root.append(el("div", { class: "bar", part: "toolbar" }, this.$.title, this.$.views),
        this.$.msg, this.$.layout, this.$.nav, this.$.credit);
      this.$.views.addEventListener("click", (e) => {
        const v = e.target.closest("button")?.dataset.view;
        if (!v) return;
        store("view", v);
        if (this.hasAttribute("view")) this.setAttribute("view", v);
        else this.#schedule();
      });
      this.$.text.addEventListener("click", (e) => this.#click(e));
      this.$.text.addEventListener("keydown", (e) => this.#key(e));
      this.$.back.addEventListener("click", () => this.#close());
      this.$.correct.addEventListener("click", () => this.#correct());
      this.$.scan.addEventListener("turn", (e) => {
        // Correct this names the chosen lines: only while they are on show
        this.$.correct.disabled = !this.#sel || !e.detail.boxed;
      });
      this.$.panel.addEventListener("keydown", (e) => {
        if (e.key === "Escape") this.#close();
      });
    }

    connectedCallback() {
      addFont();
      this.#schedule();
    }

    attributeChangedCallback() {
      this.#schedule();
    }

    get view() {
      const v = this.getAttribute("view") || store("view");
      return v === "printed" ? "printed" : "normalized";
    }

    #schedule() {
      if (this.#pending) return;
      this.#pending = true;
      queueMicrotask(() => {
        this.#pending = false;
        if (this.isConnected) this.#load().catch((e) => this.#fail(e));
      });
    }

    #fail(e) {
      const message = String(e.message || e);
      this.$.msg.textContent = message;
      this.$.msg.hidden = false;
      this.dispatchEvent(new CustomEvent("grabar-error", { bubbles: true, composed: true, detail: { message } }));
    }

    async #load() {
      const seq = ++this.#seq;
      const stale = () => seq !== this.#seq; // a newer load started meanwhile
      this.$.msg.hidden = true;
      const want = this.getAttribute("edition");
      if (!this.#ed || (want && want !== this.#ed.id)) {
        const ed = await loadEdition(want);
        if (stale()) return;
        this.#ed = ed;
        this.#shown = null;
      }
      const ed = this.#ed;
      this.#credit();
      const line = this.getAttribute("line");
      const ref = this.getAttribute("unit");
      let entry = ref ? findUnit(ed.index, ref) : null;
      if (ref && !entry) throw new ReaderError(`no unit ${ref} in edition ${ed.id}`);
      let lineIds = [];
      if (line) {
        lineIds = successors(ed.index, line);
        if (!entry) {
          for (const id of lineIds) if ((entry = await unitOfLine(ed, id))) break;
          if (stale()) return;
          if (!entry) throw new ReaderError(`no reading holds line ${line}`);
        }
      }
      this.$.correct.hidden = !this.hasAttribute("corrections");
      if (!entry) return this.#contents();
      const key = `${ed.id}|${entry.id}|${this.view}`;
      if (key !== this.#shown) {
        if (!this.#unit || this.#entry?.id !== entry.id) {
          const unit = await loadUnit(ed, entry);
          if (stale()) return;
          this.#unit = unit;
          this.#at = charSegments(this.#unit);
          this.#entry = entry;
          this.#sel = null;
          this.#lineShown = null;
          this.#close(false);
        }
        this.#render();
        this.#shown = key;
      }
      if (line && line !== this.#lineShown) {
        this.#lineShown = line;
        this.#goToLine(lineIds);
      }
    }

    #credit() {
      const { index } = this.#ed;
      const s = index.source;
      const place = [s.place, s.printed_year].filter(Boolean).join(" ");
      const lic = /^https:\/\//.test(s.license_url || "")
        ? el("a", { href: s.license_url, target: "_blank", rel: "noopener", text: s.license }) : s.license;
      this.$.credit.replaceChildren(
        `${s.title}${place ? `, ${place}` : ""}. ${estimateText(index.release)} ${s.credit}. `, lic,
        `. Edition ${index.edition.edition_id}.`);
    }

    #contents() {
      const { index } = this.#ed;
      this.#unit = this.#entry = null;
      this.#shown = null;
      this.#close(false);
      this.$.title.textContent = "Contents";
      this.$.views.hidden = true;
      this.$.nav.replaceChildren();
      const box = el("div", { class: "contents" });
      for (const vol of index.units.filter((u) => u.kind === "volume")) {
        const ol = el("ol");
        for (const u of index.units.filter((x) => x.parent === vol.id && x.file)) {
          const [a, b] = u.pages;
          const pa = pageInfo(index, a), pb = pageInfo(index, b);
          ol.append(el("li", {}, el("button", { type: "button", class: "link", "data-unit": u.id, text: u.title || u.id }),
            el("span", { class: "pages", text: `pp. ${pageLabel(a, pa?.printed)}–${pageLabel(b, pb?.printed)}` })));
        }
        box.append(el("h3", { text: vol.title }), ol);
      }
      box.addEventListener("click", (e) => {
        const a = e.target.closest("button[data-unit]");
        if (!a) return;
        this.removeAttribute("line");
        this.setAttribute("unit", a.dataset.unit);
      });
      this.$.text.replaceChildren(box);
    }

    #render() {
      const unit = this.#unit, ed = this.#ed;
      this.$.title.textContent = unit.unit.title || unit.unit.id;
      this.$.views.hidden = false;
      for (const b of this.$.views.children) b.setAttribute("aria-pressed", String(b.dataset.view === this.view));
      const frag = this.view === "printed" ? this.#printed() : this.#normalized();
      this.$.text.replaceChildren(frag);
      this.$.text.lang = "hy";
      // the units before and after, and the contents
      const list = ed.index.units.filter((u) => u.file);
      const i = list.findIndex((u) => u.id === this.#entry.id);
      const link = (u, text) => (u ? el("button", { type: "button", class: "link", "data-unit": u.id, text }) : el("span"));
      this.$.nav.replaceChildren(link(list[i - 1], `← ${list[i - 1]?.title || ""}`),
        el("button", { type: "button", class: "link", "data-contents": "", text: "Contents" }),
        link(list[i + 1], `${list[i + 1]?.title || ""} →`));
      this.$.nav.onclick = (e) => {
        const a = e.target.closest("button");
        if (!a) return;
        this.removeAttribute("line");
        if (a.hasAttribute("data-contents")) this.removeAttribute("unit");
        else this.setAttribute("unit", a.dataset.unit);
        this.scrollIntoView({ block: "start" });
      };
      this.#words = [...this.$.text.querySelectorAll(".w")];
      this.#rove(this.#sel ? this.#mark() : this.#words[0], false);
    }

    #pill(page) {
      const info = pageInfo(this.#ed.index, page);
      return el("button", { type: "button", class: "pill", part: "pill", "data-page": page,
        title: pageTitle(page, info?.printed), "aria-label": `Scan of ${pageTitle(page, info?.printed)}`,
        text: pageLabel(page, info?.printed) });
    }

    #rove(w, focus = true) {
      // One tab stop in the text: the chosen word, moved by the arrow keys
      const word = w?.classList?.contains("w") ? w : w?.querySelector?.(".w") || null;
      for (const x of this.$.text.querySelectorAll(".w[tabindex]")) {
        if (x !== word) x.removeAttribute("tabindex"); // the target keeps its own, and its focus
      }
      if (!word) return;
      word.tabIndex = 0;
      if (focus) word.focus({ preventScroll: false });
    }

    #key(e) {
      const w = e.target.closest?.(".w");
      if (!w) return;
      const i = this.#words.indexOf(w);
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (step) {
        const next = this.#words[i + step];
        if (next) this.#rove(next);
      } else if (e.key === "Home" || e.key === "End") {
        this.#rove(this.#words[e.key === "Home" ? 0 : this.#words.length - 1]);
      } else if (e.key === "Enter" || e.key === " ") {
        this.#choose(w, true);
      } else {
        return;
      }
      e.preventDefault();
    }

    #normalized() {
      const unit = this.#unit, at = this.#at, text = unit.text, rules = this.#ed.index.rules;
      const frag = document.createDocumentFragment();
      const pills = pagePills(unit);
      let next = 0;
      for (const [a, b] of paragraphs(text)) {
        const p = el("p", { class: isHeading(unit, at, a, b) ? "h" : null });
        let first = true;
        for (const [s, e] of words(text, a, b)) {
          if (!first) p.append(" ");
          first = false;
          while (next < pills.length && pills[next].r < e) p.append(this.#pill(pills[next++].page));
          const w = el("span", { class: "w", "data-a": s, "data-e": e });
          let run = "", cls = "";
          const flush = () => {
            if (!run) return;
            w.append(cls ? el("span", { class: cls, text: run }) : run);
            run = "";
          };
          for (let r = s; r < e; r++) {
            const c = charClass(unit.segments[at[r]][OP]);
            if (c !== cls) {
              flush();
              cls = c;
            }
            run += text[r];
          }
          flush();
          const notes = wordNotes(unit, rules, at, s, e);
          if (notes.length) w.title = notes.join("\n");
          p.append(w);
        }
        frag.append(p);
      }
      return frag;
    }

    #printed() {
      const unit = this.#unit;
      const frag = document.createDocumentFragment();
      let page = null, side = null;
      unit.lines.forEach(([id, pg, text, kind, sd], i) => {
        const div = el("div", { class: kind === "title" ? "ln t" : "ln", "data-i": i, title: id });
        if (pg !== page) {
          if (page !== null) div.classList.add("pagebreak");
          div.append(this.#pill(pg));
          page = pg;
        } else if (sd !== side && sd === "r" && side === "l") {
          frag.append(el("div", { class: "colmark", text: "second column" }));
        }
        side = sd;
        let prev = 0;
        for (const [s, e] of words(text, 0, text.length)) {
          if (s > prev) div.append(text.slice(prev, s));
          div.append(el("span", { class: "w", "data-a": s, "data-e": e, text: text.slice(s, e) }));
          prev = e;
        }
        frag.append(div);
      });
      return frag;
    }

    #click(e) {
      const sel = this.shadowRoot.getSelection?.() || document.getSelection();
      if (sel && !sel.isCollapsed && String(sel).trim()) return; // selecting text to copy
      const pill = e.target.closest(".pill");
      if (pill) {
        // the page, with the chosen lines boxed if they are on it (e.detail 0: a key
        // pressed the button)
        return this.#open({ page: Number(pill.dataset.page), lines: (this.#sel?.lines || []).map((x) => x.id),
          keyboard: e.detail === 0 });
      }
      const w = e.target.closest(".w");
      if (w) this.#choose(w);
    }

    #choose(w, keyboard = false) {
      const a = Number(w.dataset.a), b = Number(w.dataset.e);
      const unit = this.#unit;
      let lines, detail;
      if (this.view === "printed") {
        const i = Number(w.closest(".ln").dataset.i);
        const [id, page, text] = unit.lines[i];
        lines = [{ index: i, id, page, l: [a, b] }];
        this.#sel = { line: i, l: [a, b], lines };
        detail = { text: text.slice(a, b) };
      } else {
        lines = spanLines(unit, this.#at, a, b);
        this.#sel = { r: [a, b], lines };
        detail = { text: unit.text.slice(a, b), r: [a, b] };
      }
      this.#rove(this.#mark(), false);
      const ok = this.dispatchEvent(new CustomEvent("grabar-word", {
        bubbles: true, composed: true, cancelable: true,
        detail: { ...this.#context(), ...detail, view: this.view,
          lines: lines.map((x) => ({ id: x.id, page: x.page, l: x.l })) },
      }));
      this.#lineEvent(lines);
      if (ok && this.getAttribute("scan") !== "none") this.#open({ lines: lines.map((x) => x.id), keyboard });
    }

    #context() {
      const u = this.#unit;
      return { edition: this.#ed.id, source: u.source, release: u.release, unit: u.unit.id };
    }

    async #lineEvent(lines) {
      // grabar-line: the chosen lines with their boxes and page images, for a host's own
      // scan viewer
      try {
        const out = [];
        for (const x of lines) {
          const page = await loadPage(this.#ed, x.page);
          const ln = page.lines[x.id];
          out.push({ id: x.id, page: x.page, printed: page.printed, bbox: ln.bbox, boundary: ln.boundary,
            width: page.width, height: page.height,
            images: page.images.map(([w, h, p]) => [w, h, new URL(p, this.#ed.images).href]) });
        }
        this.dispatchEvent(new CustomEvent("grabar-line", {
          bubbles: true, composed: true, detail: { ...this.#context(), lines: out } }));
      } catch (e) {
        this.#fail(e);
      }
    }

    #mark() {
      for (const x of this.$.text.querySelectorAll(".sel")) x.classList.remove("sel");
      const s = this.#sel;
      if (!s) return null;
      let node = null;
      if (s.r && this.view === "normalized") {
        node = this.$.text.querySelector(`.w[data-a="${s.r[0]}"]`);
      } else if (s.line != null && this.view === "printed") {
        const ln = this.$.text.querySelector(`.ln[data-i="${s.line}"]`);
        node = s.l ? ln?.querySelector(`.w[data-a="${s.l[0]}"]`) : ln;
      } else if (s.lines?.length) {
        // a cited line, or the other view's choice: the lines, or the words they give
        for (const { index } of s.lines) {
          if (this.view === "printed") {
            const ln = this.$.text.querySelector(`.ln[data-i="${index}"]`);
            ln?.classList.add("sel");
            node ||= ln;
            continue;
          }
          const span = lineSpan(this.#unit, index);
          if (!span) continue;
          for (const w of this.$.text.querySelectorAll(".w")) {
            if (Number(w.dataset.e) > span[0] && Number(w.dataset.a) < span[1]) {
              w.classList.add("sel");
              node ||= w;
            }
          }
        }
        return node;
      }
      node?.classList.add("sel");
      return node;
    }

    #goToLine(ids) {
      const idx = this.#unit.lines.findIndex(([id]) => ids.includes(id));
      if (idx < 0) return;
      const [id, page] = this.#unit.lines[idx];
      this.#sel = { lines: [{ index: idx, id, page }] };
      const node = this.#mark();
      this.#rove(node, false);
      node?.scrollIntoView({ block: "center" });
    }

    #open({ lines = [], page = null, keyboard = false }) {
      this.$.panel.hidden = false;
      this.$.layout.classList.add("open");
      this.$.correct.disabled = !this.#sel;
      this.$.correct.title = this.#sel ? "" : "Choose a word or a line first";
      this.$.scan.show({ edition: this.#ed, lines, page });
      // from the keyboard, or over the text (narrow), the focus moves into the panel
      if (keyboard || this.$.layout.getBoundingClientRect().width < 900) this.$.back.focus();
    }

    #close(scroll = true) {
      if (this.$.panel.hidden) return;
      this.$.panel.hidden = true;
      this.$.layout.classList.remove("open");
      if (!scroll) return;
      const sel = this.$.text.querySelector(".sel");
      sel?.scrollIntoView({ block: "center" });
      // focus goes back to the chosen word
      const w = sel?.classList.contains("w") ? sel : sel?.querySelector(".w");
      if (w) this.#rove(w);
    }

    #correct() {
      // The corrections hook (D5): grabar-correct for the host page, and step 6's form
      // takes it from there. Inside another site's frame, the reader's own page opens in
      // a top-level tab instead (maintainer, 2026-12-18, R5).
      const s = this.#sel;
      if (!s?.lines?.length || this.$.correct.disabled) return;
      const unit = this.#unit;
      const detail = {
        ...this.#context(), view: this.view, r: s.r || null, text: selectionText(unit, s),
        lines: s.lines.map((x) => ({ id: x.id, page: x.page, text: unit.lines[x.index][2] })),
        endpoint: this.getAttribute("corrections") === "event" ? null : this.getAttribute("corrections"),
      };
      this.dispatchEvent(new CustomEvent("grabar-correct", { bubbles: true, composed: true, detail }));
      if (framedByOther()) window.open(correctionURL(detail).href, "_blank", "noopener");
    }
  }

  if (!customElements.get("grabar-scan")) customElements.define("grabar-scan", GrabarScan);
  if (!customElements.get("grabar-reader")) customElements.define("grabar-reader", GrabarReader);
}

if (typeof customElements !== "undefined") defineElements();
