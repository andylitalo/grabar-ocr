"""The label screen's layout (docs/phase_12_hosted_labeler.md, "The labeling screen";
maintainer, 2026-12-05): static checks on labeler_app/web, which has no browser tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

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
    # nothing sits between the line image and the readings but their caption (maintainer,
    # 2026-12-15)
    between = section[section.index('id="line-wrap"'):section.index('id="options"')]
    ids = re.findall(r'id="([^"]+)"', between)
    assert ids == ["line-wrap", "line", "options-wrap", "caption"], between
    assert "<button" not in between, between


def test_every_font_step_has_its_class() -> None:
    """app.js sizes the readings and the box by a class per step (no inline style under
    the CSP), so each step it can pick needs its rule in app.css."""
    js = (WEB / "app.js").read_text()
    steps = [int(n) for n in re.search(r"const FONT_STEPS = \[([\d,\s]+)\];", js)[1].split(",")]
    assert steps == sorted(steps) and len(steps) > 1
    css = (WEB / "app.css").read_text()
    for n in steps:
        assert f"#label.fs-{n} {{ --line-font: {n}px; }}" in css, n
    rule = re.search(r"\n#text \{([^}]*)\}", css)
    assert rule and "font-size: var(--line-font)" in rule[1]
    # the readings at a share of the box's size (maintainer, 2026-12-15: about 20% smaller,
    # so the line, its readings and the box fit a laptop's screen); app.js's fit measures
    # them at the box's size, so typed text still fits the box
    rule = re.search(r"\n#options \.reading \{([^}]*)\}", css)
    assert rule and "font-size: max(12px, calc(var(--line-font) * var(--reading-scale)))" in rule[1]
    assert float(re.search(r"--reading-scale: ([\d.]+);", css)[1]) == 0.8
    # the fit takes each reading at the box's size: its drawn size over the step, exact at
    # the 12 px floor too, and the step follows every step down
    size = _function(js, "textSize")
    assert "const drawn = parseFloat(getComputedStyle(t).fontSize) / step;" in size
    assert "width / drawn / t.clientWidth" in size and "setStep(step = FONT_STEPS[i - 1]);" in size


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
    ordinary text at that same size (maintainer, 2026-12-11), so the box doesn't jump on
    the first key: only the font family changes."""
    css = (WEB / "app.css").read_text()
    rule = re.search(r"\n#text:placeholder-shown \{([^}]*)\}", css)[1]
    assert "font-family: var(--sans)" in rule
    assert "font-size" not in rule and "padding" not in rule
    box = re.search(r"\n#text \{([^}]*)\}", css)[1]
    assert "font-size: var(--line-font)" in box
    assert "line-height: 1.35" in box and "padding: .2em .6em" in box


def test_the_box_stays_at_16px_on_a_phone() -> None:
    """iOS zooms into a field under 16 px on focus. The steps go down to 12 px, and the
    box's id rule outranks the phones' `input` rule, so the coarse-pointer block holds the
    box, empty or typed, at 16 px or more itself, after the box's own rules."""
    css = (WEB / "app.css").read_text()
    phone = css.split("@media (hover: none) and (pointer: coarse) {")[1].split("\n}")[0]
    assert "input, select { font-size: max(16px, 1em); }" in phone
    rule = re.search(r"\n  #text \{([^}]*)\}", phone)[1]
    assert "font-size: max(16px, var(--line-font))" in rule, rule
    assert "placeholder-shown" not in phone
    assert css.index("\n#text:placeholder-shown {") < css.index("@media (hover: none)")


def test_prefill_buttons_sit_above_the_box_one_per_reading_on_a_touch_screen() -> None:
    """"Prefill with: 1 2" above the box (maintainer, 2026-12-07): one small button per
    reading, in its colour, none on a line shown blank, the same on the pick screen. Its
    own row, so the box keeps its height. Shown on a touch screen only (maintainer,
    2026-12-15): with a keyboard a number key or a click on a reading fills the box."""
    section = _label_section()
    assert section.index('id="options-wrap"') < section.index('id="prefill"') < section.index(
        'id="text"')
    assert '<div id="prefill" hidden>Prefill with:</div>' in section
    js = (WEB / "app.js").read_text()
    buttons = _function(js, "prefillButtons")
    assert "opts.forEach(" in buttons and "div.hidden = !opts.length;" in buttons
    assert "b.className = readingClass(i);" in buttons
    # out of the Tab order: Enter and the number keys never land on a button
    assert "b.tabIndex = -1;" in buttons and 'b.type = "button";' in buttons
    for fn in ("go", "nextItem"):
        assert "prefillButtons(" in _function(js, fn), fn
    css = (WEB / "app.css").read_text()
    assert "#prefill button.on {" in css
    row = re.search(r"\n#prefill \{([^}]*)\}", css)[1]
    assert "display: none;" in row and "height" not in row
    phone = css.split("@media (hover: none) and (pointer: coarse) {")[1].split("\n}")[0]
    assert "#prefill { display: flex; }" in phone
    # `hidden` (a line shown blank) still wins over the touch screen's display
    assert "[hidden] { display: none !important; }" in css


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
    in the box a plain number key types, but for boxSwitch's one case (below)."""
    js = (WEB / "app.js").read_text()
    alt = _function(js, "altPrefill")
    assert "/^Digit([1-9])$/.exec(e.code)" in alt and "e.ctrlKey" in alt
    opts = js.split('$("options").addEventListener("keydown"')[1].split("\n  });")[0]
    assert opts.index("altPrefill(e)") < opts.index("Number(e.key)")
    box = js.split('$("text").addEventListener("keydown"')[1].split("\n  });")[0]
    assert "altPrefill(e)" in box and "Number(" not in box


def _async_function(js: str, name: str) -> str:
    body = js.split(f"async function {name}(")[1]
    return body.split("\nasync function ")[0].split("\nfunction ")[0]


def test_a_number_key_or_a_click_fills_the_box_and_saves_nothing() -> None:
    """The whole-line confirm (R1 design; maintainer, 2026-12-11): on the pick screen,
    pass A's and the queue's (and practice, the same screen), a reading's number key and
    a click on it put the reading in the box, as Alt + its number does; nothing is saved
    until Enter. The box's own number keys still type digits."""
    js = (WEB / "app.js").read_text()
    opts = js.split('$("options").addEventListener("keydown"')[1].split("\n  });")[0]
    number = opts.split("Number.isInteger(n)")[1].split("} else if")[0]
    assert "prefill(opts[n - 1])" in number and "pick(" not in number
    listed = _function(js, "options")
    assert "li.onclick = () => prefill(o);" in listed and "pick(" not in listed
    assert "li.dataset.key = o.key;" in listed
    # nothing else saves a reading: pick is called from submit alone (Enter, or Save)
    calls = [m.start() for m in re.finditer(r"(?<![\w.])pick\(", js)]
    assert len(calls) == 2 and "async function pick(" in js
    submit = _async_function(js, "submit")
    assert 'if (status_ === "done" && prefilled()) return pick(prefilled());' in submit
    box = js.split('$("text").addEventListener("keydown"')[1].split("\n  });")[0]
    assert 'if (e.key === "Enter") { e.preventDefault(); if (!e.repeat) submit("done"); }' in box


def test_the_reading_in_the_box_is_lit_in_the_list_until_an_edit() -> None:
    """The reading waiting for Enter is lit among the readings, as its prefill button is,
    and both go out at the first edit, when the box holds typed text."""
    js = (WEB / "app.js").read_text()
    marks = _function(js, "prefillMarks")
    assert "const boxed = !!S.prefill && li.dataset.key === S.prefill.key;" in marks
    assert 'li.classList.toggle("boxed", boxed);' in marks
    # for a screen reader too
    assert 'if (boxed) li.setAttribute("aria-current", "true");' in marks
    assert 'else li.removeAttribute("aria-current");' in marks
    assert "prefillMarks();" in _function(js, "edited")
    # a redraw of the readings keeps the row lit
    assert _function(js, "options").rstrip().endswith("prefillMarks();\n}")
    css = (WEB / "app.css").read_text()
    assert "#options li.boxed {" in css


def test_a_confirmed_or_edited_line_keeps_its_time_from_shown_to_enter() -> None:
    """Each save and decision keeps its `seconds`, from the line or item shown to the
    save, so the time per line with the confirm (to Enter) is measured against R0's (to
    the number key). The clock starts only when a line or item shows, never at a
    prefill; a check and a real item go through the same decide, with the same body."""
    js = (WEB / "app.js").read_text()
    assert len(re.findall(r"S\.shownAt = Date\.now\(\);", js)) == 2
    assert "S.shownAt = Date.now();" in _function(js, "go")
    assert "S.shownAt = Date.now();" in _async_function(js, "nextItem")
    for fn in ("prefill", "edited", "prefillMarks", "altPrefill"):
        assert "shownAt" not in _function(js, fn), fn
    seconds = "seconds: (Date.now() - S.shownAt) / 1000"
    pick = _async_function(js, "pick")
    assert seconds in pick and "decide({ key: o.key })" in pick
    submit = _async_function(js, "submit")
    assert "(Date.now() - S.shownAt) / 1000" in submit
    assert 'decide({ text: $("text").value })' in submit
    dec = _async_function(js, "decide")
    assert seconds in dec and "it.src" not in dec and "check" not in dec


def test_a_second_enter_sends_nothing_more() -> None:
    """On the last line of a package the line stays, so its box is cleared after a save
    (`1`, Enter, Enter sends one save); on the queue a decision on its way holds off any
    other until the next item shows, the same for a check as for a real item."""
    js = (WEB / "app.js").read_text()
    pick = _async_function(js, "pick")
    last = pick.split("else {")[1].split("\n  }")[0]
    for t in ('$("text").value = "";', "S.prefill = null;", "typoRestore([]);",
              "options(l.options, o.key);"):
        assert t in last, t
    assert pick.index("else {") < pick.index("await enqueue(item);")
    dec = _async_function(js, "decide")
    assert "if (!it || S.deciding) return;" in dec
    assert dec.index("S.deciding = true;") < dec.index("await api(")
    assert dec.index("await nextItem();") < dec.index("S.deciding = false;")
    assert "finally {" in dec


def test_enter_on_the_readings_saves_the_box_or_says_to_fill_it() -> None:
    """Enter on the readings saves what is in the box, as Enter in the box does; with the
    box empty it says to put a reading there first, as Enter on an empty box does."""
    js = (WEB / "app.js").read_text()
    hint = re.search(r'const BOX_FIRST = "([^"]+)";', js)[1]
    assert "in the box first" in hint
    opts = js.split('$("options").addEventListener("keydown"')[1].split("\n  });")[0]
    enter = opts.split('e.key === "Enter"')[1].split("} else if")[0]
    assert 'if ($("text").value) submit("done");' in enter
    assert 'else $("line-error").textContent = BOX_FIRST;' in enter
    assert '$("line-error").textContent = BOX_FIRST;' in _async_function(js, "submit")
    # no user text says a number key saves, or that only ⌥ fills the box
    assert "Pick a reading (its number)" not in js
    assert "prefill the reading (⌥/Alt + its number)" not in js


def test_the_caption_and_the_prompt_name_the_keys_of_the_readings_shown() -> None:
    """The caption above the readings and the box's placeholder (maintainer, 2026-12-15),
    their keys following the readings shown ("1", "1 or 2", "1, 2 or 3"; the caption's
    words are run in test_the_caption_s_words_run); a touch screen names no key. They
    replace the old directions under the readings."""
    section = _label_section()
    assert 'class="directions"' not in section and "Put the reading that matches" not in section
    assert '<p id="caption" class="caption"></p>' in section
    js = (WEB / "app.js").read_text()
    assert 'class="directions"' not in js
    keys = _function(js, "keyList")
    assert 'k.slice(0, -1).join(", ")} or ${k[k.length - 1]}' in keys
    p = _function(js, "prompts")
    assert "const [title, rest] = caption(n, touch);" in p
    assert "strong.textContent = title;" in p and '$("caption").replaceChildren(...(n ? [strong, ` ${rest}`] : []));' in p
    assert ("(n && !touch ? `Press ${keyList(n)}, or type the line` : \"Type the line\")\n"
            '    + ", then Enter to save";') in p
    assert '"Tap to insert a character:" : "Insert a character:"' in p
    for fn in ("go", "nextItem"):
        assert "prompts();" in _function(js, fn), fn
    # a touch screen is app.css's coarse-pointer block, and the words follow a change
    assert 'window.matchMedia("(hover: none) and (pointer: coarse)")' in js
    assert '@media (hover: none) and (pointer: coarse) {' in (WEB / "app.css").read_text()
    assert 'TOUCH.addEventListener("change", prompts);' in _function(js, "wire")
    # the long prompt never wraps: an input is one line, and it ends in an ellipsis
    css = (WEB / "app.css").read_text()
    assert "text-overflow: ellipsis" in re.search(r"\n#text:placeholder-shown \{([^}]*)\}", css)[1]


