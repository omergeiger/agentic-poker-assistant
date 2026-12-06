# Cycle 16 - developer - increment 7 terminal client

Delegation: build terminal client with __main__ entry, open_memory/close wiring, degraded notice, MemoryStore.mcp_status().

Report: 881/881 unit+e2e tests pass (53 new: 37 cli, 7 mcp_status, 9 e2e subprocess). New cli.py, __main__.py, MockPolicyLLM; mcp_status() added; stub grep 0 hits; no leftover processes.
Deviations: serve deferred to inc 8; package not installed in venv (PYTHONPATH/.pth); MockPolicyLLM; per-line flush with notices on stderr; wipe --yes.
