"""The contributor agreement at sign-in (docs/phase_12_hosted_labeler.md, "Accounts and
licence"; maintainer, 2026-12-15).

The two texts are ``docs/labeler/contributor_agreement.md`` and ``privacy_note.md`` as
committed (``config.TEXTS``; ``LABELER_TEXTS`` in the container): read once when the app
starts, rendered to HTML here (``render``: the few Markdown forms they use, nothing
more), with ``{contact_email}`` filled in from ``LABELER_CONTACT_EMAIL``. The address is the maintainer's, shown to signed-in
contributors only; it is never committed, logged or stored.

The agreement's version is its own ``**Version N · YYYY-MM-DD**`` line, so a new version
of the text asks everyone again. A contributor who hasn't accepted the current version is
refused on every work route (``require``: 403 with ``code`` ``agreement-required``);
``/api/me``, the agreement routes and the admin routes still answer. Each acceptance is a
row of ``agreement_acceptance`` (contributor, version, when): kept per version, because
work done before a new version stays under the version accepted at the time (the
agreement, "If these terms change").
"""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .errors import Conflict, Forbidden

log = logging.getLogger("labeler")

AGREEMENT = "contributor_agreement.md"
PRIVACY = "privacy_note.md"
PLACEHOLDER = "{contact_email}"
# Where a link between the two texts goes on the screen: each text's element id.
ANCHORS = {AGREEMENT: "#agreement-text", PRIVACY: "#privacy-text"}
VERSION_LINE = re.compile(r"^\*\*Version (\d+) · (\d{4}-\d{2}-\d{2})\*\*$", re.MULTILINE)
# An address, loosely: one @, no spaces or markup characters, a dot after the @. Its twin
# is deploy.py's ADDRESS, which must stay the same so a deploy never passes an address the
# app then refuses at start.
ADDRESS = re.compile(r"^[^@\s<>\"'&]+@[^@\s<>\"'&]+\.[^@\s<>\"'&]+$")
CODE = "agreement-required"
# A local run without LABELER_CONTACT_EMAIL (dev sign-in only) shows this instead.
DEV_CONTACT = (
    "<em>(the maintainer's address: LABELER_CONTACT_EMAIL isn't set on this local run)</em>"
)


class AgreementRequired(Forbidden):
    """The current agreement isn't accepted yet: the screen shows it (``code``)."""

    code = CODE


@dataclass(frozen=True)
class Texts:
    version: int
    date: str
    agreement: str  # HTML
    privacy: str  # HTML


def version(text: str) -> tuple[int, str]:
    """The agreement's version and date, from its ``**Version N · date**`` line."""
    found = VERSION_LINE.findall(text)
    if len(found) != 1:
        raise ValueError(
            f"{AGREEMENT}: expected one '**Version N · YYYY-MM-DD**' line, found {len(found)}"
        )
    n, date = found[0]
    return int(n), date


def load(texts_dir: Path, contact_email: str | None, *, dev: bool = False) -> Texts:
    """Both texts, rendered, with the contact address filled in. Without an address, only
    a dev run starts (its texts say the address isn't set); a deploy refuses to start,
    so a contributor never sees a placeholder."""
    if contact_email is None or not contact_email.strip():
        if not dev:
            raise RuntimeError(
                "LABELER_CONTACT_EMAIL isn't set: the contributor agreement and privacy note "
                "name the maintainer's address (deploy.py passes it from the deploying shell)"
            )
        contact = DEV_CONTACT
    else:
        address = contact_email.strip()
        if not ADDRESS.match(address):
            raise RuntimeError("LABELER_CONTACT_EMAIL isn't an email address")
        esc = html.escape(address)
        contact = f'<a href="mailto:{esc}">{esc}</a>'
    agreement = (texts_dir / AGREEMENT).read_text(encoding="utf-8")
    privacy = (texts_dir / PRIVACY).read_text(encoding="utf-8")
    n, date = version(agreement)
    return Texts(
        version=n,
        date=date,
        agreement=_fill(render(agreement), contact),
        privacy=_fill(render(privacy), contact),
    )