def test_the_caption_s_words_run() -> None:
    """keyList and caption, run: the keys of one, two and three readings, and the caption
    word for word with a keyboard and on a touch screen; one reading has its own caption,
    with no highlights to speak of (maintainer, 2026-12-15)."""
    js = (WEB / "app.js").read_text()
    src = "function keyList(" + _function(js, "keyList") + "function caption(" + _function(js, "caption")
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node")
    run = ("console.log(JSON.stringify({keys: [1, 2, 3].map(keyList), "
           "captions: [1, 2, 3].flatMap((n) => [false, true].map((t) => caption(n, t)))}));")
    out = json.loads(subprocess.run(
        [node, "-e", src + run], capture_output=True, text=True, check=True,
    ).stdout)
    assert out["keys"] == ["1", "1 or 2", "1, 2 or 3"]
    many = (" Highlights show where the readings disagree, but mistakes can be anywhere. Check "
            "the whole line against the image before saving.")
    one = " Mistakes can be anywhere. Check the whole line against the image before saving."
    assert out["captions"] == [
        ["Machine reading.", "Press 1 (or click it) to copy it into the box." + one],
        ["Machine reading.", "Tap it to copy it into the box." + one],
        ["Machine readings.", "Press 1 or 2 (or click one) to copy it into the box." + many],
        ["Machine readings.", "Tap one to copy it into the box." + many],
        ["Machine readings.", "Press 1, 2 or 3 (or click one) to copy it into the box." + many],
        ["Machine readings.", "Tap one to copy it into the box." + many],
    ]


def test_each_reading_has_one_colour_on_its_badge_its_button_and_the_box() -> None:
    """Maintainer, 2026-12-15: reading 1 to 5 blue, purple, cyan, pink, lime, on its number
    badge, its prefill button, and its row and the box's border while it is in the box
    (the lit state). The digit always shows."""
    js = (WEB / "app.js").read_text()
    assert "const READING_COLOURS = 5;" in js
    assert "li.className = [readingClass(i)," in _function(js, "options")
    assert "n.textContent = `${i + 1}`;" in _function(js, "options")
    marks = _function(js, "prefillMarks")
    assert "box.classList.toggle(readingClass(i), i === at);" in marks
    css = (WEB / "app.css").read_text()
    colours = dict(re.findall(r"\n\.rc(\d) \{ --rc: (#[0-9a-f]{6}); \}", css))
    assert sorted(colours) == ["1", "2", "3", "4", "5"]

    def lum(h: str) -> float:
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    def contrast(a: str, b: str) -> float:
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    # in the decided order: 1 blue, 2 purple, 3 cyan, 4 pink, 5 lime (hue in degrees)
    import colorsys

    hues = {"1": (200, 235), "2": (255, 290), "3": (175, 200), "4": (310, 340), "5": (70, 100)}
    for n, c in colours.items():
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        hue = 360 * colorsys.rgb_to_hsv(r, g, b)[0]
        assert hues[n][0] <= hue <= hues[n][1], (n, c, hue)
    root = dict(re.findall(r"--(bg|panel): (#[0-9a-f]{6});", css))
    for n, c in colours.items():
        for bg in root.values():
            assert contrast(c, bg) >= 4.5, (n, c, bg)  # 3:1 asked; text needs 4.5
        # never green, red or amber (saved, an error, a difference): the hue
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        assert not (g > r and g > b and r < 0.6 * g), (n, c)  # green
        assert not (r > g and r > b and b < 0.6 * r and g < 0.9 * r), (n, c)  # red or amber
    for sel in ("#options .n", "#options li.boxed", "#prefill button"):
        assert "var(--rc" in re.search(rf"\n{re.escape(sel)} \{{([^}}]*)\}}", css)[1], sel
    assert "#text.rc1, #text.rc2, #text.rc3, #text.rc4, #text.rc5 { border-color: var(--rc);" in css


def test_the_line_shows_its_place_and_the_title_goes_home() -> None:
    """Maintainer, 2026-12-15: "Line 8 of 64" (its place among the package's lines, as "N
    of M saved" counts them) with the line id on hover; and the header's title is a link
    home that goes as the Home button does."""
    js = (WEB / "app.js").read_text()
    go = _function(js, "go")
    assert '$("line-id").textContent = `Line ${S.idx + 1} of ${S.lines.length}`;' in go
    assert '$("line-id").title = l.line_id;' in go
    assert "${S.lines.length} saved" in _function(js, "pills")
    html = (WEB / "index.html").read_text()
    header = html.split('<header class="topbar">')[1].split("</header>")[0]
    assert ('<a id="title-home" class="brand" href="/">Grabar OCR<span class="long"> labeler</span></a>'
            in header)
    wire = _function(js, "wire")
    assert '$("home-btn").onclick = toHome;' in wire
    title = wire.split('$("title-home").onclick = (e) => {')[1].split("};")[0]
    assert "e.preventDefault();" in title and "toHome();" in title
    assert 'S.mode = "label";' in _function(js, "toHome") and "goHome();" in _function(js, "toHome")


def test_the_trouble_buttons_are_quiet_until_set() -> None:
    """Maintainer, 2026-12-15: Illegible, Bad crop and Unlisted character under "Having
    trouble?", grey outlines, one red only once the line's latest save has its status. The
    misprint link sits under the box, not here (maintainer, 2026-12-21). The palette is
    labelled."""
    section = _label_section()
    status = section.split('class="line-status"')[1].split("</div>")[0]
    group = status.split('id="trouble"')[1]
    assert 'id="typo"' not in status
    assert 'id="trouble-label" class="row-label">Having trouble?</span>' in status
    assert re.findall(r'<button id="([^"]+)" class="quiet"', group) == [
        "illegible", "bad-crop", "unlisted"]
    assert 'class="danger"' not in section
    assert '<span id="palette-label" class="row-label">Insert a character:</span>' in section
    js = (WEB / "app.js").read_text()
    marks = _function(js, "statusMarks")
    assert 'const STATUS_BUTTONS = { illegible: "illegible", "bad-crop": "bad-crop", invalid: "unlisted" };' in js
    assert "const on = !!last && last.status === st;" in marks
    assert '$(id).classList.toggle("set", on);' in marks
    assert '$(id).setAttribute("aria-pressed", `${on}`);' in marks
    # the save may still be queued or refused: never "saved"
    assert '$(id).title = on ? `Marked ${STATUS_NAMES[st]}` : "";' in marks
    assert _function(js, "pills").startswith(") {\n  statusMarks();")
    # a saved line's status reaches latest() from the server's package
    assert "status: l.saved.status" in _function(js, "latest")
    css = (WEB / "app.css").read_text()
    assert "button.quiet.set { color: var(--danger); border-color: var(--danger); }" in css
    assert "#typo.set" not in css and "button.danger" not in css
    assert '"trouble", "typo"' in _function(js, "lineButtons")


def test_the_practice_banner_says_the_first_save_is_scored() -> None:
    """The banner's rule (maintainer, 2026-12-15)."""
    banner = " ".join(_label_section().split('class="practice-rule">')[1].split("</span>")[0].split())
    assert banner == "Your first save on each line is scored. Then you'll see the answer."


def test_in_the_box_a_number_switches_an_unedited_reading_with_the_caret_at_its_end() -> None:
    """D2 (maintainer, 2026-12-11): in the box, a plain number key 1..n switches the
    reading in it, as a click would, only while the box holds a reading unedited, the
    caret at its end and nothing selected; in every other case it types its digit. So:
    - `1`, `2`, Enter saves reading 2 picked (`key`), with no stray digit: the `2` fills
      the box with reading 2 (prefill), and Enter on it unedited is that reading picked;
    - a selected digit inside an unedited reading, typed over, edits it (a selection);
    - with the caret at the end of an edited box, a number types (prefilled() is null);
    - a digit above n types (no reading n).
    The lit row and aria-current follow through prefill; the same on every item."""
    js = (WEB / "app.js").read_text()
    sw = _function(js, "boxSwitch")
    # a plain digit 1..9 only, no modifier
    assert "if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !/^[1-9]$/.test(e.key)) return false;" in sw
    # a digit above n: no reading there, the key types
    assert "const o = shown()[Number(e.key) - 1];" in sw
    # an edited box, a caret elsewhere, a selection: the key types
    assert ("if (!o || !prefilled() || box.selectionStart !== end || box.selectionEnd !== end) "
            "return false;") in sw
    assert "const end = box.value.length;" in sw
    # otherwise the digit is not typed: the reading switches, as a click does
    assert sw.index("e.preventDefault();") < sw.index("if (!e.repeat) prefill(o);")
    assert "li.onclick = () => prefill(o);" in _function(js, "options")
    # prefill lights the row (prefillMarks, aria-current) and leaves the caret at the end,
    # so `1`, `2` switches twice; Enter then saves the reading in the box as picked
    pre = _function(js, "prefill")
    assert "prefillMarks();" in pre
    assert "box.setSelectionRange(box.value.length, box.value.length)" in pre
    assert 'if (status_ === "done" && prefilled()) return pick(prefilled());' in _async_function(
        js, "submit")
    # the box's handler: after Alt + a number, before Enter; nothing tells a check apart
    box = js.split('$("text").addEventListener("keydown"')[1].split("\n  });")[0]
    assert box.index("altPrefill(e)") < box.index("boxSwitch(e)") < box.index('"Enter"')
    assert "src" not in sw and "known" not in sw


def test_home_reopens_a_finished_pages_reveal() -> None:
    """Each finished page on home is one row, one button, to its end-of-page reveal again
    (maintainer, 2026-12-07; GET /api/claims/{id}/reveal serves any done claim to its
    contributor), whose results have Correct this page while it is still editable, else
    say it is closed (maintainer, 2026-12-23: D5). The list is GET /api/progress's
    `finished`: the latest first as the route sends it, the first tagged "Last finished"
    and linked from the hero, or in printed page order; a find box; ten to a page."""
    js = (WEB / "app.js").read_text()
    assert "finishedPages(r.data.finished, mine.pages_done);" in _function(js, "dashboard")
    row = _function(js, "finishedRow")
    assert "b.onclick = () => finished(e.id, null, e);" in row
    assert row.count("onclick") == 1  # one target: no second button, no name that opens
    assert "openClaim" not in row and "Results" not in row
    # every row's name is its own: page, when, whether I can correct it, last finished
    assert 'b.setAttribute("aria-label", `${pageName(e)}' in row
    assert '"you can still correct it" : "closed"' in row and '", last finished"' in row
    assert 'last ? el("span", { class: "tag" }, "Last finished") : null' in row
    assert "const last = e === FIN.rows[0];" in row  # the route's first: the latest
    assert "me.editable" not in js
    # Page order: by the printed number, then the PDF page (maintainer, 2026-12-08)
    draw = _function(js, "drawFinished")
    assert "(printed(a) - printed(b)) || (a.page - b.page)" in draw
    assert 'if (FIN.sort === "page")' in draw and "parseInt(e.page_number, 10)" in draw
    assert 'String(e.page).startsWith(q)' in draw and 'String(e.page_number || "")' in draw
    assert "const FINISHED_SIZE = 10;" in js
    rows = _function(js, "finishedPages")
    assert '$("last-link").onclick = () => finished(last.id, null, last);' in rows
    fin = re.split(r"\n(?:async )?function ", js.split("async function finished(")[1])[0]
    assert fin.startswith("claimId, lines = null, row = null)")
    assert '$("done-correct").onclick = row.editable ? () => openClaim(row.id) : null;' in fin
    assert '$("done-closed").hidden = row.editable;' in fin
    done = _function(js, "doneScreen")
    assert '$("done-correct-wrap").hidden = true;' in done and '$("done-closed").hidden = true;' in done
    assert "`/api/claims/${claimId}/reveal`" in fin and "S.pkg" not in fin
    assert "finished(item.claim, S.lines.length)" in js
    # its page image: the label screen's when it is that claim's, else loaded (from home)
    image = _function(js, "claimImage")
    assert "S.pkg.claim.id === claimId && S.img" in image
    assert "loadImageFrom(`/api/claims/${claimId}/image`, null)" in image
    html = (WEB / "index.html").read_text()
    assert '<ol id="finished-pages" class="pages"></ol>' in html and 'id="editable"' not in html
    for t in ("finished-q", "sort-latest", "sort-page", "finished-pager", "last-link",
              "done-correct", "done-closed"):
        assert f'id="{t}"' in html, t
    # the server lists my latest pages only (claims.FINISHED_SHOWN); a line says how many
    # earlier ones aren't listed, from every page I finished (mine.pages_done)
    assert 'id="finished-more"' in html
    assert "const more = Math.max(0, total - rows.length);" in rows
    assert '$("finished-more").hidden = !more;' in rows
    # a practice page that ended on POST /api/practice (its last line retired) is offered
    # again after a reload, as after its last save
    go = _function(js, "practiceGo")
    assert 'if (r.data.attempt.state !== "active") localStorage.setItem(resultKey(),' in go


