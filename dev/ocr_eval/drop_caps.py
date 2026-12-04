"""Drop-cap lines: find the capital in a line crop and cut the ``scaled`` crop the engines read.

On a line that opens with a drop capital, the crop holds the whole capital, so the engines
read the text at a fraction of its size (Phase 11, "Drop-cap lines"; the measurements are in
``experiments/drop_caps/README.md``). Every line in the drop-cap list
(``common.DROP_CAPS``, ``data/drop_caps/<layout>.jsonl``) is read instead from its ``scaled``
crop: the capital whitened, the crop cut to the body text's rows, and the capital shrunk to
the body's capital height and set in front, so the line keeps its first letter.

The list names each line's region and its capital's box (``cap_box``, in
``crops.line_crop`` pixels) as the sweep found it (``experiments/drop_caps/sweep.py``). The
cut grows the capital again from the crop's ink, the way the sweep did (``capital``), and
refuses a line whose capital no longer comes out at that box: the list is stale, or the
render or the line changed.

Needs OpenCV and NumPy (the repo venv): crops are cut by ``export_crops --drop-caps``, and
the engine runners only read them (``common.crop_path(region, "scaled")``).
"""

from __future__ import annotations

import statistics

# Detection. A drop cap is the tallest blob in the left LEFT share of the crop, at least
# CAP_RATIO times the text band (median blob top to median blob bottom, about the
# x-height). A letter with an ascender and a descender is about 2.6 bands; the shortest
# real drop caps found are 3.2.
CAP_RATIO = 3.0
LEFT = 0.25
MIN_AREA = 30  # px; smaller blobs are dust
INK = 140      # grey level below which a pixel is ink
PAD = 6        # px kept around the body text
GAP = 8        # px left where the capital's empty columns are closed up
SEEDS = 3      # the left quarter's tallest blobs each tried as the capital's seed
STROKE = 0.6   # a tall blob is a capital stroke at this share of the seed's height. Body
               # letters (կ, ի) reach 0.506-0.556 of it; the lowest stroke only this clause
               # joins (Վ's first) 0.62. Չ's hook (p469.016, 0.50) joins as off-band ink
               # once the foot has joined.


class StaleCapital(ValueError):
    """The capital grown from a line's crop isn't at the box its list entry records."""


def blobs_of(img):
    """The crop's ink blobs (label image, ``{label: (x, y, w, h)}``) and its text band's
    top and bottom (median blob top and bottom), or None if it has too little ink."""
    import cv2
    import numpy as np

    a = np.asarray(img)
    n, lab, st, _ = cv2.connectedComponentsWithStats((a < INK).astype(np.uint8), connectivity=8)
    blobs = {i: tuple(int(v) for v in st[i][:4]) for i in range(1, n) if st[i][4] >= MIN_AREA}
    if len(blobs) < 3:
        return None
    mt = statistics.median(y for _, y, _, _ in blobs.values())
    mb = statistics.median(y + h for _, y, _, h in blobs.values())
    if mb - mt <= 0:
        return None
    return lab, blobs, mt, mb


def find_cap(img):
    """The drop cap in a line crop, or None: its pixel mask and box, the body's pixel mask,
    rows and ink columns, and the text band. Grown from the tallest blob in the left
    quarter, if it is at least ``CAP_RATIO`` bands tall (the sweep's rule A)."""
    got = blobs_of(img)
    if got is None:
        return None
    lab, blobs, mt, mb = got
    band = mb - mt
    left = [i for i, b in blobs.items() if b[0] + b[2] / 2 < LEFT * img.width]
    if not left:
        return None
    top = max(left, key=lambda i: blobs[i][3])
    if blobs[top][3] < CAP_RATIO * band:
        return None
    return grow_cap(img, lab, blobs, mt, mb, top)


def best_cap(img):
    """The tallest capital (in text bands, to 2 decimals; the first on a tie) grown from any
    of the left quarter's ``SEEDS`` tallest blobs, with no height threshold, or None. Not
    only from the tallest blob, as ``find_cap`` does: a Հ's bar is shorter than its height
    with the dot. The sweep's rules B to E take their capital from here."""
    got = blobs_of(img)
    if got is None:
        return None
    lab, blobs, mt, mb = got
    band = mb - mt
    left = sorted((i for i, b in blobs.items() if b[0] + b[2] / 2 < LEFT * img.width),
                  key=lambda i: -blobs[i][3])[:SEEDS]
    best, best_bands = None, None
    for k, i in enumerate(left):
        cap = grow_cap(img, lab, blobs, mt, mb, i)
        if cap is None:
            continue
        y1, y2 = cap["cap_box"][1], cap["cap_box"][3]
        bands = round((y2 - y1) / band, 2)
        if best is None or bands > best_bands:
            best, best_bands = {**cap, "seed": k}, bands
    return best


