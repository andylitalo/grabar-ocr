"""The committed data's text format (grabar_shared.jsonfmt): one JSON document, one record
per line. The writers are checked in tests/test_jsonfmt.py."""

from __future__ import annotations

import json

from grabar_shared import jsonfmt


def test_dumps_writes_one_record_per_line_and_round_trips() -> None:
    recs = {"p520/fedcba9876543210": {"text": None, "status": "illegible"},
            "p520/0123456789abcdef": {"text": "Ա․", "status": "done"}}
    text = jsonfmt.dumps(dict(sorted(recs.items())))
    assert json.loads(text) == recs
    assert text.splitlines() == [
        "{",
        ' "p520/0123456789abcdef": {"text": "Ա․", "status": "done"},',
        ' "p520/fedcba9876543210": {"text": null, "status": "illegible"}',
        "}",
    ]
    assert jsonfmt.dumps({}) == "{}\n" and jsonfmt.dumps([]) == "[]\n"