def test_the_arrows_and_back_next_do_nothing_at_either_end() -> None:
    """ArrowUp on the first line or ArrowDown on the last showed the same line again,
    dropping the text typed or prefilled in the box (UI4, 2026-12-07). The keys, Back,
    Next and the current line's pill now leave it alone."""
    js = (WEB / "app.js").read_text()
    step = _function(js, "step")
    assert "if (i < 0 || i >= S.lines.length) return;" in step
    wire = _function(js, "wire")
    assert "go(S.idx" not in wire, "a key or button calls go() past an end"
    assert wire.count("step(-1)") == 3 and wire.count("step(1)") == 3  # 2 key handlers, Back/Next
    assert "if (i !== S.idx) go(i);" in _function(js, "pills")


def test_each_plant_in_the_reveal_shows_its_place_and_its_line() -> None:
    """The maintainer took p488.071's plant for p488.036's, the same word standing on both
    (2026-12-07): each plant in the reveal (and a practice page's result) says "line n of
    N" and shows its line, cut from the page image as the label screen cuts it."""
    js = (WEB / "app.js").read_text()
    assert "line ${p.place.n} of ${p.place.of}" in _function(js, "plantItem")
    plants = _function(js, "revealPlants")
    assert "cutLine(c, p.boundary, viewFor(c, p.bbox, PLANT_LINE_HEIGHT), img)" in plants
    assert "await image()" in plants  # loaded only when some line has a box
    assert "c.parentElement.hidden = true" in plants  # no image: no blank strips
    assert "if (S.done !== seq) return;" in plants  # never on a later end-of-page screen
    # the line image and the reveal's lines are sized by one helper
    assert "viewFor($(\"line\"), focus().bbox, LINE_MAX_HEIGHT" in _function(js, "layoutLine")
    # the label screen's banner isn't the reveal's: it loads the image quietly
    load = js.split("async function loadImageFrom(")[1].split("\nfunction ")[0]
    assert "if (failed) banner(failed);" in load
    # the label screen's line image and the reveal's share the cut
    assert "cutLine($(\"line\")" in _function(js, "drawLine")
    fin = re.split(r"\n(?:async )?function ", js.split("async function finished(")[1])[0]
    assert "revealPlants(d.plants, seq, () => claimImage(claimId))" in fin
    res = js.split("async function practiceResult(")[1].split("\nfunction ")[0]
    assert "revealPlants(placed(d.plants, lines), seq," in res
    assert "loadImageFrom(`/api/practice/${attemptId}/image`, null)" in res
    # the way on shows before the plants load, so a slow image never hides its button
    assert res.index('$("done-outcome").hidden = false;') < res.index("/api/practice/${attemptId}`")
    assert "await revealPlants" not in res
    # a late answer never writes onto a later end-of-page screen: each await of the
    # server is followed by the check
    for body in (fin, res):
        waits = re.findall(r"await api\([^\n]*\n([^\n]*)", body)
        assert waits and all("if (S.done !== seq) return;" in w for w in waits), waits
    assert "{ place: { n: i + 1, of: lines.length }" in _function(js, "placed")
    css = (WEB / "app.css").read_text()
    assert re.search(r"\.plants \.plant-crop \{[^}]*width: 100%; height: auto;", css)
    assert int(re.search(r"const PLANT_LINE_HEIGHT = (\d+);", js)[1]) <= 80  # compact


def test_the_screen_and_the_admin_page_share_the_line_cut() -> None:
    """viewFor, outline and cutLine live once, in lines.js, which the label screen and
    the admin page's typo queue both import, so the admin sees a line as the labeler
    does."""
    lines = (WEB / "lines.js").read_text()
    for name in ("viewFor", "outline", "cutLine"):
        assert f"export function {name}(" in lines
    app = (WEB / "app.js").read_text()
    admin = (WEB / "admin.js").read_text()
    assert 'import { cutLine, loadImage, outline, viewFor } from "./lines.js";' in app
    assert 'import { cutLine, loadImage, viewFor } from "./lines.js";' in admin
    # and the page image's load: a signed URL in the cloud, the file locally
    lines_js = (WEB / "lines.js").read_text()
    assert "export async function loadImage(url, headers)" in lines_js
    assert "await loadImage(url, await headers(false))" in app
    assert "await loadImage(`/api/admin/pages/${pageNo}/image`, await AUTH.headers())" in admin
    for js in (app, admin):
        assert "new Image()" not in js
    for js in (app, admin):
        for name in ("viewFor", "outline", "cutLine", "LINE_PAD = "):
            assert f"function {name}(" not in js and "const LINE_PAD" not in js


def test_the_screen_and_the_admin_page_share_the_marks() -> None:
    """markSpan and marked live once, in marks.js, a module both pages import (the CSP
    allows scripts from the site only: no inline script), not as a copy on each page."""
    marks = (WEB / "marks.js").read_text()
    assert "export function markSpan(" in marks and "export function marked(" in marks
    assert "export function withMarks(" in marks
    app = (WEB / "app.js").read_text()
    admin = (WEB / "admin.js").read_text()
    assert 'import { marked, withMarks } from "./marks.js";' in app
    assert 'import { marked } from "./marks.js";' in admin
    for js in (app, admin):
        assert "function markSpan(" not in js and "function marked(" not in js
        assert "function withMarks(" not in js


def test_the_admin_page_shows_each_plants_note() -> None:
    """Each plant on the admin page has the reveal's note on what to look for
    (claims.plant_view's `note`)."""
    admin = (WEB / "admin.js").read_text()
    assert 'el("div", { class: "note" }, p.note)' in _function(admin, "plantRow")
    assert "td.texts .note {" in (WEB / "admin.css").read_text()


def test_home_links_the_admin_page_for_admins_only() -> None:
    """The top bar's Labeling | Admin, for admins only (maintainer, 2026-12-23: D1), with
    the count of lines waiting for them as a badge; home keeps one strip for admins (D3)."""
    html = (WEB / "index.html").read_text()
    header = html.split('<header class="topbar">')[1].split("</header>")[0]
    assert '<nav id="nav" class="nav" aria-label="Main" hidden>' in header
    assert '<a id="nav-label" href="/" aria-current="page">Labeling</a>' in header
    assert '<a id="nav-admin" href="admin.html" hidden>Admin <span id="nav-badge"' in header
    home = html.split('<section id="home"')[1].split("\n  </section>")[0]
    assert '<div id="admin-strip" class="strip" hidden>' in home and 'href="admin.html"' in home
    for gone in ('id="admin-link"', 'id="attention-card"', 'id="accuracy-card"'):
        assert gone not in html, gone  # moved to the admin page (D3)
    js = (WEB / "app.js").read_text()
    assert "workingOn(me);" in _function(js, "home")
    working = _function(js, "workingOn")
    assert '$("nav-admin").hidden = !admin;' in working
    assert '$("nav").hidden = !admin && !many;' in working
    att = js.split("async function attention()")[1].split("\n}\n")[0]
    assert 'api("/api/admin/queue")' in att and "adminBadge(n || 0);" in att
    assert '$("admin-strip").hidden = false;' in att


def test_the_admin_page_shows_a_practice_plants_attempt() -> None:
    """A practice plant has no claim, pass or stratum (labeler.admin): the plant history
    shows "practice, attempt N" instead (#116 review)."""
    admin = (WEB / "admin.js").read_text()
    lists = _function(admin, "plantRow")
    line = 'const where = p.source === "practice" ? `practice, attempt ${p.attempt}`'
    assert line in lists
    assert lists.index(line) < lists.index("`${p.stratum}, ${p.source}, pass ${p.pass}`")


# ------------------------------------------------------------------ practice (P1b)


def test_a_contributor_in_practice_is_sent_to_practice_not_real_pages() -> None:
    """GET /api/me's `practice` (null for admins and the trained) puts the practice card
    on home instead of the dashboard and Continue labeling; paused, the card holds only
    its message (docs/phase_12_hosted_labeler.md, "Contributors")."""
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    ids = re.findall(r'id="([^"]+)"', home)
    assert ids.index("practice-card") < ids.index("continue-wrap") < ids.index("continue")
    js = (WEB / "app.js").read_text()
    body = _function(js, "home")
    # an admin is never away, whatever their trust (practice.gate lets admins through)
    away = 'const away = me.role !== "admin" && (!!me.practice || me.trust === "paused");'
    assert away in body
    assert body.index(away) < body.index("practiceHome(me);") < body.index("return;")
    assert body.index("return;") < body.index("dashboard();")
    # the top bar's nav is set before the practice card returns
    assert body.index("workingOn(me);") < body.index(away)
    practice_home = _function(js, "practiceHome")
    for state in ('"blocked"', '"active"', '"none"', '"waiting"', '"pending"'):
        assert state in practice_home, state
    assert "will be in touch" in practice_home
    assert '$("practice-go").onclick = practiceGo;' in js
    assert '"/api/practice", { method: "POST" }' in _function(js, "practiceGo")


def test_a_paused_practice_page_is_named_on_home_and_picked_up_from_the_card() -> None:
    """BA-11 (maintainer, 2026-12-24): GET /api/me's `paused_practice` puts one line on
    home, whichever card it shows, for each practice page kept on another book; the
    practice card of a book with its page paused offers to pick it up (POST
    /api/practice, as any start)."""
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    assert '<p id="paused-note" class="notice" hidden></p>' in home
    js = (WEB / "app.js").read_text()
    body = _function(js, "home")
    away = body.index("const away =")
    assert body.index("pausedNote(me.paused_practice || []);") < away
    note = _function(js, "pausedNote")
    assert "is paused while the book is unavailable" in note and "pageName(p)" in note
    assert "p.served" in note and "to pick it up" in note
    practice_home = _function(js, "practiceHome")
    paused = practice_home.index('st.state === "active" && st.paused')
    assert paused < practice_home.index('} else if (st.state === "active") {')
    assert "`Pick up practice page ${at} where you left it`" in practice_home


def test_practice_reuses_the_label_screen_with_a_banner_and_no_cant_finish() -> None:
    js = (WEB / "app.js").read_text()
    body = js.split("async function enter(pkg, mode = \"label\") {")[1].split("\nasync function ")[0]
    assert "S.lines = pkg.lines.filter((l) => l.in_package);" in body
    assert '$("release").hidden = practice;' in body
    assert '$("practice-banner").hidden = !practice;' in body
    assert "`Practice set ${pkg.set.n}: page `" in body
    assert "practiceAt(pkg.attempt.page, pkg.set.pages)" in body
    # practice pages have no Illegible, Bad crop or Unlisted (maintainer, 2026-12-15)
    assert '$("trouble").hidden = practice;' in body
    assert body.index("lineButtons(true);") < body.index('$("trouble").hidden = practice;')
    assert "`/api/practice/${pkg.attempt.id}/image`" in body
    assert 'enter(r.data, "practice")' in js
    section = _label_section()
    assert section.index('id="practice-banner"') < section.index('id="pills"')


