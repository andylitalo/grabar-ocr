"""The audit draw (grabar_shared.audit), on the values the book-wide run pinned
(tests/test_ocr_eval_bookwide.py)."""

from __future__ import annotations

from grabar_shared.audit import BLANK, CONSENSUS_AUDIT, audit_u


def test_audit_u_is_pinned_per_seed_stream_and_region() -> None:
    r = "p520/5ca6df5c851878ef"
    assert audit_u("seed-0", CONSENSUS_AUDIT, r) == 0.8100076494118424
    assert audit_u("seed-0", BLANK, r) == 0.3966849690500609
    assert audit_u("seed-1", CONSENSUS_AUDIT, r) == 0.2636904904979438
    assert audit_u("seed-0", CONSENSUS_AUDIT, "p453/0000000000000000") == 0.22838945256497922


def test_audit_u_is_uniform_enough() -> None:
    us = [audit_u("s", CONSENSUS_AUDIT, f"p500/{i:016x}") for i in range(4000)]
    assert all(0 <= u < 1 for u in us)
    assert 0.08 < sum(u < 0.1 for u in us) / len(us) < 0.12
