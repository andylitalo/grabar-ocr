// The reader's pure functions, under Node's own test runner (no npm, no DOM):
// node --test reader_web/tests/reader.test.mjs. edition/tests/test_reader_web.py runs it,
// and with GRABAR_READER_BUNDLE set, the contract test below on a real build.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import * as R from "../grabar-reader.js";

// A unit as bundle.py writes it: two lines on page 10, one on page 11; "սաղ֊" + "մոս"
// joined; "Մեսե․" expanded to "Մեսեդի" (an insert anchored on the word, a delete of ․).
const LINES = [
  ["p10.001", 10, "Իսկ զկնի", "title", "s"],
  ["p10.002", 10, "շարական սաղ֊", "body", "l"],
  ["p11.001", 11, "մոս Մեսե․ Կիր․", "body", "r"],
];
const TEXT = "Իսկ զկնի\nշարական սաղմոս Մեսեդի Կիր․";
const UNIT = {
  format: R.FORMAT, version: 2, kind: "unit", edition: "e", source: "J1915", release: "r",
  unit: { id: "p10/aaaa", parent: "vol1", key: null, title: "Իսկ զկնի" },
  lines: LINES,
  text: TEXT,
  sha256: "",
  segments: [
    [0, 8, "copy", 0, 0, 8],
    [8, 9, "break", 0, 8, 8, "para:title", null, "auto"],
    [9, 20, "copy", 1, 0, 11],
    [20, 20, "join", 1, 11, 12, "join:default", null, "auto"],
    [20, 24, "copy", 2, 0, 4],
    [24, 28, "copy", 2, 4, 8],
    [28, 30, "insert", 2, 4, 9, "abbr:Մեսե․", null, "auto"],
    [30, 30, "delete", 2, 8, 9, "abbr:Մեսե․", null, "auto"],
    [30, 35, "copy", 2, 9, 14],
  ],
  pages: [10, 11],
  decisions: {},
};
const RULES = {
  "join:default": { kind: "join", action: "join", note: "a line ending in ֊ joins" },
  "abbr:Մեսե․": { kind: "expand", action: null, note: "Մեսեդի" },
};

test("only this reader's format is read", () => {
  assert.equal(R.checkFile(UNIT, "unit"), UNIT);
  assert.throws(() => R.checkFile({ ...UNIT, version: 1 }, "unit"), /only version 2/);
  assert.throws(() => R.checkFile(UNIT, "page"), /not a reader page/);
  assert.throws(() => R.checkEditions({ format: R.EDITIONS_FORMAT, version: 2 }), /editions/);
});

test("editions.json's roots resolve against its own URL, absolute ones as they are", () => {
  const eds = { data: "v/", images: "https://img.example.org/scans/", editions: [{ id: "reading-1" }] };
  const u = R.editionURLs(eds, "https://read.example.org/editions.json", "reading-1");
  assert.equal(u.root.href, "https://read.example.org/v/reading-1/");
  assert.equal(u.images.href, "https://img.example.org/scans/");
  // only an edition editions.json lists: never a path above v/
  for (const id of ["..", ".", "reading-2", "../x"]) {
    assert.throws(() => R.editionURLs(eds, "https://read.example.org/editions.json", id), /no edition/);
  }
});

test("Correct this names the word chosen, or a cited line's whole text", () => {
  assert.equal(R.selectionText(UNIT, { r: [9, 16], lines: [] }), "շարական");
  assert.equal(R.selectionText(UNIT, { line: 2, l: [4, 9], lines: [] }), "Մեսե․");
  assert.equal(R.selectionText(UNIT, { lines: [{ index: 1 }, { index: 2 }] }), "շարական սաղ֊\nմոս Մեսե․ Կիր․");
});

test("line ids, file names and retired lines", () => {
  assert.deepEqual(R.parseLine("J1915:p458.003"), { source: "J1915", page: 458, n: 3 });
  assert.deepEqual(R.parseLine("p458.003"), { source: null, page: 458, n: 3 });
  assert.equal(R.parseLine("p456/87affe0d65bb8eb6"), null);
  assert.equal(R.fileName("p456/87affe0d65bb8eb6"), "p456-87affe0d65bb8eb6");
  const index = { retired: { "p11.003": ["p11.001", "p11.004"], "p11.004": ["p11.005"], "p10.004": [] } };
  assert.deepEqual(R.successors(index, "J1915:p11.003"), ["p11.001", "p11.005"]);
  assert.deepEqual(R.successors(index, "p10.004"), []);
  assert.deepEqual(R.successors(index, "p10.001"), ["p10.001"]);
});

