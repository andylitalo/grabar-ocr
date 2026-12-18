// The reader's own page (index.html): the URL picks what <grabar-reader> shows, and
// follows it. ?edition=ID&view=printed#TARGET, TARGET a unit id (p456/87affe0d65bb8eb6),
// a unit's natural key, or a line id (p458.003); no TARGET, the contents.
import "./grabar-reader.js";

const reader = document.querySelector("grabar-reader");
const LINE = /^(?:[^:\s]+:)?p\d+\.\d+$/;

function fromURL() {
  const q = new URLSearchParams(location.search);
  for (const k of ["edition", "view"]) {
    if (q.get(k)) reader.setAttribute(k, q.get(k));
  }
  let target = location.hash.slice(1);
  try {
    target = decodeURIComponent(target);
  } catch {
    // a malformed escape: the hash as it is
  }
  if (!target) {
    reader.removeAttribute("unit");
    reader.removeAttribute("line");
  } else if (LINE.test(target)) {
    reader.removeAttribute("unit");
    reader.setAttribute("line", target);
  } else {
    reader.removeAttribute("line");
    reader.setAttribute("unit", target);
  }
}

function toURL() {
  // a unit chosen in the reader (the contents, ← →) becomes the page's address
  const target = reader.getAttribute("line") || reader.getAttribute("unit") || "";
  const hash = target ? `#${target}` : "";
  if (location.hash !== encodeURI(hash) && location.hash !== hash) history.pushState(null, "", hash || location.pathname + location.search);
}

new MutationObserver(toURL).observe(reader, { attributes: true, attributeFilter: ["unit", "line"] });
window.addEventListener("hashchange", fromURL);
window.addEventListener("popstate", fromURL);
fromURL();
