"""Caller identity in hosted mode (DESIGN_HOSTED 3.5, H1): the `email` claim of the signature-verified IAP JWT.

`X-Goog-Authenticated-User-Email` is never a source of identity; when present it must equal the verified email, otherwise
the request is refused and `on_mismatch(verified_email)` is called (the caller traces `identity_mismatch`). Every failure returns None,
which the handler turns into one identical `401 unauthenticated`. Header and claim values are never logged here.
"""
from __future__ import annotations

import re
from typing import Callable

from .jwt_verify import JwtError, JwtVerifier

JWT_HEADER = "x-goog-iap-jwt-assertion"
EMAIL_HEADER = "X-Goog-Authenticated-User-Email"
EMAIL_PREFIX = "accounts.google.com:"
MAX_EMAIL_CHARS = 254
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def normalize_email(value: object) -> str | None:
    """Lowercased plain email of at most 254 characters, else None."""
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    return email if len(email) <= MAX_EMAIL_CHARS and _EMAIL.fullmatch(email) else None


def verified_email(headers, verifier: JwtVerifier, on_mismatch: Callable[[str], None] = lambda email: None) -> str | None:
    """The verified, lowercased caller email, or None (fail closed). `headers` is any case-insensitive header mapping."""
    token = headers.get(JWT_HEADER)
    if not token:
        return None
    try:
        email = normalize_email(verifier.verify(token).get("email"))
    except JwtError:
        return None
    except Exception:  # noqa: BLE001 - nothing unexpected may let a request through
        return None
    if email is None:
        return None
    get_all = getattr(headers, "get_all", None)
    unsigned = get_all(EMAIL_HEADER) if get_all else ([headers[EMAIL_HEADER]] if headers.get(EMAIL_HEADER) is not None else None)
    for raw in unsigned or []:
        value = raw.strip()
        if value.lower().startswith(EMAIL_PREFIX):
            value = value[len(EMAIL_PREFIX):]
        if value.strip().lower() != email:
            on_mismatch(email)
            return None
    return email
