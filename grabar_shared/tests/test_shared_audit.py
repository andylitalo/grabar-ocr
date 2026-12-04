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


def test_a_seed_file_is_checked_and_committed_to_by_its_sha256() -> None:
    import hashlib

    import pytest

    from grabar_shared.audit import SEED_FORMAT, check_seed, seed_sha256

    rec = {"format": SEED_FORMAT, "layout": "review-2026", "seed": "ab12"}
    assert check_seed(rec, "review-2026") == "ab12"
    assert seed_sha256("ab12") == hashlib.sha256(b"ab12").hexdigest()
    with pytest.raises(ValueError):
        check_seed(rec, "other-layout")
    with pytest.raises(ValueError):
        check_seed({**rec, "format": "x"}, "review-2026")
