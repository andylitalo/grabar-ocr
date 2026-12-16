"""Local review pages for step 3 (Phase 13, "Gate", joins): the candidate sheet the
maintainer rules on, and the gate's sample with the paragraph overlays. Plain HTML files
opened from disk: the page images are the local renders (``--renders``, e.g.
``dev/kraken_review/data`` with ``page_<N>/render.png``), cropped by CSS, so nothing is
copied or published. Answers and rulings are saved by a button as a JSON-lines file.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from .build import Edition

SCALE = 0.5  # crops at half the render's pixels
PAGE_SCALE = 0.3  # whole pages in the paragraph overlays

_STYLE = """
body{font:15px/1.45 system-ui,sans-serif;margin:1.5em;max-width:1100px}
h1{font-size:1.4em}h2{font-size:1.15em;margin-top:2em;border-bottom:1px solid #ccc}
.item{border:1px solid #ddd;border-radius:6px;padding:.6em .8em;margin:.8em 0}
.item.done{background:#f3f8f3}
.crop{position:relative;overflow:hidden;background-repeat:no-repeat;border:1px solid #bbb;
  margin:.3em 0}
.box{position:absolute;border:2px solid #d22;box-sizing:border-box}
.text{font-family:serif;font-size:1.1em}.id{color:#666;font-size:.85em}
.page{position:relative;display:inline-block;background-repeat:no-repeat;margin:.5em;
  border:1px solid #bbb}
.page .b{position:absolute;box-sizing:border-box;border:1px solid #999}
.page .para{border:3px solid #d22}.page .join{border:2px solid #2a2}
.page .space{border:1px solid #aaa}
label{margin-right:1em}input[type=text]{width:16em}
#bar{position:sticky;top:0;background:#fff;padding:.5em 0;border-bottom:1px solid #ccc}
"""


def _esc(s: object) -> str:
    return html.escape(str(s))


def _render(renders: Path | None, page: int) -> Path | None:
    if renders is None:
        return None
    p = renders / f"page_{page}" / "render.png"
    return p if p.exists() else None


def crop(ed: Edition, renders: Path | None, line_id: str) -> str:
    """The line boxed, with about a line of context above and below."""
    ln = ed.layout.lines[line_id]
    img = _render(renders, ln.page)
    if img is None:
        return '<div class="id">(no render)</div>'
    page = ed.layout.pages[ln.page]
    x0, y0, x1, y1 = ed.box(line_id).bbox
    h = y1 - y0
    cx0, cy0 = max(0.0, x0 - 40), max(0.0, y0 - h)
    cx1, cy1 = min(page.render_w, x1 + 40), min(page.render_h, y1 + h)
    s = SCALE
    style = (f"width:{(cx1 - cx0) * s:.0f}px;height:{(cy1 - cy0) * s:.0f}px;"
             f"background-image:url('{img.resolve().as_uri()}');"
             f"background-size:{page.render_w * s:.0f}px {page.render_h * s:.0f}px;"
             f"background-position:{-cx0 * s:.0f}px {-cy0 * s:.0f}px")
    box = (f"left:{(x0 - cx0) * s:.0f}px;top:{(y0 - cy0) * s:.0f}px;"
           f"width:{(x1 - x0) * s:.0f}px;height:{(y1 - y0) * s:.0f}px")
    return f'<div class="crop" style="{style}"><div class="box" style="{box}"></div></div>'


def _pair(ed: Edition, renders: Path | None, p: str, n: str) -> str:
    text = ed.release.text
    out = []
    for lid in (p, n):
        page = ed.layout.lines[lid].page
        out.append(f'<div class="id">{_esc(lid)} (page {page})</div>'
                   f'<div class="text">{_esc(text(lid))}</div>{crop(ed, renders, lid)}')
    return "".join(out)


def _page(title: str, intro: str, body: str, script: str) -> str:
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{_esc(title)}"
            f"</title><style>{_STYLE}</style></head><body><h1>{_esc(title)}</h1>{intro}{body}"
            f"<script>{script}</script></body></html>\n")


_DOWNLOAD_JS = """
function download(name, rows){
  const blob=new Blob(rows.map(r=>JSON.stringify(r)+"\\n"),{type:"application/jsonl"});
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;a.click();
}
function today(){return new Date().toISOString().slice(0,10)}
document.addEventListener("change",e=>{const it=e.target.closest(".item");
  if(it&&it.querySelector("input[type=radio]:checked"))it.classList.add("done")});
"""


def candidates_page(ed: Edition, renders: Path | None, rows: list[dict], notes: dict) -> str:
    """The sheet of unconfirmed joins, by group, each with a ruling to choose."""
    order = ["misread", "schwa", "compound", "other"]
    body = []
    for g in order:
        items = [r for r in rows if r["group"] == g]
        if not items:
            continue
        body.append(f"<h2>{_esc(g)} ({len(items)}): {_esc(notes[g])}</h2>")
        if g == "schwa":
            body.append("<p>Proposed: <b>join</b> with the reading written whole elsewhere "
                        "(the line-break ը dropped). Check the reading against the crop.</p>")
        if g == "misread":
            body.append("<p>Ruled <b>keep</b> by default (maintainer, 2026-12-16, C2): the "
                        "line stays as printed here and goes to the labeler for correction."
                        "</p>")
        for r in items:
            i = r["n"]
            # misread: the maintainer's ruling (C2); schwa: the attested reading, proposed
            default = {"misread": "keep", "schwa": "join"}.get(g, "")
            scope = "token" if g in ("misread", "other") else "form"
            radios = "".join(
                f"<label><input type=radio name=a{i} value={a}"
                f"{' checked' if a == default else ''}> {a}</label>"
                for a in ("join", "compound", "keep"))
            body.append(
                f"<div class='item{' done' if default else ''}' data-n='{i}' "
                f"data-line='{_esc(r['line'])}' data-quoted='{_esc(r['quoted'])}'>"
                f"<div><b class='text'>{_esc(r['quoted'])}</b> "
                f"<span class='id'>#{i} · {_esc(r['line'])} → {_esc(r['next'])}</span></div>"
                f"{_pair(ed, renders, r['line'], r['next'])}"
                f"<div>{radios} reading: <input type=text name=reading "
                f"value='{_esc(r.get('proposed') or '')}' placeholder='only for join'> "
                f"<label><input type=radio name=s{i} value=form"
                f"{' checked' if scope == 'form' else ''}> every {_esc(r['quoted'])}</label>"
                f"<label><input type=radio name=s{i} value=token"
                f"{' checked' if scope == 'token' else ''}> this line only</label> "
                f"note: <input type=text name=note></div></div>")
    intro = (
        "<div id=bar><button onclick='save()'>Download rulings</button> "
        "<span class=id>Choose join, compound or keep for each; a join with a reading drops "
        "the line-break ը. Rows left unchosen are not saved. Send the file back to be "
        "added to data/edition/joins.jsonl.</span></div>"
        f"<p>{len(rows)} line-end hyphens whose joined word is written whole nowhere else "
        "in the book (or the Bible, when it was read). Every other hyphen is joined by "
        "default, and the gate samples those.</p>")
    script = _DOWNLOAD_JS + """
function save(){const rows=[],seen=new Set();
 for(const it of document.querySelectorAll(".item")){
  const a=it.querySelector("input[name^=a]:checked");if(!a)continue;
  const scope=it.querySelector("input[name^=s]:checked").value;
  const quoted=it.dataset.quoted,line=it.dataset.line;
  const id=scope==="form"?"f:"+quoted.toLowerCase():"t:"+line;
  if(seen.has(id))continue;seen.add(id);
  const r={id:id,scope:scope,quoted:quoted,action:a.value,decided_by:"maintainer",
           decided_at:today()};
  if(scope==="token")r.line=line;
  const reading=it.querySelector("input[name=reading]").value.trim();
  if(a.value==="join"&&reading&&reading!==quoted.replace("֊",""))r.reading=reading;
  const note=it.querySelector("input[name=note]").value.trim();if(note)r.note=note;
  rows.push(r);}
 download("joins-rulings.jsonl",rows);}
"""
    return _page("Line-end hyphens to rule", intro, "".join(body), script)


def sample_page(ed: Edition, renders: Path | None, items: list[dict], meta: dict) -> str:
    """The gate's sample: each join or unjoined line end, right or wrong."""
    body = []
    for kind, title, ask in (
        ("join", "Joins", "Is the joined word right (one word broken at the line end)?"),
        ("unjoined", "Line ends left unjoined",
         "Is it right to leave these apart (no word broken across the line)?"),
    ):
        its = [x for x in items if x["kind"] == kind]
        body.append(f"<h2>{_esc(title)} ({len(its)})</h2><p>{_esc(ask)}</p>")
        for x in its:
            i = x["n"]
            body.append(
                f"<div class=item data-n='{i}'><div><b class=text>{_esc(x['reading'])}</b> "
                f"<span class=id>#{i} · {_esc(x['line'])} → {_esc(x['next'])}</span></div>"
                f"{_pair(ed, renders, x['line'], x['next'])}"
                f"<label><input type=radio name=a{i} value=right> right</label>"
                f"<label><input type=radio name=a{i} value=wrong> wrong</label>"
                f"<label><input type=radio name=a{i} value=unsure> unsure</label>"
                f"note: <input type=text name=note></div>")
    intro = ("<div id=bar><button onclick='save()'>Download answers</button> "
             f"<span class=id>seed {meta['seed']}; {meta['joins']['drawn']} of "
             f"{meta['joins']['population']} confirmed joins, {meta['unjoined']['drawn']} of "
             f"{meta['unjoined']['population']} unjoined line ends</span></div>")
    items_js = json.dumps([{k: x[k] for k in ("n", "kind", "line", "next")} for x in items],
                          ensure_ascii=False)
    script = _DOWNLOAD_JS + f"const ITEMS={items_js};" + """
function save(){const rows=[];
 for(const x of ITEMS){const it=document.querySelector(`.item[data-n='${x.n}']`);
  const a=it.querySelector("input[name^=a]:checked");
  const note=it.querySelector("input[name=note]").value.trim();
  rows.push({...x,answer:a?a.value:null,note:note||null,checked_at:today()});}
 download("join-gate-answers.jsonl",rows);}
"""
    return _page("Joins: the gate's sample", intro, "".join(body), script)


def boundaries(ed: Edition) -> dict[str, str]:
    """What follows each line in its reading: ``para:<rule>``, ``space``, ``join``,
    ``compound``, or ``kept`` (a hyphen left as printed)."""
    out: dict[str, str] = {}
    for r in ed.readings.values():
        for s in r.segments:
            if s.op == "join":
                out[s.line_id] = "join"
            elif s.op == "break":
                ch = r.text[s.r_start]
                if ch == "\n":
                    out[s.line_id] = s.rule_id or "para"
                elif s.rule_id and s.rule_id.startswith("join:"):
                    out[s.line_id] = "kept"
                else:
                    out[s.line_id] = "space"
            elif s.op == "copy" and s.rule_id and s.rule_id.startswith("join:"):
                out[s.line_id] = "compound"
    return out


def paragraphs_page(ed: Edition, renders: Path | None, pages: list[int], seed: int) -> str:
    """Whole pages with each line boxed by what follows it: red, a paragraph break; green,
    a join; grey, a space (maintainer, 2026-12-16, C5: a check, not a gate)."""
    after = boundaries(ed)
    body = []
    for p in pages:
        page = ed.layout.pages[p]
        img = _render(renders, p)
        s = PAGE_SCALE
        bg = f"background-image:url('{img.resolve().as_uri()}');" if img else ""
        boxes = []
        for lid, ln in ed.layout.lines.items():
            if ln.page != p or lid not in after and not ed.release.lines.get(lid):
                continue
            k = after.get(lid, "end")
            cls = "para" if k.startswith("para") else "join" if k == "join" else "space"
            x0, y0, x1, y1 = ed.box(lid).bbox
            boxes.append(f"<div class='b {cls}' title='{_esc(lid)}: {_esc(k)}' style='left:"
                         f"{x0 * s:.0f}px;top:{y0 * s:.0f}px;width:{(x1 - x0) * s:.0f}px;"
                         f"height:{(y1 - y0) * s:.0f}px'></div>")
        body.append(f"<div><div class=id>page {p}</div><div class=page style=\"{bg}"
                    f"width:{page.render_w * s:.0f}px;height:{page.render_h * s:.0f}px;"
                    f"background-size:{page.render_w * s:.0f}px {page.render_h * s:.0f}px\">"
                    f"{''.join(boxes)}</div></div>")
    intro = (f"<p>{len(pages)} pages drawn with seed {seed}. Red: a paragraph ends after the "
             "line (hover for the rule). Green: the line's last word is joined to the next "
             "line's first. Grey: a space. Not a gate: note any wrong break.</p>")
    return _page("Paragraph breaks: pages to look over", intro, "".join(body), "")
