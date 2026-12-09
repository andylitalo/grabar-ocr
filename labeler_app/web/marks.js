// A changed span marked, shared by the labeling screen (app.js: the readings, the
// practice feedback and the end-of-page reveal) and the admin page (admin.js: its plants
// and practice attempts). A module file served from
// the site, as the CSP asks (no inline script).
//
// The accents ՛ ՜ ՞ sit over the letter before them: the bundled font kerns that letter
// back under them, so a mark's box on the accent lies over the letter. A changed span
// that starts with one marks those accents `mark.sign` (app.css, admin.css: the accent in
// the highlight color on a see-through tint), and the rest as any other change.
export const SIGNS = /^[՛՜՞]+/;

export function markSpan(span) {
  // A changed span as `<mark>`s: its leading accents (SIGNS) apart as `mark.sign`.
  const lead = span.match(SIGNS)?.[0] ?? "";
  const out = [];
  for (const [part, cls] of [[lead, "sign"], [span.slice(lead.length), ""]]) {
    if (!part) continue;
    const m = document.createElement("mark");
    if (cls) m.className = cls;
    m.textContent = part;
    out.push(m);
  }
  return out;
}

export function marked(text, pos, span) {
  // `text` with the changed span marked (a caret where something was left out), set large
  // in the bundled Armenian font.
  const out = document.createElement("div");
  out.className = "armenian";
  out.append(text.slice(0, pos), ...markSpan(span || "‸"), text.slice(pos + (span || "").length));
  return out;
}

export function withMarks(text, spans) {
  // `text` as nodes, each `[start, end)` of `spans` (in order, apart) marked: a reading's
  // differences from the others, or a practice save's from the key. An empty span is a
  // caret where something was left out, as `marked` shows one; a third item, a class on
  // the span's marks (`extra`: letters the key doesn't have).
  const out = [];
  let at = 0;
  for (const [a, b, cls] of spans) {
    const marks = markSpan(a === b ? "‸" : text.slice(a, b));
    if (cls) for (const m of marks) m.classList.add(cls);
    out.push(text.slice(at, a), ...marks);
    at = b;
  }
  out.push(text.slice(at));
  return out;
}
