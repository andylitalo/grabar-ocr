"""Page images from the private bucket: V4 signed URLs (docs/phase_12_hosted_labeler.md,
"Deploy"; maintainer, 2026-12-04).

The image routes keep their token and claim or lease checks, and in the cloud answer with
a signed GET URL for the page's object in ``LABELER_IMAGES_BUCKET``; the browser fetches
the image from GCS. Cloud Run has no private key, so the string to sign goes to the IAM
Credentials ``signBlob`` API as the service's own account (google-auth's ``iam.Signer``;
the account holds Token Creator on itself only). No Cloud Storage client library: the
canonical request is built here and tested against GCS's published V4 test vectors.

A URL is signed with its timestamp rounded down to a ``WINDOW`` and is valid for
``EXPIRES`` from then, so a page's URL is the same for everyone within a window (the
browser's cache can reuse the image) and has at least ``EXPIRES - WINDOW`` left when
handed out. Locally, ``LABELER_IMAGES_DIR`` serves files instead (``app._image``).
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

HOST = "storage.googleapis.com"
WINDOW = timedelta(minutes=30)
EXPIRES = timedelta(hours=1)
UNRESERVED = "-_.~"
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)


def signed_url(
    bucket: str,
    name: str,
    email: str,
    sign: Callable[[bytes], bytes],
    at: datetime,
    expires: timedelta = EXPIRES,
) -> str:
    """A V4 signed GET URL (path style, only ``host`` signed), signed at ``at``."""
    stamp = at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    scope = f"{stamp[:8]}/auto/storage/goog4_request"
    params = {
        "X-Goog-Algorithm": "GOOG4-RSA-SHA256",
        "X-Goog-Credential": f"{email}/{scope}",
        "X-Goog-Date": stamp,
        "X-Goog-Expires": str(int(expires.total_seconds())),
        "X-Goog-SignedHeaders": "host",
    }
    query = "&".join(f"{k}={quote(v, safe=UNRESERVED)}" for k, v in sorted(params.items()))
    path = f"/{bucket}/{quote(name, safe=UNRESERVED + '/')}"
    canonical = "\n".join(["GET", path, query, f"host:{HOST}\n", "host", "UNSIGNED-PAYLOAD"])
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    to_sign = "\n".join(["GOOG4-RSA-SHA256", stamp, scope, digest])
    return f"https://{HOST}{path}?{query}&X-Goog-Signature={sign(to_sign.encode()).hex()}"


class BucketImages:
    def __init__(
        self,
        bucket: str,
        email: str | None = None,
        sign: Callable[[bytes], bytes] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.bucket, self._email, self._sign, self._clock = bucket, email, sign, clock
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, datetime], str] = {}

    def _signer(self) -> tuple[str, Callable[[bytes], bytes]]:
        """Made at the first image, not at start. On Cloud Run the credentials are the
        service's account, whose email the metadata server gives on refresh."""
        if self._sign is None:
            import google.auth
            from google.auth import iam
            from google.auth.transport.requests import Request

            creds, _ = google.auth.default()
            request = Request()
            creds.refresh(request)
            self._email = self._email or creds.service_account_email
            self._sign = iam.Signer(request, creds, self._email).sign
        return self._email, self._sign

    def url(self, name: str) -> tuple[str, datetime]:
        """The object's signed URL and when it expires: one signBlob call per object and
        window."""
        now = self._clock()
        start = now - (now - EPOCH) % WINDOW
        with self._lock:
            if (name, start) not in self._cache:
                email, sign = self._signer()
                self._cache = {k: v for k, v in self._cache.items() if k[1] == start}
                self._cache[name, start] = signed_url(self.bucket, name, email, sign, start)
            return self._cache[name, start], start + EXPIRES