test("every character resolves to a segment, and a word to its lines", () => {
  const at = R.charSegments(UNIT);
  assert.ok([...at].every((i) => i >= 0));
  // the joined word gives both of its lines
  const [a, b] = R.wordSpan(TEXT, TEXT.indexOf("սաղմոս") + 4);
  assert.equal(TEXT.slice(a, b), "սաղմոս");
  assert.deepEqual(R.spanLines(UNIT, at, a, b).map((x) => [x.id, x.l]),
    [["p10.002", [8, 12]], ["p11.001", [0, 3]]]);
  // an added character opens the line of the word it extends
  const r = TEXT.indexOf("դի");
  assert.equal(R.charClass(UNIT.segments[at[r]][R.OP]), "add");
  const w = R.wordSpan(TEXT, r);
  assert.equal(TEXT.slice(...w), "Մեսեդի");
  assert.deepEqual(R.spanLines(UNIT, at, ...w).map((x) => x.id), ["p11.001"]);
  assert.deepEqual(R.wordNotes(UNIT, RULES, at, ...w),
    ["added: expanded from Մեսե․, p11.001 (Մեսեդի)", "dropped ․, p11.001 (Մեսեդի)"]);
  assert.deepEqual(R.wordNotes(UNIT, RULES, at, a, b),
    ["joined across the line end: p10.002 + p11.001"]);
  assert.deepEqual(R.wordNotes(UNIT, RULES, at, ...R.wordSpan(TEXT, 0)), []);
});

test("paragraphs, words, headings and page pills", () => {
  const at = R.charSegments(UNIT);
  const paras = R.paragraphs(TEXT);
  assert.deepEqual(paras, [[0, 8], [9, TEXT.length]]);
  assert.deepEqual(R.words(TEXT, ...paras[0]).map(([s, e]) => TEXT.slice(s, e)), ["Իսկ", "զկնի"]);
  assert.equal(R.isHeading(UNIT, at, ...paras[0]), true);
  assert.equal(R.isHeading(UNIT, at, ...paras[1]), false);
  // page 11 starts inside the joined word
  assert.deepEqual(R.pagePills(UNIT), [{ page: 10, r: 0 }, { page: 11, r: 20 }]);
  assert.deepEqual(R.lineSpan(UNIT, 2), [20, 35]);
  assert.equal(R.pageLabel(458, "454"), "454");
  assert.equal(R.pageLabel(456, null), "[456]");
});

test("the release's estimate, as the draft states it", () => {
  const draft = { id: "machine-draft-1", kind: "draft", book: { lines: 14127, point: 480.6, bound: null } };
  assert.equal(R.estimateText(draft), "Machine draft machine-draft-1, not yet reviewed: about 481 of "
    + "14,127 lines may be wrong (3.4%, a point estimate).");
  assert.match(R.estimateText({ ...draft, kind: "release", id: "r1", book: { lines: 100, point: 2, bound: 5 } }),
    /^Release r1: about 2 of 100 .*; at most 5 \(95% upper bound\)\.$/);
  assert.equal(R.estimateText({ id: "x", kind: "release", book: null }), "Release x.");
});

const PAGE = {
  width: 2000, height: 3000, images: [[1100, 1650, "s/p1-1100.webp"], [2000, 3000, "s/p1-2000.webp"]],
  lines: {
    "p1.001": { bbox: [100, 100, 900, 150] },
    "p1.002": { bbox: [100, 160, 900, 210] },
    "p1.003": { bbox: [100, 220, 900, 270] },
    "p1.004": { bbox: [1100, 100, 1900, 150] }, // the right column's first line
    "p1.005": { bbox: [1100, 160, 1900, 210] },
  },
};

test("the scan's views: context in the line's column, a join across columns stacked", () => {
  assert.deepEqual(R.contextBoxes(PAGE, ["p1.003"], 3), [[100, 100, 900, 150], [100, 160, 900, 210],
    [100, 220, 900, 270]]);
  const pages = new Map([[1, PAGE], [2, PAGE]]);
  const one = R.groupViews([{ id: "p1.002", page: 1 }, { id: "p1.003", page: 1 }], pages);
  assert.equal(one.length, 1);
  const cols = R.groupViews([{ id: "p1.003", page: 1 }, { id: "p1.004", page: 1 }], pages);
  assert.deepEqual(cols.map((g) => g.ids), [["p1.003"], ["p1.004"]]);
  const pagesApart = R.groupViews([{ id: "p1.003", page: 1 }, { id: "p1.001", page: 2 }], pages);
  assert.equal(pagesApart.length, 2);
});

test("the opening view, zoom and the image chosen", () => {
  const v = R.openingView([[100, 100, 900, 150]], 2, 0);
  assert.deepEqual(v, { x: 100, y: -75, w: 800, h: 400 });
  const z = R.zoomAbout(v, 2, 0, 0);
  assert.deepEqual([z.x, z.y, z.w, z.h], [100, -75, 400, 200]);
  assert.deepEqual(R.reshape({ x: 0, y: 0, w: 100, h: 100 }, 2), { x: 0, y: 25, w: 100, h: 50 });
  // the whole page 600 device px wide: the small image; 800 render px 1600 px wide: the
  // full; the small one exactly when it has a pixel for each device pixel
  assert.equal(R.pickImage(PAGE.images, 2000, 600, 2000)[0], 1100);
  assert.equal(R.pickImage(PAGE.images, 2000, 1600, 800)[0], 2000);
  assert.equal(R.pickImage(PAGE.images, 2000, 1100, 2000)[0], 1100);
  assert.equal(R.pickImage(PAGE.images, 2000, 1101, 2000)[0], 2000);
});

