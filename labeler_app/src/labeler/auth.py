"""Who is asking: a Firebase ID token in the ``Authorization`` header (Firebase Hosting
strips cookies other than ``__session``; Phase 12, "Cloud"), or, locally, a dev stub.

The token is verified with google-auth's ``verify_firebase_token`` (audience: the
Firebase project), as in the infrastructure smoke test. The ``*.run.app`` URL is
reachable without Hosting, so every route but health checks the token itself.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Callable, Protocol

from fastapi import Request

from .errors import LabelerError


class Unauthenticated(LabelerError):
    status = 401


class Authenticator(Protocol):
    def uid(self, request: Request) -> str:
        """The caller's Firebase user id; ``Unauthenticated`` if there is none."""


class CachingRequest:
    """A google-auth transport that keeps a successful GET (Google's signing certs) until
    its ``Cache-Control: max-age`` runs out, so a token check doesn't fetch the certs on
    every request. ``inner`` is the real transport; ``clock`` is for tests."""

    def __init__(self, inner: Callable[..., Any], clock: Callable[[], float] = time.monotonic):
        self._inner, self._clock = inner, clock
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: Any = None,
        headers: Any = None,
        timeout: Any = None,
        **kwargs: Any,
    ) -> Any:
        if method != "GET":
            return self._inner(
                url, method=method, body=body, headers=headers, timeout=timeout, **kwargs
            )
        with self._lock:
            hit = self._cache.get(url)
            if hit and hit[0] > self._clock():
                return hit[1]
        response = self._inner(
            url, method=method, body=body, headers=headers, timeout=timeout, **kwargs
        )
        age = _max_age(response.headers.get("cache-control", "")) if response.status == 200 else 0
        if age > 0:
            with self._lock:
                self._cache[url] = (self._clock() + age, response)
        return response


def _max_age(cache_control: str) -> int:
    m = re.search(r"max-age=(\d+)", cache_control)
    return int(m.group(1)) if m else 0


class FirebaseAuth:
    def __init__(self, project: str) -> None:
        import google.auth.transport.requests

        self.project = project
        self._transport = CachingRequest(google.auth.transport.requests.Request())

    def uid(self, request: Request) -> str:
        from google.oauth2 import id_token

        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise Unauthenticated("sign in")
        try:
            claims = id_token.verify_firebase_token(token, self._transport, audience=self.project)
        except ValueError:
            raise Unauthenticated("sign in again") from None
        if not claims or not claims.get("sub"):
            raise Unauthenticated("sign in again")
        return claims["sub"]


class DevAuth:
    """Local only: the user id is the ``X-Dev-User`` header. Refuses to exist on Cloud
    Run (``K_SERVICE`` is set there)."""

    def __init__(self) -> None:
        if os.environ.get("K_SERVICE"):
            raise RuntimeError("LABELER_AUTH=dev is for local runs; refusing on Cloud Run")

    def uid(self, request: Request) -> str:
        uid = request.headers.get("x-dev-user")
        if not uid:
            raise Unauthenticated("no X-Dev-User header")
        return uid


def authenticator(mode: str, project: str) -> Authenticator:
    if mode == "firebase":
        return FirebaseAuth(project)
    if mode == "dev":
        return DevAuth()
    raise ValueError(f"unknown auth mode {mode!r}; expected 'firebase' or 'dev'")
