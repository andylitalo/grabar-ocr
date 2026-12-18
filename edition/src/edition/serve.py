"""The reader on this machine (Phase 13, step 4): ``python -m edition serve BUNDLE``.

Two local origins, so the reader is tried as another site embeds it:

- the **reader's** (``--port``, 8095): ``reader_web/`` as its Hosting site serves it,
  with ``reader_web/firebase.json``'s headers and without the files its ``ignore`` list
  keeps out of a deploy (``firebase.json``, ``dev/``, ``tests/``); and what the public bucket serves in production (maintainer,
  2026-12-18, R1), with the CORS of ``reader_web/bucket-cors.json``: a build's ``/v/``
  (``BUNDLE/reader/v/``) and the page images under ``/images/`` (from ``--images``, the
  output of ``edition images``, else the local renders, served as PNG under the WebP
  names). Its ``editions.json`` names the bundle's edition, with the roots ``v/`` and
  ``images/``. Nothing is cached.
- a **host's** (``--host-port``, 8096): ``reader_web/dev/``, a page from another origin
  that loads the module and the iframe page from the reader's, ``{{READER}}`` replaced
  by the reader's origin.

Local only: it binds 127.0.0.1. Nothing here is deployed.
"""

from __future__ import annotations

import json
import mimetypes
import posixpath
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .images import render_path

HOST = "127.0.0.1"
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
         ".webp": "image/webp", ".png": "image/png", ".woff2": "font/woff2",
         ".html": "text/html; charset=utf-8", ".css": "text/css", ".txt": "text/plain"}
_IMAGE = re.compile(r"(?P<source>[^/]+)/p(?P<page>\d+)-(?P<w>\d+)\.webp")


def glob_regex(glob: str) -> re.Pattern:
    """A Firebase Hosting ``source`` glob as a regex: ``**`` any path, ``*`` one segment,
    ``@(a|b)`` one of."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):  # any folders, or none
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob.startswith("@(", i):
            j = glob.index(")", i)
            out, i = out + "(" + "|".join(map(re.escape, glob[i + 2 : j].split("|"))) + ")", j + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + "$")


def ignored(firebase_json: Path) -> list[re.Pattern]:
    """``hosting.ignore`` of a firebase.json: the files a deploy leaves out."""
    cfg = json.loads(firebase_json.read_text(encoding="utf-8"))["hosting"]
    return [glob_regex(g) for g in cfg.get("ignore", [])]


def header_rules(firebase_json: Path) -> list[tuple[re.Pattern, dict[str, str]]]:
    """``hosting.headers`` of a firebase.json, each as (pattern, headers)."""
    cfg = json.loads(firebase_json.read_text(encoding="utf-8"))["hosting"]
    out = []
    for rule in cfg.get("headers", []):
        pat = re.compile(rule["regex"]) if "regex" in rule else glob_regex(rule["source"])
        out.append((pat, {h["key"]: h["value"] for h in rule["headers"]}))
    return out


def bucket_headers(cors_json: Path) -> dict[str, str]:
    """The CORS header the bucket's CORS setting (``reader_web/bucket-cors.json``) gives a
    GET from any origin."""
    origins = {o for rule in json.loads(cors_json.read_text(encoding="utf-8")) for o in rule["origin"]}
    return {"Access-Control-Allow-Origin": "*"} if "*" in origins else {}


def headers_for(rules: list[tuple[re.Pattern, dict[str, str]]], path: str) -> dict[str, str]:
    """Every matching rule's headers, later ones winning."""
    out: dict[str, str] = {}
    for pat, hs in rules:
        if pat.match(path):
            out.update(hs)
    return out


@dataclass
class Site:
    web: Path  # reader_web/
    bundle: Path  # a build's OUT folder (reader/v/<edition>/ inside)
    renders: Path | None = None  # page_<N>/render.png
    images: Path | None = None  # an `edition images` OUT folder
    rules: list = field(default_factory=list)
    ignore: list = field(default_factory=list)
    bucket: dict[str, str] = field(default_factory=dict)
    reader_origin: str = ""
    host_origin: str = ""

    def editions(self) -> dict:
        v = self.bundle / "reader" / "v"
        eds = []
        for d in sorted(p for p in v.iterdir() if (p / "index.json").exists()):
            index = json.loads((d / "index.json").read_text(encoding="utf-8"))
            eds.append({"id": d.name, "release": index["release"]["id"]})
        return {"format": "grabar-reader editions", "version": 1,
                "current": eds[-1]["id"] if eds else None, "data": "v/", "images": "images/",
                "embed_report": None, "editions": eds}


def _inside(root: Path, rel: str) -> Path | None:
    p = (root / rel).resolve()
    return p if p.is_file() and p.is_relative_to(root.resolve()) else None


def _handler(site: Site, role: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:  # quiet
            pass

        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str]) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra.items():
                if k != "Cache-Control":  # nothing is cached here
                    self.send_header(k, v)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802
            path = unquote(urlsplit(self.path).path)
            found = self._reader(path) if role == "reader" else self._host(path)
            if found is None:
                self._send(404, b"not found\n", "text/plain", {})
                return
            body, ctype = found
            if role == "host":
                extra = {}
            elif path.startswith(("/v/", "/images/")):  # the bucket's, in production
                extra = {"X-Content-Type-Options": "nosniff", **site.bucket}
            else:
                extra = headers_for(site.rules, path)
            self._send(200, body, ctype, extra)

        def _reader(self, path: str) -> tuple[bytes, str] | None:
            if path == "/editions.json":
                return json.dumps(site.editions()).encode(), TYPES[".json"]
            if path.startswith("/v/"):
                f = _inside(site.bundle / "reader" / "v", path[3:])
                return (f.read_bytes(), TYPES[".json"]) if f else None
            if path.startswith("/images/"):
                rel = path[len("/images/"):]
                if site.images and (f := _inside(site.images, rel)):
                    return f.read_bytes(), TYPES[".webp"]
                m = _IMAGE.fullmatch(rel)
                if m and site.renders:
                    png = render_path(site.renders, int(m["page"]))
                    if png.exists():
                        return png.read_bytes(), TYPES[".png"]
                return None
            rel = "index.html" if path == "/" else posixpath.normpath(path.lstrip("/"))
            if rel.startswith("..") or any(pat.match(rel) for pat in site.ignore):  # not deployed
                return None
            f = _inside(site.web, rel)
            return (f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream")) if f else None

        def _host(self, path: str) -> tuple[bytes, str] | None:
            f = _inside(site.web / "dev", "host.html" if path == "/" else path.lstrip("/"))
            if not f:
                return None
            body = f.read_bytes()
            if f.suffix in (".html", ".js"):
                body = body.replace(b"{{READER}}", site.reader_origin.encode())
            return body, TYPES.get(f.suffix, mimetypes.guess_type(f.name)[0] or "text/plain")

    return Handler


def start(site: Site, port: int = 8095, host_port: int = 8096
          ) -> tuple[ThreadingHTTPServer, ThreadingHTTPServer]:
    """Both servers, running in daemon threads (port 0: any free port)."""
    reader = ThreadingHTTPServer((HOST, port), _handler(site, "reader"))
    host = ThreadingHTTPServer((HOST, host_port), _handler(site, "host"))
    site.reader_origin = f"http://{HOST}:{reader.server_address[1]}"
    site.host_origin = f"http://{HOST}:{host.server_address[1]}"
    site.rules = header_rules(site.web / "firebase.json")
    site.ignore = ignored(site.web / "firebase.json")
    site.bucket = bucket_headers(site.web / "bucket-cors.json")
    for s in (reader, host):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return reader, host