def test_practice_saves_wait_for_the_server_and_are_never_queued() -> None:
    """Practice saves aren't optimistic: the line stays until the server's feedback
    comes back, and a save that may not have arrived is sent again with its client_id."""
    js = (WEB / "app.js").read_text()
    assert 'if (S.mode === "practice") return practiceSave({ key: o.key });' in _function(js, "pick")
    submit = js.split("async function submit(")[1].split("\nasync function ")[0]
    to_save = 'if (S.mode === "practice") return practiceSave({ text: $("text").value });'
    assert to_save in submit
    # no line status is sent from practice (the server refuses one: 422)
    assert 'if (S.mode === "practice" && status_ !== "done") return;' in submit
    assert submit.index(to_save) < submit.index("enqueue(")
    save = js.split("async function practiceSave(")[1].split("\nfunction ")[0]
    assert "enqueue(" not in save and "flush(" not in save
    assert "if (S.busy) return;" in save
    assert "await api(`/api/practice/${a.id}/lines/${l.region}`" in save
    assert "S.unsent.sig === sig ? S.unsent.client_id" in save
    assert save.index("await api(") < save.index("l.saved = r.data;") < save.index("feedback(l);")
    assert "go(" not in save  # the line stays, with its feedback, unless it was right


def test_a_practice_line_right_the_first_time_moves_on_without_a_click() -> None:
    """Maintainer, 2026-12-08: a save judged right (it matches the key, no plant missed)
    goes straight to the next line, or the page's result after the last, with a tick
    that fades; only a line that isn't right shows its feedback and waits for "Next
    line"."""
    js = (WEB / "app.js").read_text()
    save = js.split("async function practiceSave(")[1].split("\nfunction ")[0]
    right = "if (r.data.judged && f.correct && !(f.plant && f.plant.found === false)) {"
    assert right in save
    branch = save.split(right)[1].split("}")[0]
    assert "flashRight(l);" in branch and "return practiceNext();" in branch
    # only on the line still shown, and before the feedback is drawn
    assert save.index("if (line() !== l) return;") < save.index(right) < save.index("feedback(l);")
    # practiceNext goes on to the result once the page has ended
    assert "practiceResult(S.pkg.attempt.id)" in _function(js, "practiceNext")
    flash = _function(js, "flashRight")
    assert '$("fb-flash")' in flash and 'classList.add("on")' in flash
    bar = _label_section().split('<div class="bar">')[1].split("</div>")[0]
    assert 'id="fb-flash"' in bar and 'aria-live="polite"' in bar
    css = (WEB / "app.css").read_text()
    assert ".fb-flash.on { animation:" in css and "@keyframes fb-flash" in css


def test_practice_feedback_marks_the_key_and_says_only_the_first_save_counts() -> None:
    js = (WEB / "app.js").read_text()
    fb = _function(js, "feedback")
    assert "withMarks(f.key, f.correct ? [] : f.diffs.map((d) => d.key))" in fb
    assert 'withMarks(s.text, f.diffs.map((d) => [...d.saved, d.key[0] === d.key[1] ? "extra" : ""]))' in fb
    assert "differenceList(s.text, f.key, f.diffs)" in fb
    assert "plantItem(f.plant, true)" in fb  # the planted change and its note
    assert "s.judged" in fb and "not judged" in fb
    section = _label_section()
    feedback = section.split('<div id="feedback"')[1].split('id="fb-next"')[0]
    assert "Only a line's first save counts" in feedback
    assert section.index('id="text"') < section.index('id="feedback"') < section.index('id="palette"')
    # a plant's change and note: always in the feedback, only when slipped in the reveal
    item = _function(js, "plantItem")
    assert "if (!full && p.found !== false)" in item and "p.note" in item


def test_the_practice_feedback_shows_every_difference_with_gaps_and_in_words() -> None:
    """Maintainer, 2026-12-08: a letter left out shows as a caret at its place, never as
    a mark on a letter both lines have; a letter the save has extra is struck through;
    and a line under the rows lists every difference in words ("2 differences: word 2,
    ե where the key has է; word 3, ո missing."), a run's edge spaces trimmed. The spans come from the server
    (practice.differences, tested in test_labeler_practice.py); there is no JS test
    harness, so the rendering is checked here as source."""
    marks = (WEB / "marks.js").read_text()
    with_marks = marks.split("export function withMarks(")[1]
    assert "for (const [a, b, cls] of spans)" in with_marks
    assert 'markSpan(a === b ? "‸" : text.slice(a, b))' in with_marks
    assert "if (cls) for (const m of marks) m.classList.add(cls);" in with_marks
    js = (WEB / "app.js").read_text()
    words = _function(js, "differenceList")
    assert "t.trim()" in words  # "word 2, ա extra", not "word 2,  ա extra"
    for t in ('" where the key has "', '" missing"', '" extra"', '"a space"',
              "`word ${a}, `", "`words ${a}–${b}, `", "${diffs.length} difference"):
        assert t in words, t
    css = (WEB / "app.css").read_text()
    assert "mark.extra { text-decoration: line-through;" in css


def test_the_practice_explains_a_poorly_printed_letter() -> None:
    """Maintainer, 2026-12-08: a key keeps the letter the context makes clear where the
    print looks like another. The practice intro says so before page 1, and a save with
    the look-alike there gets a note under the differences (practice.worn's ``worn``),
    after the save only, naming the key's word and letter as the key above does."""
    js = (WEB / "app.js").read_text()
    assert "+ CONVENTION;" in _function(js, "practiceHome")
    for t in ("type the letter the word clearly needs", "ճոնաւորութիւն, type the ո",
              "ճգնաւորութիւն is obviously meant"):
        assert t in js, t
    fb = _function(js, "feedback")
    assert "...wornNotes(f.key, f.diffs)" in fb
    assert fb.index("if (!f.correct && done)") < fb.index("wornNotes(")
    notes = _function(js, "wornNotes")
    assert "diffs.filter((d) => d.worn)" in notes
    for t in ("d.worn.looks_like", "d.worn.intended", "words[w - 1]", "TYPO_RULE"):
        assert t in notes, t


def test_a_practice_line_shown_blank_shows_no_reading() -> None:
    """A line shown blank comes with no options; nothing else on the screen shows a
    package line's machine text or its key before its first save."""
    js = (WEB / "app.js").read_text()
    go = _function(js, "go")
    assert "options(l.options," in go and "prefillButtons(l.options)" in go
    assert not re.search(r"\bl\.text\b", js)  # a non-package line's machine text: never shown
    fb = _function(js, "feedback")
    assert fb.index('$("feedback").hidden = !s;') < fb.index("f.key")
    assert 'const s = S.mode === "practice" ? l.saved : null;' in fb


def test_the_practice_page_end_says_where_its_set_stands() -> None:
    """The end of a practice page (maintainer, 2026-12-15): lines right the first time,
    new errors and planted mistakes found; then the set's next page, real pages once the
    set is passed, a new set after a failed one, or the message that ends practice for
    now: waiting for pages or a ruling, or blocked after 3 failed sets."""
    js = (WEB / "app.js").read_text()
    res = js.split("async function practiceResult(")[1].split("\nasync function ")[0]
    assert "`/api/practice/${attemptId}/result`" in res
    assert "lines right the first time, " in res and "planted mistakes found ${found} of" in res
    assert 'count(d.new_errors, "new error")' in res
    assert "real pages are open to you now" in res
    assert '"Start the next set"' in res and "new practice page" in res
    assert "set.needed" in res  # how many plants the set still needs
    for t in ("BLOCKED", "WAITING", "PENDING", 'st.state === "blocked"'):
        assert t in res, t
    assert "will be in touch" in js and "will check it" in js
    assert "Try again" not in res and "second try" not in js  # no retries of a page
    assert "S.practice = d.practice;" in res
    assert "practiceResult(S.pkg.attempt.id)" in _function(js, "practiceNext")


def test_the_practice_feedback_tells_a_new_error_from_one_left_in() -> None:
    """A difference is a new error only where the text started from was right (the
    server's ``new``; practice.marked): the verdict and the list in words say which."""
    js = (WEB / "app.js").read_text()
    fb = _function(js, "feedback")
    assert "f.new_errors" in fb and '"you changed text that was already right."' in fb
    assert "or typed a line shown blank wrong" not in fb
    assert "a line shown blank must be typed exactly." in fb and "l.options.length" in fb
    assert "no new error: each difference was already in the text you started from" in fb
    assert 'if (d.new) out.append(" (a new error)");' in _function(js, "differenceList")


def test_the_key_looks_wrong_is_offered_on_the_feedback() -> None:
    """Maintainer, 2026-12-15: a line whose first save differs from the key can be
    flagged (the feedback's ``can_dispute``), POST …/dispute; once sent, the feedback says
    the line counts for neither pass nor fail until the maintainer rules."""
    js = (WEB / "app.js").read_text()
    assert "disputeRow(l);" in _function(js, "feedback")
    row = _function(js, "disputeRow")
    assert "f.can_dispute" in row and "f.dispute.ruling" in row
    assert "/dispute`, { method: \"POST\" }" in _function(js, "practiceDispute")
    feedback = _label_section().split('<div id="feedback"')[1].split('id="fb-next"')[0]
    assert 'id="fb-dispute"' in feedback and "The key looks wrong" in feedback


def test_a_line_is_named_by_its_place_not_its_id() -> None:
    """#153's review: the practice flash, the pills' tooltips and a refused save's banner
    say "Line N", as the header does; the id stays the header's tooltip."""
    js = (WEB / "app.js").read_text()
    assert "`✓ Line ${S.lines.indexOf(l) + 1} right`" in _function(js, "flashRight")
    assert "b.title = `Line ${i + 1}" in _function(js, "pills")
    assert "(Line ${S.lines.indexOf(l) + 1})" in _function(js, "answered")
    assert "l.line_id" not in _function(js, "pills") + _function(js, "flashRight")


def test_the_admin_page_sets_trust_with_a_note_and_asks_before_a_release() -> None:
    """The trust control (maintainer, 2026-12-07): practice, trained or paused, a
    required note, POST …/trust; it asks first when the change releases the page the
    person holds (the practice report's `claim`)."""
    html = (WEB / "admin.html").read_text()
    person = html.split('<section id="person"')[1].split("</section>")[0]
    for v in ("practice", "trained", "paused"):
        assert f'<option value="{v}">' in person, v
    for t in ('id="trust-changes"', 'id="attempts"', 'id="trust-note"'):
        assert t in person, t
    admin = (WEB / "admin.js").read_text()
    body = admin.split("async function setTrust(")[1].split("\n// ---")[0]
    assert body.index("if (!note)") < body.index("confirm(") < body.index('method: "POST"')
    assert 'held && to !== "trained" && !confirm(' in body
    assert "`/api/admin/contributors/${id}/practice?book=${book}`" in body  # the claim held now
    assert "`/api/admin/contributors/${id}/trust?book=${book}`" in body
    p = admin.split("async function person()")[1].split("\nasync function ")[0]
    assert "d.changes" in p and "d.attempts" in p
    assert "person();" in _function(admin, "route")


def test_practice_leaves_nothing_on_real_screens_and_its_errors_show() -> None:
    """#119 review: the pick screen hides a practice page's banner and feedback (its key
    included); the end-of-page buttons show practiceGo's refusal where it can be seen; a
    409 on a practice save (the page stopped by a trust change) goes home and says why;
    "Start labeling" claims a page as Continue labeling does."""
    js = (WEB / "app.js").read_text()
    buttons = _function(js, "lineButtons")
    assert 'if (!on) for (const id of ["practice-banner", "feedback"]) $(id).hidden = true;' in buttons
    assert "lineButtons(false);" in js.split("async function nextItem()")[1].split("\nasync function ")[0]
    go = js.split("async function practiceGo()")[1].split("\nasync function ")[0]
    assert '$("done").hidden ? $("home-error") : $("done-outcome")' in go
    save = js.split("async function practiceSave(")[1].split("\nfunction ")[0]
    stop = save.split("if (r.status === 409) {")[1].split("}")[0]
    assert "await goHome();" in stop and '$("home-error").textContent' in stop
    res = js.split("async function practiceResult(")[1].split("\nasync function ")[0]
    assert "await goHome(); claim(null);" in res