def _fill(rendered: str, contact: str) -> str:
    if PLACEHOLDER not in rendered:
        raise ValueError(f"a text has no {PLACEHOLDER}: where does a contributor write?")
    return rendered.replace(PLACEHOLDER, contact)


# --- the record ----------------------------------------------------------------------------


def accepted(who: dict) -> int | None:
    """The latest version ``who`` accepted (the ``agreement_version`` the app's sign-in
    query adds to the contributor row), or None."""
    return who.get("agreement_version")


def require(who: dict, current: int) -> None:
    """Refuse a contributor who hasn't accepted ``current`` (admins too: the admin routes
    don't call this). The reason says what was lost and what to do, because a tab opened
    before the agreement's deploy shows it as is, after "Not saved: ", on the one line
    it refused (maintainer, 2026-12-15)."""
    if (accepted(who) or 0) < current:
        what = "is new" if accepted(who) is None else "has changed"
        raise AgreementRequired(
            f"the contributor agreement {what}. Only this line is unsaved; lines already "
            "saved are kept. Reload the page to read and accept the agreement, then save "
            "this line again"
        )


def status(conn: psycopg.Connection, who: dict, texts: Texts) -> dict:
    """Where ``who`` stands: the current version, the latest they accepted and when, and
    their credit choice."""
    row = conn.execute(
        "SELECT version, agreed_at FROM agreement_acceptance WHERE contributor = %s "
        "ORDER BY version DESC LIMIT 1",
        (who["id"],),
    ).fetchone()
    return {
        "version": texts.version,
        "date": texts.date,
        "accepted": row["version"] if row else None,
        "agreed_at": row["agreed_at"].isoformat() if row else None,
        "agreed": row is not None and row["version"] >= texts.version,
        "credit": who["credit"],
    }


def accept(
    conn: psycopg.Connection, who: dict, texts: Texts, version_seen: int, credit: bool
) -> dict:
    """``who`` accepts the version they were shown, with their credit choice. Accepting
    a version again keeps its first time and only sets the credit choice (the screen's
    settings use). 409 if the text changed since it was shown."""
    if version_seen != texts.version:
        raise Conflict(
            f"the agreement shown was version {version_seen}; it is now version "
            f"{texts.version}: reload to read it"
        )
    new = conn.execute(
        "INSERT INTO agreement_acceptance (contributor, version) VALUES (%s, %s) "
        "ON CONFLICT (contributor, version) DO NOTHING RETURNING agreed_at",
        (who["id"], texts.version),
    ).fetchone()
    conn.execute("UPDATE contributor SET credit = %s WHERE id = %s", (credit, who["id"]))
    if new is not None:
        # WARNING: the "labeler" logger has no handler under uvicorn, and Python's
        # last-resort handler writes WARNING and above only. Not an alert: no ``alert``
        # key. The id and first name only, never an email.
        log.warning(
            json.dumps(
                {
                    "agreement": texts.version,
                    "contributor": who["id"],
                    "first_name": who["first_name"],
                },
                ensure_ascii=False,
            )
        )
    return status(conn, {**who, "credit": credit}, texts)


