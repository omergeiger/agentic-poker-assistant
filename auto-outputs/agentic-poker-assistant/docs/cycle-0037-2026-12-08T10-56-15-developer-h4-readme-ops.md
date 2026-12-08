# Cycle 37 - developer - H4 README ops and API sections

- Delegation: build H4 per DESIGN_HOSTED.md section 13.
- Report: README Hosted API and Ops notes (notice, IAP-bound sessions, limits, restart resets counters, Console limit is the real cap, PSA_LIVE_PLAY_POLICY switch, 30-day logs); DEPLOY_LOCAL pointer; tests/test_hosted_h4.py (5 tests).
- Gate evidence: foreground suite 1375 passed. Dockerfile unchanged (PSA_HOSTED needs PSA_IAP_AUDIENCE, set on the service).
- Verdict: delivered, pending review.