def test_home_offers_a_practice_result_not_yet_shown() -> None:
    """A reload between a page's last save and its result: the attempt that ended is kept
    in localStorage until its result shows, and home offers it."""
    js = (WEB / "app.js").read_text()
    save = js.split("async function practiceSave(")[1].split("\nfunction ")[0]
    assert 'if (r.data.attempt.state !== "active") localStorage.setItem(resultKey(), `${a.id}`);' in save
    res = js.split("async function practiceResult(")[1].split("\nasync function ")[0]
    assert res.index("if (r.status !== 200)") < res.index("localStorage.removeItem(resultKey());")
    assert "unseenResult();" in _function(js, "home")
    assert "practiceResult(Number(id))" in _function(js, "unseenResult")
    html = (WEB / "index.html").read_text()
    home = html.split('<section id="home"')[1].split("</section>")[0]
    assert 'id="practice-result-wrap"' in home and 'id="practice-result"' in home


def test_the_admin_page_offers_no_trust_or_role_control_for_an_admin() -> None:
    """Admins aren't gated: no control on their row, so nobody pauses one by mistake; and
    an admin's role is set by the CLI only (the role route answers 409)."""
    admin = (WEB / "admin.js").read_text()
    p = admin.split("async function person()")[1].split("\nasync function ")[0]
    assert 'for (const f of ["trust-form", "trust-help", "role-form", "role-help"]) $(f).hidden = admin;' in p


def test_the_admin_page_sets_a_role_with_a_note_and_lists_the_changes() -> None:
    """The trusted-labeler control (R1 design, maintainer 2026-12-11): beside the trust
    control, contributor or trusted, a required note, POST …/role; the person's role
    changes listed from the trust report; what the maintainer judges by shown beside it."""
    html = (WEB / "admin.html").read_text()
    person = html.split('<section id="person"')[1].split("</section>")[0]
    assert person.index('id="trust-form"') < person.index('id="role-form"')
    role = person.split('<form id="role-form"')[1].split("</form>")[0]
    assert re.findall(r'<option value="([^"]+)"', role) == ["contributor", "trusted"]
    for t in ('id="role-note"', 'id="role-to"'):
        assert t in role, t
    assert 'id="role-changes"' in person and 'id="role-basis"' in person
    admin = (WEB / "admin.js").read_text()
    body = admin.split("async function setRole(")[1].split("\n// ---")[0]
    assert body.index("if (!note)") < body.index('method: "POST"')
    assert "`/api/admin/contributors/${id}/role`" in body and "{ role: to, note }" in body
    p = admin.split("async function person()")[1].split("\nasync function ")[0]
    assert "d.role_changes" in p and '$("role-to").value = d.role;' in p
    assert "entry.pages_done" in p and "entry.gold.agree" in p and "entry.decisions" in p
    assert '$("role-form").addEventListener("submit", setRole);' in admin


def test_the_admin_page_shows_decisions_and_both_readings_wrong() -> None:
    """Each contributor's decisions in the table, and the "Both readings wrong" tile
    with the counts and the rule's reading (admin.both_wrong)."""
    html = (WEB / "admin.html").read_text()
    head = html.split('<table id="people">')[1].split("</thead>")[0]
    cols = re.findall(r"<th[^>]*>(.*?)</th>", head)
    admin = (WEB / "admin.js").read_text()
    cells = _function(admin, "people").split("const tr = row(")[1].split(");")[0]
    assert len(cols) == cells.count(",") + 1  # one cell per column
    assert cols.index("decisions") == cols.index("gold") + 1
    assert cols.index("checks") == cols.index("decisions") + 1  # known-answer items (R1-2)
    assert cells.index("gold, num(c.decisions), checks, alerts") > 0
    tile = html.split('<div id="both-wrong"')[1].split("</details>")[0]
    for t in ("both-wrong-count", "both-wrong-limits", "both-wrong-reading", "both-wrong-detail"):
        assert f'id="{t}"' in tile, t
    assert "below 90%" in tile and "at least 75%" in tile
    bw = _function(admin, "bothWrong")
    for k in ("b.undone", "b.plants", "b.lower", "b.upper", "b.reading", "b.typed_first",
              "b.picked_first", "b.kept_pages", "b.single", "b.known"):
        assert k in bw, k
    assert "bothWrong(DATA);" in _function(admin, "load")


def test_the_pick_screen_goes_home_when_no_longer_a_decider() -> None:
    """Set back to contributor mid-queue (admin.set_role): a decision or the next item
    is refused (403), and the pick screen goes home saying why instead of staying on an
    item it can't decide."""
    js = (WEB / "app.js").read_text()
    nxt = js.split("async function nextItem()")[1].split("\nasync function ")[0]
    refused = nxt.split("if (r.status !== 200) {")[1].split("\n  }")[0]
    assert 'if (S.mode === "pick") { S.item = null; await goHome(); }' in refused
    assert refused.index("goHome") < refused.index('$("home-error").textContent = detail(r);')
    dec = js.split("async function decide(")[1].split("\nfunction ")[0]
    assert "if (r.status !== 409 && r.status !== 403) return;" in dec
    assert "await nextItem();" in dec


def test_text_inputs_stop_at_the_servers_caps() -> None:
    """The server refuses longer text with a 422 (labeler.app: LINE_MAX for a line's text,
    a decision, a report and a typo's words; NOTE_MAX for the trust note and a typo
    verdict's note). The inputs stop there too, the
    numbers kept in one module both pages import (web/limits.js), and match the server's
    when it has them."""
    limits = (WEB / "limits.js").read_text()
    line_max = int(re.search(r"export const LINE_MAX = (\d+);", limits)[1])
    note_max = int(re.search(r"export const NOTE_MAX = (\d+);", limits)[1])
    assert (line_max, note_max) == (400, 2000)
    app_py = (WEB.parent / "src/labeler/app.py").read_text()
    for name, n in (("LINE_MAX", line_max), ("NOTE_MAX", note_max)):
        m = re.search(rf"^{name} = (\d+)$", app_py, re.M)
        assert m is None or int(m[1]) == n, name  # the server's, once it caps (#120)
    app = (WEB / "app.js").read_text()
    assert 'import { LINE_MAX } from "./limits.js";' in app
    assert '$("text").maxLength = LINE_MAX;' in _function(app, "wire")
    assert '$("typo-meant").maxLength = LINE_MAX;' in _function(app, "wire")
    assert '$("typo-printed").maxLength = LINE_MAX;' in _function(app, "wire")
    admin = (WEB / "admin.js").read_text()
    assert 'import { LINE_MAX, NOTE_MAX } from "./limits.js";' in admin
    assert '$("trust-note").maxLength = NOTE_MAX;' in admin
    assert '$("role-note").maxLength = NOTE_MAX;' in admin
    form = _function(admin, "verdictForm")
    assert "intended.maxLength = LINE_MAX;" in form and "note.maxLength = NOTE_MAX;" in form
    # the admin's correction of a done line (a report)
    assert "box.maxLength = LINE_MAX;" in _function(admin, "findCorrect")
    # one text box takes every line's text (label, practice, a decision), and no other
    # text input on the screen takes free text but sign-in's, a misprint's words and
    # the admins' page search (a query, not stored)
    html = (WEB / "index.html").read_text()
    # (a checkbox takes no text: the agreement's credit choice)
    ids = re.findall(r'<(?:input|textarea)(?![^>]*type="checkbox")[^>]*\bid="([^"]+)"', html)
    # (and the finished pages' and the catalogue's find boxes: filters on the screen, sent
    # nowhere)
    assert sorted(ids) == [
        "books-q", "finished-q", "open-q", "signin-email", "signin-password", "signin-uid", "text",
        "typo-meant", "typo-printed",
    ], ids
    admin_html = (WEB / "admin.html").read_text()
    ids = re.findall(r'<(?:input|textarea)(?![^>]*type="checkbox")[^>]*\bid="([^"]+)"', admin_html)
    assert sorted(ids) == ["alpha", "correct-line-id", "role-note", "trust-note", "typo-line-id"], ids
    for src in (app, admin):  # the numbers live in limits.js only
        assert re.search(r"maxLength = \d", src) is None
    assert "maxlength" not in html.lower() and "maxlength" not in admin_html.lower()


def test_admins_open_a_chosen_page_and_correct_a_line() -> None:
    """Admins only (contributors see nothing new): home's Open a page searches the pages
    and opens a free one through the claim route, its refusal shown beside the search;
    the admin page's Correct a line sends a report on a looked-up line."""
    app = (WEB / "app.js").read_text()
    assert '$("open-card").hidden = me.role !== "admin";' in _function(app, "home")
    find = _function(app, "findPages")
    assert "/api/pages?q=${encodeURIComponent(q)}" in find
    assert 'claim(p.page, "open-msg", p.book)' in find and 'p.state === "free"' in find
    assert "$(error).textContent = detail(r);" in _function(app, "claim")
    html = (WEB / "index.html").read_text()
    assert '<details id="open-card" class="fold open-card" hidden>' in html  # folded (D4)
    admin = (WEB / "admin.js").read_text()
    correct = _function(admin, "findCorrect")
    assert "/api/admin/typos/lines/${encodeURIComponent(id)}" in correct
    assert "/api/admin/lines/${encodeURIComponent(ln.line_id)}/reports" in correct
    assert '$("correct-find").addEventListener("submit", findCorrect);' in admin


# ------------------------------------------------------------------ typos in the print
# (docs/phase_12_hosted_labeler.md, "Typo in print" and "Typos in the print"; maintainer,
# 2026-12-08)


def test_the_misprint_link_sits_under_the_box_and_opens_the_panel() -> None:
    """"Misprint in the book?" sits just under the box, right of the line's marks, a quiet
    link (maintainer, 2026-12-21); ⌥/Alt+T (by e.code: ⌥+T types † on a Mac) in the box or
    the readings opens the panel too. The panel has the box's words as chips, As printed ⇄
    Should be, Mark and Cancel, and the note on faded letters, word for word; Enter marks
    and Esc cancels there, never saving the line. Practice and the pick screen show none."""
    section = _label_section()
    assert section.index('id="text"') < section.index('class="typo-row"') < section.index(
        'id="typo-field"') < section.index('id="typo-notice"')
    row = section.split('class="typo-row"')[1].split("</div>\n")[1]
    assert re.findall(r'id="([^"]+)"', row) == ["typo"], row
    assert ('<button id="typo" class="link" type="button" title="Mark a word the printer set '
            'wrong (⌥T / Alt+T)">Misprint in the book?</button>') in row
    field = section.split('id="typo-field"')[1].split('<p id="typo-notice"')[0]
    text = " ".join(re.sub(r"<[^>]+>", " ", field).split())
    for words in ("Misprint in the book", "Which word is misprinted?",
                  "(drag or shift+click for several)", "As printed (stays in the box)", "⇄",
                  "Should be", "Mark misprint ⏎", "Cancel (Esc)",
                  "Only for a wrong letter the printer set. A faded or broken letter isn't a "
                  "misprint: type the letter meant in the box, with no mark."):
        assert words in text, words
    # the tab order: the chips (one stop), As printed, ⇄, Should be, Mark; ✕ is Esc's
    ids = re.findall(r'id="([^"]+)"', field)
    order = ["typo-words", "typo-printed", "typo-swap", "typo-meant", "typo-ok", "typo-cancel"]
    assert [i for i in ids if i in order] == order
    assert 'id="typo-words" class="typo-words" tabindex="0"' in field
    assert 'id="typo-close" type="button" class="x" tabindex="-1"' in field
    js = (WEB / "app.js").read_text()
    key = _function(js, "typoKey")
    assert 'e.code === "KeyT" && e.altKey && !e.ctrlKey && !e.metaKey' in key
    wire = _function(js, "wire")
    assert wire.count("if (typoKey(e)) { e.preventDefault(); if (!e.repeat) typoOpen(); return; }") == 2
    assert '$("typo").onclick = () => typoOpen();' in wire
    assert '$("typo-field").addEventListener("keydown", typoKeys);' in wire
    keys = _function(js, "typoKeys")
    assert "e.stopPropagation();" in keys and "typoClose();" in keys and "typoConfirm();" in keys
    # practice and the pick screen take no marks
    assert '"typo", "illegible"' in _function(js, "lineButtons")
    assert '$("typo").hidden = practice;' in js.split("async function enter(")[1].split("\nfunction ")[0]
    assert 'if (S.mode !== "label") return;' in _function(js, "typoOpen")


