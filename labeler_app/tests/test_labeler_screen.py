"""The label screen's layout (docs/phase_12_hosted_labeler.md, "The labeling screen";
maintainer, 2026-12-05): static checks on labeler_app/web, which has no browser tests."""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
REPO = WEB.parents[1]


def _label_section() -> str:
    html = (WEB / "index.html").read_text()
    return html.split('<section id="label"')[1].split("</section>")[0]


def test_the_line_comes_first_then_its_readings_the_box_the_actions_and_the_page() -> None:
    """The line image sits right above the readings, the box below them, then the
    palette and line statuses, Save, and the page around the line as a reference
    (maintainer, 2026-12-05, 2026-12-06)."""
    section = _label_section()
    order = ['id="line"', 'id="options"', 'id="text"', 'id="palette"', 'id="submit"',
             'id="view"']
    at = [section.index(s) for s in order]
    assert at == sorted(at), dict(zip(order, at))
    # nothing sits between the line image and the readings
    between = section[section.index('id="line-wrap"'):section.index('id="options-wrap"')]
    assert re.findall(r'id="([^"]+)"', between) == ["line-wrap", "line"], between
    assert "<p" not in between and "<button" not in between, between


def test_every_font_step_has_its_class() -> None:
    """app.js sizes the readings and the box by a class per step (no inline style under
    the CSP), so each step it can pick needs its rule in app.css."""
    js = (WEB / "app.js").read_text()
    steps = [int(n) for n in re.search(r"const FONT_STEPS = \[([\d,\s]+)\];", js)[1].split(",")]
    assert steps == sorted(steps) and len(steps) > 1
    css = (WEB / "app.css").read_text()
    for n in steps:
        assert f"#label.fs-{n} {{ --line-font: {n}px; }}" in css, n
    for sel in ("#options .reading", "#text"):
        rule = re.search(rf"\n{re.escape(sel)} \{{([^}}]*)\}}", css)
        assert rule and "font-size: var(--line-font)" in rule[1], sel


def _function(js: str, name: str) -> str:
    return js.split(f"function {name}(")[1].split("\nfunction ")[0]


def test_every_reading_fits_on_one_line() -> None:
    """At some widths a reading wrapped to a second line (maintainer, 2026-12-07: "better a
    little small than a little big"). The size rounds down to a step, then steps down
    until the widest reading fits its row with a margin, one size for all of a line's
    readings; nowrap only guards, and nothing clips them."""
    js = (WEB / "app.js").read_text()
    margin = float(re.search(r"const FIT_MARGIN = ([\d.]+);", js)[1])
    assert 0.9 <= margin < 1
    assert "b <= px" in _function(js, "stepAtMost")
    size = _function(js, "textSize")
    assert size.index("stepAtMost(px)") < size.index("getBoundingClientRect().width")
    assert "> FIT_MARGIN" in size and "FONT_STEPS[i - 1]" in size
    assert "textSize(" in _function(js, "layoutLine")
    # each line's readings are in place before they are measured
    for fn in ("go", "nextItem"):
        body = _function(js, fn)
        assert body.index("options(") < body.index("layoutLine()"), fn
    # a resize, and the bundled font arriving, measure again
    assert "relayout()" in js.split('addEventListener("resize"')[1].split("});")[0]
    assert "document.fonts.load(" in js and ".then(relayout" in js
    css = (WEB / "app.css").read_text()
    rule = re.search(r"\n#options \.reading \{([^}]*)\}", css)[1]
    assert "white-space: nowrap" in rule and "overflow" not in rule, rule


def test_the_box_types_at_the_readings_size_with_an_ordinary_prompt() -> None:
    """Typed Armenian compares with the readings at their size; the empty box's prompt is
    ordinary text, padded to the same height so the box doesn't jump on the first key."""
    css = (WEB / "app.css").read_text()
    rule = re.search(r"\n#text:placeholder-shown \{([^}]*)\}", css)[1]
    assert "font-size: min(1rem, var(--line-font))" in rule
    assert "* .675 + .2 * var(--line-font)" in rule  # (1.35 / 2) and the box's .2em padding
    box = re.search(r"\n#text \{([^}]*)\}", css)[1]
    assert "line-height: 1.35" in box and "padding: .2em .6em" in box