def grow_cap(img, lab, blobs: dict, mt: float, mb: float, top: int):
    """The capital grown from blob ``top`` (see ``find_cap``), or None."""
    import numpy as np

    a = np.asarray(img)
    W = a.shape[1]
    band = mb - mt
    # The capital's other pieces (a Շ's hook and foot, a decorated swash, Ա's second
    # stroke), grown until nothing more joins: the window follows the capital as it grows,
    # but never reaches far into the text (accents above it would chain).
    caps, cw = {top}, blobs[top][2]
    limit = blobs[top][0] + 3.5 * cw
    changed = True
    while changed:
        changed = False
        cx1 = min(blobs[k][0] for k in caps)
        cx2 = max(blobs[k][0] + blobs[k][2] for k in caps)
        for i, (x, y, w, h) in blobs.items():
            if i in caps:
                continue
            off_band = not (mt - 0.3 * band <= y + h / 2 <= mb + 0.3 * band)
            near = cx1 - 0.3 * cw <= x + w / 2 <= min(cx2 + cw, limit)
            stroke = h >= max(STROKE * blobs[top][3], 2.8 * band) and x + w / 2 <= cx2 + 1.2 * cw
            if (off_band and near) or stroke:
                caps.add(i)
                changed = True
    cap_mask = np.isin(lab, list(caps))
    # A capital touching the first letters is one blob with them: it is capital only up to
    # its last column that reaches outside the text band (with room for ascenders and
    # descenders); the rest of that blob is body text.
    outside = cap_mask.copy()
    outside[max(0, int(mt - 0.6 * band)):max(0, int(mb + 0.6 * band))] = False
    reach = outside.any(axis=0)
    end = int(np.nonzero(reach)[0].max()) + 1 if reach.any() else W
    spill = cap_mask.copy()
    spill[:, :end] = False
    cap_mask[:, end:] = False
    body_mask = np.isin(lab, [i for i in blobs if i not in caps]) | spill
    if not body_mask.any() or not cap_mask.any():
        return None
    rows = np.nonzero(body_mask.any(axis=1))[0]
    ys, xs = np.nonzero(cap_mask)
    return {"cap_mask": cap_mask, "body_mask": body_mask, "band": float(band), "baseline": float(mb),
            "cap_box": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1),
            "body_rows": (int(rows.min()), int(rows.max()) + 1)}


def variants(img, cap: dict):
    """(blank, body, scaled) crops: the capital whitened in place, crop otherwise unchanged;
    the capital whitened, its empty columns closed up to GAP px and the crop cut to the body
    text's rows; and the same with the capital scaled to the body's capital height (top of the body's
    ink to its baseline) set in the gap."""
    import cv2
    import numpy as np
    from PIL import Image

    a = np.asarray(img).copy()
    halo = cv2.dilate(cap["cap_mask"].astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2)
    a[halo.astype(bool) & ~cap["body_mask"]] = 255  # the capital and its grey edge
    blank = Image.fromarray(a.copy())
    W, H = img.size
    y1, y2 = cap["body_rows"]
    r1, r2 = max(0, y1 - PAD), min(H, y2 + PAD)
    cx1, cy1, cx2, cy2 = cap["cap_box"]
    cols = cap["body_mask"].any(axis=0)
    # close up only empty columns: the run around the capital's left edge with no body ink
    g1, g2 = cx1, cx1
    while g1 > 0 and not cols[g1 - 1]:
        g1 -= 1
    while g2 < W and not cols[g2]:
        g2 += 1
    left, right = a[r1:r2, :g1], a[r1:r2, g2:]
    gap = np.full((r2 - r1, GAP), 255, np.uint8)

    glyph = np.asarray(img)[cy1:cy2, cx1:cx2].copy()
    glyph[~cap["cap_mask"][cy1:cy2, cx1:cx2]] = 255
    th = max(1, round(cap["baseline"] - y1))
    small = Image.fromarray(glyph).resize((max(1, round(glyph.shape[1] * th / glyph.shape[0])), th),
                                          Image.LANCZOS)
    cap_col = np.full((r2 - r1, small.width), 255, np.uint8)
    cap_col[y1 - r1:y1 - r1 + th] = np.asarray(small)[:(r2 - r1) - (y1 - r1)]

    def trim(parts):
        x = np.hstack([p for p in parts if p.shape[1]])
        ink = np.nonzero((x < INK).any(axis=0))[0]
        return Image.fromarray(x[:, max(0, ink.min() - PAD):ink.max() + 1 + PAD] if len(ink) else x)

    return blank, trim([left, gap, right]), trim([left, gap, cap_col, gap, right])


def capital(img, entry: dict) -> dict:
    """The capital of ``entry`` (a drop-cap list record) in its line's crop ``img``, grown
    the way the sweep found it: ``find_cap`` for rule A, ``best_cap`` for the others.
    Raises ``StaleCapital`` unless it comes out at the entry's ``cap_box``."""
    cap = find_cap(img) if entry["rule"] == "A" else best_cap(img)
    got = list(cap["cap_box"]) if cap else None
    if got != list(entry["cap_box"]):
        raise StaleCapital(f"{entry['id']} ({entry['region']}): the capital grows to {got}, "
                           f"the list has {entry['cap_box']}; rerun the sweep "
                           "(experiments/drop_caps/sweep.py features, then detect)")
    return cap


def scaled_crop(img, entry: dict):
    """The ``scaled`` crop of a listed line, from its ``crops.line_crop`` ``img``."""
    return variants(img, capital(img, entry))[2]
