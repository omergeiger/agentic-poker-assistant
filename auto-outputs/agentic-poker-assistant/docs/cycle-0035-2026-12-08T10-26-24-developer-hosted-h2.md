# Cycle 35 - developer - hosted H2

Delegation: build H2 (POST /session, server-issued ids bound to verified email, uniform 404, user on traces) plus architect follow-ups 1-4.

Report: api.py, limits.py (new SlidingWindow), session.py owner, jwt_verify.py, identity.py (on_mismatch takes email), config.py (iap_audience check), tests/test_hosted_h2.py (29 tests). 30/min window and busy 429 pulled forward from H3. Full suite 1354/1354 mocked. Deviations: early limits, 503 busy Retry-After 30 when table full, hosted DELETE /memory scoped to caller. No process left running.