def test_the_panel_says_misprint_and_its_texts_are_the_maintainers() -> None:
    """The screen says "misprint", never "typo" (the code and the API keep typo); the
    panel's messages word for word (maintainer, 2026-12-21)."""
    js = (WEB / "app.js").read_text()
    for name, words in (
        ("TYPO_ASK", "Which word is misprinted?"),
        ("TYPO_TAP", "Tap the misprinted word"),
        ("TYPO_EMPTY", "Put the line in the box first: press a reading's number, or type it."),
        ("TYPO_SAME", "Should be is the same as the print. If the print is right, cancel."),
        ("TYPO_SPLIT", "The text rules would split or join words here: mark the words around it too."),
    ):
        assert f'const {name} = "{words}";' in js, name
    assert ('const TYPO_FULL = `This line has ${MAX_TYPOS} misprints marked, the most a line can '
            'take. `\n  + "Remove one to add another.";') in js
    assert ('const TYPO_FIXED = "The box has the corrected word. Type the misprint, as the book '
            'has it, in "\n  + "As printed.";') in js
    chips = _function(js, "typoChips")
    assert "`Misprint: ${m.printed} → ${m.intended || \"∅\"}`" in chips
    assert "open.onclick = () => typoOpen(m);" in chips
    render = _function(js, "typoRender")
    assert ('$("typo-ok").textContent = (st.replaces ? "Replace mark" : "Mark misprint") + '
            '(touch ? "" : " ⏎");') in render
    # by device, as prompts() words the rest (maintainer, 2026-12-21): no shift+click, Enter
    # or Esc to name on a touch screen
    assert ('$("typo-how").textContent = touch ? "(drag for several)" : '
            '"(drag or shift+click for several)";') in render
    assert '$("typo-cancel").textContent = touch ? "Cancel" : "Cancel (Esc)";' in render
    assert "if (S.typoAt) typoRender();" in _function(js, "prompts")
    # "same as the print" waits until a field was changed from its prefill, so nothing is
    # shown or announced as the panel opens; Mark stays disabled either way
    state = _function(js, "typoState")
    assert "if (intended === at.guess && untouched) return { replaces };" in state
    assert "return { msg: untouched ? TYPO_FIXED : TYPO_SAME, fixed: untouched, replaces };" in state
    assert "$(\"typo-ok\").disabled = !st.mark;" in render
    # the box empty: said in the panel, not under the box
    assert "TYPO_EMPTY" in render and "line-error" not in render
    # no "typo" left in anything the screen shows
    code = re.sub(r"(?m)(^|\s)//\s.*$", "", js)  # comments may say typo
    word = re.compile(r"(?<![-_.$\w])typos?(?![-_\w])", re.I)  # not an id, class or field
    for a, b in re.findall(r'"([^"\n]*)"|`([^`\n]*)`', code):
        t = a or b
        assert " " not in t or not word.search(t), t  # one word: an element's id
    html = re.sub(r"<!--.*?-->", "", _label_section(), flags=re.S)
    assert "typo" not in " ".join(re.sub(r"<[^>]+>", " ", html).split()).lower()


def test_the_panel_opens_on_a_chosen_place_and_prefills_both_fields() -> None:
    """The default choice (maintainer, 2026-12-21): a selection in the box, else the caret in
    a word but not at the box's end, else the one place the box differs from the readings,
    else none (the fields disabled, the chips focused). As printed: the words; Should be: a
    mark's reading, else another reading's words there, else the words. A mark's chip opens
    the panel on it. On a touch screen no field takes the focus."""
    js = (WEB / "app.js").read_text()
    opened = _function(js, "typoOpen")
    assert "typoPlaces(words, shown().map((o) => o.text.split(\" \").filter(Boolean)))" in opened
    assert "typoSelect(sel, from ? from.intended : null);" in opened
    assert opened.index("if (TOUCH.matches)") < opened.index('focusEnd($("typo-meant"));') < opened.index(
        '$("typo-words").focus();')
    select = _function(js, "typoSelect")
    assert "else meant = typoGuess(words, lo, hi - lo + 1) ?? printed;" in select
    assert "else if (had) meant = had.intended;" in select
    render = _function(js, "typoRender")
    assert 'for (const id of ["typo-printed", "typo-swap", "typo-meant"]) $(id).disabled = !sel;' in render
    guess = _function(js, "typoGuess")
    assert "for (const o of shown())" in guess and "counterpart(" in guess
    # a mark stores As printed's words; an edited As printed replaces the words in the box
    state = _function(js, "typoState")
    assert "count: printed.length, printed: printed.join(\" \"), intended" in state
    assert "const replaces = others.length < S.typos.length;" in state
    assert "if (others.length >= MAX_TYPOS) return { msg: TYPO_FULL, replaces };" in state
    confirm = _function(js, "typoConfirm")
    assert "typoRewrite(box.value, at.words, S.typos, at.sel, st.mark)" in confirm
    assert "S.typoText = box.value;" in confirm and "box.setSelectionRange(end, end);" in confirm
    assert '$("typo-printed").select();' in confirm
    # the chips: a tap, a drag or shift+click, the arrows; 44 px, and the page pans vertically
    css = (WEB / "app.css").read_text()
    assert "touch-action: pan-y;" in re.search(r"\n\.typo-words \{([^}]*)\}", css)[1]
    chip = re.search(r"\n\.typo-words \.w \{([^}]*)\}", css)[1]
    assert "min-width: 44px; min-height: 44px;" in chip
    assert "background: var(--warn)" in re.search(r"\n\.typo-words \.w\.on \{([^}]*)\}", css)[1]
    assert "underline dotted" in re.search(r"\n\.typo-words \.w\.marked \{([^}]*)\}", css)[1]
    wired = _function(js, "wireTypoWords")
    assert "typoPick(i, e.shiftKey);" in wired
    assert "typoArrow(e);" in _function(js, "typoKeys")
    # a touch chooses on lifting or on its first sideways move, never on landing, so a
    # scroll that starts on a chip changes nothing
    down = wired.split('row.addEventListener("pointerdown"')[1].split("});")[0]
    branch = down.split('if (e.pointerType === "touch") {')[1].split("\n    }")[0]
    assert branch.split() == ["touch", "=", "{", "i,", "x:", "e.clientX,", "y:", "e.clientY", "};", "return;"]
    assert "if (dx < TOUCH_SLOP || dx <= dy) return;" in wired
    assert "if (touch) typoPick(touch.i, false); // a tap" in wired
    assert 'row.addEventListener("pointercancel", () => { drag = false; touch = null; });' in wired


def test_the_chips_speak_to_a_screen_reader_and_marks_are_in_the_tab_order() -> None:
    """Each word chip has an id, and the listbox points at the end that moves
    (aria-activedescendant); a mark's "Misprint: X → Y" chip is a button in the Tab order,
    so the panel can be reopened from the keyboard."""
    js = (WEB / "app.js").read_text()
    render = _function(js, "typoRender")
    assert "c.id = `typo-w-${i}`;" in render
    assert ('row.setAttribute("aria-activedescendant", `typo-w-${at.anchor === sel[0] ? sel[1] : '
            'sel[0]}`);') in render
    assert 'row.removeAttribute("aria-activedescendant");' in render
    chips = _function(js, "typoChips")
    opener = chips.split('const open = document.createElement("button");')[1].split("const x =")[0]
    assert "tabIndex" not in opener
    assert "x.tabIndex = -1;" in chips


def _run_js(js: str, names: list[str], run: str) -> object:
    """app.js's functions `names`, with its word patterns, run in node; the JSON printed."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node")
    consts = "".join(re.search(rf"\nconst {c} = [^\n]+\n", js)[0]
                     for c in ("ZERO_WIDTH", "WORD", "MAX_TYPOS", "TYPO_PLACE_MAX"))
    src = consts + "".join(f"function {n}(" + _function(js, n) for n in names)
    out = subprocess.run([node, "-e", src + run], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_as_printed_rewrite_runs() -> None:
    """typoRewrite, run: As printed in place of the chosen words, the marks they overlap
    replaced, and the marks after them moved by the change in the word count, so each mark
    still names its words in the new box."""
    js = (WEB / "app.js").read_text()
    box = "ա բ գ դ ե զ"
    mk = lambda word, printed, intended="օ": {  # noqa: E731
        "word": word, "count": len(printed.split(" ")), "printed": printed, "intended": intended}
    cases = {
        # 2 words to 1: բ գ printed as բգ; the mark on ե moves back one
        "shrink": ([mk(0, "ա"), mk(4, "ե")], [1, 2], mk(1, "բգ", "բ գ")),
        # 1 word to 3: գ printed as գ x y; the marks on ե and զ move on two
        "grow": ([mk(4, "ե"), mk(5, "զ")], [2, 2], mk(2, "գ x y", "գ")),
        # a mark on դ replaced by a 2-word As printed; the mark on զ moves on one
        "replace": ([mk(3, "դ"), mk(5, "զ")], [3, 3], mk(3, "դ դ", "դ")),
        # As printed unedited: the text stays, a mark across the choice goes, others stay
        "same": ([mk(1, "բ գ"), mk(4, "ե")], [2, 2], mk(2, "գ")),
    }
    # As printed unedited over words a double space, a no-break space or a word of
    # zero-width characters alone parts: the box is kept, its spacing too (an unedited
    # reading still counts as picked)
    spaced = "աա  բբ\u00a0գգ \u200b դդ"
    cases["spaced"] = ([mk(3, "դդ")], [0, 2], mk(0, "աա բբ գգ"))
    run = f"""
const box = {json.dumps(box)}, cases = {json.dumps(cases)};
const out = {{}};
for (const [k, [marks, sel, mark]] of Object.entries(cases)) {{
  const raw = k === "spaced" ? {json.dumps(spaced)} : box, ws = boxWords(raw);
  const r = typoRewrite(raw, ws, marks, sel, mark);
  const now = boxWords(r.text).map((w) => w.text);
  out[k] = {{ text: r.text, marks: r.marks.map((m) => [m.word, m.printed]),
    stand: r.marks.every((m) => now.slice(m.word, m.word + m.count).join(" ") === m.printed) }};
}}
console.log(JSON.stringify(out));"""
    out = _run_js(js, ["boxWords", "typoRewrite"], run)
    assert out["shrink"] == {"text": "ա բգ դ ե զ", "marks": [[0, "ա"], [1, "բգ"], [3, "ե"]], "stand": True}
    assert out["grow"] == {"text": "ա բ գ x y դ ե զ", "marks": [[2, "գ x y"], [6, "ե"], [7, "զ"]],
                           "stand": True}
    assert out["replace"] == {"text": "ա բ գ դ դ ե զ", "marks": [[3, "դ դ"], [6, "զ"]], "stand": True}
    assert out["same"] == {"text": box, "marks": [[2, "գ"], [4, "ե"]], "stand": True}
    assert out["spaced"] == {"text": spaced, "marks": [[0, "աա բբ գգ"], [3, "դդ"]], "stand": True}


def test_the_default_choice_runs() -> None:
    """typoPlaces, typoDefault and typoGuess, run on a line whose second word a reading
    prints otherwise: the caret at the box's end (where it sits after a prefill) takes the one
    place the box differs; the caret in a word or a selection takes theirs; two places, a
    reading with a word more, or none, take nothing."""
    js = (WEB / "app.js").read_text()
    box = "վուեսցէ. Տեառէ է երկիր. Առ քեզ տէր"
    fixed = box.replace("Տեառէ", "Տեառն")
    # a place of three words opens chosen, one of four opens with nothing (TYPO_PLACE_MAX)
    three = "վուեսցէ. Տեառն էր երկիրս. Առ քեզ տէր"
    four = "վուեսցէ. Տեառն էր երկիրս. Առն քեզ տէր"
    box46 = "եւ այլ վ 46․ զհողի իմ։ Եւ տեառնա֊"
    reading46 = box46.replace("զհողի", "զհոգի")
    run = f"""
