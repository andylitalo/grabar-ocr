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
    actions, and the page around the line last, as a reference."""
    section = _label_section()
    order = ['id="line"', 'id="options"', 'id="text"', 'id="submit"', 'id="palette"',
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
    assert '$("hello").textContent = name ? `Hi ${name}` : "Hi there!";' in js
    assert 'const name = (me.first_name || "").trim();' in js
