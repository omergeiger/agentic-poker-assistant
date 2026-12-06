# Cycle 17 - developer - increment 8 HTTP API

Delegation: build HTTP API, /health, serve command, setup/install step.

Report:
- New: api.py (stdlib ThreadingHTTPServer, 127.0.0.1:8787), scripts/setup.sh, scripts/smoke_test.py, README.md, tests/test_api.py (47), tests/e2e/test_api_e2e.py (8).
- Changed: cli.py (serve), config.py and config/default.yaml (host, port, session_ttl_s).
- Routes: GET /health, POST /chat, GET/DELETE /memory, POST /session/end.
- Full suite 936/936 (881 + 55), key unset, mock LLM.
- Smoke script PASS; port freed; no leftover processes.
- Install via .pth file in venv (no setuptools offline).
- Six deviations from DESIGN reported (see ADR-19).