def test_the_box_stays_at_16px_on_a_phone() -> None:
    """iOS zooms into a field under 16 px on focus. The steps go down to 12 px, and the
    box's id rules outrank the phones' `input` rule, so the coarse-pointer block holds the
    box, empty or typed, at 16 px or more itself."""
    css = (WEB / "app.css").read_text()
    phone = css.split("@media (hover: none) and (pointer: coarse) {")[1].split("\n}")[0]
    assert "input, select { font-size: max(16px, 1em); }" in phone
    rule = re.search(r"\n  #text:not\(:placeholder-shown\) \{([^}]*)\}", phone)[1]
    assert "font-size: max(16px, var(--line-font))" in rule, rule
    # after the box's own rules, so it wins at their specificity
    assert css.index("\n#text:placeholder-shown {") < css.index("@media (hover: none)")


def test_the_context_view_fits_the_panel_and_follows_the_window() -> None:
    """The context view opens on the whole line fitted to the panel's width, and keeps
    its zoom and pan relative to that fit, so narrowing the window refits it instead of
    cropping the line (maintainer, 2026-12-07); ±, the wheel, a pinch and a drag act on
    top of the fit."""
    js = (WEB / "app.js").read_text()
    assert "S.view = { k: 1," in _function(js, "resetView")
    assert "fitScale(w, h) * v.k" in _function(js, "viewMap")
    assert "viewMap(w, h)" in _function(js, "draw")
    for fn in ("zoom", "pan"):
        body = _function(js, fn)
        assert "viewMap(" in body, fn
    assert "pan(" in js.split('addEventListener("mousemove"')[1].split("});")[0]
    assert "draw()" in _function(js, "relayout")


def test_the_line_image_is_cut_like_the_engines_crops() -> None:
    """The line image whitens the page outside the line's polygon and pads its bbox as
    dev/line_review/crops.py's line_crop does, so the labeler sees what the engines read."""
    js = (WEB / "app.js").read_text()
    pad = int(re.search(r"const LINE_PAD = (\d+);", js)[1])
    crops = (REPO / "dev/line_review/crops.py").read_text()
    assert int(re.search(r"^PAD = (\d+)", crops, re.M)[1]) == pad
    draw_line = js.split("function drawLine()")[1].split("\nfunction ")[0]
    assert "g.clip()" in draw_line and "focus().boundary" in draw_line


def test_home_greets_the_contributor_by_first_name() -> None:
    """Home opens with "Hi <first name>" from /api/me, the contributor's own, or "Hi
    there!" without one (maintainer, 2026-12-06)."""
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    assert re.findall(r'id="([^"]+)"', home)[0] == "hello"
    js = (WEB / "app.js").read_text()
    assert '$("hello")' in js and '"Hi there!"' in js


def test_home_has_no_search_no_plant_notice_and_one_way_on() -> None:
    """Home: the greeting, the dashboard, Continue labeling; the plant notice moved to a
    first-time pop-up on the label screen (maintainer, 2026-12-06)."""
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    ids = re.findall(r'id="([^"]+)"', home)
    assert ids.index("hello") < ids.index("decide-card") < ids.index("stats") < ids.index("continue")
    for gone in ("search-form", "next-page", "admin-load", "told"):
        assert gone not in ids, gone
    assert 'id="told"' in html and 'id="told-close"' in html  # the pop-up, outside home
    js = (WEB / "app.js").read_text()
    assert '"/api/pages' not in js  # the page search is gone from the screen


def test_the_wheel_zooms_only_with_ctrl_or_cmd() -> None:
    """A plain wheel scrolls the page; ctrl/⌘ + wheel, or a pinch, zooms the context view
    (maintainer, 2026-12-06)."""
    js = (WEB / "app.js").read_text()
    wheel = js.split('addEventListener("wheel"')[1].split("}, { passive: false });")[0]
    assert wheel.index("if (!e.ctrlKey && !e.metaKey) return;") < wheel.index("preventDefault")


def test_the_armenian_font_is_bundled_with_its_licence() -> None:
    """Noto Sans Armenian from 'self' (the CSP's font-src), with its OFL, first in the
    Armenian stack (maintainer, 2026-12-06)."""
    fonts = WEB / "fonts"
    (woff2,) = fonts.glob("*.woff2")
    assert woff2.read_bytes()[:4] == b"wOF2"
    assert "SIL Open Font License" in (fonts / "OFL.txt").read_text()
    css = (WEB / "app.css").read_text()
    face = css.split("@font-face {")[1].split("}")[0]
    assert f'url("fonts/{woff2.name}") format("woff2")' in face
    assert "font-display: swap" in face
    family = re.search(r'font-family: "([^"]+)";', face)[1]
    assert re.search(rf'--armenian: "{family}",', css)


