"""ES256 verification of the IAP signed header `x-goog-iap-jwt-assertion` (DESIGN_HOSTED 3.5, H7, ADR-30).

Only `verify` decides anything: it returns the claims of a token whose signature, `alg`, `kid`, `iss`, `aud`, `exp` and
`iat` all check out, and raises `JwtError` for everything else (fail closed, including a key fetch that fails). The public
keys are cached by `kid`; the cache is refetched at most once per 5 minutes, and only when an unknown `kid` arrives or the
cache is older than 1 hour, so a flood of bad tokens cannot cause a flood of outbound fetches. Stale keys keep verifying
while the fetch fails. No network access happens unless `verify` needs keys and no `fetch` function was injected.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import threading
import time
import urllib.request
from typing import Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

IAP_ISSUER = "https://cloud.google.com/iap"
KEYS_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"
SKEW_S = 30
MAX_LIFETIME_S = 600 + 2 * SKEW_S
MIN_REFETCH_S = 300
MAX_KEY_AGE_S = 3600
MAX_TOKEN_CHARS = 8192
FETCH_TIMEOUT_S = 5


class JwtError(Exception):
    """The token is not acceptable; the message is for tests and traces, never for the client."""


def _b64(part: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    except (binascii.Error, ValueError):
        raise JwtError("bad base64") from None


def _json_object(part: str) -> dict:
    try:
        obj = json.loads(_b64(part))
    except (ValueError, UnicodeDecodeError):
        raise JwtError("bad json") from None
    if not isinstance(obj, dict):
        raise JwtError("not an object")
    return obj


def fetch_iap_keys() -> list[dict]:
    """Download the IAP JWK set (the only network call of this module)."""
    with urllib.request.urlopen(KEYS_URL, timeout=FETCH_TIMEOUT_S) as resp:     # noqa: S310 - fixed https URL
        return json.loads(resp.read(65536))["keys"]


def _public_key(jwk: dict) -> ec.EllipticCurvePublicKey:
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ValueError("not an EC P-256 key")
    x, y = (int.from_bytes(_b64(jwk[c]), "big") for c in ("x", "y"))
    return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()


class JwtVerifier:
    def __init__(self, audience: str, fetch: Callable[[], list[dict]] = fetch_iap_keys,
                 clock: Callable[[], float] = time.time):
        if not audience:
            raise ValueError("audience must not be empty")
        self.audience, self._fetch, self._clock = audience, fetch, clock
        self._keys: dict[str, ec.EllipticCurvePublicKey] = {}
        self._loaded_at: float | None = None
        self._last_attempt: float | None = None
        self._lock = threading.Lock()

    def _key(self, kid: str) -> ec.EllipticCurvePublicKey:
        with self._lock:
            now = self._clock()
            stale = self._loaded_at is None or now - self._loaded_at > MAX_KEY_AGE_S
            wanted = kid not in self._keys or stale
            if wanted and (self._last_attempt is None or now - self._last_attempt >= MIN_REFETCH_S):
                self._last_attempt = now
                try:
                    keys = {}
                    for jwk in self._fetch():
                        try:
                            keys[str(jwk["kid"])] = _public_key(jwk)
                        except (KeyError, TypeError, ValueError, JwtError):
                            continue                        # one malformed key never poisons the others
                    if keys:
                        self._keys, self._loaded_at = keys, now
                except Exception:                           # noqa: BLE001 - any fetch failure keeps the old keys
                    pass
            key = self._keys.get(kid)
        if key is None:
            raise JwtError("no key for kid")
        return key

    def verify(self, token: str) -> dict:
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS:
            raise JwtError("bad token")
        parts = token.split(".")
        if len(parts) != 3:
            raise JwtError("not a JWS")
        header = _json_object(parts[0])
        if header.get("alg") != "ES256":
            raise JwtError("alg")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise JwtError("kid")
        sig = _b64(parts[2])
        if len(sig) != 64:
            raise JwtError("signature length")
        key = self._key(kid)
        r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        try:
            key.verify(encode_dss_signature(r, s), f"{parts[0]}.{parts[1]}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
        except (InvalidSignature, UnicodeEncodeError):
            raise JwtError("signature") from None
        claims = _json_object(parts[1])
        if claims.get("iss") != IAP_ISSUER:
            raise JwtError("iss")
        if claims.get("aud") != self.audience:
            raise JwtError("aud")
        exp, iat, now = claims.get("exp"), claims.get("iat"), self._clock()
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (exp, iat)):
            raise JwtError("exp or iat missing")
        if not (math.isfinite(exp) and math.isfinite(iat)):
            raise JwtError("exp or iat not finite")
        if exp < now - SKEW_S:
            raise JwtError("expired")
        if iat > now + SKEW_S:
            raise JwtError("iat in the future")
        if exp - iat > MAX_LIFETIME_S:
            raise JwtError("lifetime too long")
        return claims