const box = {json.dumps(box)}, w = (t) => t.split(" ");
const ws = boxWords(box), words = ws.map((x) => x.text);
const end = box.length, at = box.indexOf("է երկիր");
const def = (readings, a, b) => typoDefault(box, ws, a, b, typoPlaces(words, readings.map(w)));
console.log(JSON.stringify({{
  words: words.length,
  oneAtEnd: def([{json.dumps(fixed)}], end, end),
  noneAtEnd: def([box], end, end),
  caretIn: def([{json.dumps(fixed)}], at, at),
  selection: def([], 10, at + 1),
  twoPlaces: def([{json.dumps(fixed)}, {json.dumps(box.replace("քեզ", "քէզ"))}], end, end),
  samePlace: def([{json.dumps(fixed)}, {json.dumps(fixed.replace("Տեառն է", "Տեառն եւ"))}], end, end),
  wordMore: def([{json.dumps(box + " ամէն")}], end, end),
  threeWords: def([{json.dumps(three)}], end, end),
  fourWords: def([{json.dumps(four)}], end, end),
  places: typoPlaces(words, [w({json.dumps(fixed)}), w({json.dumps(box.replace("Առ քեզ", "Առ"))})]),
  guess: counterpart(words, w({json.dumps(fixed)}), 1, 1),
  guesses: [[1, 1], [0, 1], [1, 2]].map(([f, c]) => typoGuess(words, f, c)),
  guesses46: (() => {{
    READ = [{json.dumps(reading46)}];
    const ws46 = boxWords({json.dumps(box46)}).map((x) => x.text);
    return [[4, 1], [3, 1], [1, 3], [3, 2]].map(([f, c]) => typoGuess(ws46, f, c));
  }})(),
  one: typoDropped([{{printed: "Տեառէ"}}]),
  two: typoDropped([{{printed: "Տեառէ"}}, {{printed: "քեզ"}}]),
  stands: [standing(["ա", "բ", "գ"], ["գ"], 1), standing(["ա", "գ", "գ"], ["գ"], 0),
    standing(["ա", "բ"], ["բ"], 1)],
}}));"""
    # the readings shown (shown()): the fixed line; then p.491's first line, where reading 2
    # has զհոգի for զհողի, right after 46․
    run = (f"let READ = [{json.dumps(fixed)}];\n"
           "function shown() { return READ.map((text) => ({ text })); }\n" + run)
    out = _run_js(js, ["boxWords", "wordMatch", "counterpart", "typoGuess", "typoPlaces",
                       "typoDefault", "typoDropped", "standing"], run)
    assert out["words"] == 7
    assert out["oneAtEnd"] == [1, 1]
    assert out["noneAtEnd"] is None
    assert out["caretIn"] == [2, 2]
    assert out["selection"] == [1, 2]
    assert out["twoPlaces"] is None
    assert out["samePlace"] == [1, 2]  # two readings' overlapping runs are one place
    assert out["wordMore"] is None  # a reading's extra word: nothing in the box to choose
    assert int(re.search(r"const TYPO_PLACE_MAX = (\d+);", js)[1]) == 3
    assert out["threeWords"] == [1, 3]
    assert out["fourWords"] is None
    assert out["places"] == [[1, 1], [5, 5]]
    assert out["guess"] == ["Տեառն"]
    # Should be's guess only where exactly the chosen words differ: a neighbouring word
    # that differs never joins it (maintainer, 2026-12-21). 46․, or այլ վ 46․, before the
    # differing զհողի guessed "46․ զհոգի" and "այլ վ 46․ զհոգի" before.
    assert out["guesses"] == ["Տեառն", None, None]
    assert out["guesses46"] == ["զհոգի", None, None, None]
    assert out["one"] == ("The misprint mark on «Տեառէ» was removed: that word changed. Mark it "
                          "again if you need to.")
    assert out["two"] == ("The misprint marks on «Տեառէ», «քեզ» were removed: those words "
                          "changed. Mark them again if you need to.")
    assert out["stands"] == [2, -1, 1]


def test_the_screens_words_are_the_servers() -> None:
    """A mark's word index is the server's (typos.tokens): runs between Python's
    whitespace, a word of zero-width characters alone skipped, with the fold's zero-width
    characters."""
    js = (WEB / "app.js").read_text()
    zw = re.search(r"const ZERO_WIDTH = /\[(.+?)\]/g;", js)[1]
    shared = (REPO / "grabar_shared/src/grabar_shared/text.py").read_text()
    assert re.search(r'_ZERO_WIDTH = dict\.fromkeys\(map\(ord, "(.+?)"\)\)', shared)[1] == zw
    space = re.search(r"const WORD = /\[\^(.+?)\]\+/g;", js)[1]
    pattern = re.compile(f"[^{space}]+")
    every = "".join(chr(c) for c in range(0x3001) if chr(c).isspace())
    assert "".join(pattern.findall(every)) == ""  # no Python space is part of a word
    probe = f"a{every}b​c"
    assert pattern.findall(probe) == probe.split()
    assert 'if (m[0].replace(ZERO_WIDTH, ""))' in _function(js, "boxWords")
    from labeler import typos as ty

    assert int(re.search(r"const MAX_TYPOS = (\d+);", js)[1]) == ty.MAX_MARKS


def test_marks_ride_with_the_save_and_come_back_with_the_line() -> None:
    """A line's marks go with its save only when it is saved done (typed, or a reading
    picked from the box unedited), wait in the queue with it, stay with a refused save,
    and come back from the package; edited, a mark follows its words or is dropped. A
    line without a mark sends nothing more."""
    js = (WEB / "app.js").read_text()
    flush = _function(js, "flush")
    assert "if (item.typos && item.typos.length) body.typos = sent(item.typos);" in flush
    assert "typos: item.typos" in _function(js, "settle")
    assert "typos: l.saved.typos" in _function(js, "latest")
    sub = _function(js, "submit")
    assert 'if (status_ === "done" && S.typos.length) item.typos = S.typos;' in sub
    pick = _function(js, "pick")
    assert "if (S.typos.length) item.typos = S.typos;" in pick
    go = _function(js, "go")
    assert "typoRestore(marks);" in go and "prefill(keyed, false)" in go
    assert "typoEdited();" in _function(js, "prefill")
    assert "typoEdited();" in js.split('$("text").addEventListener("input"')[1].split("\n")[0]


def test_the_reveal_and_the_admin_plants_say_a_plant_was_marked_as_a_typo() -> None:
    js = (WEB / "app.js").read_text()
    item = _function(js, "plantItem")
    assert "if (p.typo_marked)" in item and "Check the page before marking a misprint." in item
    admin = (WEB / "admin.js").read_text()
    assert 'p.typo_marked ? el("span", { class: "role" }, "marked as a typo") : null' in admin


def test_the_pick_screen_says_which_words_were_marked_as_a_typo() -> None:
    js = (WEB / "app.js").read_text()
    assert "pickTypos(it.options);" in js.split("async function nextItem(")[1].split("\nfunction ")[0]
    assert "marked as a misprint in the book" in _function(js, "pickTypos")
    assert 'id="pick-typos"' in _label_section()


def test_the_admin_page_has_the_typo_queue() -> None:
    """Each place with its line image, its text, who marked it and the verdicts; any live
    line by its id; the note is public."""
    html = (WEB / "admin.html").read_text()
    section = html.split('<section id="v-typos"')[1].split("\n  </section>")[0]
    assert "Typos marked" in section and 'id="typo-find"' in section
    admin = (WEB / "admin.js").read_text()
    form = _function(admin, "verdictForm")
    assert '"Public note (published in typos.jsonl) "' in form
    from labeler import typos as ty

    for v in ty.VERDICTS:
        assert f'"{v}")' in form, v
    for c in ty.CLASSES:
        assert f'el("option", {{ value: "{c}" }}, "{c}")' in form, c
    assert 'api("/api/admin/typos", { method: "POST", body })' in form
    assert "/api/admin/typos/lines/${encodeURIComponent(id)}" in _function(admin, "findLine")
    assert "/api/admin/pages/${pageNo}/image" in _function(admin, "pageImage")
    assert "cutLine(c, ln.boundary, viewFor(c, ln.bbox, TYPO_LINE_HEIGHT), img)" in _function(admin, "lineImage")
    # loaded once and after each verdict, never by load() (α, a trust change), so a verdict
    # form being filled in stays
    assert "loadTypos" not in admin.split("async function load(")[1].split("\n}\n")[0]
    # load() routes again (a trust change), and the route loads them only the first time
    assert "TYPOS === null" in _function(admin, "route") and "route(false);" in _function(admin, "load")
    # the view's first opening loads them (D2)
    assert 'if (view === "typos" && TYPOS === null) loadTypos();' in _function(admin, "route")
    # the place's offsets come from the server (typo_review: at, end)
    assert "marked(row.text, row.at, row.text.slice(row.at, row.end))" in admin
    assert "function wordsAt(" not in admin


def test_a_stale_typo_mark_never_gets_the_line_refused() -> None:
    """A mark whose words changed would make the server refuse the whole save: an edit of
    the box (typed, the palette, a prefill) moves or drops each mark, with a notice naming
    its words (maintainer, 2026-12-21), and an open panel shows the box's words again, its
    choice kept where its words still stand; and a save checks every mark first, taking a
    stale one off and waiting for another Enter."""
    js = (WEB / "app.js").read_text()
    edited = _function(js, "typoEdited")
    assert "typoFollow();" in edited and "standing(" in edited
    assert "typoEdited();" in js.split('$("text").addEventListener("input"')[1].split("\n")[0]
    assert "typoEdited();" in _function(js, "insert")
    assert "if (follow) typoEdited();" in _function(js, "prefill")
    assert "typoNotice(typoDropped(dropped));" in _function(js, "typoFollow")
    stale = _function(js, "typoStale")
    assert "now.slice(m.word, m.word + m.count).join(\" \") === m.printed" in stale
    assert "typoNotice(typoDropped(" in stale
    assert 'if (S.mode === "label" && status_ === "done" && typoStale()) return;' in _function(js, "submit")
    # pick is called from submit alone, after that check
    assert "typoStale()" not in _async_function(js, "pick")
    assert 'id="typo-notice"' in _label_section()


def _js_regex(src: str) -> re.Pattern:
    """A JS regex literal of app.js as Python compiles it (the syntax used is common)."""
    body = re.fullmatch(r"/(.+)/[dg]*", src.strip().rstrip(","))[1]
    return re.compile(body)


def test_the_field_reads_the_intended_words_as_the_server_does() -> None:
    """typos.make reads the intended reading in its line with text.normalize: the fold,
    chapter numerals upper-cased, then the ՚ի rule. The field does the same (serverRead,
    readIn), so a reading the rules make the printed word (ժա for ԺԱ in a citation, ի for
    ՚ի) is refused there and not with the save. Its patterns are text.py's: compared here
    on every ceiling reading and on cases of each rule."""
    from grabar_shared import text as tx

    js = (WEB / "app.js").read_text()
    assert re.search(r'const NUMERALS = "(\S+)";', js)[1] == tx.NUMERALS
    block = js.split("const CHAPTER = [")[1].split("];")[0]
    chapter = [_js_regex(ln) for ln in block.strip().splitlines()]
    standalone = _js_regex(re.search(r"const STANDALONE_I = (/.+/g);", js)[1])
    assert standalone.pattern == tx.STANDALONE_I.pattern

    def spans(patterns: list[re.Pattern], text: str) -> set:
        return {m.span(1) for p in patterns for m in p.finditer(text)}

    preds = json.loads((REPO / "data/ocr_predictions/ceiling/corr-gemini-4-v4+rules.json").read_text())
    samples = [tx.fold(t) for t in preds["lines"].values()] + [
        "Զաքար․ ժա․ 11․", "վ․ ԺԴ․ 6", "Սաղ․ իզ․", "Սաղմոս ԻԶ․", "այն․ 3․", "ի․ 3․ ի տէր"
    ]
    assert len(samples) > 400
    for t in samples:
        assert spans(chapter, t) == spans(list(tx.CHAPTER), t), t
    serve = _function(js, "serverRead")
    assert "if (numeral(m[1]))" in serve and 'replace(STANDALONE_I, "$1՚ի")' in serve
    assert "serverRead(" in _function(js, "readIn")
    state = _function(js, "typoState")
    assert "const asPrinted = readIn(toks, lo, printed.length, printed.join(\" \"));" in state
    assert "if (meant === asPrinted)" in state


# ------------------------------------------------------------------ the UX redesign
# (maintainer, 2026-12-23: D1-D10; the shared parts in chrome.js and chrome.css)


def test_both_pages_share_the_top_bar_and_chrome() -> None:
    """One top bar on both pages (D1): the name going home, Labeling | Admin with
    aria-current, the account menu; chrome.js and chrome.css shared, as marks.js is."""
    chrome = (WEB / "chrome.js").read_text()
    for name in ("wireTopbar", "adminBadge", "remember", "rememberAll", "stackLabels", "ago"):
        assert f"export function {name}(" in chrome, name
    assert "export class Pager {" in chrome
    for page, js in (("index.html", "app.js"), ("admin.html", "admin.js")):
        html = (WEB / page).read_text()
        assert '<link rel="stylesheet" href="chrome.css">' in html, page
        header = html.split('<header class="topbar">')[1].split("</header>")[0]
        assert 'class="brand" href="/"' in header and 'aria-label="Main"' in header
        assert '<details id="account" class="account" hidden>' in header
        assert 'id="sign-out"' in header and 'id="agreement-link"' in header
        assert 'from "./chrome.js";' in (WEB / js).read_text(), js
    admin = (WEB / "admin.html").read_text()
    assert ('<a id="nav-admin" href="admin.html" aria-current="page">Admin' in admin)
    # a contributor who opens the admin page sees no admin nav: shown once the stats answer
    assert '<nav id="nav" class="nav" aria-label="Main" hidden>' in admin
    assert '$("nav").hidden = out || r.status === 0;' in _function((WEB / "admin.js").read_text(), "load")
    # the admin page's "Agreement and credit" opens the labeling screen's (/#agreement)
    assert '<a id="agreement-link" href="/#agreement">' in admin
    assert 'if (location.hash === "#agreement") {' in _function((WEB / "app.js").read_text(), "start")
    # focus mode: no nav on the label screen (nor on the agreement)
    css = (WEB / "chrome.css").read_text()
    assert "body.screen-label .topbar .nav, body.screen-agreement .topbar .nav { display: none; }" in css
    # the menu: Esc closes it and gives the focus back to its summary
    top = _function(chrome, "wireTopbar")
    assert 'e.key === "Escape"' in top and 'menu.querySelector("summary").focus();' in top


def test_folded_sections_remember_per_person_and_device() -> None:
    """<details class="fold">, remembered in localStorage as labeler.fold.<uid>.<id> (D4):
    action items open by default, reference panels closed."""
    chrome = (WEB / "chrome.js").read_text()
    assert "const key = `labeler.fold.${uid}.${details.id}`;" in _function(chrome, "remember")
    assert 'details.addEventListener("toggle"' in _function(chrome, "remember")
    assert "rememberAll(S.uid);" in _function((WEB / "app.js").read_text(), "start")
    assert "rememberAll(uid);" in (WEB / "admin.js").read_text()
    admin = (WEB / "admin.html").read_text()
    assert '<details id="fold-attention" class="fold" open>' in admin  # an action item
    for closed in ("fold-catch", "fold-both", "fold-acc", "fold-judged"):
        assert re.search(rf'<details id="{closed}" class="fold[^"]*">', admin), closed
    html = (WEB / "index.html").read_text()
    for closed in ("team-card", "open-card"):
        assert re.search(rf'<details id="{closed}" class="fold[^"]*" hidden>', html), closed


def test_one_pager_pages_every_list_and_says_where_it_is() -> None:
    """One pager (D6, phase 1, on the client): the range in a polite live region, Newer and
    Older (Previous and Next in page order) named for their list, and a page change moves
    the focus to the list's heading. Home 10 to a page, the admin page 25 (plants 10 on a
    phone)."""
    chrome = (WEB / "chrome.js").read_text()
    pager = chrome.split("export class Pager {")[1].split("\n}\n")[0]
    assert 'el("span", { class: "range", "aria-live": "polite" })' in pager
    assert 'this.heading.setAttribute("tabindex", "-1");' in pager and "this.heading.focus();" in pager
    assert 'this.prev.setAttribute("aria-label", `${back} ${this.noun}`);' in pager
    admin = (WEB / "admin.js").read_text()
    assert "const PAGE_SIZE = 25;" in admin and "const PLANTS_PHONE = 10;" in admin
    for name in ("attention", "alerts", "plants", "typos", "judged"):
        assert f"PAGERS.{name} = new Pager(" in admin, name


def test_the_admin_page_shows_one_view_at_a_time_by_its_hash() -> None:
    """Views by hash under a sticky section nav (D2): #overview, #people, #alerts,
    #plants, #typos, #tools; #people/<id> one person, and the old #c<id>, which the alert
    emails link (alerts.py), becomes it. Still one GET /api/admin/stats."""
    admin = (WEB / "admin.js").read_text()
    where = _function(admin, "where")
    assert "location.hash.match(/^#c(\\d+)$/)" in where
    assert 'history.replaceState(null, "", `#people/${old[1]}`);' in where
    route = _function(admin, "route")
    assert 'a.setAttribute("aria-current", String(a.getAttribute("href") === `#${view}`));' in route
    assert "document.title = " in route
    assert '$(id !== null && DATA ? "person-h" : `h-${view}`).focus();' in route
    assert admin.count("api(`/api/admin/stats") == 1
    html = (WEB / "admin.html").read_text()
    nav = html.split('<nav id="subnav"')[1].split("</nav>")[0]
    for v in ("overview", "people", "alerts", "plants", "typos", "tools"):
        assert f'<a href="#{v}">' in nav, v
        assert f'data-view="{v}"' in html and f'id="h-{v}" tabindex="-1"' in html, v


def test_alerts_group_repeats_and_tables_stack_on_a_phone() -> None:
    """Alerts grouped by person and kind, on by default, with Who and Kind filters (D7);
    Alerts, Plants and Attention as cards on a phone, each cell labelled by its column
    (D10); the contributors table scrolls sideways, its name column sticky (D9)."""
    html = (WEB / "admin.html").read_text()
    assert '<input type="checkbox" id="alerts-group" checked>' in html
    for t in ("alerts-who", "alerts-kind", "plants-who", "plants-result", "plants-source"):
        assert f'<select id="{t}">' in html, t
    for t in ("attention", "alerts", "plants"):
        assert f'<table id="{t}" class="stack">' in html, t
    assert '<div class="scroll-x">\n        <table id="people">' in html
    admin = (WEB / "admin.js").read_text()
    grouped = _function(admin, "grouped")
    assert "const k = `${a.contributor}|${a.kind}`;" in grouped
    assert 'if ($("alerts-group").checked) alerts = grouped(alerts);' in _function(admin, "alertsView")
    css = (WEB / "chrome.css").read_text()
    assert 'table.stack td[data-h]::before { content: attr(data-h) ": ";' in css
    assert ".scroll-x th:first-child, .scroll-x td:first-child { position: sticky; left: 0;" in css


def test_the_contrast_tokens_and_touch_targets() -> None:
    """D8: blue text, the primary button's fill, the danger text and control outlines at
    WCAG 2.2 contrast on the dark theme; the bar's, the menu's, the pager's and the rows'
    targets at least 44 px."""
    css = (WEB / "chrome.css").read_text()
    for token in ("--accent-text: #7aa9ff;", "--accent-btn: #3a70d4;", "--danger-text: #f07a73;",
                  "--border-strong: #787e8d;"):
        assert token in css, token

    def lum(hex_: str) -> float:
        c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    def ratio(a: str, b: str) -> float:
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    bg, panel = "#1e1f24", "#2a2c33"
    assert ratio("#7aa9ff", bg) >= 4.5 and ratio("#7aa9ff", panel) >= 4.5
    assert ratio("#ffffff", "#3a70d4") >= 4.5 and ratio("#ffffff", "#2f62c0") >= 4.5
    assert ratio("#f07a73", bg) >= 4.5
    assert ratio("#787e8d", bg) >= 3 and ratio("#787e8d", panel) >= 3
    for sel in (".topbar .menu button, .topbar .menu a", ".pager button", ".seg button"):
        body = re.search(re.escape(sel) + r" \{([^}]*)\}", css)[1]
        assert "min-height: 44px" in body, sel
    assert "min-height: 48px" in (WEB / "app.css").read_text().split("ol.pages li > button {")[1].split("}")[0]


def test_ago_reads_by_calendar_day() -> None:
    """chrome.js's ago: "today, 12:15 PM", "yesterday, …", "N days ago", then the date."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node")
    script = """
import { ago } from "%s";
const now = new Date(2026, 11, 23, 12, 15);
const out = [new Date(2026, 11, 23, 0, 5), new Date(2026, 11, 22, 23, 59),
  new Date(2026, 11, 20, 9, 0), new Date(2026, 11, 1, 9, 0), new Date(2025, 0, 2, 9, 0)]
  .map((t) => ago(t.toISOString(), now));
console.log(JSON.stringify(out));
""" % (WEB / "chrome.js").as_uri()
    r = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True,
                       env={"TZ": "America/New_York", "LANG": "en_US.UTF-8", "PATH": ""})
    if r.returncode and "document" in r.stderr:
        pytest.skip("chrome.js needs a DOM at import")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out[0].startswith("today, ") and out[1].startswith("yesterday, ")
    assert out[2] == "3 days ago"
    assert "2026" not in out[3] and "2025" in out[4]


