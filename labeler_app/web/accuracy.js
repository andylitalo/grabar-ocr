// The admins' accuracy panel (maintainer, 2026-12-08), on the admin page's Overview since
// the UX redesign (maintainer, 2026-12-23: D3): GET /api/admin/accuracy drawn into the
// markup admin.html holds (the tiles, the pie, the groups, the release bars). A module of
// its own, as the panel moved from home's app.js; its styles and colours in chrome.css.
import { $ } from "./chrome.js";

// The accuracy panel's kinds of line, in the server's order (labeler.accuracy.KINDS); each
// takes its colour from chrome.css (.acc-k0 to .acc-k6, a fixed order, never cycled).
const ACC_KINDS = [
  ["consensus_machine", "Consensus: machine text, not audited"],
  ["flagged_machine", "Flagged: machine text, not yet reviewed"],
  ["consensus_audited", "Consensus: checked in the audit"],
  ["flagged_reviewed", "Flagged: reviewed once"],
  ["settled", "Two passes agree, or decided"],
  ["waiting", "Waiting for a decision"],
  ["practice", "Practice pages: the answer key"],
];
const STEP_NAMES = { now: "already passed" };

export async function accuracyPanel(api, bookId = null) {
  // Admins: GET /api/admin/accuracy (maintainer, 2026-12-08): the book's estimate as the
  // export computes it, a pie of the kinds of line, and the team's lines to each bar.
  // Aggregates only. Shown only once its numbers are in; a failure says so quietly.
  // `api`: the page's own fetch, which signs the request; `bookId`: the book the page
  // shows. The section's summary carries the key numbers, so it says something folded
  // (D4).
  let r;
  try {
    r = await api(`/api/admin/accuracy${bookId ? `?book=${encodeURIComponent(bookId)}` : ""}`);
  } catch (e) {
    r = { status: 0 };
  }
  if (r.status !== 200) {
    $("acc-note").hidden = false;
    $("acc-sum").textContent = "not available right now";
    return;
  }
  const d = r.data;
  const pct = (x, digits = 1) => `${(100 * x).toFixed(digits)}%`;
  // a lower bound never rounds up: 147 of 14,127 wrong is 98.96% right, shown 98.9%
  const pctFloor = (x, digits = 1) => {
    const scale = 10 ** digits;
    return `${(Math.floor(100 * x * scale + 1e-9) / scale).toFixed(digits)}%`;
  };
  const num = (x) => (x == null ? "–" : Number(x).toLocaleString());
  $("accuracy-card").hidden = false;
  $("acc-asof").textContent = `as of ${new Date(d.as_of).toLocaleString()}`;

  const cert = d.certainty;
  const book = cert ? cert.book : null;
  // the live point estimate; while it is missing, the machine draft's, labelled rough
  // (the machine text before review, at the stage-0 rates; maintainer, 2026-12-08)
  const rough = d.machine && d.machine.point != null ? d.machine : null;
  if (book && book.point != null) {
    $("acc-point").textContent = pct(1 - book.point / book.lines);
    $("acc-point-label").textContent = "of lines right (point estimate)";
    $("acc-point-note").textContent =
      `about ${num(Math.round(book.point))} of ${num(book.lines)} lines wrong`;
  } else if (rough) {
    $("acc-point").textContent = `≈${pct(1 - rough.point / rough.lines)}`;
    $("acc-point-label").textContent = "of lines right (rough)";
    $("acc-point-note").textContent = "rough: the machine text before review, from the "
      + "sample checked before R0; "
      + `about ${num(Math.round(rough.point))} of ${num(rough.lines)} lines wrong`;
  } else {
    $("acc-point").textContent = "–";
    $("acc-point-label").textContent = "of lines right (point estimate)";
    $("acc-point-note").textContent = "not known yet";
  }
  $("acc-lower").textContent = book && book.bound != null
    ? pctFloor(1 - book.bound / book.lines) : "–";
  $("acc-lower-note").textContent = book && book.bound != null
    ? `at most ${num(book.bound)} lines wrong` + (book.bar ? `; release bar ${book.bar} passed` : "")
    : "no 95% bound yet: see below";
  const cr = cert ? cert.catch_rate : null;
  if (cr) {
    const caught = cr.single.caught + cr.multi.caught;
    const plants = cr.single.plants + cr.multi.plants;
    $("acc-catch").textContent = plants ? pct(caught / plants, 0) : "–";
    $("acc-catch-note").textContent = `${caught} of ${plants}: one option ${cr.single.caught}`
      + ` of ${cr.single.plants}, several ${cr.multi.caught} of ${cr.multi.plants}`;
  } else {
    $("acc-catch").textContent = "–";
    $("acc-catch-note").textContent = "";
  }

  // a book whose release bar counts letters (the Ճաշոց's; maintainer, 2026-12-23): its
  // figures, the catch rate's too, are counted on letters, and the exact text's is said beside it
  if (cert && cert.counted_on === "letters") {
    const exact = cert.exact.book;
    const exactPoint = book && book.point != null ? exact.point
      : rough ? d.machine.exact.point : null;
    $("acc-point-label").textContent += ", counted on letters";
    if (exactPoint != null) {
      $("acc-point-note").textContent += `; the exact text: about ${num(Math.round(exactPoint))}`;
    }
    $("acc-lower-note").textContent += exact.bound != null
      ? `; the exact text: at most ${num(exact.bound)}` : "";
    // the people's catch rates and the plant-miss alert (GET /api/admin/stats) count every
    // plant: only this tile's is on letters
    if (cr) {
      $("acc-catch-note").textContent += " (the plants that change letters only; each "
        + "person's catch rate and the plant-miss alert count every plant)";
    }
  }

  // the summary: the first tile's number and what it is, and the catch rate
  const sum = [`${$("acc-point").textContent} ${$("acc-point-label").textContent}`];
  if ($("acc-catch").textContent !== "–") sum.push(`${$("acc-catch").textContent} of planted mistakes found`);
  $("acc-sum").textContent = sum.join(" · ");

  // the pie and its table: every kind named, with its count and share
  const counts = Object.fromEntries(d.categories.map((c) => [c.key, c.lines]));
  const total = d.lines || 1;
  const svg = $("acc-pie");
  svg.querySelectorAll("path").forEach((el) => el.remove());
  const tbody = $("acc-kinds");
  tbody.replaceChildren();
  let angle = -Math.PI / 2;
  ACC_KINDS.forEach(([key, label], k) => {
    const n = counts[key] || 0;
    const tr = document.createElement("tr");
    const sw = document.createElement("span");
    sw.className = `acc-swatch acc-k${k}`;
    const cells = [sw, label, num(n), pct(n / total)];
    cells.forEach((v, i) => {
      const td = document.createElement("td");
      if (i >= 2) td.className = "num";
      if (v instanceof Node) td.append(v); else td.textContent = v;
      tr.append(td);
    });
    tbody.append(tr);
    if (!n) return;
    const sweep = (2 * Math.PI * n) / total;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    if (n === total) {
      path.setAttribute("d", "M 0 -1 A 1 1 0 1 1 0 1 A 1 1 0 1 1 0 -1 Z");
    } else {
      const [x0, y0] = [Math.cos(angle), Math.sin(angle)];
      const [x1, y1] = [Math.cos(angle + sweep), Math.sin(angle + sweep)];
      const large = sweep > Math.PI ? 1 : 0;
      path.setAttribute("d", `M 0 0 L ${x0} ${y0} A 1 1 0 ${large} 1 ${x1} ${y1} Z`);
    }
    path.setAttribute("class", `acc-k${k}`);
    const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = `${label}: ${num(n)} lines (${pct(n / total)})`;
    path.append(title);
    svg.append(path);
    angle += sweep;
  });

  // the estimate per group, as certainty.json has it; a book counted on letters says so,
  // with the exact text's point and bound beside each group's
  const letters = cert && cert.counted_on === "letters";
  const groups = $("acc-groups");
  groups.replaceChildren();
  if (cert) {
    for (const [name, g] of Object.entries(cert.groups)) {
      let basis = g.look ? `the audit at ${pct(g.look.share, 0)}`
        : name === "consensus" ? "stage 0 (typed lines)" : "stage 0 and pass A";
      if (letters) {
        const e = cert.exact.groups[name];
        basis += `, counted on letters (the exact text: ${e.point == null ? "–" : num(e.point)}`
          + ` / ${e.bound == null ? "–" : num(e.bound)})`;
      }
      const tr = document.createElement("tr");
      for (const [v, cls] of [[name === "consensus" ? "Consensus" : "Flagged", ""],
        [num(g.lines), "num"], [g.point == null ? "–" : num(g.point), "num"],
        [g.bound == null ? "–" : num(g.bound), "num"], [basis, ""]]) {
        const td = document.createElement("td");
        td.className = cls;
        td.textContent = v;
        tr.append(td);
      }
      groups.append(tr);
    }
  }

  // the team's lines to each release bar: bound ≤ 1%, 0.5%, 0.1% of the book's lines
  const bars = $("acc-bars");
  bars.replaceChildren();
  const proj = d.projection;
  for (const b of proj ? proj.bars : []) {
    const right = (100 - parseFloat(b.bar)).toFixed(1).replace(/\.0$/, "");
    const tr = document.createElement("tr");
    for (const [v, cls] of [[`${right}% right (bound ≤ ${b.bar} wrong)`, ""],
      [b.lines == null ? "not in this cycle" : num(b.lines), "num"],
      [b.at_step == null ? "a second audit cycle" : STEP_NAMES[b.at_step] || b.at_step, ""]]) {
      const td = document.createElement("td");
      td.className = cls;
      td.textContent = v;
      tr.append(td);
    }
    bars.append(tr);
  }
  const share = proj && proj.inputs.letters_share;
  $("acc-assume").textContent = proj
    ? (letters ? "Counted on letters. " : "")
      + `A projection, not a promise: it assumes ${num(proj.inputs.consensus_wrong)} wrong consensus lines `
      + `(${proj.inputs.wrong_from.consensus}), `
      + `${num(proj.inputs.flagged_after_b)} flagged lines left wrong after pass B `
      + `(${proj.inputs.wrong_from.flagged}), a catch rate of `
      + `${pct(proj.inputs.catch.single, 0)} on one option and `
      + `${pct(proj.inputs.catch.multi, 0)} on several`
      + (share ? ` (on the plants that change letters, ${pct(share.single, 0)} and `
        + `${pct(share.multi, 0)} of those to come)` : "")
      + ", and the plan's order of rounds. "
      + `${num(proj.checked)} lines checked so far.`
    : "";
  const ul = $("acc-missing");
  ul.replaceChildren();
  for (const m of d.missing) {
    const li = document.createElement("li");
    li.textContent = m;
    ul.append(li);
  }
}