def test_the_pop_up_makes_the_page_behind_it_inert() -> None:
    """While the plant notice shows, Tab can't reach the readings behind it, where a number
    key or Enter would pick or save; closing it gives the page back."""
    js = (WEB / "app.js").read_text()
    told = js.split("function told()")[1].split("\nfunction ")[0]
    close = js.split("function closeTold()")[1].split("\nfunction ")[0]
    assert told.index("behind(true)") < told.index('$("told-ok").focus()')
    assert "behind(false)" in close
    behind = js.split("function behind(inert)")[1].split("\nfunction ")[0]
    assert 'querySelectorAll("body > header, body > main")' in behind and ".inert = inert" in behind
    html = (WEB / "index.html").read_text()
    assert html.index("</main>") < html.index('id="told"')  # outside what goes inert


def test_the_dashboard_shows_its_tiles_only_with_their_numbers() -> None:
    html = (WEB / "index.html").read_text()
    assert '<div id="stats" class="stats" hidden>' in html
    js = (WEB / "app.js").read_text()
    dash = js.split("async function dashboard()")[1].split("\nasync function ")[0]
    assert dash.index('$("dash-note").hidden = false') < dash.index('$("stats").hidden = false')


def test_the_screen_offers_no_report_on_another_line() -> None:
    """The page's other lines show no text, so the screen can't ask for a mistake in one
    (maintainer, 2026-12-06); the server's report route stays."""
    web = "".join((WEB / f).read_text() for f in ("index.html", "app.js", "app.css"))
    assert "report" not in web.lower().replace("reported", ""), "a report link is back"


def test_a_changed_accent_leaves_the_letter_under_it_visible() -> None:
    """՛ ՜ ՞ stand over the letter before them: the bundled Noto Sans Armenian kerns
    that letter back under the accent, so an opaque highlight on the accent hid it
    (maintainer, 2026-12-06). Every mark goes through markSpan, which sets a span's
    leading accents apart as `mark.sign`, and that style keeps a see-through
    background."""
    marks = (WEB / "marks.js").read_text()
    assert re.search(r"export const SIGNS = /\^\[([^\]]+)\]\+/;", marks)[1] == "՛՜՞"
    mark_span = marks.split("export function markSpan(")[1].split("\nexport function ")[0]
    assert 'createElement("mark")' in mark_span and '"sign"' in mark_span
    assert "...markSpan(" in marks.split("export function marked(")[1]
    # every mark on both pages comes from marks.js
    for page in ("app.js", "admin.js"):
        js = (WEB / page).read_text()
        assert "<mark" not in js and '"mark"' not in js and "SIGNS" not in js, page
    js = (WEB / "app.js").read_text()
    assert js.count("markSpan(") == 1  # the readings; the reveal through marked
    css = (WEB / "app.css").read_text()
    rule = re.search(r"\nmark\.sign \{([^}]*)\}", css)[1]
    assert "transparent" in rule and "var(--bg)" not in rule, rule
    # the reveal's padding would push the accent off its letter
    assert "#done-plants .armenian mark:not(.sign) { padding" in css


def test_the_empty_prompt_is_16px_on_a_tablet_and_keeps_the_typed_height() -> None:
    """On a tablet --line-font reaches ~44 px, and max(16px, --line-font) made the empty
    prompt that big (#111 review). The prompt is 16 px, and its padding is the desktop's
    formula at the typed size max(16px, --line-font), so empty and typed are the same
    height: 1.35 * 16 + 2 * ((F - 16) * .675 + .2F) = 1.75F."""
    css = (WEB / "app.css").read_text()
    phone = css.split("@media (hover: none) and (pointer: coarse) {")[1].split("\n}")[0]
    rule = re.search(r"#text:placeholder-shown \{([^}]*)\}", phone)[1]
    assert "font-size: 16px;" in rule, rule
    f = "max(16px, var(--line-font))"
    assert f"calc(({f} - 16px) * .675 + .2 * {f}) calc(.6 * {f})" in rule, rule
    typed = re.search(r"\n  #text:not\(:placeholder-shown\) \{([^}]*)\}", phone)[1]
    assert f"font-size: {f}" in typed and "padding: .2em .6em" in typed


def test_prefill_buttons_sit_above_the_box_one_per_reading() -> None:
    """"Prefill with: 1 2" above the box (maintainer, 2026-12-07): one small button per
    reading, none on a line shown blank, the same on the pick screen. Its own row, so the
    box keeps its height."""
    section = _label_section()
    assert section.index('id="options-wrap"') < section.index('id="prefill"') < section.index(
        'id="text"')
    assert '<div id="prefill" hidden>Prefill with:</div>' in section
    js = (WEB / "app.js").read_text()
    buttons = _function(js, "prefillButtons")
    assert "opts.forEach(" in buttons and "div.hidden = !opts.length;" in buttons
    # out of the Tab order: Enter and the number keys never land on a button
    assert "b.tabIndex = -1;" in buttons and 'b.type = "button";' in buttons
    for fn in ("go", "nextItem"):
        assert "prefillButtons(" in _function(js, fn), fn
    css = (WEB / "app.css").read_text()
    assert "#prefill button.on {" in css
    assert "height" not in re.search(r"\n#prefill \{([^}]*)\}", css)[1]


