# Cycle 34 - developer - H1 + H7 identity and JWT verification

Delegation: build H1 with H7 per DESIGN_HOSTED.md rev 3.
Report: jwt_verify.py (ES256 only, iss/aud/exp/iat, bounded key cache, fail closed), identity.py (verified email only, header must match else 401), hosted/iap_audience config, CSRF rule, uniform 401, /health minimal, trace `user` field. `cryptography==51.0.1` pinned, requirements test updated.
Gate evidence: full suite 1325 passed (1263 + 62 new), mocked only. No deviations. H2 items (POST /session, owners, limits) left.
