"""The reader (``reader_web/``, Phase 13 step 4) against the build's files: its functions
under Node, every character of a bundle resolving in JavaScript to the line the build
gives, the local server's headers, the page images, and the component in headless Chrome
from another origin. Node and Chrome are optional: without them those tests skip."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import edition_fixtures as fx
from edition import build, bundle, images, layout, release, segments, serve, sources, units

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "reader_web"
DRAFT = ROOT / "corpus" / "book.grabar.draft.md"
CERTAINTY = ROOT / "corpus" / "book.grabar.draft.certainty.json"
NODE = shutil.which("node")
CHROME = os.environ.get("GRABAR_CHROME") or next(
    (c for c in (shutil.which("google-chrome"), shutil.which("chromium"),
                 "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
     if c and Path(c).exists()), None)


def _fixture_edition(tmp_path: Path) -> build.Edition:
    source = sources.default(sources.load(fx.write_sources(tmp_path)))
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    unit_list, members = units.load(fx.write_sections(tmp_path), lay.book_order())
    rel = release.from_export(fx.write_export(tmp_path))
    return build.build("reading-0", source, lay, rel, unit_list, members)


def _bundle(ed: build.Edition, out: Path) -> Path:
    """The edition's bundle, with expect.json: each reading character's line, by
    segments.resolve (what the JavaScript must agree with)."""
    bundle.write(ed, out, None, {})
    expect = {"edition": ed.edition_id, "characters": sum(len(r.text) for r in ed.readings.values()),
              "units": {uid: [segments.resolve(r, i).line_id for i in range(len(r.text))]
                        for uid, r in ed.readings.items()}}
    (out / "expect.json").write_text(json.dumps(expect), encoding="utf-8")
    return out


def _node(bundle_dir: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "GRABAR_READER_BUNDLE": str(bundle_dir)} if bundle_dir else None
    return subprocess.run([NODE, "--test", "--test-reporter=tap", str(WEB / "tests" / "reader.test.mjs")],
                          capture_output=True, text=True, env=env, timeout=300)


@pytest.mark.skipif(NODE is None, reason="no node")
def test_the_readers_functions_and_the_fixture_bundle_under_node(tmp_path):
    ed = _fixture_edition(tmp_path)
    run = _node(_bundle(ed, tmp_path / "out"))
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-2000:]
    assert "# fail 0" in run.stdout and "# skipped 0" in run.stdout


@pytest.mark.skipif(NODE is None, reason="no node")
def test_every_character_of_the_book_resolves_alike_in_javascript(tmp_path):
    """The gate's "Links" check in full, not a sample: each of the draft's reading
    characters opens, in the reader's own code, the line the build gives, boxed on its
    page."""
    if not DRAFT.exists():
        pytest.skip("no machine draft in this checkout")
    source = sources.default(sources.load(ROOT / "data" / "edition" / "sources.json"))
    lay = layout.load(ROOT / "data" / "verified_lines", source["layout"])
    unit_list, members = units.load(ROOT / "data" / "sections" / "sections.csv", lay.book_order())
    rel = release.from_draft_book(DRAFT, CERTAINTY, source["layout"])
    ed = build.build("reading-0", source, lay, rel, unit_list, members)
    out = _bundle(ed, tmp_path / "book")
    assert len(list((out / "reader" / "v" / "reading-0" / "pages").iterdir())) == len(lay.pages) == 191
    run = _node(out)
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-2000:]
    assert "# skipped 0" in run.stdout


def _renders(root: Path, size: tuple[int, int] = (600, 900)) -> Path:
    from PIL import Image

    d = root / "renders"
    for page in fx.PAGES:
        (d / f"page_{page}").mkdir(parents=True)
        Image.new("RGB", size, (240, 235, 220)).save(d / f"page_{page}" / "render.png")
    return d


def test_the_page_images_at_two_widths(tmp_path):
    assert bundle.image_files("J1915", 458, 2192, 3284) == [
        [1100, 1648, "J1915/p458-1100.webp"], [2192, 3284, "J1915/p458-2192.webp"]]
    assert bundle.image_files("J1915", 10, 600, 900) == [[600, 900, "J1915/p10-600.webp"]]
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    renders = _renders(tmp_path)
    shutil.rmtree(renders / "page_12")
    head = images.write(lay, "J1915", renders, tmp_path / "img", "abc")
    assert (head["pages"], head["missing"], head["quality"]) == (2, [12], 75)
    rows = [json.loads(r) for r in (tmp_path / "img" / "images.jsonl").read_text().splitlines()]
    assert rows[0] == head and [r["page"] for r in rows[1:]] == [10, 11]
    (f,) = rows[1]["files"]
    assert (tmp_path / "img" / f["path"]).read_bytes()[8:12] == b"WEBP"
    with pytest.raises(bundle.BundleError):
        images.write(lay, "J1915", renders, tmp_path / "img", "abc")  # never into a used folder
    big = _renders(tmp_path / "big", (700, 900))
    with pytest.raises(images.ImageError, match="700×900"):
        images.write(lay, "J1915", big, tmp_path / "img2", "abc")
    assert not (tmp_path / "img2").exists()


def test_embedding_is_one_setting_and_allows_every_site():
    """Maintainer, 2026-12-18 (R5): any site may frame the reader; frame-ancestors is set
    in one place."""
    text = (WEB / "firebase.json").read_text(encoding="utf-8")
    assert text.count("frame-ancestors") == 1
    rules = serve.header_rules(WEB / "firebase.json")
    for page in ("/", "/index.html", "/embed.html"):
        csp = serve.headers_for(rules, page)["Content-Security-Policy"]
        assert csp.endswith("frame-ancestors *")
    for path in ("/grabar-reader.js", "/editions.json", "/fonts/NotoSansArmenian-v2.008.woff2"):
        assert serve.headers_for(rules, path)["Access-Control-Allow-Origin"] == "*", path
    assert serve.headers_for(rules, "/editions.json")["Cache-Control"] == "no-cache"
    assert "immutable" in serve.headers_for(rules, "/fonts/x.woff2")["Cache-Control"]
    # /v/ and the images are the public bucket's (R1), which any origin may read
    assert serve.bucket_headers(WEB / "bucket-cors.json") == {"Access-Control-Allow-Origin": "*"}


def _csp_sources(directive: str) -> list[str]:
    rules = serve.header_rules(WEB / "firebase.json")
    csp = serve.headers_for(rules, "/index.html")["Content-Security-Policy"]
    (d,) = [d.split()[1:] for d in csp.split(";") if d.split()[:1] == [directive]]
    return d


def test_every_host_editions_json_names_is_allowed_by_the_reader_pages_csp():
    """editions.json can repoint the data and the images (an abuse response, a CDN), and
    turn the embed report on, without republishing an edition: but the reader's own
    pages fetch only what their CSP allows, so each absolute origin it names must be
    there too (firebase.json, then a deploy)."""
    from urllib.parse import urlsplit

    eds = json.loads((WEB / "editions.json").read_text(encoding="utf-8"))
    for key, directive in (("data", "connect-src"), ("images", "img-src"),
                           ("embed_report", "connect-src")):
        url = eds.get(key)
        if not url or not urlsplit(url).scheme:
            continue  # relative: the reader's own origin, 'self'
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        assert origin in _csp_sources(directive), (key, origin)
    # the public bucket (E2) is allowed already
    assert "https://storage.googleapis.com" in _csp_sources("connect-src")
    assert "https://storage.googleapis.com" in _csp_sources("img-src")


def test_the_images_command_checks_its_page_range(tmp_path, capsys):
    from edition import __main__ as cli

    fx.write_layout(tmp_path)
    fx.write_sources(tmp_path)
    for bad, msg in (("abc", "a page or a range"), ("12-10", "a page or a range"),
                     ("90-99", "no page of the layout")):
        with pytest.raises(SystemExit, match=msg):
            cli.main(["images", str(tmp_path / "img"), "--renders", str(tmp_path), "--pages", bad,
                      "--layout-dir", str(tmp_path / "verified_lines"),
                      "--sources", str(tmp_path / "sources.json")])


def test_the_committed_editions_file_publishes_nothing_and_reports_nothing():
    eds = json.loads((WEB / "editions.json").read_text(encoding="utf-8"))
    assert (eds["format"], eds["version"]) == ("grabar-reader editions", 1)
    assert eds["current"] is None and eds["editions"] == [] and eds["embed_report"] is None
    assert (eds["data"], eds["images"]) == ("v/", "images/")


def _get(url: str) -> tuple[int, dict, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), b""


@pytest.fixture
def site(tmp_path):
    ed = _fixture_edition(tmp_path)
    out = _bundle(ed, tmp_path / "out")
    s = serve.Site(WEB, out, _renders(tmp_path))
    servers = serve.start(s, 0, 0)
    yield s
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def test_the_local_server_serves_the_reader_as_its_site_would(site):
    code, hs, body = _get(f"{site.reader_origin}/editions.json")
    eds = json.loads(body)
    assert code == 200 and eds["current"] == "reading-0" and eds["embed_report"] is None
    code, hs, _ = _get(f"{site.reader_origin}/v/reading-0/pages/10.json")
    assert code == 200 and hs["Access-Control-Allow-Origin"] == "*"
    code, hs, body = _get(f"{site.reader_origin}/images/J1915/p10-600.webp")
    assert code == 200 and hs["Content-Type"] == "image/png" and body[:4] == b"\x89PNG"
    code, hs, _ = _get(f"{site.reader_origin}/embed.html")
    assert hs["Content-Security-Policy"].endswith("frame-ancestors *")
    assert hs["Cache-Control"] == "no-store"
    # what a deploy leaves out (firebase.json's ignore list) isn't served either
    for path in ("/firebase.json", "/bucket-cors.json", "/dev/check.js", "/tests/reader.test.mjs"):
        assert _get(f"{site.reader_origin}{path}")[0] == 404, path
    # nor by a path with dot segments, sent as it is (curl --path-as-is)
    import http.client

    host, port = site.reader_origin.removeprefix("http://").split(":")
    for raw in ("/./firebase.json", "/dev/../firebase.json", "/x/../../reader_web/firebase.json"):
        conn = http.client.HTTPConnection(host, int(port), timeout=10)
        conn.request("GET", raw)
        assert conn.getresponse().status == 404, raw
        conn.close()
    assert _get(f"{site.host_origin}/check.js")[0] == 200
    assert _get(f"{site.reader_origin}/v/../../../etc/passwd")[0] == 404
    assert _get(f"{site.reader_origin}/images/J1915/p99-600.webp")[0] == 404
    code, _, body = _get(f"{site.host_origin}/")
    assert code == 200 and site.reader_origin.encode() in body and b"{{READER}}" not in body


@pytest.mark.skipif(CHROME is None, reason="no Chrome")
def test_the_component_works_from_another_origin_in_chrome(site, tmp_path):
    """The gate's "Embedding" check, locally: a page on another origin loads the module,
    shows a unit, a click on a word fires grabar-word and grabar-line, and the scan boxes
    the word's line on a page image fetched across origins; the printed view shows every
    line; Correct this fires grabar-correct."""
    url = (f"{site.host_origin}/check.html?unit=p10/bbbbbbbbbbbbbbbb&word="
           + urllib.request.quote("Մեսե․"))
    run = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run",
                          f"--user-data-dir={tmp_path / 'chrome'}", "--virtual-time-budget=20000",
                          "--dump-dom", url], capture_output=True, text=True, timeout=120)
    dom = run.stdout
    result = json.loads(dom.split('<pre id="result">', 1)[1].split("</pre>", 1)[0])
    assert result["errors"] == [], result
    assert result["version"] == 2
    assert result["word"] == {"text": "Մեսե․", "r": [14, 19], "lines": ["p11.001"]}
    assert result["boxes"] == 1 and result["views"] == 1 and result["image_cors"] is True, result
    assert result["image"] == f"{site.reader_origin}/images/J1915/p11-600.webp"
    assert result["pills"] == ["6", "7"] and result["printed_lines"] == 3
    assert result["correct"] == ["p11.001"]
    assert "CC BY-NC 4.0" in result["credit"] and "Edition reading-0" in result["credit"]


@pytest.mark.skipif(CHROME is None, reason="no Chrome")
def test_a_cited_line_and_correct_this_in_chrome(site, tmp_path):
    """A citation (``line=``) finds its unit and marks the line, with one tab stop in the
    text; its page pill opens the scan with the line boxed; Correct this names the whole
    line, and goes off once the scan turns to another page."""
    url = f"{site.host_origin}/check.html?line=p11.001"
    run = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run",
                          f"--user-data-dir={tmp_path / 'chrome'}", "--virtual-time-budget=20000",
                          "--dump-dom", url], capture_output=True, text=True, timeout=120)
    result = json.loads(run.stdout.split('<pre id="result">', 1)[1].split("</pre>", 1)[0])
    assert result["errors"] == [], result
    assert result["line"]["text"] == "Մեսե․" and result["line"]["focusable"] == 1
    assert result["keyboard"] == {"moved": True, "stops": 1, "word": "Աստուածածնի", "enter": {
        "document": True, "focus": "Back to the text", "wordKeepsStop": True}}
    assert result["correct"] == [{"lines": ["p11.001"], "text": "Մեսե․ Աստուածածնի"}]
    assert result["correct_after_turn"] is True
