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
    js = (WEB / "app.js").read_text()
    assert re.search(r"const SIGNS = /\^\[([^\]]+)\]\+/;", js)[1] == "՛՜՞"
    assert js.count('createElement("mark")') == 1
    mark_span = js.split("function markSpan(")[1].split("\nfunction ")[0]
    assert 'createElement("mark")' in mark_span and '"sign"' in mark_span
    assert js.count("markSpan(") == 3  # its definition, the readings, the reveal
    css = (WEB / "app.css").read_text()
    rule = re.search(r"\nmark\.sign \{([^}]*)\}", css)[1]
    assert "transparent" in rule and "var(--bg)" not in rule, rule
    # the reveal's padding would push the accent off its letter
    assert "#done-plants .armenian mark:not(.sign) { padding" in css
