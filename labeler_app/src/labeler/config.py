"""Settings, from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

# The labeling screen's static files: labeler_app/web in a checkout. The app serves them
# only with dev sign-in or LABELER_WEB_DIR set, so the run.app URL never serves a dev
# sign-in page; Firebase Hosting serves them in the cloud.
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
LEASE = timedelta(days=7)  # a claim's lease, renewed by any save (Phase 12, "Claims")
# The audit plans (data/audit/<layout>-<cycle>.json) the accuracy panel reads: the
# checkout's in development; the container's copy (LABELER_AUDIT_PLANS, set in
# deploy/Dockerfile) in the cloud.
AUDIT_PLANS = Path(__file__).resolve().parents[3] / "data" / "audit"
# The contributor agreement and privacy note (labeler.agreement): the checkout's in
# development; the container's copy (LABELER_TEXTS, set in deploy/Dockerfile) in the cloud.
TEXTS = Path(__file__).resolve().parents[3] / "docs" / "labeler"


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth: str = "firebase"  # "firebase", or "dev" (local only)
    firebase_project: str = "grabar-ocr"
    images_dir: Path | None = None  # LABELER_IMAGES_DIR: page images in a local folder
    images_bucket: str | None = None  # LABELER_IMAGES_BUCKET: signed URLs to it (images.py)
    lease: timedelta = LEASE
    rate_limits: bool = True  # per-contributor token buckets (limits.py)
    web_dir: Path | None = None  # LABELER_WEB_DIR; with auth "dev", WEB_DIR by default
    audit_plans: Path | None = None  # LABELER_AUDIT_PLANS; AUDIT_PLANS by default
    accuracy_ttl: float = 60.0  # seconds the accuracy panel's numbers are reused
    snapshot_ttl: float = 60.0  # seconds the admins' text snapshot is reused
    # LABELER_CONTACT_EMAIL: the maintainer's address in the agreement and privacy note
    # (labeler.agreement); required unless auth is "dev". Never committed or logged.
    contact_email: str | None = field(default=None, repr=False)
    texts: Path | None = None  # LABELER_TEXTS; TEXTS by default

    def texts_dir(self) -> Path:
        """Where the agreement and privacy note are (see TEXTS)."""
        return self.texts if self.texts is not None else TEXTS

    def plans_dir(self) -> Path:
        """Where the audit plans are (see AUDIT_PLANS)."""
        return self.audit_plans if self.audit_plans is not None else AUDIT_PLANS

    def screen_dir(self) -> Path | None:
        """The static files to serve, if any (see WEB_DIR)."""
        if self.web_dir is not None:
            return self.web_dir
        return WEB_DIR if self.auth == "dev" and WEB_DIR.is_dir() else None

    @classmethod
    def from_env(cls) -> "Settings":
        images = os.environ.get("LABELER_IMAGES_DIR")
        bucket = os.environ.get("LABELER_IMAGES_BUCKET")
        if images and bucket:
            raise ValueError("set LABELER_IMAGES_DIR or LABELER_IMAGES_BUCKET, not both")
        web = os.environ.get("LABELER_WEB_DIR")
        plans = os.environ.get("LABELER_AUDIT_PLANS")
        texts = os.environ.get("LABELER_TEXTS")
        return cls(
            database_url=os.environ["LABELER_DATABASE_URL"],
            auth=os.environ.get("LABELER_AUTH", "firebase"),
            firebase_project=os.environ.get("LABELER_FIREBASE_PROJECT", "grabar-ocr"),
            images_dir=Path(images) if images else None,
            images_bucket=bucket or None,
            web_dir=Path(web) if web else None,
            audit_plans=Path(plans) if plans else None,
            contact_email=os.environ.get("LABELER_CONTACT_EMAIL") or None,
            texts=Path(texts) if texts else None,
        )