def test_a_decider_keeps_their_check_results_with_nothing_to_decide() -> None:
    """The Changes to decide strip holds the checks' results ("found X of Y. Results"): it
    shows while changes wait or I have results, and with none waiting only the Decide
    button goes."""
    dash = _function((WEB / "app.js").read_text(), "dashboard")
    assert '$("decide-card").hidden = !(waiting || checked);' in dash
    assert '$("decide").hidden = !waiting;' in dash
    assert '$("checks-wrap").hidden = !checked;' in dash
    html = (WEB / "index.html").read_text()
    card = html.split('<div id="decide-card"')[1].split("</div>")[0]
    assert 'id="checks-wrap"' in card and 'id="decide"' in card


def test_the_people_tables_header_does_not_stick_inside_its_scroller() -> None:
    """admin.css sticks headers under the bars; inside .scroll-x that would draw the name
    header over the rows, so there it only sticks to the left."""
    css = (WEB / "chrome.css").read_text()
    assert ".scroll-x th { top: auto; }" in css
    assert ".acc-table:not(.wide) { width: auto; }" in (WEB / "admin.css").read_text()



def test_a_printed_number_names_its_part_in_a_book_with_two_paginations() -> None:
    """The Ճաշոց prints two paginations, each from 1 (maintainer, 2026-12-23): its printed
    number is named with its part, on the screen and the admin page; the Տօնացոյց's isn't
    (no ``parts``)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node")
    app, admin = (WEB / "app.js").read_text(), (WEB / "admin.js").read_text()
    parts = [[7, 424, "Part 1"], [427, 824, "Part 2"]]
    screen = (
        f"const S = {{books: [{{id: 'tonatsoyts'}}, {{id: 'chashots', parts: {json.dumps(parts)}}}]}};"
        + "function printedAs(" + _function(app, "printedAs")
        + "console.log(JSON.stringify([pageName({book: 'chashots', page: 101, page_number: '95'}), "
        "pageName({book: 'chashots', page: 520, page_number: '94'}), "
        "pageName({book: 'chashots', page: 3, page_number: null}), "
        "pageName({book: 'tonatsoyts', page: 520, page_number: '61'})]));"
    )
    out = json.loads(subprocess.run([node, "-e", screen], capture_output=True, text=True,
                                    check=True).stdout)
    assert out == ["Page 101 (Part 1, printed 95)", "Page 520 (Part 2, printed 94)", "Page 3",
                   "Page 520 (printed 61)"]
    for shown in ("current-page", "page-title"):
        assert f'$("{shown}").textContent = pageName(' in app
    assert "printed ${" not in app.replace(_function(app, "printedAs"), "")
    page = "function page(" + _function(admin, "page")
    run = "console.log(JSON.stringify([page(101, '95'), page(520, '94'), page(null)]));"
    for data, want in (
        ({"book": "chashots", "parts": parts},
         ["p101 (Part 1, 95)", "p520 (Part 2, 94)", "–"]),
        ({"book": "tonatsoyts"}, ["p101 (95)", "p520 (94)", "–"]),
    ):
        src = f"const DATA = {json.dumps(data)};" + page + run
        got = subprocess.run([node, "-e", src], capture_output=True, text=True, check=True)
        assert json.loads(got.stdout) == want
