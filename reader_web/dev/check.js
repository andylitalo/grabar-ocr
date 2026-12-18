// The browser check (edition/tests/test_reader_web.py): from another origin, load the
// module, show a unit, click a word, and see the scan box its lines. The result goes into
// #result as JSON, which headless Chrome's --dump-dom prints.
const READER = "{{READER}}";
const out = document.getElementById("result");
const q = new URLSearchParams(location.search);
const result = { errors: [] };
const wait = async (test, ms = 8000) => {
  const t0 = performance.now();
  while (performance.now() - t0 < ms) {
    const v = test();
    if (v) return v;
    await new Promise((r) => setTimeout(r, 50));
  }
  throw new Error(`timed out: ${test}`);
};

try {
  const mod = await import(`${READER}/grabar-reader.js`);
  result.version = mod.VERSION;
  const reader = document.createElement("grabar-reader");
  if (q.get("line")) {
    // a citation: the reader finds the line's unit, scrolls to it and marks it
    reader.setAttribute("line", q.get("line"));
    reader.setAttribute("corrections", "event");
    if (q.get("view")) reader.setAttribute("view", q.get("view"));
    document.body.append(reader);
    const sel = await wait(() => reader.shadowRoot.querySelector(".sel"));
    const r = sel.getBoundingClientRect();
    result.line = { unit: reader.shadowRoot.querySelector(".title").textContent, text: sel.textContent,
      top: Math.round(r.top), inView: r.top >= 0 && r.bottom <= innerHeight, scrollY: Math.round(scrollY),
      focusable: reader.shadowRoot.querySelectorAll(".w[tabindex='0']").length };
    // the cited line's page pill opens the scan with the line boxed; Correct this names
    // the whole line, and is off once the scan turns to another page
    const page = q.get("line").replace(/^.*p(\d+)\..*$/, "$1");
    const events = [];
    document.addEventListener("grabar-correct", (e) => events.push(e.detail));
    reader.shadowRoot.querySelector(`.pill[data-page="${page}"]`).click();
    const scan = reader.shadowRoot.querySelector("grabar-scan");
    await wait(() => scan.shadowRoot.querySelector("polygon.box"));
    const correct = reader.shadowRoot.querySelector(".panel-bar button:nth-child(2)");
    await wait(() => !correct.disabled);
    correct.click();
    result.correct = events.map((d) => ({ lines: d.lines.map((l) => l.id), text: d.text }));
    scan.shadowRoot.querySelector("button[data-act=next]").click();
    await wait(() => correct.disabled);
    result.correct_after_turn = correct.disabled;
    // the keyboard: the one tab stop moves to the next word
    const stop = reader.shadowRoot.querySelector(".w[tabindex='0']");
    stop.focus();
    stop.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, composed: true }));
    const now = reader.shadowRoot.activeElement;
    result.keyboard = { moved: now !== stop && now?.classList.contains("w"),
      stops: reader.shadowRoot.querySelectorAll(".w[tabindex='0']").length, word: now?.textContent };
    // Enter on a word opens the scan and moves the focus into it (Back to the text)
    now.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, composed: true }));
    await wait(() => reader.shadowRoot.querySelector("grabar-scan").shadowRoot.querySelector("polygon.box"));
    const active = reader.shadowRoot.activeElement;
    result.keyboard.enter = { document: document.activeElement === reader,
      focus: active?.textContent || null, wordKeepsStop: now.getAttribute("tabindex") === "0" };
    throw null; // done
  }
  reader.setAttribute("unit", q.get("unit"));
  reader.setAttribute("corrections", "event");
  const events = [];
  for (const n of ["grabar-word", "grabar-line", "grabar-correct", "grabar-error"]) {
    document.addEventListener(n, (e) => events.push([n, e.detail]));
  }
  document.body.append(reader);
  const root = reader.shadowRoot;
  await wait(() => root.querySelector(".w"));
  result.words = root.querySelectorAll(".w").length;
  result.pills = [...root.querySelectorAll(".pill")].map((p) => p.textContent);
  result.credit = root.querySelector("footer").textContent;
  // a word: the one the test names by its text, else the first
  const want = q.get("word");
  const w = [...root.querySelectorAll(".w")].find((x) => !want || x.textContent === want);
  w.click();
  await wait(() => events.some(([n]) => n === "grabar-line"));
  const word = events.find(([n]) => n === "grabar-word")[1];
  result.word = { text: word.text, r: word.r, lines: word.lines.map((l) => l.id) };
  const line = events.find(([n]) => n === "grabar-line")[1];
  result.line_images = line.lines.map((l) => l.images.map((i) => i[2]));
  const scan = root.querySelector("grabar-scan");
  await wait(() => scan.shadowRoot.querySelector("polygon.box"));
  result.boxes = scan.shadowRoot.querySelectorAll("polygon.box").length;
  result.views = scan.shadowRoot.querySelectorAll("svg").length;
  const href = await wait(() => scan.shadowRoot.querySelector("image").getAttribute("href"));
  result.image = href;
  const img = await fetch(href, { mode: "cors" });
  result.image_cors = img.ok;
  result.viewbox = scan.shadowRoot.querySelector("svg").getAttribute("viewBox");
  root.querySelector("button[data-view=printed]").click();
  await wait(() => root.querySelector(".ln"));
  result.printed_lines = root.querySelectorAll(".ln").length;
  root.querySelector(".panel-bar button:nth-child(2)").click(); // Correct this
  result.correct = events.find(([n]) => n === "grabar-correct")?.[1]?.lines?.map((l) => l.id) || null;
  result.errors = events.filter(([n]) => n === "grabar-error").map(([, d]) => d.message);
} catch (e) {
  if (e !== null) result.errors.push(String(e && e.stack || e));
}
out.textContent = JSON.stringify(result);