# --- the Markdown the two texts use ---------------------------------------------------------

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING = re.compile(r"^(#{1,3}) +(.*)$")
_ITEM = re.compile(r"^( *)(-|\d+\.) +(.*)$")
# A list starts only at a bullet: numbered items only nest under one, so a paragraph line
# such as "1915. …" stays a paragraph.
_BULLET = re.compile(r"^- +")
_INLINE = re.compile(
    r"`([^`]+)`"  # code
    r"|\[([^\]]+)\]\(([^)\s]+)\)"  # [text](target)
    r"|(https?://[^\s<]*[^\s<.,;:)])"  # a bare URL, without its trailing punctuation
)
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def render(md: str) -> str:
    """The texts' Markdown as HTML: headings (``#`` as ``h2``, ``##`` as ``h3``),
    paragraphs, bullet and numbered lists one level deep under a bullet, a table, and
    inline ``**bold**``, code, links and bare URLs. Everything is escaped first; HTML
    comments are dropped; bold can't span code or a link. Not a general Markdown renderer:
    a form these texts don't use comes out as a paragraph."""
    lines = _COMMENT.sub("", md).splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if m := _HEADING.match(line):
            level = len(m.group(1)) + 1
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
        elif line.startswith("|"):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            out.append(_table(lines[i:j]))
            i = j
        elif _BULLET.match(line):
            j = i + 1
            while (
                j < len(lines)
                and lines[j].strip()
                and (lines[j].startswith(" ") or _BULLET.match(lines[j]))
            ):
                j += 1
            out.append(_list(lines[i:j]))
            i = j
        else:
            j = i + 1
            while (
                j < len(lines)
                and lines[j].strip()
                and not (
                    _HEADING.match(lines[j]) or lines[j].startswith("|") or _BULLET.match(lines[j])
                )
            ):
                j += 1
            out.append(f"<p>{_inline(' '.join(s.strip() for s in lines[i:j]))}</p>")
            i = j
    return "\n".join(out) + "\n"


def _list(block: list[str]) -> str:
    """A list: top-level items, each with its continuation lines and at most one nested
    list (its items indented)."""
    items: list[dict] = []
    for line in block:
        m = _ITEM.match(line)
        if m and not m.group(1):
            items.append({"kind": m.group(2), "text": [m.group(3)], "sub": []})
        elif m:
            items[-1]["sub"].append({"kind": m.group(2), "text": [m.group(3)]})
        elif items[-1]["sub"]:
            items[-1]["sub"][-1]["text"].append(line.strip())
        else:
            items[-1]["text"].append(line.strip())

    def tag(kind: str) -> str:
        return "ul" if kind == "-" else "ol"

    def li(item: dict) -> str:
        body = _inline(" ".join(item["text"]))
        sub = item.get("sub")
        if sub:
            t = tag(sub[0]["kind"])
            body += f"<{t}>" + "".join(li(s) for s in sub) + f"</{t}>"
        return f"<li>{body}</li>"

    t = tag(items[0]["kind"])
    return f"<{t}>" + "".join(li(it) for it in items) + f"</{t}>"


def _table(block: list[str]) -> str:
    def cells(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    head, rows = cells(block[0]), [cells(r) for r in block[2:]]
    th = "".join(f"<th>{_inline(c)}</th>" for c in head)
    body = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def _inline(text: str) -> str:
    """Escaped, then code, links and bare URLs; bold only in the text outside them, so a
    ``**`` in a URL or a code span stays as it is."""
    text = html.escape(text, quote=True)

    def bold(part: str) -> str:
        return _BOLD.sub(r"<strong>\1</strong>", part)

    def one(m: re.Match) -> str:
        if m.group(1) is not None:
            return f"<code>{m.group(1)}</code>"
        if m.group(2) is not None:
            label = bold(m.group(2))
            target = html.unescape(m.group(3))
            if target in ANCHORS:
                return f'<a href="{ANCHORS[target]}">{label}</a>'
            if target.startswith(("https://", "http://")):
                return _external(m.group(3), label)
            return label  # a repo path: no link on the screen
        return _external(m.group(4), m.group(4))

    out, at = [], 0
    for m in _INLINE.finditer(text):
        out += [bold(text[at : m.start()]), one(m)]
        at = m.end()
    out.append(bold(text[at:]))
    return "".join(out)


def _external(href: str, label: str) -> str:
    return f'<a href="{href}" target="_blank" rel="noopener noreferrer">{label}</a>'
