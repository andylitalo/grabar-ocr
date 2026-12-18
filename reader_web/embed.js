// The iframe page (embed.html), for hosts that want no script: its query gives
// <grabar-reader>'s attributes, e.g. embed.html?unit=p456/87affe0d65bb8eb6&view=printed
// or embed.html?line=p458.003. Who may frame it: firebase.json's frame-ancestors.
import { reportEmbed } from "./grabar-reader.js";

const reader = document.querySelector("grabar-reader");
const q = new URLSearchParams(location.search);
for (const k of ["edition", "unit", "line", "view", "translation", "scan", "corrections"]) {
  if (q.has(k)) reader.setAttribute(k, q.get(k));
}

// which site frames this page, to editions.json's embed_report (off while it is null)
reportEmbed().catch(() => {});