test("embedding: the framer's origin, corrections in their own tab, no report unless configured", async () => {
  const self = {};
  self.top = self;
  self.self = self;
  assert.equal(R.embeddingOrigin(self), null);
  assert.equal(R.framedByOther(self), false);
  const framed = { top: {}, location: { origin: "https://read.example.org",
    ancestorOrigins: ["https://companion.example.org"], pathname: "/embed.html" } };
  framed.self = framed;
  assert.equal(R.embeddingOrigin(framed), "https://companion.example.org");
  assert.equal(R.framedByOther(framed), true);
  const own = { ...framed, location: { ...framed.location, ancestorOrigins: ["https://read.example.org"] } };
  own.self = own;
  assert.equal(R.framedByOther(own), false);
  const byReferrer = { top: {}, location: { origin: "https://read.example.org" },
    document: { referrer: "https://other.example.org/page?x=1" } };
  byReferrer.self = byReferrer;
  assert.equal(R.embeddingOrigin(byReferrer), "https://other.example.org");

  const u = R.correctionURL({ edition: "reading-1", unit: "p10/aaaa", view: "normalized",
    lines: [{ id: "p10.002" }, { id: "p11.001" }], r: [9, 20] }, "https://read.example.org/grabar-reader.js");
  assert.equal(u.href, "https://read.example.org/index.html?edition=reading-1&view=normalized"
    + "&correct=p10.002+p11.001&r=9-20#p10.002");

  const sent = [];
  framed.navigator = { sendBeacon: (url, body) => (sent.push([url, JSON.parse(body)]), true) };
  const eds = (report) => "data:application/json," + encodeURIComponent(JSON.stringify({
    format: R.EDITIONS_FORMAT, version: 1, current: "reading-1", data: "v/", images: "images/",
    embed_report: report, editions: [] }));
  assert.equal(await R.reportEmbed(eds(null), framed), false);
  assert.equal(sent.length, 0);
  assert.equal(await R.reportEmbed(eds("https://log.example.org/embeds"), framed), true);
  assert.deepEqual(sent, [["https://log.example.org/embeds",
    { origin: "https://companion.example.org", page: "/embed.html", edition: "reading-1" }]]);
});

// The contract with the build: on a real bundle, every reading character resolves in
// JavaScript to the line Python's segments.resolve gives (expect.json, written by
// edition/tests/test_reader_web.py), and each of its lines is on the page file it names.
const BUNDLE = process.env.GRABAR_READER_BUNDLE;
test("every character resolves to the line the build says", { skip: !BUNDLE && "no GRABAR_READER_BUNDLE" }, () => {
  const expect = JSON.parse(readFileSync(join(BUNDLE, "expect.json"), "utf8"));
  const root = join(BUNDLE, "reader", "v", expect.edition);
  const index = R.checkFile(JSON.parse(readFileSync(join(root, "index.json"), "utf8")), "index");
  const pages = new Map(readdirSync(join(root, "pages")).map((f) => {
    const p = R.checkFile(JSON.parse(readFileSync(join(root, "pages", f), "utf8")), "page");
    return [p.page, p];
  }));
  assert.equal(pages.size, index.pages.length);
  let chars = 0;
  for (const entry of index.units.filter((u) => u.file)) {
    const unit = R.checkFile(JSON.parse(readFileSync(join(root, entry.file), "utf8")), "unit");
    const at = R.charSegments(unit);
    const want = expect.units[unit.unit.id];
    assert.equal(want.length, unit.text.length, entry.id);
    for (let r = 0; r < unit.text.length; r++) {
      const [id, page] = unit.lines[unit.segments[at[r]][R.LINE]];
      if (id !== want[r]) assert.fail(`${entry.id} at ${r}: ${id}, the build says ${want[r]}`);
      const box = pages.get(page)?.lines[id];
      if (!box || box.unit !== unit.unit.id) assert.fail(`${id} isn't boxed on page ${page}`);
    }
    for (const [a, b] of R.words(unit.text, 0, unit.text.length)) {
      const ids = new Set(R.spanLines(unit, at, a, b).map((x) => x.id));
      for (let r = a; r < b; r++) if (!ids.has(want[r])) assert.fail(`${entry.id} word at ${a} lacks ${want[r]}`);
    }
    chars += unit.text.length;
  }
  assert.equal(chars, expect.characters);
});
