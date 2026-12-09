// A line cut from its page image, and the page image loaded, shared by the labeling screen
// (app.js: the line image, the end-of-page reveal's plants, the context view's outline)
// and the admin page (admin.js: the typo queue's lines). A module file served from the site, as the CSP asks
// (no inline script).
//
// The line image (maintainer, 2026-12-05): the line's bbox and LINE_PAD px of page around
// it, the pixels outside its polygon white, as dev/line_review/crops.py's line_crop cuts
// the engines' crops. No line is drawn above LINE_MAX_SCALE times the page image's size.
export const LINE_PAD = 6;
export const LINE_MAX_SCALE = 3;

export function viewFor(c, bbox, maxHeight, typicalW = null) {
  // A line's view on canvas c, as {s, r, ox, oy, w, h} (canvas = (page - o) * s in CSS
  // px; r the bitmap's pixel ratio; w, h the box and its LINE_PAD in page px): as wide as
  // the canvas's row, at most maxHeight CSS px tall and LINE_MAX_SCALE times the page
  // image's size, and with `typicalW` (the page's typical line width) no larger than the
  // scale that fits that line to the row. Sets the bitmap at the device's pixel ratio,
  // only when its size changes (setting it clears the canvas): app.css sets the width,
  // the bitmap's aspect ratio the height. The label screen's line image, and the reveal's.
  const r = window.devicePixelRatio || 1;
  const [x1, y1, x2, y2] = bbox;
  const w = x2 - x1 + 2 * LINE_PAD, h = Math.max(1, y2 - y1) + 2 * LINE_PAD;
  const cw = c.clientWidth || c.parentElement.clientWidth;
  const page = typicalW ? cw / (typicalW + 2 * LINE_PAD) : Infinity;
  const s = Math.min(cw / w, maxHeight / h, LINE_MAX_SCALE, page);
  const bw = Math.round(cw * r), bh = Math.round(h * s * r);
  if (c.width !== bw || c.height !== bh) {
    c.width = bw;
    c.height = bh;
  }
  return { s, r, ox: x1 - LINE_PAD, oy: y1 - LINE_PAD, w, h };
}

export function outline(g, boundary, v) {
  g.beginPath();
  boundary.forEach(([x, y], i) => {
    const px = (x - v.ox) * v.s, py = (y - v.oy) * v.s;
    if (i) g.lineTo(px, py); else g.moveTo(px, py);
  });
  g.closePath();
}

export function cutLine(c, boundary, v, img) {
  // On canvas c, white, then the box and its pad of view v ({s, r, ox, oy, w, h}) cut from
  // the page image along the line's polygon: the line image, and a reveal's plant lines.
  const g = c.getContext("2d");
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = "#fff";
  g.fillRect(0, 0, c.width, c.height);
  if (!img || !v || !boundary) return;
  g.setTransform(v.r, 0, 0, v.r, 0, 0); // the ratio that sized the bitmap
  g.save();
  outline(g, boundary, v);
  g.clip();
  g.imageSmoothingQuality = "high";
  // only the box and its pad, cut from the page image
  const sx = Math.max(0, v.ox), sy = Math.max(0, v.oy);
  const sw = Math.min(img.width, v.ox + v.w) - sx, sh = Math.min(img.height, v.oy + v.h) - sy;
  if (sw > 0 && sh > 0) {
    g.drawImage(img, sx, sy, sw, sh, (sx - v.ox) * v.s, (sy - v.oy) * v.s, sw * v.s, sh * v.s);
  }
  g.restore();
}

export async function loadImage(url, headers) {
  // A page image from its route, sent with `headers` (the ID token, or the dev stub's):
  // in the cloud the server answers with a signed URL for the bucket's object ({url,
  // expires}), stable for half an hour so the browser's cache can reuse it, and the image
  // loads from there without the token; locally it sends the file. null when the route
  // refuses; throws when the network or the decoding fails. The canvas only draws the
  // image, never reads its pixels, so it needs no CORS.
  const r = await fetch(url, { headers });
  if (!r.ok) return null;
  const img = new Image();
  const json = (r.headers.get("content-type") || "").startsWith("application/json");
  img.src = json ? (await r.json()).url : URL.createObjectURL(await r.blob());
  await img.decode();
  return img;
}