def test_a_prefill_puts_the_shown_reading_in_the_box_lit_until_an_edit() -> None:
    """A click puts the reading's text as shown (`o.text`, as the readings show it) in the
    box, the cursor at its end, and lights its button; another button switches both; any
    edit, typed or from the palette, unlights it."""
    js = (WEB / "app.js").read_text()
    body = _function(js, "prefill")
    assert "box.value = o.text;" in body and "S.prefill = o;" in body
    assert "box.setSelectionRange(box.value.length, box.value.length)" in body
    assert "S.prefill = null;" in _function(js, "edited")
    assert 'addEventListener("input", () => { edited();' in js
    assert "edited();" in _function(js, "insert")
    assert 'classList.toggle("on"' in _function(js, "prefillMarks")


def test_an_unedited_prefill_saves_as_a_pick() -> None:
    """Saved unedited, a prefilled reading is that reading picked (`key`), as its number
    key would; edited, it is typed `text`. Only a done save: Illegible and the others send
    the text."""
    js = (WEB / "app.js").read_text()
    assert "S.prefill.text ? S.prefill : null" in _function(js, "prefilled")
    submit = js.split("async function submit(")[1].split("\nasync function ")[0]
    line = 'if (status_ === "done" && prefilled()) return pick(prefilled());'
    assert line in submit
    assert submit.index(line) < submit.index('if (S.mode === "pick")')


def test_alt_and_a_number_prefills_and_a_number_in_the_box_types_it() -> None:
    """Alt + a number prefills that reading, read from e.code (⌥ + a digit types a symbol
    on a Mac), before the readings' own number check (Alt+1 gives e.key "1" on Windows);
    in the box a plain number key still types."""
    js = (WEB / "app.js").read_text()
    alt = _function(js, "altPrefill")
    assert "/^Digit([1-9])$/.exec(e.code)" in alt and "e.ctrlKey" in alt
    opts = js.split('$("options").addEventListener("keydown"')[1].split("\n  });")[0]
    assert opts.index("altPrefill(e)") < opts.index("Number(e.key)")
    box = js.split('$("text").addEventListener("keydown"')[1].split("\n  });")[0]
    assert "altPrefill(e)" in box and "Number(" not in box


def test_home_reopens_a_finished_pages_reveal() -> None:
    """Each finished page on home has Results, which shows its end-of-page reveal again
    (maintainer, 2026-12-07; GET /api/claims/{id}/reveal serves any done claim to its
    contributor)."""
    js = (WEB / "app.js").read_text()
    home = _function(js, "home")
    assert "results.onclick = () => finished(e.id);" in home
    fin = js.split("async function finished(")[1].split("\nasync function ")[0]
    assert fin.startswith("claimId, lines = null)")
    assert "`/api/claims/${claimId}/reveal`" in fin and "S.pkg" not in fin
    assert "finished(item.claim, S.lines.length)" in js


def test_the_screen_and_the_admin_page_share_the_marks() -> None:
    """markSpan and marked live once, in marks.js, a module both pages import (the CSP
    allows scripts from the site only: no inline script), not as a copy on each page."""
    marks = (WEB / "marks.js").read_text()
    assert "export function markSpan(" in marks and "export function marked(" in marks
    app = (WEB / "app.js").read_text()
    admin = (WEB / "admin.js").read_text()
    assert 'import { markSpan, marked } from "./marks.js";' in app
    assert 'import { marked } from "./marks.js";' in admin
    for js in (app, admin):
        assert "function markSpan(" not in js and "function marked(" not in js


def test_the_admin_page_shows_each_plants_note() -> None:
    """Each plant on the admin page has the reveal's note on what to look for
    (claims.plant_view's `note`)."""
    admin = (WEB / "admin.js").read_text()
    lists = admin.split("function lists()")[1].split("\nfunction ")[0]
    assert 'el("div", { class: "note" }, p.note)' in lists
    assert "td.texts .note {" in (WEB / "admin.css").read_text()


def test_home_links_the_admin_page_for_admins_only() -> None:
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    assert '<p id="admin-link" class="admin-link" hidden><a href="admin.html">' in home
    js = (WEB / "app.js").read_text()
    assert '$("admin-link").hidden = me.role !== "admin";' in _function(js, "home")
